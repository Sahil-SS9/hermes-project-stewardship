"""What the app shows of the daily check: one day, all projects, or one project. Reads only."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from . import rules, words
from .errors import DailyCheckError, NotThere
from .own import shown
from .service import ASIDE_WORDS, LOOK_BACK_DAYS, DailyCheck


def _story(problem: Dict[str, Any], calendar: words.Calendar, looked_back: bool) -> List[Dict[str, Any]]:
    """How one problem went, oldest first. Several builds at once have no single story."""
    parts, told = problem["facts"].get("parts") or [], "You would have heard about it" if looked_back else "You heard about it"
    steps: List[tuple[str, str, bool]] = []
    if problem["kind"] == "reply":
        for part in parts:
            opened = "last wrote on" if part["answered_before"] else "opened"
            steps.append((part["since"], f"{words.name(part['by'], 40)} {opened} {part['kind']} #{part['number']}", False))
    elif problem["kind"] == "build" and len(parts) == 1:
        part = parts[0]
        if part.get("last_good"):
            steps.append((part["last_good"], "Last run that passed", False))
        steps.append((part["since"], "First run that failed", True))
        if part.get("fix"):
            pull = part["fix"]["pull"]
            where = f"in pull request #{pull['number']}" if pull else f"on “{words.name(part['fix']['branch'], 60)}”"
            steps.append((part["fix"]["at"], f"The same build passed {where}", False))
        if part["newest"] != part["since"] and calendar.day(part["newest"]) <= calendar.today:
            steps.append((part["newest"], "Newest run, failed again", True))
    elif problem["kind"] == "own":
        facts = problem["facts"]
        steps = [(facts["last_good"], "Last run that passed", False)] if facts.get("last_good") else []
        steps += [(problem["since"], "First run that failed", True)] + ([(facts["newest"], "Newest run, failed again", True)] if facts["newest"] != problem["since"] else [])
    if not steps:
        return []
    rows = [{"at": calendar.day(moment).isoformat(), "when": calendar.short(moment), "text": text, "bad": bad, "order": moment} for moment, text, bad in steps]
    first = date.fromisoformat(problem["first_day"])
    if first > calendar.day(problem["since"]):
        rows.append({"at": first.isoformat(), "when": calendar.short(first), "text": told, "bad": False, "order": first.isoformat() + "T"})
    rows.sort(key=lambda row: (row["at"], row["order"]))
    return [{key: row[key] for key in ("when", "text", "bad")} for row in rows] if len(rows) > 1 else []


def _details(problem: Dict[str, Any], calendar: words.Calendar) -> List[Dict[str, Any]]:
    """What goes wrong, build by build."""
    if problem["kind"] == "own":
        facts = problem["facts"]
        return [{"name": words.name(shown(facts["command"])), "text": f"It runs in {facts['folder']}.", "lines": facts.get("lines") or [], "url": None}]
    if problem["kind"] != "build":
        return []
    out = []
    for part in problem["facts"]["parts"]:
        since = f"{words.plural(part['runs'], 'run')} since {calendar.date(part['since'])}, all failed." if part["runs"] > 1 else f"It failed on {calendar.date(part['since'])}."
        out.append({"name": words.name(part["workflow"]), "text": " ".join(filter(None, (since, words.stops(part)))), "lines": part.get("lines") or [],
                    "url": words.github_link(part["url"])})
    return out


class View:
    def __init__(self, check: DailyCheck) -> None:
        self.check, self.db = check, check.db

    def _first_kept(self, today: date) -> date:
        return today - timedelta(days=LOOK_BACK_DAYS - 1)

    def _problem(self, problem: Dict[str, Any], calendar: words.Calendar, *, now: bool, looked_back: set[str], tag: Optional[str] = None, fixed: bool = False) -> Dict[str, Any]:
        told = words.describe(problem, calendar, now=now)
        shown = {
            "id": problem["id"], "kind": problem["kind"], "repo": problem["repo"], "project": told["project"], "tag": tag, "fixed": fixed,
            "short": told["fixed"] if fixed else told["short"], "title": told["fixed"] if fixed else told["title"],
            "facts": f"It took {words.plural(calendar.waited(problem['since']), 'day')}. The problem closed by itself, because the check passed." if fixed else told["facts"],
            "since": f"since {calendar.short(problem['since'])}", "url": told["url"], "alert": told["alert"], "can_task": told["task"] is not None, "closes": told["closes"],
            "task": self._task(problem, calendar) if now else None,
            "aside": problem["aside"] if now else None, "fix": None, "projects": told.get("projects"), "about": [], "details": [], "story": []}
        if fixed and problem["closed_why"] == "removed":
            shown |= {"short": "The build was removed", "title": "The failing build is gone", "facts": "It was removed or switched off, so there is nothing left to check."}
        if fixed and problem["closed_why"] == "setting":
            shown |= {"short": "Not checked any more", "title": "This isn’t checked any more", "facts": "The check was switched off, or the project was taken off the list."}
        if fixed:
            return shown
        if now and problem["aside"]:
            stopped = {"reply": "checking for replies", "own": "running your own check"}.get(problem["kind"], "checking builds")
            shown["aside_text"] = ASIDE_WORDS.get(problem["aside"], f"You stopped {stopped} in this project.")
        if problem["kind"] == "reply":
            shown["about"] = [{"number": part["number"], "title": words.name(part["title"], 200), "url": words.github_link(part["url"]), "by": words.name(part["by"], 40),
                               **{key: (part.get("about") or {}).get(key) for key in ("text", "files")}} for part in problem["facts"]["parts"]]
        shown["fix"] = words.fix_words(problem["facts"], calendar) if now else None
        shown["details"] = _details(problem, calendar) if now else [{**row, "text": "", "lines": []} for row in _details(problem, calendar)]
        shown["story"] = _story(problem, calendar, problem["first_day"] in looked_back)
        return shown

    def _task(self, problem: Dict[str, Any], calendar: words.Calendar) -> Optional[Dict[str, Any]]:
        task = self.check.task(problem)
        return words.task_words(task, problem["kind"], calendar) if task else None

    def _bots(self) -> List[Dict[str, str]]:
        """The bots a task can go to; none when Hermes's board does not answer."""
        try:
            return [{"id": bot, "name": words.bot_name(bot)} for bot in self.check.board.bots()]
        except DailyCheckError:
            return []

    def _asked(self, problem_id: int, today: date) -> Dict[str, Any]:
        """A problem somebody came for, through an alert, that is not in today's list any more."""
        problem = self.db.problem(problem_id)
        if problem is None or not problem["closed_day"]:
            return {"id": problem_id, "kind": "build", "repo": None, "project": "The daily check", "fixed": True, "task": None, "url": None,
                    "title": "This problem isn’t in the list any more", "facts": "It is over. Problems that are over are deleted after a year."}
        closed = date.fromisoformat(problem["closed_day"])
        shown = self._problem(problem, words.Calendar(self.check.zone, closed), now=True, looked_back=set(), fixed=True)
        return {**shown, "facts": f"{shown['facts']} That was on {words.Calendar(self.check.zone, today).date(closed)}."}

    def day(self, wanted: Optional[str] = None, *, first: bool = False, problem: Optional[int] = None) -> Dict[str, Any]:
        """Everything the page shows for one day; today unless ``wanted`` says otherwise.

        ``problem`` is one somebody came for: when it is not in today's list, ``asked`` says what became of it.
        """
        check, settings, today = self.check, self.check.settings(), self.check.today()
        shown = today
        if wanted:
            try:
                shown = date.fromisoformat(wanted)
            except ValueError:
                raise DailyCheckError("day must be written like 2026-12-27") from None
        kept = self.db.days(self._first_kept(today).isoformat(), today.isoformat())
        run = self.db.day(today.isoformat())
        running = run if run and run["state"] == "running" and self.check.store.mutex_holder("daily-check") else None
        answer: Dict[str, Any] = {
            "on": settings["on"], "settings": settings, "today": today.isoformat(), "day": shown.isoformat(), "search": dict(check._search),
            "running": {"done": 0, "total": 0, "label": "", **running["progress"]} if running else None,
            "error": run["error"] if run and run["state"] == "failed" else None, "looked": bool(self.db.last_done()), "strip": self._strip(today, kept)}
        if not answer["looked"]:
            return {**answer, "sections": [], "headline": "", "summary": ""}
        now, calendar = shown == today, words.Calendar(check.zone, shown)
        if not now and shown.isoformat() not in kept:
            raise NotThere("nothing was checked on that day")
        last = self.db.last_done()
        assert last is not None  # "looked" above says there is one
        record = (last if now else self.db.day(shown.isoformat())) or last
        looked_back = {day for day, row in kept.items() if row["state"] == "looked_back"}
        rows = self.db.open_now().values() if now else self.db.open_on(shown.isoformat())
        rows = sorted(rows, key=lambda row: (not words.ready_fix(row["facts"]) if now else True, row["since"], row["id"]))
        aside = [row for row in rows if now and row["aside"]]
        seen = [row for row in rows if not (now and row["aside"])]
        told = self.db.told_on(shown.isoformat())
        fresh, reminded = ({one["id"] for one in told if bool(one["told"]) is again} for again in (False, True))
        # Its task is done and it still isn't fixed: not new, and not just open either, until somebody opens the task again.
        wrong_again = [row for row in seen if row["id"] in reminded and (not now or (row["task"] or {}).get("told"))]
        news = [row for row in seen if row["id"] in fresh and row not in wrong_again]
        older = [row for row in seen if row not in news and row not in wrong_again]
        fixed = self.db.closed_on(shown.isoformat())
        failing = {row["repo"] for row in rows if row["kind"] == "build"}
        refused = any(row["kind"] == "account" for row in rows)
        unsure = [entry for entry in (self._untested(last) if now else record["untested"]) if entry["why"] == "own" or entry["repo"] not in failing and not (refused and entry["why"] == "billing")]

        def items(some: List[Dict[str, Any]], tag: Optional[str] = None, *, done: bool = False) -> List[Dict[str, Any]]:
            return [self._problem(row, calendar, now=now, looked_back=looked_back, tag=tag, fixed=done) for row in some]

        sections: List[Dict[str, Any]] = [
            {"name": "New today" if now else f"New on {calendar.date(shown)}", "items": items(news, "New")},
            {"name": "Task done, still wrong", "items": items(wrong_again, "New")},
            {"name": "Fixed since yesterday", "items": items(fixed, done=True)},
            {"name": "Still open", "items": items(older)},
            {"name": "Couldn’t check", "items": [{"id": None, "key": f"{entry['repo']}|{entry['workflow']}", "kind": "untested", "repo": entry["repo"], "tag": None,
                                                 "since": "", **words.untested(entry, calendar)} for entry in unsure]},
            {"name": "Put aside", "items": items(aside)}]
        watched = self.db.projects(watched=True) if now else []
        total = len(watched) if now else record["projects"]
        wrong = {row["repo"] for row in seen if row["repo"]}
        unsure_repos = {entry["repo"] for entry in unsure} - wrong
        aside_repos = {row["repo"] for row in aside if row["repo"]} - wrong - unsure_repos
        off = {project["repo"] for project in watched if not check.wanted(project, settings)} - wrong - unsure_repos - aside_repos
        counts = {"total": total, "news": len(news), "older": len({row["repo"] or words.ACCOUNT for row in older}), "unsure": len(unsure_repos), "aside": len(aside_repos), "off": len(off),
                  "fine": max(0, total - len(wrong | unsure_repos | aside_repos | off)), "open": len(seen)}
        looked = last["day"] == today.isoformat() if now else kept[shown.isoformat()]["looked"]
        return {
            **answer, "counts": counts, "sections": [section for section in sections if section["items"]], "bots": self._bots() if now else [],
            # What went out that day, a problem that was over by the evening included.
            "message": [{"project": words.project_name(row["repo"]), "text": row["told"] or words.describe(row, calendar)["alert"]} for row in told],
            "asked": self._asked(problem, today) if now and problem and not any(item["id"] == problem for section in sections for item in section["items"]) else None,
            "checked_at": last["done_at"], "checked_day": last["day"],
            "headline": words.headline(counts, day=shown, today=today, looked=looked, reminded=len(wrong_again), fixed=len(fixed), first=first),
            "summary": words.summary(counts, checked=words.checked(last["done_at"], calendar) if now else None, first=first)}

    def _strip(self, today: date, kept: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        days = [self._first_kept(today) + timedelta(days=n) for n in range(LOOK_BACK_DAYS)]
        return [{"day": day.isoformat(), "name": "Today" if day == today else words.Calendar.full(day), "state": None, "looked": False, "new": 0, "reminders": 0, "open": 0, **kept.get(day.isoformat(), {})} for day in days]

    def _untested(self, last: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """What nobody could check, as far as it still matters, for the projects on today's list. A project's own check
        says so by itself: it may have run again since."""
        settings, projects = self.check.settings(), self.db.projects(watched=True)
        wanted = {project["repo"]: self.check.wanted(project, settings) for project in projects}
        new = [project["repo"] for project in projects if set(wanted[project["repo"]]) - {"own"} - set(project["looked"])]
        entries = [entry for entry in (last["untested"] if last else []) if entry["repo"] not in new and entry["why"] != "own" and ("builds" in wanted.get(entry["repo"], []) or wanted.get(entry["repo"]) and not entry["workflow"])]
        entries += [{"repo": repo, "why": "own", "workflow": shown(one["command"]), "trouble": one["trouble"]} for repo, one in self.db.own_checks().items()
                    if one["trouble"] and "own" in wanted.get(repo, [])]
        return entries + [{"repo": repo, "why": "new", "workflow": ""} for repo in new]

    # ---- projects ---------------------------------------------------------- #

    def _bad_days(self, repo: str, days: List[str]) -> str:
        """``0010…``: one mark per day, 1 where something of this project was wrong."""
        rows = self.db.problems("repo = ? AND (closed_day IS NULL OR closed_day > ?)", (repo, days[0]))
        return "".join("1" if any(row["first_day"] <= day and (row["closed_day"] is None or row["closed_day"] > day) for row in rows) else "0" for day in days)

    def _off(self, project: Dict[str, Any]) -> Dict[str, str]:
        """Which checks are off in a project, and where: ``{check: sentence}``."""
        return {check: "Switched off for this project." if check in project["skip"] else "Switched off in the settings."
                for check, on in self.check.settings()["checks"].items() if not on or check in project["skip"]}

    def _words(self, project: Dict[str, Any], problems: List[Dict[str, Any]], whys: set[str]) -> Dict[str, Any]:
        """How a project does, in a few words for its builds and for the replies. ``whys``: what the last look could not check."""
        off = self._off(project) if project["watched"] else {"builds", "replies"}
        failing = 0 if "builds" in off else sum(len(row["facts"]["parts"]) for row in problems if row["kind"] == "build")
        waiting, total = 0 if "replies" in off else sum(row["kind"] == "reply" for row in problems), len(project.get("builds") or [])

        def says(check: str, wrong: Optional[str], unknown: set[str], fine: str) -> str:
            if check in off:
                return "Not checked"
            return wrong or ("Not checked yet" if check not in project["looked"] else "Couldn’t check" if whys & unknown else fine)

        builds = says("builds", f"{failing} of {words.plural(max(total, failing), 'build')} {'fails' if max(total, failing) == 1 else 'fail'}" if failing else None,
                      whys - {"new", "own"}, "Its build passes" if total == 1 else f"All {total} builds pass" if total else "No run lately")
        replies = says("replies", f"{words.plural(waiting, 'person', 'people')} waiting" if waiting else None, {"unread", "gone"}, "Nobody waiting")
        return {"builds": builds if project.get("has_builds") else "No builds", "builds_bad": bool(failing), "waiting": replies, "waiting_bad": bool(waiting)}

    def _state(self, project: Dict[str, Any], entries: List[Dict[str, Any]], last: Optional[Dict[str, Any]], calendar: words.Calendar) -> Dict[str, str]:
        """What a project page says when no problem is known: no more than was looked at."""
        if not project["watched"]:
            title, text = "Not checked", "You took it off the list."
        elif not self.check.wanted(project, self.check.settings()):
            title, text = "Not checked", "Every check is switched off here."
        elif entries:
            told = words.untested(entries[0], calendar)
            title, text = told["title"], told["facts"]
        else:
            partly = any(project.get(f"has_{check}", True) for check in self._off(project))
            title, text = "No problems found" if partly else "Nothing is wrong", words.checked(last["done_at"], calendar) if last else "The next check looks at it."
        return {"title": title, "text": text}

    def projects(self) -> Dict[str, Any]:
        """Every known project: the watched ones with how they do, the others to pick from."""
        today = self.check.today()
        days = [(self._first_kept(today) + timedelta(days=n)).isoformat() for n in range(LOOK_BACK_DAYS)]
        last = self.db.last_done()
        whys: Dict[str, set[str]] = {}
        for entry in self._untested(last):
            whys.setdefault(entry["repo"], set()).add(entry["why"])
        open_now: Dict[str, List[Dict[str, Any]]] = {}
        for row in self.db.open_now().values():
            open_now.setdefault(row["repo"] or "", []).append(row)
        rows = []
        for project in sorted(self.db.projects(), key=lambda row: row.get("pushed") or "", reverse=True):
            mine = open_now.get(project["repo"], [])
            pushed = (today - rules.when(project["pushed"]).astimezone(self.check.zone).date()).days if project.get("pushed") else None
            rows.append({
                "repo": project["repo"], "name": words.project_name(project["repo"]), "watched": project["watched"], "fork": bool(project.get("fork")),
                "has_builds": bool(project.get("has_builds")), "wrong": any(row["aside"] != "never" for row in mine),
                "worked_on": None if pushed is None else "today" if pushed <= 0 else "yesterday" if pushed == 1 else f"{pushed} days ago",
                "strip": self._bad_days(project["repo"], days) if project["watched"] else None, **self._words(project, mine, whys.get(project["repo"], set()))})
        rows.sort(key=lambda row: not row["wrong"])
        return {"projects": rows, "search": dict(self.check._search), "settings": self.check.settings()}

    def _own(self, project: Dict[str, Any], calendar: words.Calendar) -> Dict[str, Any]:
        """The project's own check, or what to propose for one."""
        repo = project["repo"]
        own = self.db.own_checks().get(repo)
        if own is None:
            return {"set": False, "running": False, **self.check.own_hint(repo)}
        text = own["trouble"] or ("It hasn’t run yet." if own["last_at"] is None else f"It {'passed' if own['last_ok'] else 'failed'} on {calendar.date(own['last_at'])} at {calendar.clock(own['last_at'])}.")
        return {"set": True, "folder": own["folder"], "command": words.name(shown(own["command"]), 200), "running": self.check.own_busy(repo), "text": text, "off": self._off(project).get("own")}

    def project(self, repo: str) -> Dict[str, Any]:
        project = self.db.project(repo)
        if project is None:
            raise NotThere(f"{repo} is not in the list of your projects")
        today = self.check.today()
        calendar = words.Calendar(self.check.zone, today)
        days = [(self._first_kept(today) + timedelta(days=n)).isoformat() for n in range(LOOK_BACK_DAYS)]
        mine = self.db.problems("repo = ? AND closed_day IS NULL", (repo,))
        last = self.db.last_done()
        entries = [entry for entry in self._untested(last) if entry["repo"] == repo]
        return {
            "repo": repo, "name": words.project_name(repo), "about": words.name(project.get("about"), 300) or None, "url": words.github_link(f"https://github.com/{repo}"),
            "watched": project["watched"], "skip": project["skip"], "off": self._off(project), "own": self._own(project, calendar), "language": project.get("language"), "has_builds": bool(project.get("has_builds")),
            "builds_named": [words.name(build) for build in project.get("builds") or []], "strip": self._bad_days(repo, days),
            "problems": [self._problem(row, calendar, now=True, looked_back=set()) for row in mine], "bots": self._bots(), "state": self._state(project, entries, last, calendar),
            **self._words(project, mine, {entry["why"] for entry in entries})}
