"""Finds the projects, looks at each of them once a day, and answers what the app asks about it.

Two rules hold everywhere:

- Only a passing check closes a problem. What could not be read today stays as it was yesterday.
- Reading GitHub happens in worker threads; every row is written by the one thread that holds the lease.
"""
from __future__ import annotations

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from time import monotonic, sleep
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional
from uuid import uuid4
from zoneinfo import ZoneInfo

from ..bot_context import owner_home
from ..events.notifications import DAILY_CHECK_KIND, GITHUB_PROJECT, NotificationEngine, _machine_zone
from ..persistence.service import StewardshipService
from ..persistence.store import Store, iso
from . import own, rules, words
from .errors import DailyCheckError, NotThere
from .github import GitHub, GitHubError
from .store import CHECK_OF, DailyStore
from .tasks import TaskBoard

logger = logging.getLogger(__name__)

LEASE = "daily-check"
LEASE_SECONDS = 300
LOOK_BACK_DAYS = 60
LATELY_DAYS = 45  # "projects you worked on lately"
READERS = 6
TICK_SECONDS = 60  # how often a run that is under way says so
CHANGE_SECONDS = 15  # how long a change to a task waits for another one; stopping a bot takes a few seconds
# Without one of these there is nothing to read at all; any other failure concerns one project.
STOPS_EVERYTHING = frozenset({"missing", "signed_out", "limit"})
NEEDS_A_PERSON = frozenset({"missing", "signed_out"})  # waiting doesn't help
ITSELF = "itself"  # what an alert is about when the daily check doesn't work
DEFAULTS: Dict[str, Any] = {"on": False, "time": "07:00", "wait_days": 3, "follow_new": True, "checks": {"builds": True, "replies": True, "own": True},
                            "tell": {"popup": True, "discord": True}}  # besides the app itself, which always shows it
_HHMM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
ASIDE_WORDS = {"quiet": "You put this aside. You hear about it again if it gets fixed and then breaks.", "week": "You put this aside for a week."}


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _LostLease(Exception):
    """Another process of Hermes has taken over."""


class _Lease:
    """The right to run, which one process of Hermes has at a time, kept for as long as the work takes.

    A thread of its own renews it, however long GitHub or a command needs. A computer that slept may find that another
    process took over meanwhile: ``confirm`` is asked right before anything is written.
    """

    def __init__(self, db: DailyStore, name: str, holder: str) -> None:
        self.db, self.name, self.holder = db, name, holder
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._keep, name=f"{name}-lease", daemon=True)

    def __enter__(self) -> "_Lease":
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self._done.set()
        self._thread.join()
        self.db.store.mutex_release(self.name, self.holder)

    def _keep(self) -> None:
        try:
            while not self._done.wait(TICK_SECONDS):
                try:
                    self.db.renew(self.name, self.holder, seconds=LEASE_SECONDS)
                except Exception:  # a busy database: the next minute is another chance
                    logger.info("A lease of the daily check could not be renewed", exc_info=True)
        finally:
            self.db.store.close_thread()

    def confirm(self) -> None:
        if not self.db.renew(self.name, self.holder, seconds=LEASE_SECONDS):
            raise _LostLease


