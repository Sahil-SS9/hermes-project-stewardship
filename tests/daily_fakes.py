"""GitHub's answers, made up: enough of its REST and GraphQL shape for the daily check, and nothing more.

``FakeGitHub`` stands in for ``gh_json``, the one way out, so the real parsing is under test.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlsplit

from hermes_project_stewardship.daily.errors import DailyCheckError
from hermes_project_stewardship.daily.github import GitHub, GitHubError
from hermes_project_stewardship.daily.service import DailyCheck
from hermes_project_stewardship.persistence.store import Store

NOW = datetime(2026, 12, 27, 21, 0, tzinfo=timezone.utc)


def ago(days: float = 0, hours: float = 0) -> str:
    return (NOW - timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    """A clock tests move by hand."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def pass_time(self, days: float = 0, hours: float = 0, minutes: float = 0) -> None:
        self.now += timedelta(days=days, hours=hours, minutes=minutes)


class FakeGitHub:
    def __init__(self, login: str = "me") -> None:
        self.login = login
        self.repos: Dict[str, Dict[str, Any]] = {}
        self.jobs: Dict[int, List[Dict[str, Any]]] = {}
        self.notes: Dict[int, str] = {}
        self.logs: Dict[int, str] = {}
        self.asked: List[str] = []
        self.down: Optional[str] = None  # an error code for every question
        self.unread: set[str] = set()  # projects that answer with an error of their own
        self._next, self._ids = 1000, 0

    # ---- setting the scene ---- #

    def repo(self, name: str, *, private: bool = False, fork: bool = False, builds: bool = True, pushed: Optional[str] = None,
             permission: str = "ADMIN", archived: bool = False) -> str:
        full = name if "/" in name else f"{self.login}/{name}"
        self._ids += 1
        self.repos[full] = {"id": self._ids, "private": private, "fork": fork, "builds": builds, "pushed": pushed or ago(1), "permission": permission, "archived": archived,
                            "runs": [], "threads": [], "flows": {}, "pulls": []}
        return full

    def run(self, repo: str, flow: str, at: str, result: str = "success", *, never_started: Optional[str] = None, no_jobs: bool = False,
            event: str = "push", branch: str = "main", step: str = "Run tests", sha: Optional[str] = None, steps_dropped: bool = False) -> int:
        self._next += 1
        number, flows = self._next, self.repos[repo]["flows"]
        flow_id = flows.setdefault(flow, {"id": 10 + len(flows), "state": "active"})["id"]
        self.repos[repo]["runs"].append({
            "id": number, "workflow_id": flow_id, "name": flow, "conclusion": result, "status": "completed", "event": event, "head_branch": branch,
            "head_sha": sha or f"{branch}-1", "head_repository": {"owner": {"login": repo.split("/")[0]}}, "run_started_at": at, "created_at": at, "updated_at": ago(0), "html_url": f"https://github.com/{repo}/actions/runs/{number}"})
        if result not in ("success", "cancelled") and not no_jobs:
            job = {"id": number * 10, "check_run_url": f"https://api.github.com/repos/{repo}/check-runs/{number * 10 + 1}", "name": "test", "conclusion": "cancelled" if never_started == "shortage" else "failure",
                   "html_url": f"https://github.com/{repo}/actions/runs/{number}/job/{number * 10}",
                   "runner_id": 0 if never_started else 7, "steps": [] if never_started or steps_dropped else [{"name": "Checkout", "conclusion": "success"}, {"name": step, "conclusion": "failure"}]}
            self.jobs[number] = [job]
            self.notes[number * 10 + 1] = {"billing": "The job was not started because recent account payments have failed or your spending limit needs to be increased.",
                                     "shortage": "The job was not acquired by Runner of type hosted even after multiple attempts", None: ""}.get(never_started, "")
        return number

    def thread(self, repo: str, number: int, by: str, at: str, *, kind: str = "issue", title: str = "Please help", closed: Optional[str] = None,
               draft: bool = False, association: str = "NONE", bot: bool = False) -> Dict[str, Any]:
        row = {"number": number, "kind": kind, "title": title, "by": by, "at": at, "closed": closed, "draft": draft, "association": association, "bot": bot, "said": []}
        self.repos[repo]["threads"].append(row)
        return row

    @staticmethod
    def say(thread: Dict[str, Any], who: str, at: str, association: str = "NONE") -> None:
        thread["said"].append({"author": {"login": who}, "createdAt": at, "authorAssociation": association})

    # ---- answering ---- #

    def __call__(self, path: str, *, query: Optional[str] = None, fields: Optional[Dict[str, str]] = None) -> Any:
        self.asked.append(path if path != "graphql" else f"graphql {str(query)[:60]}")
        if self.down:
            raise GitHubError(self.down)
        if path == "graphql":
            return {"data": self._graphql(str(query), fields or {})}
        address = urlsplit(path)
        asked = {key: values[0] for key, values in parse_qs(address.query).items()}
        parts = address.path.split("/")
        full, rest = "/".join(parts[1:3]), parts[3:]
        if full in self.unread:
            raise GitHubError("failed")
        if full not in self.repos:
            raise GitHubError("not_found")
        return self._rest(full, self.repos[full], rest, asked)

    def _rest(self, full: str, repo: Dict[str, Any], rest: List[str], asked: Dict[str, str]) -> Any:
        if rest == ["actions", "workflows"]:
            flows = [{"name": name, **flow} for name, flow in repo["flows"].items() if flow["state"] != "deleted"]
            return {"total_count": len(flows), "workflows": flows}
        if rest[:1] == ["actions"] and rest[-1] == "runs":
            rows = [row for row in repo["runs"] if len(rest) == 2 or str(row["workflow_id"]) == rest[2]]
            if "branch" in asked:
                rows = [row for row in rows if row["head_branch"] == unquote(asked["branch"])]
            if asked.get("status") == "success":
                rows = [row for row in rows if row["conclusion"] == "success"]
            if "created" in asked:
                rows = [row for row in rows if row["created_at"][:10] >= asked["created"].removeprefix(">=")]
            rows = sorted(rows, key=lambda row: row["run_started_at"], reverse=True)
            size, page = int(asked.get("per_page", 30)), int(asked.get("page", 1))
            return {"workflow_runs": rows[(page - 1) * size:page * size]}
        if rest[:2] == ["actions", "runs"] and rest[-1] == "jobs":
            size, page = int(asked.get("per_page", 30)), int(asked.get("page", 1))
            return {"jobs": self.jobs.get(int(rest[2]), [])[(page - 1) * size:page * size]}
        if rest[0] == "check-runs":
            if int(rest[1]) not in self.notes:
                raise GitHubError("not_found")
            return [{"message": self.notes[int(rest[1])]}]
        if rest == ["pulls"]:
            branch = unquote(asked["head"]).split(":", 1)[1]
            return [row for row in repo["pulls"] if row["branch"] == branch]
        if rest[0] in ("issues", "pulls"):
            row = next((row for row in repo["threads"] if row["number"] == int(rest[1])), None)
            if row is None:
                raise GitHubError("not_found")
            if rest[-1] in ("comments", "reviews"):
                said, page = [] if rest[-1] == "reviews" else row["said"], int(asked["page"])
                return [{"user": word["author"], "created_at": word["createdAt"], "author_association": word["authorAssociation"]} for word in said[(page - 1) * 100:page * 100]]
            return {"state": "closed" if row["closed"] else "open", "body": "## Hello\nPlease **look** at this <!-- hidden -->", "changed_files": 2 if rest[0] == "pulls" else None}
        raise AssertionError(f"the fake does not know {rest}")

    def pull(self, repo: str, number: int, branch: str, *, state: str = "open", merged_at: Optional[str] = None, sha: Optional[str] = None) -> None:
        self.repos[repo]["pulls"].append({"number": number, "branch": branch, "state": state, "merged_at": merged_at, "head": {"sha": sha or f"{branch}-1"},
                                          "html_url": f"https://github.com/{repo}/pull/{number}"})

    def _node(self, full: str, repo: Dict[str, Any]) -> Dict[str, Any]:
        return {"databaseId": repo["id"], "nameWithOwner": full, "isPrivate": repo["private"], "isArchived": repo["archived"], "isFork": repo["fork"], "pushedAt": repo["pushed"],
                "description": f"About {full}", "viewerPermission": repo["permission"], "primaryLanguage": {"name": "Python"}, "defaultBranchRef": {"name": "main"},
                "workflows": {"entries": [{"name": "ci.yml"}]} if repo["builds"] else None}

    def _graphql(self, query: str, fields: Dict[str, str]) -> Dict[str, Any]:
        if "contributionsCollection" in query:
            shared = [self._node(full, repo) for full, repo in self.repos.items() if not full.startswith(self.login + "/")]
            return {"viewer": {"login": self.login, "contributionsCollection": {"commitContributionsByRepository": [{"repository": row} for row in shared]}}}
        if "repositories(" in query:
            rows = sorted((self._node(full, repo) for full, repo in self.repos.items() if full.startswith(self.login + "/")), key=lambda row: row["pushedAt"], reverse=True)
            start = int(fields.get("after", 0))
            return {"viewer": {"login": self.login, "repositories": {"nodes": rows[start:start + 50], "pageInfo": {"hasNextPage": start + 50 < len(rows), "endCursor": str(start + 50)}}}}
        data: Dict[str, Any] = {"viewer": {"login": self.login}}
        for name, owner, repo, asked in re.findall(r'(r\d+): repository\(owner: "([^"]+)", name: "([^"]+)"\) (.*?)(?=r\d+: repository|\Z)', query, flags=re.S):
            if f"{owner}/{repo}" not in self.repos:
                raise GitHubError("not_found")
            data[name] = {key: self._page(self.repos[f"{owner}/{repo}"]["threads"], kind, how) for kind, key in (("issue", "issues"), ("pull request", "pullRequests"))
                          for how in re.findall(rf"\b{key}\(([^)]*)\)", asked)}
        return data

    def _page(self, threads: List[Dict[str, Any]], kind: str, how: str) -> Dict[str, Any]:
        rows = [self._thread(row) for row in threads if row["kind"] == kind and ("states: OPEN" not in how or not row["closed"])]
        rows.sort(key=lambda row: row["updatedAt"], reverse=True)
        after = re.search(r'after: "(\d+)"', how)
        start, size = int(after[1]) if after else 0, int(re.findall(r"first: (\d+)", how)[0])
        return {"nodes": rows[start:start + size], "pageInfo": {"hasNextPage": start + size < len(rows), "endCursor": str(start + size)}}

    @staticmethod
    def _thread(row: Dict[str, Any]) -> Dict[str, Any]:
        node = {"number": row["number"], "title": row["title"], "url": f"https://github.com/x/y/issues/{row['number']}", "createdAt": row["at"], "closedAt": row["closed"],
                "updatedAt": max([row["at"], row["closed"] or "", *(word["createdAt"] for word in row["said"])]), "authorAssociation": row["association"],
                "author": {"login": row["by"], "__typename": "Bot" if row["bot"] else "User"}, "comments": {"nodes": row["said"][-40:], "pageInfo": {"hasPreviousPage": len(row["said"]) > 40}}}
        return node | ({"isDraft": row["draft"], "reviews": {"nodes": [], "pageInfo": {"hasPreviousPage": False}}} if row["kind"] == "pull request" else {})


