"""The project's change history, read with git and nothing else.

Only readings, never writes: ``rev-parse``, ``log`` and ``show`` of a blob. Each one runs through the same
allowlist gate as every other command in Project Stewardship (security/allowlist.py), with git as the only
executable on the list, inside the project's own folder, under a deadline, with the environment scrubbed the
same way. The commands are given the defensive settings that keep a project's own git configuration from
starting anything: no filesystem monitor, no signature verification, no external diff tool.

A folder that is not a git repository, or where git cannot run, says so. The map shows that plainly instead of
guessing at history.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ..security.allowlist import CommandResult, run_allowlisted
from . import reader as reader_mod

GIT_ONLY = reader_mod.GIT_ONLY
TIMEOUT_SECONDS = 30
MAX_LOG = 60
_SHA = re.compile(r"^[0-9a-fA-F]{7,64}$")
# A commit, or its first parent: the only revision shape the map asks for, and the only one git is given.
_REVISION = re.compile(r"^[0-9a-fA-F]{7,64}\^$")
_SAFE = list(reader_mod.GIT_SAFE)


@dataclass
class Commit:
    """One entry of the project's change history."""

    sha: str
    author: str
    when: str  # ISO date and time, as git recorded it
    subject: str
    files: List[Dict[str, str]] = field(default_factory=list)  # {path} or {status, path}

    def as_dict(self) -> Dict[str, Any]:
        return {"sha": self.sha, "author": self.author, "when": self.when, "subject": self.subject,
                "files": list(self.files)}


