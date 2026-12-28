"""The daily check's own rows: which projects are watched, their problems, and one row for every day.

A problem lives from the day it was first reported to the day it closed, so any earlier day can be told again: it was
open on day D when ``first_day <= D`` and it had not closed by then.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, Iterable, List, Optional
from uuid import uuid4

from ..persistence.store import Store, iso
from .rules import when

SETTINGS_KEY = "daily_check"
# New that day. What left again the same day because somebody switched it off never was.
_NEW = "first_day = {} AND NOT (closed_why IS 'setting' AND closed_day = first_day)"
_PROJECTS = "SELECT *, EXISTS(SELECT 1 FROM daily_own_checks o WHERE o.repo = daily_projects.repo) AS has_own FROM daily_projects"
CHECK_OF = {"build": "builds", "account": "builds", "reply": "replies", "own": "own"}  # the switch that covers a problem


class DailyStore:
    def __init__(self, store: Store) -> None:
        self.store = store

    def _now(self) -> str:
        return iso(self.store._clock())

    # ---- settings ---------------------------------------------------------- #

    def settings(self) -> Dict[str, Any]:
        row = self.store._conn.execute("SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
        return self.store._uj(row["value_json"], {}) if row else {}

    def save_settings(self, patch: Dict[str, Any], *, actor: str) -> None:
        """Save these settings and keep the others, in one step, so that two changes made at once both last."""
        with self.store.tx() as cx:
            row = cx.execute("SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
            value = self.store._uj(row["value_json"], {}) if row else {}
            for key, wanted in patch.items():
                value[key] = {**(value.get(key) or {}), **wanted} if isinstance(wanted, dict) else wanted
            cx.execute("INSERT INTO dockyard_app_settings(key, value_json, updated_at, updated_by) VALUES(?,?,?,?)"
                       " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                       (SETTINGS_KEY, self.store._j(value), self._now(), actor))

    # ---- projects ---------------------------------------------------------- #

    def _project(self, row: Any) -> Dict[str, Any]:
        return {"repo": row["repo"], "watched": bool(row["watched"]) and "#" not in row["repo"], "has_own": bool(row["has_own"]), "looked": self.store._uj(row["looked_json"], []), "skip": self.store._uj(row["skip_json"], []), **self.store._uj(row["info_json"], {})}

    def projects(self, *, watched: Optional[bool] = None) -> List[Dict[str, Any]]:
        # "me/shop#7" lost the address "me/shop" to another project (keep_projects). Until GitHub shows it again, only earlier days do.
        where, args = " WHERE instr(repo, '#')=0", ()
        if watched is not None:
            where, args = f"{where} AND watched=?", (int(watched),)
        return [self._project(row) for row in self.store._conn.execute(f"{_PROJECTS}{where} ORDER BY repo", args)]

    def project(self, repo: str) -> Optional[Dict[str, Any]]:
        row = self.store._conn.execute(f"{_PROJECTS} WHERE repo=?", (repo,)).fetchone()
        return self._project(row) if row else None

    def keep_projects(self, found: Iterable[Dict[str, Any]], *, watch_new: bool, unless: Optional[str] = None) -> List[str]:
        """Save what GitHub says about each project; returns the new ones that are watched from now on.

        A project is its id, not its address: it can get a new one, and another project can take the old one. Nothing moves
        while somebody has the lease ``unless``: a check knows the projects by their names then, and the next one sorts it out.
        """
        found, added, now = list(found), [], self._now()
        with self.store.tx() as cx:
            known = {row["repo"]: self.store._uj(row["info_json"], {}) for row in cx.execute("SELECT repo, info_json FROM daily_projects")}

            def move(before: str, repo: str) -> None:
                self._rename(cx, before, repo)
                known[repo] = known.pop(before)

            if unless and self.store.mutex_holder(unless):
                names = {info["id"]: repo for repo, info in known.items()}
                found = [one for one in found if known.get(one["repo"], one)["id"] == one["id"] and names.get(one["id"], one["repo"]) == one["repo"]]
            for project in found:  # first free every address that is another project's by now
                owner = known.get(project["repo"], project)["id"]
                if owner != project["id"]:
                    move(project["repo"], f"{project['repo']}#{owner}")
            names = {info["id"]: repo for repo, info in known.items()}
            for project in found:
                repo = project["repo"]
                if names.get(project["id"], repo) != repo:
                    move(names[project["id"]], repo)
                builds = known.get(repo, {}).get("builds")
                info = self.store._j({**({"builds": builds} if builds else {}), **{key: value for key, value in project.items() if key != "repo"}})
                watched = int(watch_new and not project["fork"] and repo not in known)
                cx.execute("INSERT INTO daily_projects(repo, watched, info_json, added_at, updated_at) VALUES(?,?,?,?,?)"
                           " ON CONFLICT(repo) DO UPDATE SET info_json=excluded.info_json, updated_at=excluded.updated_at",
                           (repo, watched, info, now, now))
                if watched:
                    added.append(repo)
        return added

    def _rename(self, cx: Any, before: str, repo: str) -> None:
        """The same project at another address: one project, not two. What is known about it goes along."""
        cx.execute("UPDATE daily_projects SET repo=? WHERE repo=?", (repo, before))
        cx.execute("UPDATE daily_problems SET repo=?, key=? || substr(key, ?) WHERE repo=?", (repo, repo, len(before) + 1, before))
        cx.execute("UPDATE daily_own_checks SET repo=? WHERE repo=?", (repo, before))
        for row in cx.execute("SELECT day, untested_json FROM daily_runs WHERE untested_json <> '[]'").fetchall():
            entries = [{**entry, "repo": repo} if entry["repo"] == before else entry for entry in self.store._uj(row["untested_json"], [])]
            cx.execute("UPDATE daily_runs SET untested_json=? WHERE day=?", (self.store._j(entries), row["day"]))

    def keep_builds(self, names: Dict[str, List[str]]) -> None:
        """Remember what the builds of each project are called."""
        with self.store.tx() as cx:
            for repo, builds in names.items():
                row = cx.execute("SELECT info_json FROM daily_projects WHERE repo=?", (repo,)).fetchone()
                if row is not None:
                    cx.execute("UPDATE daily_projects SET info_json=? WHERE repo=?", (self.store._j({**self.store._uj(row["info_json"], {}), "builds": builds}), repo))

    def watch(self, repos: Iterable[str], *, only: bool) -> None:
        """Watch these projects; with ``only`` no others."""
        wanted, now = list(repos), self._now()
        with self.store.tx() as cx:
            if only:
                cx.execute(f"UPDATE daily_projects SET watched=0, updated_at=? WHERE watched=1 AND repo NOT IN ({','.join('?' * len(wanted))})", (now, *wanted))
            cx.executemany("UPDATE daily_projects SET watched=1, updated_at=? WHERE repo=? AND watched=0", [(now, repo) for repo in wanted])

    def unwatch(self, repo: str) -> None:
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_projects SET watched=0, updated_at=? WHERE repo=?", (self._now(), repo))

    def skip(self, repo: str, check: str, on: bool) -> None:
        """Switch one check off (``on``) or back on for one project. Back on, what was put aside with it is back in the list."""
        with self.store.tx() as cx:
            row = cx.execute("SELECT skip_json FROM daily_projects WHERE repo=?", (repo,)).fetchone()
            if row is not None:
                kept = set(self.store._uj(row["skip_json"], [])) - {check} | ({check} if on else set())
                cx.execute("UPDATE daily_projects SET skip_json=?, updated_at=? WHERE repo=?", (self.store._j(sorted(kept)), self._now(), repo))
            for problem in [] if on else self.problems("repo=? AND aside='never'", (repo,)):
                if CHECK_OF[problem["kind"]] == check:
                    cx.execute("UPDATE daily_problems SET aside=NULL, aside_by=NULL WHERE id=?", (problem["id"],))

    # ---- a project's own check ---------------------------------------------- #

    def own_checks(self) -> Dict[str, Dict[str, Any]]:
        rows = self.store._conn.execute("SELECT * FROM daily_own_checks ORDER BY repo")
        return {row["repo"]: {**{key: row[key] for key in row.keys() if key != "command_json"}, "command": self.store._uj(row["command_json"], [])} for row in rows}

    def save_own(self, repo: str, check: Dict[str, Any], *, actor: str) -> None:
        """Keep the check, and switch it on for the project: whoever adds one wants it to run."""
        with self.store.tx() as cx:
            cx.execute("INSERT OR REPLACE INTO daily_own_checks(repo, copy_of, folder, command_json, version, added_by, added_at) VALUES(?,?,?,?,?,?,?)",
                       (repo, repo, check["folder"], self.store._j(check["command"]), uuid4().hex, actor, self._now()))
            row = cx.execute("SELECT skip_json FROM daily_projects WHERE repo=?", (repo,)).fetchone()
            if row is not None:
                cx.execute("UPDATE daily_projects SET skip_json=? WHERE repo=?", (self.store._j([one for one in self.store._uj(row["skip_json"], []) if one != "own"]), repo))

    def drop_own(self, repo: str) -> None:
        with self.store.tx() as cx:
            cx.execute("DELETE FROM daily_own_checks WHERE repo=?", (repo,))

    def own_starts(self, version: str, *, at: str) -> None:
        """Mark the one that runs now. There is only one, so a mark goes that a process left behind when it died."""
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_own_checks SET started_at=CASE version WHEN ? THEN ? END", (version, at))

    def own_ran(self, version: str, result: Dict[str, Any], *, at: str) -> Optional[str]:
        """Keep how a run went, and return what its project is called by now; nothing when that check is gone. One that could
        not start says nothing about the project."""
        with self.store.tx() as cx:
            row = cx.execute("SELECT repo FROM daily_own_checks WHERE version=?", (version,)).fetchone()
            if row is None:
                return None
            cx.execute("UPDATE daily_own_checks SET started_at=NULL, last_at=?, trouble=?, last_ok=COALESCE(?, last_ok), last_good=CASE WHEN ? THEN ? ELSE last_good END WHERE version=?",
                       (at, result["trouble"], None if result["ok"] is None else int(result["ok"]), result["ok"] is True, at, version))
            if result["ok"]:
                cx.execute("UPDATE daily_problems SET returns=0 WHERE kind='own' AND repo=?", (row["repo"],))
        return row["repo"]

    # ---- problems ---------------------------------------------------------- #

    def _problem(self, row: Any) -> Dict[str, Any]:
        return {**{key: row[key] for key in row.keys() if not key.endswith("_json")}, "facts": self.store._uj(row["facts_json"], {}),
                "task": self.store._uj(row["task_json"], None)}

    def problems(self, where: str, args: Iterable[Any] = ()) -> List[Dict[str, Any]]:
        return [self._problem(row) for row in self.store._conn.execute(f"SELECT * FROM daily_problems WHERE {where} ORDER BY since, id", tuple(args))]

    def open_now(self) -> Dict[str, Dict[str, Any]]:
        return {problem["key"]: problem for problem in self.problems("closed_day IS NULL")}

    def open_on(self, day: str) -> List[Dict[str, Any]]:
        """What was open on an earlier day, with what was known then."""
        return self._as_of(day, self.problems("first_day <= ? AND (closed_day IS NULL OR closed_day > ?)", (day, day)))

    def _as_of(self, day: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        then = {row["problem_id"]: row for row in self.store._conn.execute(
            "SELECT problem_id, since, facts_json, MAX(day) FROM daily_facts WHERE day <= ? GROUP BY problem_id", (day,))}
        return [{**row, "since": then[row["id"]]["since"], "facts": self.store._uj(then[row["id"]]["facts_json"], {})} if row["id"] in then else row for row in rows]

    def told_on(self, day: str) -> List[Dict[str, Any]]:
        """What was news that day, once for each time it was told, with what was known then, even when it was over by the evening.

        ``told`` is the text of a reminder. Without one the problem itself was the news.
        """
        rows = self.store._conn.execute(
            f"SELECT *, NULL AS told FROM daily_problems WHERE {_NEW.format('?')}"
            " UNION ALL SELECT p.*, t.text FROM daily_told t JOIN daily_problems p ON p.id = t.problem_id WHERE t.day = ? ORDER BY since, id", (day, day))
        return self._as_of(day, [self._problem(row) for row in rows])

    def closed_on(self, day: str) -> List[Dict[str, Any]]:
        """What got fixed that day. A problem that only left because a setting changed is not a fix."""
        return self.problems("closed_day = ? AND closed_why <> 'setting'", (day,))

    def problem(self, problem_id: int) -> Optional[Dict[str, Any]]:
        found = self.problems("id = ?", (problem_id,))
        return found[0] if found else None

    def _wanted(self, cx: Any, problem: Dict[str, Any]) -> bool:
        """Whether somebody still wants to know. Asked in the step that saves it: a check takes a while, and meanwhile
        a project can be taken off the list or a check switched off. What was put aside together with its check stays."""
        row = cx.execute("SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
        settings, check = self.store._uj(row["value_json"], {}) if row else {}, CHECK_OF[problem["kind"]]
        if not (settings.get("checks") or {}).get(check, True):
            return False
        if problem["kind"] == "reply" and self.store._clock() - when(problem["since"]) < timedelta(days=settings.get("wait_days", 0)):
            return False
        if problem["repo"] is None:
            return True
        if problem["kind"] == "own":
            own = cx.execute("SELECT version FROM daily_own_checks WHERE repo=?", (problem["repo"],)).fetchone()
            if own is None or own["version"] != problem["facts"]["version"]:
                return False
        project = cx.execute("SELECT watched, skip_json FROM daily_projects WHERE repo=? AND instr(repo, '#')=0", (problem["repo"],)).fetchone()
        return bool(project and project["watched"] and (problem.get("aside") == "never" or check not in self.store._uj(project["skip_json"], [])))

    def save_problem(self, key: str, problem: Dict[str, Any], *, day: str) -> bool:
        """Add or refresh the open problem under ``key``; True when it is new today. Somebody can run a project's own check
        while it is switched off: when it fails then, that is kept for when it is switched on again."""
        since, facts, still_open = problem["since"], problem["facts"], "SELECT id FROM daily_problems WHERE key=? AND closed_day IS NULL"
        with self.store.tx() as cx:
            wanted = self._wanted(cx, problem)
            if not wanted and problem["kind"] != "own":
                return False
            known = cx.execute(still_open, (key,)).fetchone() or self._back_today(cx, key, facts, day)
            if known:
                cx.execute("UPDATE daily_problems SET since=?, last_day=?, facts_json=?, closed_day=NULL, closed_why=NULL, returns=0 WHERE id=?", (since, day, self.store._j(facts), known["id"]))
            else:
                cx.execute("UPDATE daily_problems SET returns=0 WHERE key=?", (key,))
                cx.execute("INSERT INTO daily_problems(key, repo, kind, since, first_day, last_day, facts_json) VALUES(?,?,?,?,?,?,?)",
                           (key, problem["repo"], problem["kind"], since, day, day, self.store._j(facts)))
            self._keep_facts(cx, cx.execute(still_open, (key,)).fetchone()["id"], day, since, facts)
            if not wanted:
                cx.execute("UPDATE daily_problems SET closed_day=?, closed_why='setting', returns=1 WHERE key=? AND closed_day IS NULL", (day, key))
        return wanted and known is None

    def _back_today(self, cx: Any, key: str, facts: Dict[str, Any], day: str) -> Any:
        """The same problem when it closed earlier today: one bad day is one problem. But not when it was put aside until it
        breaks again, because that is what it just did, and not when it is another command now. A project's own check that was
        switched off meanwhile goes on where it was."""
        row = cx.execute("SELECT id, facts_json FROM daily_problems WHERE key=? AND (closed_day=? OR kind='own' AND returns=1) AND (aside IS NULL OR closed_why='setting')"
                         " ORDER BY id DESC LIMIT 1", (key, day)).fetchone()
        return row if row and self.store._uj(row["facts_json"], {}).get("version") == facts.get("version") else None

    def _keep_facts(self, cx: Any, problem_id: int, day: str, since: str, facts: Dict[str, Any]) -> None:
        """What was known that day, without what an earlier day does not show. Only a change makes a new row."""
        parts = [{key: value for key, value in part.items() if key not in ("lines", "fix", "deep")} for part in facts.get("parts") or []]
        slim = self.store._j({**{key: value for key, value in facts.items() if key != "lines"}, **({"parts": parts} if parts else {})})
        last = cx.execute("SELECT since, facts_json FROM daily_facts WHERE problem_id=? AND day<? ORDER BY day DESC LIMIT 1", (problem_id, day)).fetchone()
        cx.execute("DELETE FROM daily_facts WHERE problem_id=? AND day=?", (problem_id, day))
        if last is None or (last["since"], last["facts_json"]) != (since, slim):
            cx.execute("INSERT INTO daily_facts(problem_id, day, since, facts_json) VALUES(?,?,?,?)", (problem_id, day, since, slim))

    def close_problem(self, problem_id: int, *, day: str, why: str) -> None:
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_problems SET closed_day=?, closed_why=? WHERE id=? AND closed_day IS NULL", (day, why, problem_id))

    def follow_settings(self, day: str) -> List[Dict[str, Any]]:
        """The list after something was switched on or off, in one step; returns what left.

        What nobody wants to know any more leaves, and is not called fixed. It comes back when it is wanted again, as long as
        nobody has looked since (``cover``): then it is still what is known.
        """
        with self.store.tx() as cx:
            left = [problem for problem in self.problems("closed_day IS NULL") if not self._wanted(cx, problem)]
            cx.executemany("UPDATE daily_problems SET closed_day=?, closed_why='setting', returns=1 WHERE id=?", [(day, problem["id"]) for problem in left])
            back = [problem for problem in self.problems("returns=1") if self._wanted(cx, problem)]
            cx.executemany("UPDATE daily_problems SET closed_day=NULL, closed_why=NULL, returns=0 WHERE id=?", [(problem["id"],) for problem in back])
        return left

    def cover(self, looked: Dict[str, List[str]]) -> None:
        """The checks a look covered in each project; nothing in all others. What a setting closed before stays closed now."""
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_projects SET looked_json='[]'")
            cx.executemany("UPDATE daily_projects SET looked_json=? WHERE repo=?", [(self.store._j(checks), repo) for repo, checks in looked.items()])
            cx.execute("UPDATE daily_problems SET returns=0 WHERE kind <> 'own'")

    def no_fix(self, key: str, day: str) -> None:
        """What closed today under ``key`` is no news any more: whatever checked it is gone."""
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_problems SET closed_why='setting' WHERE key=? AND closed_day=?", (key, day))

    def put_aside(self, problem_id: int, how: Optional[str], *, until: Optional[str], actor: Optional[str]) -> None:
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_problems SET aside=?, aside_until=?, aside_by=? WHERE id=?", (how, until, actor, problem_id))

    def set_task(self, problem_id: int, task: Optional[Dict[str, Any]]) -> None:
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_problems SET task_json=? WHERE id=?", (self.store._j(task) if task else None, problem_id))

    def told_of_task(self, problem_id: int, task_id: str, done_at: str, *, day: str, text: str) -> bool:
        """Remember that a finished task was told to be no fix, and in which words. False when the problem has another task by now."""
        with self.store.tx() as cx:
            row = cx.execute("SELECT task_json FROM daily_problems WHERE id=?", (problem_id,)).fetchone()
            task = self.store._uj(row["task_json"], None) if row else None
            if not task or task["id"] != task_id:
                return False
            cx.execute("UPDATE daily_problems SET task_json=? WHERE id=?", (self.store._j({**task, "told": done_at}), problem_id))
            cx.execute("INSERT OR REPLACE INTO daily_told(problem_id, day, text) VALUES(?,?,?)", (problem_id, day, text))
        return True

    def wake(self, day: str, *, own: bool) -> List[Dict[str, Any]]:
        """Problems put aside for a week whose week is over: back in the list, and told again today. Those of a project's own
        check are asked for by themselves (``own``), because they are looked at later."""
        with self.store.tx() as cx:
            due = self.problems("closed_day IS NULL AND aside='week' AND aside_until <= ? AND (kind='own') = ?", (day, own))
            cx.executemany("UPDATE daily_problems SET aside=NULL, aside_until=NULL, aside_by=NULL WHERE id=?", [(row["id"],) for row in due])
            cx.executemany("INSERT OR REPLACE INTO daily_told(problem_id, day) VALUES(?,?)", [(row["id"], day) for row in due])
        return due

    # ---- one check at a time ----------------------------------------------- #

    def renew(self, lease: str, holder: str, *, seconds: int) -> bool:
        """Keep the lease for longer. False when another process has it by now."""
        with self.store.tx() as cx:
            return cx.execute("UPDATE cycle_mutex SET expires_at=? WHERE project_id=? AND holder=?",
                              (iso(self.store._clock() + timedelta(seconds=seconds)), lease, holder)).rowcount == 1

    # ---- days -------------------------------------------------------------- #

    def _day(self, row: Any) -> Dict[str, Any]:
        return {"day": row["day"], "state": row["state"], "started_at": row["started_at"], "finished_at": row["finished_at"], "done_at": row["done_at"], "projects": row["projects"],
                "progress": self.store._uj(row["progress_json"], {}), "untested": self.store._uj(row["untested_json"], []), "error": self.store._uj(row["error_json"], None)}

    def day(self, day: str) -> Optional[Dict[str, Any]]:
        row = self.store._conn.execute("SELECT * FROM daily_runs WHERE day=?", (day,)).fetchone()
        return self._day(row) if row else None

    def last_done(self) -> Optional[Dict[str, Any]]:
        """The newest day with a check that worked, whatever became of a later attempt that day."""
        row = self.store._conn.execute("SELECT * FROM daily_runs WHERE done_at IS NOT NULL ORDER BY day DESC LIMIT 1").fetchone()
        return self._day(row) if row else None

    def days(self, first: str, last: str) -> Dict[str, Dict[str, Any]]:
        """``{day: {state, looked, new, reminders, open}}`` for the strip of days."""
        rows = self.store._conn.execute(
            "SELECT r.day, r.state, r.done_at IS NOT NULL OR r.state='looked_back' AS looked,"
            f" (SELECT COUNT(*) FROM daily_problems WHERE {_NEW.format('r.day')}) + (SELECT COUNT(*) FROM daily_told t WHERE t.day = r.day AND t.text IS NULL) AS new,"
            " (SELECT COUNT(*) FROM daily_told t WHERE t.day = r.day AND t.text IS NOT NULL) AS reminders,"
            " (SELECT COUNT(*) FROM daily_problems p WHERE p.first_day <= r.day AND (p.closed_day IS NULL OR p.closed_day > r.day)) AS open"
            " FROM daily_runs r WHERE r.day BETWEEN ? AND ? ORDER BY r.day", (first, last))
        return {row["day"]: {**{key: row[key] for key in ("state", "new", "reminders", "open")}, "looked": bool(row["looked"])} for row in rows}

    def start_day(self, day: str) -> None:
        with self.store.tx() as cx:
            cx.execute("INSERT INTO daily_runs(day, state, started_at) VALUES(?,'running',?)"
                       " ON CONFLICT(day) DO UPDATE SET state='running', started_at=excluded.started_at, finished_at=NULL, progress_json='{}', error_json=NULL",
                       (day, self._now()))

    def progress(self, day: str, value: Dict[str, Any]) -> None:
        with self.store.tx() as cx:
            cx.execute("UPDATE daily_runs SET progress_json=? WHERE day=?", (self.store._j(value), day))

    def finish_day(self, day: str, *, projects: int = 0, untested: Iterable[Dict[str, Any]] = (), error: Optional[Dict[str, Any]] = None) -> None:
        """The end of an attempt: how many projects it was about, and what nobody could check in them."""
        now = self._now()
        with self.store.tx() as cx:
            if error is not None:  # what was known before stays: an attempt that failed changes nothing
                cx.execute("UPDATE daily_runs SET state='failed', finished_at=?, error_json=? WHERE day=?", (now, self.store._j(error), day))
                return
            cx.execute("UPDATE daily_runs SET state='done', finished_at=?, done_at=?, projects=?, untested_json=?, progress_json='{}', error_json=NULL WHERE day=?",
                       (now, now, projects, self.store._j(list(untested)), day))

    def save_past(self, days: List[Dict[str, Any]], problems: List[Dict[str, Any]]) -> None:
        """The first look back, in one step: either all of it is there or none. A project's own check is not part of it."""
        with self.store.tx() as cx:
            cx.execute("DELETE FROM daily_problems WHERE kind <> 'own'")
            cx.execute("DELETE FROM daily_facts WHERE problem_id NOT IN (SELECT id FROM daily_problems)")
            cx.execute("DELETE FROM daily_runs WHERE state='looked_back'")
            cx.executemany("INSERT OR IGNORE INTO daily_runs(day, state, started_at, projects, untested_json) VALUES(?,'looked_back',?,?,?)",
                           [(row["day"], self._now(), row["projects"], self.store._j(row["untested"])) for row in days])
            for row in problems:
                if self._wanted(cx, row):
                    added: int = cx.execute("INSERT INTO daily_problems(key, repo, kind, since, first_day, last_day, closed_day, closed_why, facts_json) VALUES(?,?,?,?,?,?,?,?,?)",
                                       (row["key"], row["repo"], row["kind"], row["since"], row["first_day"], row["last_day"], row["closed_day"],
                                        "passed" if row["closed_day"] else None, self.store._j(row["facts"]))).lastrowid or 0
                    for day, since, facts in row["then"]:
                        self._keep_facts(cx, added, day, since, facts)