class FakeBoard:
    """Hermes's board as the daily check sees it. The real one is under test in ``test_daily_check_tasks.py``."""

    def __init__(self, clock: Clock) -> None:
        self.clock, self.tasks, self.down, self.places = clock, {}, False, []

    def _up(self) -> None:
        if self.down:
            raise DailyCheckError("Hermes's board can't be reached right now.")

    def bots(self) -> List[str]:
        self._up()
        return ["default", "octacon", "quan"]

    def folders(self) -> List[str]:
        return [str(place) for place in self.places]

    def make(self, *, title: str, body: str, key: str, by: str) -> str:
        self._up()
        same = next((number for number, task in self.tasks.items() if task["key"] == key and task["state"] != "dropped"), None)
        if same is None:
            same = f"t_{len(self.tasks) + 1}"
            self.tasks[same] = {"title": title, "body": body, "key": key, "by": by, "bot": None, "state": "waiting", "result": None, "done_at": None}
        return same

    def give(self, number: str, bot: str) -> None:
        self._up()
        assert self.tasks[number]["state"] == "waiting" and self.tasks[number]["bot"] is None, "only a task that waits and that nobody has can be given"
        self.tasks[number] |= {"bot": bot, "state": "queued"}

    def drop(self, number: str) -> None:
        self._up()
        self.tasks[number]["state"] = "dropped"

    def close(self, number: str, why: str) -> None:
        self._up()
        self.finish(number, why)

    def finish(self, number: str, result: str) -> None:
        self.tasks[number] |= {"state": "done", "result": result, "done_at": self.clock.now.strftime("%Y-%m-%dT%H:%M:%SZ")}

    def read(self, number: str) -> Optional[Dict[str, Any]]:
        self._up()
        task = self.tasks[number]
        return None if task["state"] == "dropped" else {"id": number, **{key: task[key] for key in ("title", "bot", "state", "result", "done_at")}}


def daily(path, fake: FakeGitHub, clock: Optional[Clock] = None, *, on: Optional[List[str]] = None) -> DailyCheck:
    """A daily check over ``fake`` in a fresh database, watching ``on`` (every own project when it is ``None``)."""

    def tail(address: str) -> str:
        return fake.logs.get(int(address.split("/")[-2]), "")

    clock = clock or Clock()
    check = DailyCheck(Store(path / "daily.db", clock=clock), github=GitHub(fake, tail), board=FakeBoard(clock), zone="Europe/London")
    check.find_now()
    check.pick(on if on is not None else [row["repo"] for row in check.db.projects() if not row["fork"]], at="07:00", actor="owner")
    return check
