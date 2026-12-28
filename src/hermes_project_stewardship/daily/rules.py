"""What counts as a problem. Plain functions over what was read from GitHub: no network and no clock.

Learned by replaying 60 real days of many projects:

- A build that never got a machine is neither a pass nor a fail: look past it to the last one that ran.
- GitHub refusing to start any build is one problem of the account, not one per project. It is over once a private
  project gets a machine again.
- Several failing builds of one project are one problem. So is one person who waits on several things.
- Only a passing check closes a problem. Something that could not be read changes nothing.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable, Container, Dict, Iterable, List, Optional

ACCOUNT_KEY = "account|refused"
# After this long without a run, a build says nothing about the project today.
STALE_DAYS = 90
REFUSED_DAYS = 14
_LOOK_PAST = 40
_CHECK_EACH = 12

REAL = ("step", "file")  # why a run failed: a step did, or GitHub could not read its workflow file

Why = Callable[[int], Dict[str, Any]]


def when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _by_flow(runs: Iterable[Dict[str, Any]], at: datetime) -> Dict[int, List[Dict[str, Any]]]:
    flows: Dict[int, List[Dict[str, Any]]] = {}
    for run in runs:
        if when(run["at"]) <= at:
            flows.setdefault(run["flow"], []).append(run)
    for history in flows.values():
        history.sort(key=lambda run: run["at"], reverse=True)
    return flows


def streak(history: List[Dict[str, Any]], why: Why) -> Optional[tuple[int, str, Optional[str]]]:
    """How often in a row a build really failed, since when, and when it last passed. ``history`` is newest first.

    A run that never got a machine is no failure. Telling the two apart costs a question to GitHub for each run, so in a
    long row only its beginning is looked at.
    """
    end = next((n for n, run in enumerate(history) if run["ok"]), len(history))
    bad, good = history[:end], history[end]["at"] if end < len(history) else None
    if end < _CHECK_EACH:
        bad = [run for run in bad if why(run["id"])["kind"] in REAL]
    else:
        for _ in range(_CHECK_EACH):
            if why(bad[-1]["id"])["kind"] in REAL:
                break
            bad = bad[:-1]
    return (len(bad), bad[-1]["at"], good) if bad else None


def read_builds(runs: Iterable[Dict[str, Any]], at: datetime, why: Why, *, private: bool, keep: Container[int] = ()) -> Dict[str, Any]:
    """The state of every build of one project at ``at``.

    ``failing``, ``passing`` and ``untested`` go by workflow. ``refused`` and ``started`` are what the account's own
    problem is read from (see :func:`read_account`). A build in ``keep`` is a known problem: it stays one however
    long ago it last ran, because nothing has passed since.
    """
    out: Dict[str, Any] = {"failing": {}, "passing": [], "untested": {}, "refused": [], "started": []}
    for flow, history in _by_flow(runs, at).items():
        newest = history[0]
        if flow not in keep and at - when(newest["at"]) > timedelta(days=STALE_DAYS):
            continue
        unstarted: List[tuple[Dict[str, Any], Dict[str, Any]]] = []
        verdict: Optional[tuple[int, Dict[str, Any], Optional[Dict[str, Any]]]] = None
        for index, run in enumerate(history[:_LOOK_PAST]):
            reason = None if run["ok"] else why(run["id"])
            if reason and reason["kind"] not in REAL:
                unstarted.append((run, reason))
                continue
            verdict = (index, run, reason)
            break
        if private:  # the newest run that got a machine; one whose workflow file GitHub can't read never asks for it
            machine = next((run["at"] for run in history[:_LOOK_PAST] if run["ok"] or why(run["id"]).get("job_id")), None)
            out["started"] += [machine] if machine else []
        if unstarted:
            run, reason = unstarted[0]
            if reason["kind"] == "billing":
                out["refused"].append(run["at"])
            out["untested"][flow] = {
                "flow": flow, "workflow": run["name"], "why": reason["kind"], "newest": run["at"], "runs": len(unstarted), "url": run["url"],
                "last_result": {"ok": verdict[2] is None, "at": verdict[1]["at"]} if verdict else None}
        if verdict and verdict[2]:
            index, run, reason = verdict
            runs_failed, since, good = streak(history[index:], why) or (1, run["at"], None)
            out["failing"][flow] = {
                "flow": flow, "workflow": run["name"], "runs": runs_failed, "since": since, "newest": run["at"], "url": run["url"], "last_good": good, "why": reason}
        elif verdict:
            out["passing"].append(flow)
    return out


def read_waiting(threads: Iterable[Dict[str, Any]], at: datetime, *, wait_days: int) -> List[Dict[str, Any]]:
    """Who has waited ``wait_days`` or longer at ``at`` for a word from somebody who runs the project."""
    waiting = []
    for row in threads:
        if when(row["said"][0]["at"]) > at or (row["closed"] and when(row["closed"]) <= at):
            continue
        said = [word for word in row["said"] if when(word["at"]) <= at]
        ours = [word["at"] for word in said if not word["them"]]
        theirs = [word["at"] for word in said if word["them"] and (not ours or word["at"] > ours[-1])]
        if theirs and at - when(theirs[0]) >= timedelta(days=wait_days):
            waiting.append({key: row[key] for key in ("kind", "number", "title", "url", "by")} | {"since": theirs[0], "answered_before": bool(ours)})
    return waiting


def read_account(readings: Dict[str, Dict[str, Any]], at: datetime, known: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """GitHub refusing to start builds, read over all projects: ``{since, newest, repos}``, or nothing.

    ``known`` is the problem that is open already. Its age never ends it: only a private project that got a machine since
    the last refusal does. Without one, a refusal of more than two weeks ago is no news.
    """
    refused = [(moment, repo) for repo, reading in readings.items() for moment in reading["refused"]]
    last = max([moment for moment, _ in refused] + ([known["facts"]["newest"]] if known else []), default=None)
    if last is None or any(moment > last for reading in readings.values() for moment in reading["started"]):
        return None
    if known is None and at - when(last) > timedelta(days=REFUSED_DAYS):
        return None
    recent = [(moment, repo) for moment, repo in refused if when(last) - when(moment) <= timedelta(days=REFUSED_DAYS)]
    since, repos = [moment for moment, _ in recent], sorted({repo for _, repo in recent})
    if known:
        since, repos = since + [known["since"]], repos or known["facts"]["repos"]
    return {"since": min(since), "newest": last, "repos": repos}


def problems(repo: str, builds: Optional[Dict[str, Any]], waiting: Optional[List[Dict[str, Any]]]) -> Dict[str, Dict[str, Any]]:
    """The problems of one project, one per check and one per waiting person: ``{key: {kind, repo, since, facts}}``."""
    found: Dict[str, Dict[str, Any]] = {}
    if builds and builds["failing"]:
        parts = sorted(builds["failing"].values(), key=lambda part: part["since"])
        found[f"{repo}|build"] = {"kind": "build", "repo": repo, "since": parts[0]["since"], "facts": {"parts": parts, "total": len(builds.get("names") or parts)}}
    for row in sorted(waiting or [], key=lambda row: row["since"]):
        key = f"{repo}|reply|{row['by']}"
        entry = found.setdefault(key, {"kind": "reply", "repo": repo, "since": row["since"], "facts": {"parts": []}})
        entry["facts"]["parts"].append(row)
        entry["since"] = min(entry["since"], row["since"])
    return found


def own_problem(repo: str, check: Dict[str, Any], lines: List[str], at: str, before: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The project's own check fails: since its first failure in a row."""
    return {f"{repo}|own": {"kind": "own", "repo": repo, "since": before["since"] if before else at,
                            "facts": {"command": check["command"], "version": check["version"], "folder": check["folder"], "newest": at, "last_good": check.get("last_good"), "lines": lines}}}


def account_problem(account: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    if account is None:
        return {}
    return {ACCOUNT_KEY: {"kind": "account", "repo": None, "since": account["since"],
                          "facts": {"newest": account["newest"], "repos": account["repos"]}}}