class DailyCheck:
    def __init__(self, store: Store, *, github: Optional[GitHub] = None, board: Optional[TaskBoard] = None, zone: Optional[str] = None) -> None:
        self.store = store
        self.db = DailyStore(store)
        self.github = github or GitHub()
        self.board = board or TaskBoard(lambda: owner_home(store.db_path))
        self.alerts = NotificationEngine(store, StewardshipService(store), zone=zone)
        self.zone = ZoneInfo(zone or _machine_zone())
        self._search: Dict[str, Any] = {"state": "idle"}
        self._search_lock = threading.Lock()
        self._own_waiting: set[str] = set()  # the versions of own checks that somebody asked for

    def now(self) -> datetime:
        return self.store._clock()

    def today(self) -> date:
        return self.now().astimezone(self.zone).date()

    # ---- settings ---------------------------------------------------------- #

    def settings(self) -> Dict[str, Any]:
        kept = self.db.settings()
        return {**DEFAULTS, **kept, **{group: {**DEFAULTS[group], **(kept.get(group) or {})} for group in ("checks", "tell")}}

    def change(self, patch: Dict[str, Any], *, actor: str) -> Dict[str, Any]:
        """Save the given settings, and let the list follow them."""
        unknown = sorted(set(patch) - set(DEFAULTS))
        if unknown:
            raise DailyCheckError(f"unknown setting: {', '.join(unknown)}")
        for key in ("on", "follow_new"):
            if key in patch and not isinstance(patch[key], bool):
                raise DailyCheckError(f"{key} must be true or false")
        if "time" in patch and not (isinstance(patch["time"], str) and _HHMM.fullmatch(patch["time"])):
            raise DailyCheckError("time must be written like 07:00")
        if "wait_days" in patch and (type(patch["wait_days"]) is not int or not 1 <= patch["wait_days"] <= 60):
            raise DailyCheckError("wait_days must be a number from 1 to 60")
        for group in ("checks", "tell"):
            switches = patch.get(group, {})
            if not isinstance(switches, dict) or set(switches) - set(DEFAULTS[group]) or any(not isinstance(value, bool) for value in switches.values()):
                raise DailyCheckError(f"{group} can switch {words.listed(DEFAULTS[group])} on or off")
        since = {"on_since": iso(self.now())} if patch.get("on") and not self.settings()["on"] else {}  # for _gave_up
        self.db.save_settings({**patch, **since}, actor=actor)
        self.store.audit(actor=actor, interface="daily_check", action="daily_check.settings", subject=LEASE, detail=patch)
        self._follow_settings()
        if patch.get("on") is False:
            self._switched_off()
        return self.settings()

    def _follow_settings(self) -> None:
        for problem in self.db.follow_settings(self.today().isoformat()):
            self.alerts.resolve_about(DAILY_CHECK_KIND, str(problem["id"]), note="It is not checked any more.")

    def _switched_off(self) -> None:
        self.alerts.resolve_about(DAILY_CHECK_KIND, ITSELF, note="The daily check was switched off.")

    # ---- projects ---------------------------------------------------------- #

    def find(self) -> Dict[str, Any]:
        """Ask GitHub for the projects in the background. ``search`` in :meth:`projects` tells how it goes."""
        with self._search_lock:
            if self._search["state"] != "searching":
                self._search = {"state": "searching"}
                threading.Thread(target=self._find, name="daily-check-find", daemon=True).start()
            return dict(self._search)

    def _find(self) -> None:
        try:
            self.find_now()
            self._search = {"state": "done"}
        except GitHubError as error:
            self._search = {"state": "failed", "code": error.code, "message": str(error)}
        except Exception:
            logger.exception("Looking for GitHub projects failed")
            self._search = {"state": "failed", "code": "failed", "message": "Looking for your projects didn't work. Try again."}
        finally:
            self.store.close_thread()

    def find_now(self, *, checking: bool = False) -> List[str]:
        """Read the projects worked on lately; returns the new ones that are watched from now on. ``checking`` is for a check
        itself, which has the lease."""
        settings = self.settings()
        found = self.github.projects(_iso(self.now() - timedelta(days=LATELY_DAYS)))
        added = self.db.keep_projects(found["projects"], watch_new=settings["on"] and settings["follow_new"], unless=None if checking else LEASE)
        self._follow_settings()
        return added

    def start(self, repos: Iterable[str], *, at: str, actor: str) -> bool:
        """Switch the daily check on for exactly these projects, and run it now in the background."""
        self.pick(repos, at=at, actor=actor)
        return self.begin()

    def pick(self, repos: Iterable[str], *, at: str, actor: str) -> None:
        """Switch the daily check on for exactly these projects."""
        wanted = list(dict.fromkeys(repos))
        unknown = [repo for repo in wanted if self.db.project(repo) is None]
        if not wanted or unknown:
            raise DailyCheckError(f"not in the list of your projects: {words.listed(unknown[:5])}" if unknown else "pick at least one project")
        self.change({"on": True, "time": at}, actor=actor)
        self.db.watch(wanted, only=True)
        self._follow_settings()

    def watch(self, repo: str, on: bool, *, actor: str) -> None:
        self._project(repo)
        if on:
            self.db.watch([repo], only=False)
        else:
            self.db.unwatch(repo)
        self._follow_settings()
        self.store.audit(actor=actor, interface="daily_check", action="daily_check.watch" if on else "daily_check.unwatch", subject=repo)

    def switch(self, repo: str, check: str, on: bool, *, actor: str) -> None:
        """Switch one check on or off for one project."""
        self._project(repo)
        self.db.skip(repo, check, not on)
        self._follow_settings()
        self.store.audit(actor=actor, interface="daily_check", action="daily_check.check_on" if on else "daily_check.check_off", subject=repo, detail={"check": check})

    def _project(self, repo: str) -> Dict[str, Any]:
        project = self.db.project(repo)
        if project is None:
            raise NotThere(f"{repo} is not in the list of your projects")
        return project

    def _close(self, problem: Dict[str, Any], day: str, why: str) -> None:
        self.db.close_problem(problem["id"], day=day, why=why)
        note = {"passed": "It is fixed.", "removed": "There is nothing left to check."}.get(why, "It is not checked any more.")
        self.alerts.resolve_about(DAILY_CHECK_KIND, str(problem["id"]), note=note)

    # ---- putting a problem aside -------------------------------------------- #

    def aside(self, problem_id: int, how: str, *, actor: str) -> None:
        problem = self._open_problem(problem_id)
        if how not in ("quiet", "week", "never"):
            raise DailyCheckError("a problem is put aside as quiet, week or never")
        if how == "never" and problem["kind"] == "account":
            raise DailyCheckError("this one can only be put aside, not switched off")
        if "never" in (how, problem["aside"]):
            self.db.skip(problem["repo"], CHECK_OF[problem["kind"]], how == "never")
        until = (self.today() + timedelta(days=7)).isoformat() if how == "week" else None
        self.db.put_aside(problem_id, how, until=until, actor=actor)
        self._follow_settings()  # the same check may have found more in this project
        self.alerts.resolve_about(DAILY_CHECK_KIND, str(problem_id), note="It was put aside.")
        self.store.audit(actor=actor, interface="daily_check", action="daily_check.aside", subject=problem["key"], detail={"how": how})

    def bring_back(self, problem_id: int, *, actor: str) -> None:
        problem = self._open_problem(problem_id)
        if problem["aside"] == "never":
            self.db.skip(problem["repo"], CHECK_OF[problem["kind"]], False)
        self.db.put_aside(problem_id, None, until=None, actor=None)
        self._follow_settings()
        self.store.audit(actor=actor, interface="daily_check", action="daily_check.back", subject=problem["key"])

    # ---- tasks -------------------------------------------------------------- #

    def task(self, problem: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The problem's task as it stands on Hermes's board; ``unknown`` when the board does not answer."""
        kept = problem["task"]
        if not kept:
            return None
        try:
            task = self.board.read(kept["id"])
        except DailyCheckError:
            return {"id": kept["id"], "title": kept["title"], "bot": None, "state": "unknown", "result": None, "done_at": None, "told": None}
        return task and {**task, "told": kept.get("told") if kept.get("told") == task["done_at"] else None}

    @contextmanager
    def _changing(self, problem_id: int) -> Iterator[None]:
        """One change to a problem's task at a time. Two at once could lose sight of a bot that is working."""
        name, holder, until = f"daily-task:{problem_id}", uuid4().hex, monotonic() + CHANGE_SECONDS
        while not self.store.mutex_acquire(name, holder, ttl_seconds=LEASE_SECONDS):
            if monotonic() > until:
                raise DailyCheckError("Somebody is changing this task right now. Try again in a moment.")
            sleep(0.05)
        try:
            yield
        finally:
            self.store.mutex_release(name, holder)

    def make_task(self, problem_id: int, *, actor: str) -> None:
        """A task with everything known about the problem. It waits until somebody gives it to a bot."""
        with self._changing(problem_id):
            problem = self._open_problem(problem_id)
            if self.task(problem) is None:
                self._new_task(problem, actor)
                self.store.audit(actor=actor, interface="daily_check", action="daily_check.task_made", subject=problem["key"])

    def _new_task(self, problem: Dict[str, Any], actor: str) -> str:
        calendar = words.Calendar(self.zone, self.today())
        title = words.describe(problem, calendar)["task"]
        if title is None:
            raise DailyCheckError("only you can fix this one, so there is no task to make")
        body = words.instructions(problem, calendar, branch=(self.db.project(problem["repo"]) or {}).get("branch") or "main")
        task_id = self.board.make(title=title, body=body, key=f"daily-check:{problem['key']}:{problem['first_day']}:{problem['id']}", by=actor)
        self.db.set_task(problem["id"], {"id": task_id, "title": title})
        return task_id

    def give_task(self, problem_id: int, bot: Optional[str], *, actor: str) -> None:
        """Give the task to a bot, and Hermes starts it. ``None`` takes it back, which stops a bot that is on it."""
        with self._changing(problem_id):
            problem = self._open_problem(problem_id)
            task = self.task(problem)
            if task is None:
                raise NotThere("there is no task for this problem yet")
            if task["state"] == "unknown":  # who has it can't be known, so nothing may look as if it had worked
                raise DailyCheckError("Hermes's board can't be reached right now. Try again in a moment.")
            if bot is not None and bot not in self.board.bots():
                raise DailyCheckError(f"Hermes has no bot called {words.name(bot, 40)}")
            if bot == task["bot"] and task["state"] not in ("done", "stuck"):
                return
            task_id = task["id"]
            if task["state"] != "waiting" or task["bot"]:
                self.board.drop(task_id)
                task_id = self._new_task(problem, actor)
            if bot is not None:
                self.board.give(task_id, bot)
            self.store.audit(actor=actor, interface="daily_check", action="daily_check.task_given" if bot else "daily_check.task_taken_back", subject=problem["key"], detail={"bot": bot})

    def drop_task(self, problem_id: int, *, actor: str) -> None:
        """Undo: the task leaves the board. Hermes keeps it in its archive."""
        with self._changing(problem_id):
            problem = self._any_problem(problem_id)
            if self.task(problem) is not None:
                self.board.drop(problem["task"]["id"])
            self.db.set_task(problem_id, None)
            self.store.audit(actor=actor, interface="daily_check", action="daily_check.task_dropped", subject=problem["key"])

    def close_task(self, problem_id: int, *, actor: str) -> None:
        """The problem is over, so its task may be too."""
        with self._changing(problem_id):
            problem = self._any_problem(problem_id)
            task = self.task(problem)
            if task is None:
                raise NotThere("there is no task for this problem")
            if task["state"] == "waiting":
                self.board.close(task["id"], "The daily check found the problem gone.")
            elif task["state"] != "done":
                self.board.drop(task["id"])  # a bot has it; taking it off the board is what stops the bot
            self.store.audit(actor=actor, interface="daily_check", action="daily_check.task_closed", subject=problem["key"])

    def _any_problem(self, problem_id: int) -> Dict[str, Any]:
        problem = self.db.problem(problem_id)
        if problem is None:
            raise NotThere("this problem is not in the list any more")
        return problem

    def _open_problem(self, problem_id: int) -> Dict[str, Any]:
        problem = self._any_problem(problem_id)
        if problem["closed_day"]:
            raise DailyCheckError("this problem is over")
        return problem

    # ---- a project's own check ----------------------------------------------- #

    def own_hint(self, repo: str) -> Dict[str, str]:
        """What to propose for a project without an own check: its folder, if Hermes knows it, and its usual test command."""
        project = self._project(repo)
        return {"folder": own.folder_for(repo, self.board.folders()) or "", "command": own.TESTS.get(project.get("language") or "", "")}

    def add_own(self, repo: str, folder: str, command: str, *, actor: str) -> None:
        """Allow one command for one project, and run it now, so that a mistake in it shows right away."""
        self._project(repo)
        check = own.read(repo, folder, command)
        self.remove_own(repo, actor=actor, quiet=True)
        self.db.save_own(repo, check, actor=actor)
        self.store.audit(actor=actor, interface="daily_check", action="daily_check.own_added", subject=repo, detail=check)
        self.run_own(repo)

    def remove_own(self, repo: str, *, actor: str, quiet: bool = False) -> None:
        if repo not in self.db.own_checks():
            return
        self.db.drop_own(repo)
        self._follow_settings()
        self.db.no_fix(f"{repo}|own", self.today().isoformat())
        if not quiet:
            self.store.audit(actor=actor, interface="daily_check", action="daily_check.own_removed", subject=repo)

    def run_own(self, repo: str) -> bool:
        """Run it in the background as soon as it is its turn. False when it is waiting or running already."""
        check = self.db.own_checks().get(repo)
        if check is None:
            raise NotThere("this project has no check of its own")
        version = check["version"]
        with self._search_lock:
            if version in self._own_waiting or self._own_runs(check):
                return False
            self._own_waiting.add(version)

        def work() -> None:
            try:
                self._run_one_own(version)
            except Exception:
                logger.exception("A project's own check stopped")
            finally:
                self._own_waiting.discard(version)
                self.store.close_thread()

        threading.Thread(target=work, name="daily-check-own", daemon=True).start()
        return True

    def _run_one_own(self, version: str, *, daily: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Run one own check when it is its turn: one command at a time, whichever process of Hermes starts it.

        ``version`` says which one. When it was removed or replaced meanwhile, it does not run; a new one has its own request.
        ``daily`` is when the daily round began: that one also wants the check to be switched on, and leaves out what ran
        since. Returns nothing when nothing was run.
        """
        with own.turn(self.store.db_path) as run:
            check = next((one for one in self.db.own_checks().values() if one["version"] == version), None)
            project = check and self.db.project(check["repo"])
            if check is None or project is None:
                return None
            settings = self.settings()
            if daily and ((check["last_at"] or "") >= daily or not (settings["on"] and project["watched"] and self._wants(project, settings, "own"))):
                return None
            self.db.own_starts(version, at=_iso(self.now()))
            return self._own_result(check, run(check))

    def own_busy(self, repo: str) -> bool:
        """Whether it runs or waits for its turn."""
        check = self.db.own_checks().get(repo)
        return check is not None and (check["version"] in self._own_waiting or self._own_runs(check))

    def _own_runs(self, check: Dict[str, Any]) -> bool:
        """Whether it runs right now, in whichever process of Hermes. The mark alone may be from one that died."""
        return bool(check["started_at"]) and own.busy(self.store.db_path)

    def _own_result(self, check: Dict[str, Any], result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Keep how a run went. ``new`` is the problem's key when it fails and that is new. Only a pass closes the problem."""
        day, at = self.today().isoformat(), _iso(self.now())
        repo = self.db.own_ran(check["version"], result, at=at)
        if repo is None:
            return None  # removed or replaced while it ran
        key = f"{repo}|own"
        known = self.db.problems("key=? AND (closed_day IS NULL OR returns=1)", (key,))
        before = next((one for one in known if one["facts"]["version"] == check["version"]), None)  # another command is another problem
        if result["ok"] and before:
            self._close(before, day, "passed")
        new = result["ok"] is False and self.db.save_problem(key, rules.own_problem(repo, check, result["lines"], at, before)[key], day=day)
        return {**result, "repo": repo, "command": check["command"], "new": key if new else None}

    # ---- the check ---------------------------------------------------------- #

    def begin(self) -> bool:
        """Run the check in the background. False when one is already on its way."""
        holder = uuid4().hex
        if not self.store.mutex_acquire(LEASE, holder, ttl_seconds=LEASE_SECONDS):
            return False
        self.db.start_day(self.today().isoformat())

        def work() -> None:
            try:
                self._guarded(holder)
            finally:
                self.store.close_thread()

        threading.Thread(target=work, name="daily-check", daemon=True).start()
        return True

    def run(self) -> bool:
        """The same, waiting for the end. False when one is already on its way."""
        holder = uuid4().hex
        if not self.store.mutex_acquire(LEASE, holder, ttl_seconds=LEASE_SECONDS):
            return False
        self._guarded(holder)
        return True

    def _guarded(self, holder: str) -> None:
        day = self.today()
        with _Lease(self.db, LEASE, holder) as lease:
            try:
                self.db.start_day(day.isoformat())
                self._check(day, lease)
            except _LostLease:
                logger.info("The daily check stopped: another process of Hermes took over")
            except GitHubError as error:
                self._gave_up(day, lease, error.code, str(error))
            except Exception:
                logger.exception("The daily check stopped")
                self._gave_up(day, lease, "failed", "The check stopped half way. Nothing was changed; it is tried again later.")

    def _gave_up(self, day: date, lease: _Lease, code: str, message: str) -> None:
        """Keep why it didn't work. Silence has to mean that all is quiet, so after two days, or at once when only a person
        can help, that is told as well."""
        try:
            lease.confirm()
        except _LostLease:
            return  # the day belongs to the process that took over
        self.db.finish_day(day.isoformat(), error={"code": code, "message": message})
        last, calendar = self.db.last_done(), words.Calendar(self.zone, day)
        worked = last["done_at"] if last else None
        since = max(worked or "", self.settings().get("on_since", "")) or iso(self.now())  # switched off it couldn't work
        if (code in NEEDS_A_PERSON or calendar.waited(since) > 1) and not self.alerts.told_since(DAILY_CHECK_KIND, ITSELF, since):
            self.alerts.create(GITHUB_PROJECT + "Daily check", severity="high", kind=DAILY_CHECK_KIND, title=words.not_working(worked, message, calendar),
                               dedupe_key=f"daily:{ITSELF}", ref=ITSELF, delivered_at=iso(self.now()))
            if not self.settings()["on"]:  # asked after it was made, so that switching off always wins
                self._switched_off()

    def _check(self, day: date, lease: _Lease) -> None:
        settings = self.settings()
        first = self.db.last_done() is None
        self.find_now(checking=True)
        projects = self.db.projects(watched=True)
        steps = len(projects) + (1 if first else 0)

        def progress(done: int, label: str) -> None:
            self.db.progress(day.isoformat(), {"done": done, "total": steps, "label": label})

        progress(0, "")
        untested = (self._look_back if first else self._look_now)(day, projects, settings, progress, lease)
        looked = self._cover(projects, settings)
        untested += self._run_own_checks(day.isoformat(), lambda label: progress(len(projects), label), tell=not first)
        lease.confirm()
        self.db.finish_day(day.isoformat(), projects=looked, untested=untested)
        self.alerts.resolve_about(DAILY_CHECK_KIND, ITSELF, note="It works again.")

    def _cover(self, projects: List[Dict[str, Any]], settings: Dict[str, Any]) -> int:
        """Remember what this look covered, without what somebody switched off meanwhile; returns how many projects it was about."""
        asked, now = {project["repo"]: self.wanted(project, settings) for project in projects}, self.settings()
        looked = {project["repo"]: [check for check in self.wanted(project, now) if check in asked[project["repo"]]]
                  for project in self.db.projects(watched=True) if project["repo"] in asked}
        self.db.cover(looked)
        return sum(map(bool, looked.values()))

    def _each(self, projects: List[Dict[str, Any]], read: Callable[[Dict[str, Any]], Any], progress: Callable[[int, str], None]) -> Dict[str, Any]:
        """``read`` for every project, several at once. A project that cannot be read gets its ``GitHubError``;
        when none can, that error is raised."""
        out: Dict[str, Any] = {}
        with ThreadPoolExecutor(READERS, thread_name_prefix="daily-check-read") as pool:
            asked = {pool.submit(read, project): project["repo"] for project in projects}
            try:
                for done, future in enumerate(as_completed(asked), start=1):
                    repo = asked[future]
                    try:
                        out[repo] = future.result()
                    except GitHubError as error:
                        if error.code in STOPS_EVERYTHING:
                            raise
                        out[repo] = error
                    progress(done, words.project_name(repo))
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
        errors = [got for got in out.values() if isinstance(got, GitHubError)]
        if errors and len(errors) == len(out):
            raise errors[0]
        return out

    def wanted(self, project: Dict[str, Any], settings: Dict[str, Any]) -> List[str]:
        """The checks that have something to look at in this project."""
        return [check for check in settings["checks"] if self._wants(project, settings, check)]

    def _run_own_checks(self, day: str, step: Callable[[str], None], *, tell: bool) -> List[Dict[str, Any]]:
        """Every project's own check, one after another. Returns those that could not run."""
        begun, stuck, news = _iso(self.now()), [], []
        for repo, check in self.db.own_checks().items():
            step(words.project_name(repo))
            ran = self._run_one_own(check["version"], daily=begun)
            if ran and ran["new"]:
                news.append(ran["new"])
            if ran and ran["ok"] is None:
                stuck.append({"repo": ran["repo"], "why": "own", "workflow": own.shown(ran["command"]), "newest": _iso(self.now()), "runs": 0, "url": None, "trouble": ran["trouble"]})
        news += [problem["key"] for problem in self.db.wake(day, own=True)]
        if tell:
            still = self.db.open_now()
            self._tell(still[key] for key in news if key in still)
            self._look_at_tasks([problem for key, problem in still.items() if problem["kind"] == "own" and key not in news], day)
        return stuck

    @staticmethod
    def _wants(project: Dict[str, Any], settings: Dict[str, Any], check: str) -> bool:
        return settings["checks"][check] and check not in project["skip"] and project.get(f"has_{check}", True)

    def _look_now(self, day: date, projects: List[Dict[str, Any]], settings: Dict[str, Any], progress: Callable[[int, str], None], lease: _Lease) -> List[Dict[str, Any]]:
        at, before = self.now(), self.db.open_now()
        threads = self.github.threads([p["repo"] for p in projects if self._wants(p, settings, "replies")])

        def read(project: Dict[str, Any]) -> Dict[str, Any]:
            repo, builds, waiting = project["repo"], None, None
            if self._wants(project, settings, "builds"):
                known = (before.get(f"{repo}|build") or {"facts": {"parts": []}})["facts"]["parts"]
                builds = self._builds(project, at, {part["flow"]: part for part in known})
            if self._wants(project, settings, "replies"):
                if repo not in threads:
                    raise GitHubError("not_found")
                waiting = rules.read_waiting(threads[repo]["rows"], at, wait_days=settings["wait_days"])
                for row in waiting:
                    row["about"] = self._about(repo, row, before)
            return {"builds": builds, "waiting": waiting}

        read_all = self._each(projects, read, progress)
        lease.confirm()
        found: Dict[str, Dict[str, Any]] = {}
        untested: List[Dict[str, Any]] = []
        readings: Dict[str, Dict[str, Any]] = {}
        for repo, got in read_all.items():
            if isinstance(got, GitHubError):
                untested.append(self._not_read(repo, got, at))
                continue
            found |= rules.problems(repo, got["builds"], got["waiting"])
            if got["builds"]:
                readings[repo] = got["builds"]
                untested += [{**entry, "repo": repo} for entry in got["builds"]["untested"].values()]
        unread = {repo for repo, got in read_all.items() if isinstance(got, GitHubError)}
        private = {project["repo"] for project in projects if project["private"] and self._wants(project, settings, "builds")}
        if private:
            found |= rules.account_problem(rules.read_account(readings, at, before.get(rules.ACCOUNT_KEY)))
        today = day.isoformat()
        for key, problem in before.items():
            repo, parts, why = problem["repo"], problem["facts"].get("parts") or [], "passed"
            if key in found or repo in unread or problem["aside"] == "never" or problem["kind"] == "own":
                continue
            if problem["kind"] == "account":
                if private & unread:
                    continue  # one that could not be read may still be refused
                why = "passed" if private else "setting"
            elif problem["kind"] == "build":
                why = "passed" if any(part["flow"] in readings.get(repo, {"passing": []})["passing"] for part in parts) else "removed"
            elif repo in threads and not threads[repo]["all"] and not {part["number"] for part in parts} & {row["number"] for row in threads[repo]["rows"]}:
                continue  # behind more than could be read, so nobody knows
            self._close(problem, today, why)
        new = [key for key, problem in found.items() if self.db.save_problem(key, problem, day=today)]
        self.db.keep_builds({repo: reading["names"] for repo, reading in readings.items()})
        news = list(dict.fromkeys(new + [problem["key"] for problem in self.db.wake(today, own=False)]))
        still = self.db.open_now()
        self._tell(still[key] for key in news if key in still)  # somebody may have switched one off this very second
        # Only what was really looked at today: an answer may be on GitHub already in a project that could not be read.
        self._look_at_tasks([problem for key, problem in still.items() if key not in news and problem["repo"] not in unread and problem["kind"] != "own"], today)
        return untested

    @staticmethod
    def _not_read(repo: str, error: GitHubError, at: datetime) -> Dict[str, Any]:
        """A project that could not be read. Even one GitHub does not know stays on the list: perhaps only the sign-in changed."""
        return {"repo": repo, "why": "gone" if error.code == "not_found" else "unread", "workflow": "", "newest": _iso(at), "runs": 0, "url": None}

    # ---- telling ------------------------------------------------------------ #

    def _tell(self, problems: Iterable[Dict[str, Any]], *, says: Optional[str] = None) -> None:
        """One alert for each problem that is news. It closes by itself when the problem does."""
        calendar = words.Calendar(self.zone, self.today())
        for problem in problems:
            told, ref = words.describe(problem, calendar), str(problem["id"])
            self.alerts.resolve_about(DAILY_CHECK_KIND, ref, note="There is newer news about it.")
            self.alerts.create(GITHUB_PROJECT + (problem["repo"] or words.ACCOUNT), severity="medium" if problem["kind"] == "reply" else "high", kind=DAILY_CHECK_KIND,
                               title=says or told["alert"], body=told["facts"], dedupe_key=f"daily:{ref}", ref=ref, delivered_at=iso(self.now()))
            now = self.db.problem(problem["id"])  # asked after it was made, so that putting it aside or switching it off always wins
            if now is None or now["aside"] or now["closed_day"]:
                self.alerts.resolve_about(DAILY_CHECK_KIND, ref, note="Nobody wants to hear about it any more.")

    def _look_at_tasks(self, problems: List[Dict[str, Any]], day: str) -> None:
        """Say it once when a task is done and its problem is still there."""
        for problem in problems:
            task = None if problem["aside"] else self.task(problem)
            if task is None or task["state"] != "done" or task["told"] or not task["done_at"]:
                continue
            if problem["kind"] == "reply":
                still_wrong = self.now() - rules.when(task["done_at"]) >= timedelta(hours=12)
            else:
                still_wrong = any(part["newest"] > task["done_at"] for part in problem["facts"].get("parts") or [problem["facts"]])
            says = words.task_words({**task, "told": task["done_at"]}, problem["kind"], words.Calendar(self.zone, self.today()))["text"]
            if still_wrong and self.db.told_of_task(problem["id"], task["id"], task["done_at"], day=day, text=says):
                self._tell([problem], says=says)

    def _builds(self, project: Dict[str, Any], at: datetime, known: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
        """Every build of one project today, with what a person needs to know about the failing ones."""
        repo, branch = project["repo"], project["branch"]
        active, why = self.github.active_flows(repo), self._why(repo)
        known = {flow: part for flow, part in known.items() if active is None or flow in active}
        runs, _ = self.github.past_runs(repo, branch, (at - timedelta(days=100)).date().isoformat(), flows=active or (), pages=3)
        for flow in known.keys() - {run["flow"] for run in runs}:
            runs += self.github.runs(repo, branch, flow)
        runs = [run for run in runs if active is None or run["flow"] in active]  # a build that was removed fails no more
        reading = rules.read_builds(runs, at, why, private=project["private"], keep=known)
        for flow, part in known.items():  # only a pass ends it: runs that were cancelled or never started say nothing
            if flow not in reading["passing"]:
                reading["failing"].setdefault(flow, part)
        reading["names"] = sorted({run["name"] for run in runs} | {part["workflow"] for part in reading["failing"].values()})
        reading["failing"] = {flow: self._deepen(repo, branch, part, known.get(flow), why) for flow, part in reading["failing"].items()}
        return reading

    def _why(self, repo: str) -> rules.Why:
        kept: Dict[int, Dict[str, Any]] = {}

        def why(run: int) -> Dict[str, Any]:
            if run not in kept:
                try:
                    kept[run] = self.github.why(repo, run)
                except GitHubError as error:
                    if error.code != "not_found":
                        raise
                    kept[run] = {"kind": "step", "job": None, "job_id": None, "step": None, "jobs": 0, "url": None}  # deleted since: it failed, and more is not known
            return kept[run]

        return why

    def _deepen(self, repo: str, branch: str, part: Dict[str, Any], known: Optional[Dict[str, Any]], why: rules.Why) -> Dict[str, Any]:
        """Since when it really fails, what it said last, and whether a fix is waiting."""
        if known and known.get("deep") and known["newest"] == part["newest"]:
            part = dict(known)
        else:
            runs = self.github.runs(repo, branch, part["flow"], pages=8, good_before=part["newest"])
            row = rules.streak([run for run in runs if run["at"] <= part["newest"]], why)
            if row:
                part = {**part, "runs": row[0], "since": row[1], "last_good": row[2]}
            job = part["why"].get("job_id")
            part = {**part, "deep": True, "lines": self.github.last_lines(repo, job) if job else []}
        return {**part, "fix": self.github.fix(repo, branch, part["flow"], part["since"], part["newest"])}

    def _about(self, repo: str, row: Dict[str, Any], before: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """How an issue or pull request begins; read once."""
        kept = (before.get(f"{repo}|reply|{row['by']}") or {"facts": {"parts": []}})["facts"]["parts"]
        known = next((part.get("about") for part in kept if part["number"] == row["number"]), None)
        if known:
            return known
        try:
            thread = self.github.thread(repo, row["kind"], row["number"])
        except GitHubError as error:
            if error.code in STOPS_EVERYTHING:
                raise
            return {}
        return {"text": thread["text"], "files": thread["files"]}

    # ---- the first look back ------------------------------------------------- #

    def _look_back(self, today: date, projects: List[Dict[str, Any]], settings: Dict[str, Any], progress: Callable[[int, str], None], lease: _Lease) -> List[Dict[str, Any]]:
        """What the check would have said on each of the last 60 days, so the first page is not an empty one.

        The day before those 60 only sets the scene: what was already wrong then is old, not new.
        """
        hour, minute = (int(part) for part in settings["time"].split(":"))
        days = [today - timedelta(days=back) for back in range(LOOK_BACK_DAYS, -1, -1)]
        now = self.now()
        moments = [min(datetime.combine(day, time(hour, minute), self.zone), now) for day in days[:-1]] + [now]
        since = (days[0] - timedelta(days=60)).isoformat()
        wanted = [p["repo"] for p in projects if self._wants(p, settings, "replies")]
        threads = {repo: found["rows"] for repo, found in self.github.threads(wanted).items()}
        for repo, found in self.github.threads(wanted, since=_iso(moments[0])).items():
            seen = {row["number"] for row in found["rows"]}
            threads[repo] = found["rows"] + [row for row in threads.get(repo, []) if row["number"] not in seen]

        def read(project: Dict[str, Any]) -> Dict[str, Any]:
            repo, waiting = project["repo"], [[] for _ in moments]
            if self._wants(project, settings, "replies"):
                if repo not in threads:
                    raise GitHubError("not_found")
                waiting = [rules.read_waiting(threads[repo], at, wait_days=settings["wait_days"]) for at in moments]
                for row in waiting[-1]:
                    row["about"] = self._about(repo, row, {})
            if not self._wants(project, settings, "builds"):
                return {"builds": [None for _ in moments], "waiting": waiting, "known_from": None}
            active = self.github.active_flows(repo)
            runs, known_from = self.github.past_runs(repo, project["branch"], since, flows=active or ())
            newest = {run["flow"]: max(r["at"] for r in runs if r["flow"] == run["flow"]) for run in runs}
            living = {flow for flow, moment in newest.items() if (active is None or flow in active) and now - rules.when(moment) <= timedelta(days=rules.STALE_DAYS)}
            for flow in living:
                oldest = min((run for run in runs if run["flow"] == flow), key=lambda run: run["at"])
                if not oldest["ok"]:  # it failed before the time we look at: since when, and has it ever passed?
                    more = self.github.runs(repo, project["branch"], flow, pages=8, good_before=oldest["at"])
                    runs = list({run["id"]: run for run in [*runs, *more]}.values())
            why = self._why(repo)
            builds = [rules.read_builds([run for run in runs if run["flow"] in living], at, why, private=project["private"], keep=living) for at in moments]
            builds[-1]["failing"] = {flow: self._deepen(repo, project["branch"], part, None, why) for flow, part in builds[-1]["failing"].items()}
            names = sorted({run["name"] for run in runs if active is None or run["flow"] in active})
            for reading in builds:
                reading["names"] = names
            return {"builds": builds, "waiting": waiting, "known_from": known_from}

        read_all = self._each(projects, read, progress)
        progress(len(projects), f"Looking back over the last {LOOK_BACK_DAYS} days")
        not_read = [self._not_read(repo, got, now) for repo, got in read_all.items() if isinstance(got, GitHubError)]
        read_all = {repo: got for repo, got in read_all.items() if not isinstance(got, GitHubError)}
        asked = {p["repo"] for p in projects if any(self._wants(p, settings, check) for check in ("builds", "replies"))}
        rows: List[Dict[str, Any]] = []
        past: List[Dict[str, Any]] = []
        open_now: Dict[str, Dict[str, Any]] = {}
        untested: List[Dict[str, Any]] = []
        for index, (day, at) in enumerate(zip(days, moments)):
            found: Dict[str, Dict[str, Any]] = {}
            untested = list(not_read) if day == today else []
            for repo, got in read_all.items():
                found |= rules.problems(repo, got["builds"][index], got["waiting"][index])
                untested += [{**entry, "repo": repo} for entry in (got["builds"][index] or {"untested": {}})["untested"].values()]
            readings = {repo: got["builds"][index] for repo, got in read_all.items() if got["builds"][index]}
            found |= rules.account_problem(rules.read_account(readings, at, open_now.get(rules.ACCOUNT_KEY)))
            for key in open_now.keys() - found.keys():
                open_now.pop(key)["closed_day"] = day.isoformat()
            for key, problem in found.items():
                if key not in open_now:
                    start = read_all[problem["repo"]]["known_from"] if problem["kind"] == "build" else None
                    known = start is None or at - rules.when(start) > timedelta(days=2)
                    open_now[key] = {"key": key, "repo": problem["repo"], "kind": problem["kind"], "first_day": (day if known else days[0]).isoformat(), "closed_day": None, "then": []}
                    rows.append(open_now[key])
                row = open_now[key]
                row.update(since=problem["since"], facts=problem["facts"], last_day=day.isoformat())
                row["then"].append((day.isoformat() if row["then"] else row["first_day"], problem["since"], problem["facts"]))
            if day != today:
                known = {repo for repo, got in read_all.items() if repo in asked and (got["known_from"] is None or rules.when(got["known_from"]) <= at)}
                past.append({"day": day.isoformat(), "known": known | {entry["repo"] for entry in untested}, "untested": untested})
        for row in past:  # the projects somebody can say something about, that day
            row["projects"] = len(row["known"] | {one["repo"] for one in rows if one["repo"] and one["first_day"] <= row["day"] and (one["closed_day"] or "9") > row["day"]})
        lease.confirm()
        self.db.save_past(past, rows)
        self.db.keep_builds({repo: got["builds"][-1]["names"] for repo, got in read_all.items() if got["builds"][-1]})
        return untested
