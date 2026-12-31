"""What the daily check reads from GitHub, through the installed ``gh`` and its own sign-in.

Reads only: every call is a GET or a GraphQL query, and nothing here takes a token. ``gh``'s error text
is used to tell one failure from another and then dropped, because it can name hosts and accounts.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set
from urllib.parse import quote

from ..security.untrusted import clean_text

REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
MAX_ANSWER_BYTES = 12_000_000  # a page of 100 runs is one to two megabytes
LOG_TAIL_BYTES = 256 * 1024
# A workflow result that says something. "cancelled" and "skipped" do not.
RESULTS = ("success", "failure", "timed_out", "startup_failure")
# Pull requests say nothing about the main branch, even when a fork's branch has the same name.
EVENTS = ("push", "schedule", "workflow_dispatch")
INSIDE = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
RUNS_THE_PROJECT = frozenset({"ADMIN", "MAINTAIN"})
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_LOG_TIME = re.compile(r"^\d{4}-\d\d-\d\dT[0-9:.]+Z ")

_WORDS = {
    "missing": "The GitHub command line tool (gh) isn't installed on this computer.",
    "signed_out": "This computer isn't signed in to GitHub. Run: gh auth login",
    "limit": "GitHub has had enough questions from this account for now. It answers again within the hour.",
    "offline": "GitHub can't be reached from this computer right now.",
    "not_found": "GitHub doesn't know this project, or this sign-in may not see it.",
    "failed": "GitHub didn't answer as expected.",
}


class GitHubError(RuntimeError):
    """Why GitHub could not be read: ``code`` for the program, the message for a person."""

    def __init__(self, code: str) -> None:
        super().__init__(_WORDS[code])
        self.code = code


def _tool() -> str:
    """``gh`` on the PATH, or where its installers put it: an app started from a menu has a short PATH."""
    found = shutil.which("gh")
    if found:
        return found
    for place in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh", str(Path("/home", "linuxbrew", ".linuxbrew/bin/gh")),
                  str(Path.home() / ".local/bin/gh"), r"C:\Program Files\GitHub CLI\gh.exe"):
        if os.path.isfile(place):
            return place
    raise GitHubError("missing")


def _environment() -> Dict[str, str]:
    return {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}


def _why(exit_code: int, said: str) -> str:
    text = said.lower()
    if exit_code == 4 or "http 401" in text or "gh auth login" in text:
        return "signed_out"
    if "http 429" in text or "rate limit" in text:
        return "limit"
    if "http 404" in text or "could not resolve to a repository" in text:
        return "not_found"
    if any(sign in text for sign in ("error connecting", "dial tcp", "no such host", "i/o timeout", "connection re")):
        return "offline"
    return "failed"


def gh_json(path: str, *, query: Optional[str] = None, fields: Optional[Dict[str, str]] = None,
            timeout: float = 60) -> Any:
    """One answer of ``gh api`` as data. ``query`` makes it a GraphQL read."""
    words = [_tool(), "api", "--hostname", "github.com", path]
    for name, value in {**({"query": query} if query else {}), **(fields or {})}.items():
        words += ["-f", f"{name}={value}"]
    with tempfile.TemporaryFile() as answer, tempfile.TemporaryFile() as said:
        try:
            ran = subprocess.run(words, stdin=subprocess.DEVNULL, stdout=answer, stderr=said, timeout=timeout,
                                 env=_environment(), creationflags=_CREATE_NO_WINDOW, check=False)
        except subprocess.TimeoutExpired:
            raise GitHubError("offline") from None
        except OSError:
            raise GitHubError("missing") from None
        if ran.returncode:
            said.seek(0)
            raise GitHubError(_why(ran.returncode, said.read(4000).decode("utf-8", "replace")))
        if answer.tell() > MAX_ANSWER_BYTES:
            raise GitHubError("failed")
        answer.seek(0)
        try:
            return json.load(answer)
        except ValueError:
            raise GitHubError("failed") from None


def gh_tail(path: str, *, timeout: float = 60) -> str:
    """The end of a long text answer (a build log), never the whole of it in memory."""
    # Newer versions of gh refuse coloured text without this word, and older ones don't know it. last_lines takes the colours out.
    for word in (["--allow-escape-sequences"], []):
        text = _tail([_tool(), "api", "--hostname", "github.com", path, *word], timeout)
        if text is not None:
            return text
    raise GitHubError("failed")


def _tail(words: List[str], timeout: float) -> Optional[str]:
    """The end of what a command says, or nothing when it fails."""
    try:
        run = subprocess.Popen(words, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               env=_environment(), creationflags=_CREATE_NO_WINDOW)
    except OSError:
        raise GitHubError("missing") from None
    stop = threading.Timer(timeout, run.kill)
    stop.daemon = True
    stop.start()
    kept = b""
    try:
        assert run.stdout is not None  # the pipe is requested above
        while chunk := run.stdout.read(65536):
            kept = (kept + chunk)[-LOG_TAIL_BYTES:]
    finally:
        stop.cancel()
        if run.stdout is not None:
            run.stdout.close()
        code = run.wait()
    return None if code else kept.decode("utf-8", "replace")


def patient(call: Callable[..., Any], *, tries: int = 3, pause: float = 20, sleep: Callable[[float], None] = time.sleep):
    """The same call, waiting a little when GitHub asks for fewer questions at once."""

    def asked(*args: Any, **kwargs: Any) -> Any:
        for turn in range(1, tries + 1):
            try:
                return call(*args, **kwargs)
            except GitHubError as error:
                if error.code != "limit" or turn == tries:
                    raise
                sleep(pause * turn)

    return asked


def _connection(kind: str, *, open_only: bool, after: Optional[str] = None) -> str:
    key, fields = _THREADS[kind]
    how = "first: 50, orderBy: {field: UPDATED_AT, direction: DESC}" + (", states: OPEN" if open_only else "") + (f", after: {json.dumps(after)}" if after else "")
    return f"{key}({how}) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ {fields} }} }}"


_REPOSITORY = """
fragment R on Repository {
  databaseId nameWithOwner isPrivate isArchived isFork pushedAt description viewerPermission
  primaryLanguage { name } defaultBranchRef { name }
  workflows: object(expression: "HEAD:.github/workflows") { ... on Tree { entries { name } } }
}"""
_OWNED = "query($after: String) { viewer { login repositories(first: 50, after: $after, ownerAffiliations: [OWNER], " \
         "orderBy: {field: PUSHED_AT, direction: DESC}) { pageInfo { hasNextPage endCursor } nodes { ...R } } } }" + _REPOSITORY
_SHARED = "query($from: DateTime) { viewer { login contributionsCollection(from: $from) { " \
          "commitContributionsByRepository(maxRepositories: 100) { repository { ...R } } } } }" + _REPOSITORY
_SAID = "pageInfo { hasPreviousPage } nodes { createdAt authorAssociation author { login } }"
_THREAD = "number title url createdAt closedAt updatedAt authorAssociation author { login __typename } comments(last: 40) { " + _SAID + " }"
_THREADS = {"issue": ("issues", _THREAD), "pull request": ("pullRequests", _THREAD + " isDraft reviews(last: 30) { " + _SAID + " }")}
_MOST_PAGES = 20  # of 50 issues or pull requests; more than that in one project, and the oldest are left out
_THREADS_AT_ONCE = 10


class GitHub:
    """The questions the daily check asks. ``fetch`` and ``tail`` are the only ways out, so tests replace them."""

    def __init__(self, fetch: Callable[..., Any] = gh_json, tail: Callable[..., str] = gh_tail) -> None:
        self.fetch = patient(fetch)
        self.tail = tail

    def projects(self, since: str) -> Dict[str, Any]:
        """``{login, projects}``: what the account owns and somebody pushed to since ``since``, and what it runs
        for a group (it is an admin or maintainer there, and committed to it since then)."""
        found: Dict[str, Dict[str, Any]] = {}
        after: Dict[str, str] = {}
        while True:
            viewer = self.fetch("graphql", query=_OWNED, fields=after)["data"]["viewer"]
            page = viewer["repositories"]
            rows = [row for row in page["nodes"] if row and (row["pushedAt"] or "") >= since]
            found.update({row["nameWithOwner"]: row for row in rows})
            if len(rows) < len(page["nodes"]) or not page["pageInfo"]["hasNextPage"]:
                break
            after = {"after": page["pageInfo"]["endCursor"]}
        shared = self.fetch("graphql", query=_SHARED, fields={"from": since})["data"]["viewer"]
        for entry in shared["contributionsCollection"]["commitContributionsByRepository"]:
            row = entry["repository"]
            if row["viewerPermission"] in RUNS_THE_PROJECT:
                found.setdefault(row["nameWithOwner"], row)
        return {"login": viewer["login"], "projects": [self._project(row) for row in found.values()
                                                       if not row["isArchived"] and row["defaultBranchRef"]]}

    @staticmethod
    def _project(row: Dict[str, Any]) -> Dict[str, Any]:
        files = ((row.get("workflows") or {}).get("entries")) or []
        return {
            "repo": row["nameWithOwner"], "id": row["databaseId"], "private": bool(row["isPrivate"]), "fork": bool(row["isFork"]),
            "pushed": row["pushedAt"], "about": row["description"], "branch": row["defaultBranchRef"]["name"],
            "language": (row["primaryLanguage"] or {}).get("name"),
            "has_builds": any(entry["name"].endswith((".yml", ".yaml")) for entry in files),
        }

    def runs(self, repo: str, branch: str, flow: int, *, pages: int = 1, good_before: str = "") -> List[Dict[str, Any]]:
        """The finished runs of one build on ``branch`` that say something, newest first. Reads on until it has a good one from
        before ``good_before``, for ``pages`` pages at most."""
        rows: List[Dict[str, Any]] = []
        for page in range(1, pages + 1):
            got = self._finished(f"repos/{repo}/actions/workflows/{flow}/runs", branch, page)
            rows += self._telling(got)
            if len(got) < 100 or any(row["ok"] and row["at"] < good_before for row in rows):
                break
        return sorted(rows, key=lambda row: row["at"], reverse=True)

    def past_runs(self, repo: str, branch: str, since: str, *, flows: Iterable[int], pages: int = 10) -> tuple[List[Dict[str, Any]], Optional[str]]:
        """Every run since ``since``, and from when on that is complete: GitHub gives the newest thousand at most.

        What that leaves out of a build in ``flows`` is read by itself: one that runs all day must not hide one that runs once a week.
        """
        rows: List[Dict[str, Any]] = []
        oldest = None
        for page in range(1, pages + 1):
            got = self._finished(f"repos/{repo}/actions/runs", branch, page, f"&created=%3E%3D{quote(since, safe='')}")
            rows += self._telling(got)
            oldest = got[-1]["run_started_at"] if len(got) == 100 else None
            if oldest is None:
                return rows, None
        for flow in set(flows) - {row["flow"] for row in rows}:
            rows += self.runs(repo, branch, flow)
        return rows, oldest

    def _finished(self, place: str, branch: str, page: int, more: str = "") -> List[Dict[str, Any]]:
        return self.fetch(f"{place}?branch={quote(branch, safe='')}&status=completed&per_page=100&page={page}{more}")["workflow_runs"]

    def _telling(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Those that say something about the branch."""
        return [self._run(row) for row in rows if row["conclusion"] in RESULTS and row["event"] in EVENTS]

    def active_flows(self, repo: str) -> Optional[Set[int]]:
        """The builds that still exist and are switched on; ``None`` when there are too many to tell."""
        got = self.fetch(f"repos/{repo}/actions/workflows?per_page=100")
        return {flow["id"] for flow in got["workflows"] if flow["state"] == "active"} if got["total_count"] <= 100 else None

    def thread(self, repo: str, kind: str, number: int) -> Dict[str, Any]:
        """How one issue or pull request begins, and how many files it changes."""
        row = self.fetch(f"repos/{repo}/{'pulls' if kind == 'pull request' else 'issues'}/{number}")
        return {"text": _plain(str(row.get("body") or "")), "files": row.get("changed_files")}

    @staticmethod
    def _run(row: Dict[str, Any]) -> Dict[str, Any]:
        # Dated by when it started. GitHub changes "updated_at" of old runs when it clears their logs after 90
        # days: old failures then look new, and an old success hides a build that is broken now.
        return {"id": row["id"], "flow": row["workflow_id"], "name": row["name"] or "Build",
                "ok": row["conclusion"] == "success", "at": row["run_started_at"], "url": row["html_url"]}

    def why(self, repo: str, run: int) -> Dict[str, Any]:
        """What stopped a failed run: the first step that failed, or that GitHub never started it."""
        jobs = self._jobs(repo, run)
        if not jobs:
            return {"kind": "file"}  # GitHub could not read the workflow file, so no job exists
        bad = [job for job in jobs if job["conclusion"] in ("failure", "timed_out", "cancelled")]
        # GitHub drops the steps of old runs, but not which machine they ran on. Without a machine a job never started.
        ran = [job for job in bad if job["conclusion"] != "cancelled" and (job["steps"] or job.get("runner_id"))]
        if ran:
            job = next((job for job in ran if job["steps"]), ran[0])
            step = next((step["name"] for step in job["steps"] if step["conclusion"] in ("failure", "timed_out")), None)
            return {"kind": "step", "job": job["name"], "job_id": job["id"], "step": step, "jobs": len(ran), "url": job["html_url"]}
        for job in [job for job in bad if not job["steps"] and not job.get("runner_id")][:3]:
            text = self._notes(repo, job)
            if "payments have failed" in text or "spending limit" in text:
                return {"kind": "billing", "job": job["name"]}
            if "not acquired by Runner" in text or "capacity" in text:
                return {"kind": "shortage", "job": job["name"]}
        return {"kind": "unstarted", "job": None}

    def _jobs(self, repo: str, run: int) -> List[Dict[str, Any]]:
        """Every job of a run. A large one has several pages, and the job that failed may be on the last."""
        jobs: List[Dict[str, Any]] = []
        for page in range(1, 11):
            got = self.fetch(f"repos/{repo}/actions/runs/{run}/jobs?per_page=100&page={page}")["jobs"]
            jobs += got
            if len(got) < 100:
                break
        return jobs

    def _notes(self, repo: str, job: Dict[str, Any]) -> str:
        """What GitHub noted at a job, for example why it never started. Nothing when there is no note any more."""
        try:
            notes = self.fetch(f"repos/{repo}/check-runs/{str(job['check_run_url']).rsplit('/', 1)[-1]}/annotations")
        except GitHubError as error:
            if error.code != "not_found":
                raise
            return ""
        return " ".join(str(note.get("message") or "") for note in notes)

    def threads(self, repos: Iterable[str], *, since: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        """Per project the issues and pull requests somebody from outside opened, with who spoke when: ``{rows, all}``.

        These are all that are open or, with ``since``, all to which something happened after that. ``all`` is False when
        there were too many to read. A project GitHub does not know is left out.
        """
        wanted, found = [repo for repo in repos if REPO.fullmatch(repo)], {}
        for start in range(0, len(wanted), _THREADS_AT_ONCE):
            first = " ".join(_connection(kind, open_only=since is None) for kind in _THREADS)
            for repo, answer in self._repositories(wanted[start:start + _THREADS_AT_ONCE], first).items():
                rows, everything, gone = [], True, False
                for kind, (key, _) in _THREADS.items():
                    page = answer[key]
                    for number in range(1, _MOST_PAGES + 1):
                        rows += [row for row in (self._thread_row(repo, kind, node, answer["me"], since) for node in page["nodes"]) if row]
                        if not page["pageInfo"]["hasNextPage"] or (since and page["nodes"][-1]["updatedAt"] < since):
                            break
                        if number == _MOST_PAGES:
                            everything = False
                            break
                        follow = self._repositories([repo], _connection(kind, open_only=since is None, after=page["pageInfo"]["endCursor"]))
                        if repo not in follow:
                            gone = True
                            break
                        page = follow[repo][key]
                    if gone:
                        break
                if gone:
                    continue
                found[repo] = {"rows": rows, "all": everything}
        return found

    def _repositories(self, repos: List[str], part: str) -> Dict[str, Dict[str, Any]]:
        """The same question about several projects at once: ``{repo: answer}``."""
        asked = " ".join(f'r{n}: repository(owner: "{repo.split("/")[0]}", name: "{repo.split("/")[1]}") {{ {part} }}' for n, repo in enumerate(repos))
        try:
            data = self.fetch("graphql", query=f"query {{ viewer {{ login }} {asked} }}")["data"]
        except GitHubError as error:
            if error.code != "not_found" or len(repos) == 1:
                if error.code == "not_found":
                    return {}
                raise
            found: Dict[str, Dict[str, Any]] = {}
            for repo in repos:  # one project is gone: ask for each by itself, so the others are still read
                found.update(self._repositories([repo], part))
            return found
        return {repo: {**data[f"r{n}"], "me": data["viewer"]["login"]} for n, repo in enumerate(repos) if data.get(f"r{n}") is not None}

    def _thread_row(self, repo: str, kind: str, node: Dict[str, Any], me: str, since: Optional[str]) -> Optional[Dict[str, Any]]:
        """One issue or pull request with who spoke when, or nothing when nobody from outside opened it."""
        author = node["author"] or {"login": "ghost", "__typename": "User"}
        by, parts = author["login"], [node["comments"], *([node["reviews"]] if "reviews" in node else [])]
        if author["__typename"] == "Bot" or by.endswith("[bot]") or by == me or node["authorAssociation"] in INSIDE or node.get("isDraft"):
            return None
        words = [((word["author"] or {}).get("login"), word["createdAt"], word["authorAssociation"]) for part in parts for word in part["nodes"]]
        # Long conversations come cut. What is missing matters when our last word may be in it, or a day we look back at.
        cut = max((part["nodes"][0]["createdAt"] for part in parts if part["pageInfo"]["hasPreviousPage"]), default=None)
        ours = max((at for who, at, role in words if who and who != by and (who == me or role in INSIDE)), default="")
        if cut and (ours < cut or (since and since < cut)):
            words = list(dict.fromkeys(self._conversation(repo, kind, node["number"]) + words))
        said = [{"at": at, "them": who == by} for who, at, role in words if who and (who in (by, me) or role in INSIDE)]
        return {"kind": kind, "number": node["number"], "title": node["title"], "url": node["url"], "by": by, "closed": node["closedAt"],
                "said": sorted([{"at": node["createdAt"], "them": True}, *said], key=lambda word: word["at"])}

    def _conversation(self, repo: str, kind: str, number: int) -> List[tuple[Optional[str], str, str]]:
        """Every word of one issue or pull request: who, when, and as what."""
        places = [("issues", "comments", "created_at")] + ([("pulls", "reviews", "submitted_at")] if kind == "pull request" else [])
        words = []
        for place, what, moment in places:
            for page in range(1, 11):
                got = self.fetch(f"repos/{repo}/{place}/{number}/{what}?per_page=100&page={page}")
                words += [((word["user"] or {}).get("login"), word[moment], word["author_association"]) for word in got if word.get(moment)]
                if len(got) < 100:
                    break
        return words

    def fix(self, repo: str, branch: str, flow: int, since: str, newest_failure: str) -> Optional[Dict[str, Any]]:
        """The same build passing on another branch after it broke, with the pull request that brings it in.

        ``ready`` says that the pull request passes as it stands now. Nothing when that branch broke again, or when its pull
        request is merged and the build failed after that: then it was no fix.
        """
        def source(run: Dict[str, Any]) -> tuple[str, str]:
            return (((run.get("head_repository") or {}).get("owner") or {}).get("login") or repo.split("/")[0], str(run["head_branch"]))

        place = f"repos/{repo}/actions/workflows/{flow}/runs"
        good = [run for run in self.fetch(f"{place}?status=success&per_page=50")["workflow_runs"]
                if run["run_started_at"] > since and source(run) != (repo.split("/")[0], branch)]
        for owner, name in list(dict.fromkeys(source(run) for run in sorted(good, key=lambda run: run["run_started_at"], reverse=True)))[:3]:
            runs = [run for run in self.fetch(f"{place}?status=completed&per_page=30&branch={quote(name, safe='')}")["workflow_runs"]
                    if source(run) == (owner, name) and run["conclusion"] in RESULTS]
            newest = max(runs, key=lambda run: run["run_started_at"], default=None)
            if newest is None or newest["conclusion"] != "success":
                continue
            pulls = self.fetch(f"repos/{repo}/pulls?state=all&base={quote(branch, safe='')}&per_page=20&head={quote(f'{owner}:{name}', safe='')}")
            pull = next((row for row in pulls if row["state"] == "open"), None) or next((row for row in pulls if row["merged_at"]), None)
            if pull and pull["merged_at"] and pull["merged_at"] < newest_failure:
                continue
            passed = min((run for run in runs if run["head_sha"] == newest["head_sha"] and run["conclusion"] == "success"), key=lambda run: run["run_started_at"])
            return {"branch": name, "at": passed["run_started_at"], "url": passed["html_url"],
                    "ready": bool(pull and not pull["merged_at"] and pull["head"]["sha"] == newest["head_sha"]),
                    "pull": {"number": pull["number"], "url": pull["html_url"], "merged_at": pull["merged_at"]} if pull else None}
        return None

    def last_lines(self, repo: str, job: int, *, count: int = 6) -> List[str]:
        """What a failed job said last, without GitHub's own marks. Empty when the log is gone."""
        try:
            lines = [_LOG_TIME.sub("", _ANSI.sub("", line)).rstrip() for line in self.tail(f"repos/{repo}/actions/jobs/{job}/logs").splitlines()]
        except GitHubError:
            return []
        end = next((n for n, line in enumerate(lines) if line.startswith("##[error]")), None)
        if end is None:
            return []
        said = [line.removeprefix("##[error]") for line in lines[max(0, end - 24):end + 1] if not re.match(r"##\[(?!error)|shell: |env:$", line)]
        said = [line for line in said if line.strip(" -=") and not line.startswith("Process completed with exit code")]
        return [line if len(line) <= 230 else line[:228] + "…" for line in said[-count:]]


def _plain(markdown: str, limit: int = 420) -> str:
    """The beginning of a text somebody wrote on GitHub, without its marks."""
    text = re.sub(r"<!--.*?-->", "", clean_text(markdown, 20_000), flags=re.S)
    text = re.sub(r"!?\[([^\]\n]{0,400})\]\([^)\n]{0,2000}\)", r"\1", text)
    text = re.sub(r"(?m)^[ \t]*(?:#{1,6}|>)[ \t]*", "", text)
    text = re.sub(r"\*{1,3}(?=\S)|(?<=\S)\*{1,3}|`+", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip() + "…"