class Git:
    """The change history of one folder, read within bounds. ``runner`` swaps how a command runs; the default is
    the allowlist gate."""

    def __init__(self, folder: str | Path, *, runner: Optional[Callable[[List[str]], CommandResult]] = None,
                 timeout: int = TIMEOUT_SECONDS) -> None:
        self.folder = Path(folder)
        self.timeout = timeout
        self._runner = runner or self._gated

    def _gated(self, argv: List[str]) -> CommandResult:
        return run_allowlisted(argv, cwd=self.folder, allowlist=GIT_ONLY, timeout_seconds=self.timeout)

    def _run(self, argv: List[str]) -> Optional[CommandResult]:
        try:
            return self._runner(argv)
        except Exception:  # the gate refusing, a missing binary: history is simply not available
            return None

    # ---- readings ---------------------------------------------------------------- #

    def available(self) -> bool:
        result = self._run(["git", *_SAFE, "rev-parse", "--is-inside-work-tree"])
        return bool(result and result.ok and result.stdout.strip() == "true")

    def head(self) -> Optional[str]:
        result = self._run(["git", *_SAFE, "rev-parse", "HEAD"])
        if not result or not result.ok:
            return None
        sha = result.stdout.strip()
        return sha if _SHA.match(sha) else None

    def recent(self, limit: int = 40) -> Optional[List[Commit]]:
        """The newest ``limit`` entries, each with the files it changed. None when history cannot be read."""
        limit = max(1, min(limit, MAX_LOG))
        argv = ["git", *_SAFE, "log", f"--max-count={limit}", "--no-ext-diff", "--no-show-signature",
                "--format=%H\x1f%an\x1f%aI\x1f%s", "--name-only"]
        return self._parse_log(self._run(argv))

    def deleted(self, sha: str) -> Set[str]:
        """The files one entry of :meth:`recent` deleted. None are named when that cannot be read."""
        result = self._run(["git", *_SAFE, "show", "--format=", "--name-only", "--diff-filter=D", "--no-ext-diff",
                            "--no-show-signature", sha])
        if not result or not result.ok or result.truncated:
            return set()
        return {line.strip() for line in result.stdout.splitlines() if line.strip()}

    def commit(self, sha: str) -> Optional[Commit]:
        """One entry by its sha, with the files it changed and how each changed.

        The reference is resolved as an object id (see :meth:`_resolve_object_commit`), never as a symbolic
        revision name, so a tag or branch that looks like a short hash cannot name a commit here.
        """
        if not _SHA.match(sha or ""):
            return None
        full = self._resolve_object_commit(sha)
        if full is None:
            return None
        argv = ["git", *_SAFE, "log", "-1", "--no-ext-diff", "--no-show-signature", "--name-status",
                "--format=%H\x1f%an\x1f%aI\x1f%s", full]
        result = self._run(argv)
        if not result or not result.ok:
            return None
        commits = self._parse_log(result, with_status=True)
        return commits[0] if commits else None

    def _resolve_object_commit(self, ref: str) -> Optional[str]:
        """The full id of the one commit object ``ref`` starts, or None.

        Abbreviated object ids are asked of git's object database (``--disambiguate``), never of git's
        revision-name resolver: a tag or branch called ``deadbee`` is a revision name, not an object id,
        and names nothing here. The answer must be exactly one object, must carry the asked prefix and
        must be a commit (a blob, tree or tag object is refused as ambiguous for a commit lookup).
        """
        text = str(ref or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{7,64}", text):
            return None
        found = self._run(["git", *_SAFE, "rev-parse", f"--disambiguate={text}"])
        if not found or not found.ok or found.truncated:
            return None
        matches = [line.strip().lower() for line in found.stdout.splitlines() if line.strip()]
        if len(matches) != 1:
            return None
        sha = matches[0]
        if not sha.startswith(text) or not re.fullmatch(r"[0-9a-f]{40,64}", sha):
            return None
        kind = self._run(["git", *_SAFE, "cat-file", "-t", sha])
        if not kind or not kind.ok or kind.truncated or kind.stdout.strip() != "commit":
            return None
        return sha

    def message(self, sha: str) -> Optional[str]:
        """One change's own message, for the lines that name a chat. Read, bounded, never shown whole."""
        if not _SHA.match(sha or ""):
            return None
        result = self._run(["git", *_SAFE, "log", "-1", "--no-ext-diff", "--no-show-signature",
                            "--format=%B", sha])
        if not result or not result.ok or result.truncated:
            return None
        return result.stdout

    def resolve_commit(self, ref: str) -> Optional[str]:
        """The one commit an abbreviated reference names in the project's whole history, or None.

        The reference is resolved as an object id against the whole object database, never as a symbolic
        revision name: a tag or branch named ``deadbee`` is not a commit that starts with ``deadbee``. An
        abbreviation matching more than one object (or one that is not a commit) is refused, as is a commit
        that is not in this project's own history (another branch, a dangling object). When uniqueness
        cannot be established the reference names nothing.
        """
        sha = self._resolve_object_commit(ref)
        if sha is None:
            return None
        inside = self._run(["git", *_SAFE, "merge-base", "--is-ancestor", sha, "HEAD"])
        if not inside or not inside.ok:
            return None
        return sha

    def last_touched(self, path: str) -> Optional[Tuple[str, str]]:
        """The newest entry that changed ``path``, as (sha, when), or None. Used for the touched labels."""
        if not _safe_path(path):
            return None
        argv = ["git", *_SAFE, "log", "-1", "--no-ext-diff", "--no-show-signature",
                "--format=%H\x1f%aI", "--", path]
        result = self._run(argv)
        if not result or not result.ok:
            return None
        fields = tuple(result.stdout.split("\x1f", 1))
        if len(fields) != 2 or not _SHA.match(fields[0]):
            return None
        return fields[0], fields[1].strip()

    def blob(self, revision: str, path: str) -> Optional[str]:
        """The text of one file at one revision, or None when it cannot be read. Never runs the file."""
        if not (_SHA.match(revision or "") or _REVISION.match(revision or "")) or not _safe_path(path):
            return None
        result = self._run(["git", *_SAFE, "show", f"{revision}:{path}"])
        if not result or not result.ok or result.truncated:
            return None
        return result.stdout

    def before_after(self, path: str, line: int, sha: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """What the line looked like before and after a change to the file it is in.

        With ``sha`` that change is the one compared (its first parent's version against its own); without
        it the newest entry that changed the file. The comparison is only ever made here, at the deepest
        drill; the views above never show it.
        """
        if sha:
            entry = self.commit(sha)
            if entry is None:
                return None
            touched: Optional[Tuple[str, str]] = (entry.sha, entry.when)
            selected = True
        else:
            touched = self.last_touched(path)
            selected = False
        if not touched:
            return None
        sha, when = touched
        after = self.blob(sha, path)
        if after is None:
            return None
        before = self.blob(f"{sha}^", path)
        after_lines = after.splitlines()
        before_lines = before.splitlines() if before is not None else []

        def pick(lines: List[str]) -> Optional[str]:
            return lines[line - 1] if 0 < line <= len(lines) else None

        return {"sha": sha, "when": when, "before": pick(before_lines), "after": pick(after_lines),
                "first_version": before is None, "selected": selected}

    # ---- parsing ----------------------------------------------------------------- #

    def _parse_log(self, result: Optional[CommandResult], with_status: bool = False) -> Optional[List[Commit]]:
        if not result or not result.ok or result.truncated:
            return None
        commits: List[Commit] = []
        current: Optional[Commit] = None
        for raw in result.stdout.split("\n"):
            if "\x1f" in raw:
                fields = raw.split("\x1f")
                if len(fields) != 4 or not _SHA.match(fields[0]):
                    current = None
                    continue
                current = Commit(sha=fields[0], author=fields[1], when=fields[2], subject=fields[3])
                commits.append(current)
                continue
            if not raw.strip() or current is None:
                continue
            if with_status and "\t" in raw:
                status, _, path = raw.partition("\t")
                if path.strip():
                    current.files.append({"status": status.strip(), "path": path.strip()})
            else:
                current.files.append({"path": raw.strip()})
        return commits


def _safe_path(path: str) -> bool:
    """A path git will be asked about: the project's own, relative, no surprises, and never a secret."""
    if not path or path.startswith(("-", "/")) or "\x00" in path:
        return False
    parts = Path(path).parts
    if ".." in parts or "\\" in path:
        return False
    return not any(reader_mod._is_secret(part) for part in parts)