"""The project map: one of your projects, seen as parts, links and facts, read from its own folder.

The map answers two questions about a project you already have, and only projects Hermes already knows on this
computer (the same folders the daily check watches):

- the simple view: what the project is made of, what leans on each part and what each part leans on, and what was
  touched lately, each touched thing linked to the task that names it or marked unknown with a way to make one;
- the technical view: the drawings a builder asks for -- the parts and their links, the database the code
  declares, what leans on what, the change history as the only recorded sequence, the APIs, the build, the
  libraries and the docs.

Everything is read, never run. Every fact carries the file and line it came from. A folder that is not there, is
not a project, or has no history says so plainly. Projects are isolated: each view reads only its own folder.
"""
from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import grouping as grouping_mod
from . import reader as reader_mod
from .errors import MapError, NotThere
from .history import Git
from .names import clean_name
from .reader import MapRead, ReadFile
from .source import git_resolver, source_index, source_of
from .tasks import BOARD_NAME, MapBoard

MAX_TOUCHED = 30


def _project_id(folder: str) -> str:
    """A stable, url-safe name for one project folder. The same folder always gives the same id."""
    return hashlib.sha256(str(folder).encode("utf-8", "replace")).hexdigest()[:12]


def _folder_name(folder: str) -> str:
    name = PureWindowsPath(str(folder).rstrip("/\\")).name
    return name or str(folder)


class ProjectMap:
    """Reads one project's folder on demand. ``folders`` is where the projects come from; ``board`` makes tasks;
    ``git`` is how history is read. Each can be swapped for a test; the defaults are the real ones."""

    def __init__(self, folders: Callable[[], List[str]], *, board: Optional[MapBoard] = None,
                 git: Optional[Callable[[str], Git]] = None,
                 chats: Optional[Callable[[str], Dict[str, Dict[str, Any]]]] = None,
                 naming: Optional[Callable[[Dict[str, Any]], Any]] = None,
                 preferences: Optional[Any] = None,
                 favourites: Optional[Any] = None) -> None:
        self._folders = folders
        self._board = board
        self._git = git or (lambda folder: Git(folder))
        # The project's own recorded chats, by session id: the app's chat links. None means none are known.
        self._chats = chats
        # Optional naming responder (see projectmap/naming.py): given keys and counts only, never private
        # text. None keeps the deterministic names the map makes for itself.
        self._naming = naming
        # Saved part display names (see projectmap/names.py): a preference in the app's own database, never
        # a write into the project. None means no names have been saved yet.
        self._preferences = preferences
        # Starred drawings per person and project (see projectmap/favourites.py): an app preference too.
        self._favourites = favourites

    def _chats_for(self, pid: str) -> Dict[str, Dict[str, Any]]:
        try:
            return dict(self._chats(pid)) if self._chats else {}
        except Exception:  # a chat store that cannot be read claims no chat
            return {}

    def _names_for(self, pid: str) -> Dict[str, str]:
        """The saved display names for this project; a store that cannot be read claims none."""
        try:
            return dict(self._preferences.names(pid)) if self._preferences else {}
        except Exception:  # noqa: BLE001 -- a preference store that cannot be read keeps the map's own names
            return {}

    # ---- which projects ---------------------------------------------------------- #

    def projects(self) -> Dict[str, Any]:
        """Every project Hermes knows on this computer, and whether its folder can be read."""
        seen: Dict[str, str] = {}
        out: List[Dict[str, Any]] = []
        for folder in self._folders():
            pid = _project_id(folder)
            if pid in seen:  # the same folder listed twice is one project
                continue
            seen[pid] = folder
            place = Path(folder)
            if not place.exists():
                state, why = "unavailable", "that folder isn't on this computer"
            elif not place.is_dir():
                state, why = "unavailable", "that isn't a folder"
            else:
                state, why = "ready", None
            out.append({"id": pid, "name": _folder_name(folder), "state": state, "why": why})
        return {"projects": out}

    def _folder_for(self, pid: str) -> str:
        for folder in self._folders():
            if _project_id(folder) == pid:
                return folder
        raise NotThere("that project isn't one Hermes knows on this computer")

    # ---- the two views ----------------------------------------------------------- #

    def simple(self, pid: str) -> Dict[str, Any]:
        folder = self._folder_for(pid)
        read = reader_mod.read(folder)
        if not read.ok:
            return self._unavailable(pid, folder, read.trouble or "that folder couldn't be read")
        files = [one.path for one in read.files]
        group = grouping_mod.load(folder, files)
        git = self._git(folder)
        history = self._history(git)
        touched = self._touched(git, read, group, pid) if history["available"] else []
        links = _resolve_links(read, group.top)
        parts = _part_summary(group, links)
        return {
            "project": {"id": pid, "name": _folder_name(folder)},
            "state": "ready", "why": None,
            "grouping": {"used_file": group.used_file, "reason": group.file_reason,
                         "source": "named" if group.used_file else "determined"},
            "parts": parts,
            "names": {key: value for key, value in self._names_for(pid).items()
                      if key in {one["name"] for one in parts} and isinstance(value, str) and value},
            "touched": touched,
            "history": history,
            "bounds": {"truncated": read.truncated, "left_alone": len(read.skipped)},
        }

    def technical(self, pid: str) -> Dict[str, Any]:
        folder = self._folder_for(pid)
        read = reader_mod.read(folder)
        if not read.ok:
            return self._unavailable(pid, folder, read.trouble or "that folder couldn't be read")
        files = [one.path for one in read.files]
        group = grouping_mod.load(folder, files)
        git = self._git(folder)
        history = self._history(git)
        links = _resolve_links(read, group.top)
        parts = _part_summary(group, links)
        commits = git.recent() if history["available"] else None
        return {
            "project": {"id": pid, "name": _folder_name(folder)},
            "state": "ready", "why": None,
            "grouping": {"used_file": group.used_file, "reason": group.file_reason,
                         "source": "named" if group.used_file else "determined"},
            "parts": parts,
            "links": links,
            "changes": [_safe_commit(commit) for commit in commits or []],
            "flows": {"available": False, "runs": [],
                      "why": "a data flow is what happens when the project runs, and no run is recorded; "
                             "the links above are imports, not runtime flows"},
            "database": _database(read),
            "sequences": {"available": False, "runs": [],
                          "why": "no run of this project has been recorded, so there is no sequence to show; "
                                 "the change history is kept apart and is not a trace"},
            "states_events": {"available": False,
                              "why": "the reader doesn't read states and events out of a project yet"},
            "apis": _apis(read),
            "build": _build(read),
            "libraries": _libraries(read),
            "docs": _docs(read),
            "history": history,
            "bounds": {"truncated": read.truncated, "left_alone": len(read.skipped)},
        }

    def _unavailable(self, pid: str, folder: str, why: str) -> Dict[str, Any]:
        return {"project": {"id": pid, "name": _folder_name(folder)}, "state": "unavailable", "why": why,
                "grouping": {"used_file": False, "reason": None, "source": "determined"},
                "parts": [], "touched": [], "history": {"available": False, "head": None, "why": why},
                "bounds": {"truncated": None, "left_alone": 0}}

    # ---- drilling ---------------------------------------------------------------- #

    def part(self, pid: str, name: str) -> Dict[str, Any]:
        folder = self._folder_for(pid)
        read = reader_mod.read(folder)
        if not read.ok:
            raise NotThere(read.trouble or "that folder couldn't be read")
        group = grouping_mod.load(folder, read.paths())
        part = group.part(name)
        if part is None:
            raise NotThere(f"the project has no part called “{name}”")
        links = _resolve_links(read, group.top)
        inbound, outbound, mutual = _part_edges(part.name, links, group)
        return {"project": {"id": pid, "name": _folder_name(folder)},
                "part": {"name": part.name, "source": part.source, "paths": list(part.paths),
                         "files": list(part.files)},
                "inbound": inbound, "outbound": outbound, "mutual": mutual}

    def rename_part(self, pid: str, *, part: str, name: str, by: str) -> Dict[str, Any]:
        """Save a part's display name as a preference in the app's own store; the project is never written.

        The part must be one this project's grouping produced today. The saved name is shown wherever the map
        shows a part's name, and survives a reload; a blank or malformed name is refused and nothing is saved.
        """
        folder = self._folder_for(pid)
        read = reader_mod.read(folder)
        if not read.ok:
            raise NotThere(read.trouble or "that folder couldn't be read")
        group = grouping_mod.load(folder, read.paths())
        target = group.part(part)
        if target is None:
            raise NotThere(f"the project has no part called “{part}”")
        clean = clean_name(name)
        if clean is None:
            raise MapError("a part name must be one line of plain text, up to 40 characters")
        if self._preferences is None:
            raise MapError("saved part names can't be stored right now")
        try:
            saved = dict(self._preferences.set_name(pid, target.name, clean, actor=by))
        except ValueError as exc:
            raise MapError(str(exc)) from None
        except Exception:  # noqa: BLE001 -- a store that cannot save says so plainly
            raise MapError("the new name could not be saved just now") from None
        known = {one.name for one in group.parts}
        names = {key: value for key, value in saved.items() if key in known and isinstance(value, str) and value}
        return {"project": {"id": pid, "name": _folder_name(folder)}, "part": target.name,
                "name": clean, "names": names}

    def favourites(self, pid: str, user: str) -> Dict[str, Any]:
        """The drawings one person has starred for this project (empty when none, or no store)."""
        folder = self._folder_for(pid)
        try:
            saved = list(self._favourites.list(pid, user)) if self._favourites else []
        except Exception:  # noqa: BLE001 -- a preference store that cannot be read claims no stars
            saved = []
        return {"project": {"id": pid, "name": _folder_name(folder)}, "favourites": saved}

    def set_favourite(self, pid: str, *, drawing: str, starred: bool, user: str, by: str) -> Dict[str, Any]:
        """Star or unstar one drawing for one person; a stable drawing id only, never the project folder."""
        folder = self._folder_for(pid)
        if self._favourites is None:
            raise MapError("stars can't be saved right now")
        try:
            saved = list(self._favourites.set(pid, drawing, bool(starred), user=user, actor=by))
        except ValueError as exc:
            raise MapError(str(exc)) from None
        except Exception:  # noqa: BLE001 -- a store that cannot save says so plainly
            raise MapError("that star could not be saved just now") from None
        return {"project": {"id": pid, "name": _folder_name(folder)}, "drawing": drawing,
                "starred": bool(starred), "favourites": saved}

    def file(self, pid: str, path: str) -> Dict[str, Any]:
        folder = self._folder_for(pid)
        read = reader_mod.read(folder)
        if not read.ok:
            raise NotThere(read.trouble or "that folder couldn't be read")
        opened = read.file(path)
        if opened is None:
            raise NotThere(f"the project has no file called “{path}”")
        group = grouping_mod.load(folder, read.paths())
        links = _resolve_links(read, group.top)
        by_from: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
        for link in links:
            by_from.setdefault((link["from"]["file"], link["from"]["line"]), []).append(link)
        imports = []
        for found in opened.imports:
            key = (path, found["line"])
            for link in by_from.get(key, []):
                imports.append({"to": link["to_name"], "line": found["line"], "resolved": link["to"],
                                "external": link["external"]})
        return {"project": {"id": pid, "name": _folder_name(folder)},
                "file": {"path": opened.path, "language": opened.language, "kind": opened.kind,
                         "lines": opened.lines, "bytes": opened.bytes, "part": _part_of_file(opened.path, group),
                         "title": opened.title},
                "imports": imports, "routes": list(opened.routes), "tables": list(opened.tables),
                "steps": list(opened.steps), "libraries": list(opened.libraries)}

    def change(self, pid: str, sha: str) -> Dict[str, Any]:
        folder = self._folder_for(pid)
        git = self._git(folder)
        if not git.available():
            raise NotThere("this folder isn't a git repository, so it has no change history")
        commit = git.commit(sha)
        if commit is None:
            raise NotThere(f"the project has no change called “{sha}”")
        index = source_index(self._board.tasks(), pid) if self._board else {}
        chats = self._chats_for(pid)
        message = git.message(commit.sha) if chats else None
        source = source_of(index, commit.sha, resolve=git_resolver(git),
                           message=message, chats=chats)
        return {"project": {"id": pid, "name": _folder_name(folder)},
                "change": _safe_commit(commit), "source": source}

    def task(self, pid: str, *, task_id: str, change: Optional[str] = None) -> Dict[str, Any]:
        """One task of the map's own board, for the task a change names.

        Only a task that names this project -- and, when ``change`` is given, that change's commit -- is
        shown; another project's task, or one that names no genuine change of this one, is not there. With
        no ``change`` the task must still independently name a real commit of this project that attributes
        to it: a hex-shaped word on the task that matches no commit names nothing. Nothing of the task's
        body is returned here: the board keeps it.
        """
        folder = self._folder_for(pid)
        if self._board is None:
            raise NotThere("there's no board to read a task from right now")
        wanted = str(task_id or "").strip()
        if not wanted:
            raise NotThere("no task was named")
        git = self._git(folder)
        index = source_index(self._board.tasks(), pid)
        if change:
            full = git.resolve_commit(change) if git.available() else None
            named = source_of(index, full, resolve=git_resolver(git)) if full else {"kind": "unknown"}
            if named.get("kind") != "task" or named.get("id") != wanted:
                raise NotThere("that task does not name this change")
        else:
            # No change was named: the task must still own a genuine commit of this project.
            resolver = git_resolver(git)
            verified = False
            if git.available():
                for ref, owner in index.items():
                    if owner.get("id") != wanted:
                        continue
                    full = resolver(ref)
                    if not full:
                        continue
                    named = source_of(index, full, resolve=resolver)
                    if named.get("kind") == "task" and named.get("id") == wanted:
                        verified = True
                        break
            if not verified:
                raise NotThere("that task does not name a change of this project")
        task = self._board.read(wanted)
        if task is None:
            raise NotThere("this task is not on Hermes's board any more")
        return {"project": {"id": pid, "name": _folder_name(folder)}, "task": task}

    def line(self, pid: str, path: str, line: int, sha: Optional[str] = None) -> Dict[str, Any]:
        folder = self._folder_for(pid)
        read = reader_mod.read(folder)
        if not read.ok:
            raise NotThere(read.trouble or "that folder couldn't be read")
        opened = read.file(path)
        if opened is None:
            raise NotThere(f"the project has no file called “{path}”")
        if not 1 <= line <= opened.lines:
            raise NotThere(f"“{path}” has {opened.lines} lines, so there is no line {line}")
        text = reader_mod._tidy_line(_line_at(folder, path, line))
        group = grouping_mod.load(folder, read.paths())
        facts = _facts_at(opened, line)
        git = self._git(folder)
        before = after = None
        sha_shown = when = None
        first_version = False
        selected = False
        if sha and git.available() and git.commit(sha) is None:
            # The selected change is not this project's: say so, never fall back to the latest.
            raise NotThere(f"the project has no change called “{sha}”")
        if git.available():
            compared = git.before_after(path, line, sha=sha)
            if compared:
                before, after = _shown(compared["before"]), _shown(compared["after"])
                sha_shown, when = compared["sha"], compared["when"]
                first_version = bool(compared.get("first_version"))
                selected = bool(compared.get("selected"))
        return {"project": {"id": pid, "name": _folder_name(folder)},
                "line": {"path": path, "line": line, "text": text, "part": _part_of_file(path, group),
                         "facts": facts, "before": before, "after": after, "sha": sha_shown, "when": when,
                         "first_version": first_version, "selected": selected}}

    # ---- making a task ------------------------------------------------------------ #

    def make_task(self, pid: str, *, sha: Optional[str] = None, path: Optional[str] = None,
                  line: Optional[int] = None, part: Optional[str] = None,
                  title: Optional[str] = None, by: str) -> Dict[str, Any]:
        """A task for a change (or a place in the project), on the map's board, waiting. The same change gives the
        same task until it is dropped."""
        if self._board is None:
            raise MapError("there's no board to make a task on right now")
        folder = self._folder_for(pid)
        name = _folder_name(folder)
        chosen = title.strip() if isinstance(title, str) else ""
        if sha:
            default_title = f"From the project map: change {sha[:12]}"
            where = f"change {sha}"
        elif path:
            default_title = f"From the project map: {path}" + (f" line {line}" if line else "")
            where = f"{path}" + (f" line {line}" if line else "")
        else:
            raise MapError("a task from the map needs a change or a place in the project")
        task_title: str = chosen or default_title
        if part:
            where = f"{where}, in the part “{part}”"
        body = (f"Made from the project map of {name}.\nProject: {pid}\n\nIt came from: {where}.\n"
                f"The map read this from the project's own folder; the facts carry the file and line they came from.\n")
        if sha:
            body += f"\nCommit: {sha}\n"
        key = hashlib.sha256(f"{pid}:{sha or ''}:{path or ''}:{line or ''}:{part or ''}".encode()).hexdigest()[:24]
        task_id = self._board.make(title=task_title, body=body, key=key, by=by)
        return {"task_id": task_id, "board": BOARD_NAME, "state": "waiting"}

    # ---- helpers ----------------------------------------------------------------- #

    def _history(self, git: Git) -> Dict[str, Any]:
        if not git.available():
            return {"available": False, "head": None,
                    "why": "this folder isn't a git repository, so there's no change history to show"}
        head = git.head()
        why = None if head else "this folder has no changes recorded yet"
        return {"available": True, "head": head, "why": why}

    def _touched(self, git: Git, read: MapRead, group: Any, pid: str) -> List[Dict[str, Any]]:
        commits = git.recent() or []
        index = source_index(self._board.tasks(), pid) if self._board else {}
        chats = self._chats_for(pid)
        resolver = git_resolver(git)
        newest: Dict[str, Dict[str, Any]] = {}
        for commit in commits:  # newest first, so the first sighting is the newest touch
            for changed in commit.files:
                path = changed.get("path", "")
                if not path or path in newest:
                    continue
                part = _part_of_file(path, group) if read.file(path) else None
                message = git.message(commit.sha) if chats else None
                newest[path] = {"path": path, "part": part, "when": commit.when, "sha": commit.sha,
                                "source": source_of(index, commit.sha, resolve=resolver,
                                                    message=message, chats=chats)}
        return list(newest.values())[:MAX_TOUCHED]


# ---- reading the project, assembled ------------------------------------------------ #


def _shown(text: Optional[str]) -> Optional[str]:
    """A line read from the project or its history, shown by the same rule as today's line: secrets never."""
    return None if text is None else reader_mod._tidy_line(text)


def _safe_commit(commit: Any) -> Dict[str, Any]:
    """One change as it leaves the backend: the same text rule as every other line the map shows."""
    shown = commit.as_dict()
    shown["author"] = reader_mod._tidy_line(str(shown.get("author") or ""))
    shown["subject"] = reader_mod._tidy_line(str(shown.get("subject") or ""))
    shown["files"] = [{**changed, "path": reader_mod._tidy_line(str(changed.get("path") or ""))}
                      for changed in shown.get("files", [])]
    return shown


def _line_at(folder: str, path: str, line: int) -> str:
    """One line of a file, read as text within the reader's bounds. Never runs the file, never follows a
    link, and never leaves the project's own folder."""
    data = reader_mod.open_within(folder, path)
    if data is None:
        return ""
    lines = data.decode("utf-8", "replace").splitlines()
    return lines[line - 1] if 0 < line <= len(lines) else ""


def _part_index(group: Any) -> Dict[str, Optional[str]]:
    """path -> part name, built once per grouping. On a large project a part's file list is huge, so a
    membership test against the list for every link (hundreds of thousands of them) was quadratic."""
    index = getattr(group, "_path_index", None)
    if index is None:
        index = {}
        for part in group.parts:
            for one in part.files:
                index.setdefault(one, part.name)
        try:
            group._path_index = index
        except Exception:  # noqa: BLE001 -- a grouping that cannot hold the cache still answers the same
            pass
    return index


def _part_of_file(path: str, group: Any) -> Optional[str]:
    index = _part_index(group)
    try:
        return index[path]
    except KeyError:
        pass
    for part in group.parts:
        if any(path == p or path.startswith(p + "/") for p in part.paths):
            index[path] = part.name
            return part.name
    index[path] = None
    return None


def _resolve_links(read: MapRead, top: str = "") -> List[Dict[str, Any]]:
    """Every import the reader saw, resolved to a file in the project when it has one and named as an outside
    library when it does not. Each link carries the file and line it was read from."""
    modules = _module_index(read, top)
    paths = {one.path for one in read.files}
    links: List[Dict[str, Any]] = []
    for opened in read.files:
        for found in opened.imports:
            target = _resolve_one(opened, found, modules, paths, read)
            links.append({"from": {"file": opened.path, "line": found["line"]},
                          "to": target, "to_name": found["to"], "external": target is None,
                          "language": opened.language})
            if len(links) >= reader_mod.MAX_LINKS:
                read.links_truncated = True
                return links
    return links


def _module_index(read: MapRead, top: str = "") -> Dict[str, str]:
    """Python module paths to files, read from the project's top, from src/, and from the folder the parts hang
    off, so an absolute import finds the file it names. The first reading of a module wins."""
    roots = [""]
    for root in ("src", top):
        if root and root not in roots:
            roots.append(root)
    index: Dict[str, str] = {}
    for opened in read.files:
        if opened.language != "Python":
            continue
        for root in roots:
            path = opened.path
            if root and not path.startswith(root + "/"):
                continue
            tail = path[len(root) + 1:] if root else path
            if tail.endswith("/__init__.py"):
                module = tail[: -len("/__init__.py")].replace("/", ".")
            elif tail.endswith(".py"):
                module = tail[: -len(".py")].replace("/", ".")
            else:
                continue
            if module and module not in index:
                index[module] = path
    return index


def _resolve_one(opened: ReadFile, found: Dict[str, Any], modules: Dict[str, str], paths: set,
                 read: MapRead) -> Optional[str]:
    to = found["to"]
    language = opened.language
    if language == "Python":
        if found["relative"]:
            return _resolve_python_relative(opened.path, to, paths)
        return modules.get(to)
    if language in ("JavaScript", "TypeScript"):
        if found["relative"]:
            return _resolve_js_relative(opened.path, to, paths)
        return None  # a bare specifier is an outside library
    if language == "Rust":
        return _resolve_rust(opened.path, to, paths)
    return None


def _resolve_python_relative(from_path: str, to: str, paths: set) -> Optional[str]:
    directory = str(PurePosixPath(from_path).parent)
    dots = 0
    while dots < len(to) and to[dots] == ".":
        dots += 1
    rest = to[dots:].strip(".")
    up = max(dots - 1, 0)
    base = directory
    for _ in range(up):
        parent = str(PurePosixPath(base).parent)
        if parent == base:
            break
        base = parent
    candidates = []
    if rest:
        rel = rest.replace(".", "/")
        candidates = [f"{base}/{rel}.py", f"{base}/{rel}/__init__.py"] if base != "." else [f"{rel}.py", f"{rel}/__init__.py"]
    else:
        candidates = [f"{base}/__init__.py"]
    for candidate in candidates:
        clean = candidate.lstrip("./")
        if clean in paths:
            return clean
    return None


def _resolve_js_relative(from_path: str, to: str, paths: set) -> Optional[str]:
    directory = str(PurePosixPath(from_path).parent)
    target = to
    if target.startswith("./"):
        target = target[2:]
    elif target.startswith("/"):
        target = target.lstrip("/")
    base = directory
    while target.startswith("../"):
        parent = str(PurePosixPath(base).parent)
        if parent == base:
            break
        base = parent
        target = target[3:]
    joined = f"{base}/{target}" if base not in (".", "") else target
    joined = joined.lstrip("./")
    extensions = ["", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".json", ".css"]
    for ext in extensions:
        if joined + ext in paths:
            return joined + ext
    for ext in (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"):
        if f"{joined}/index{ext}" in paths:
            return f"{joined}/index{ext}"
    return None


def _resolve_rust(from_path: str, to: str, paths: set) -> Optional[str]:
    root = to.split("::")[0]
    if root in ("crate", "super", "self"):
        directory = str(PurePosixPath(from_path).parent)
        rest = to[len(root):].lstrip(":")
        name = rest.split("::")[0].strip("{}")
        if not name:
            return None
        for candidate in (f"{directory}/{name}.rs", f"{directory}/{name}/mod.rs"):
            if candidate.lstrip("./") in paths:
                return candidate.lstrip("./")
        return None
    return None  # an outside crate


def _part_summary(group: Any, links: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each part with how many files it holds and how many parts lean on it and it leans on."""
    edges: Dict[str, Dict[str, int]] = {}
    for link in links:
        if link["to"] is None:
            continue
        from_part = _part_of_name(link["from"]["file"], group)
        to_part = _part_of_name(link["to"], group)
        if not from_part or not to_part or from_part == to_part:
            continue
        edges.setdefault(from_part, {}).setdefault(to_part, 0)
        edges[from_part][to_part] += 1
    out = []
    for part in group.parts:
        leaning_on_me = {src for src, targets in edges.items() if part.name in targets}
        i_lean_on = edges.get(part.name, {})
        out.append({"name": part.name, "files": len(part.files),
                    "inbound": sum(edges.get(src, {}).get(part.name, 0) for src in edges),
                    "outbound": sum(i_lean_on.values()),
                    "mutual": bool(leaning_on_me and i_lean_on)})
    return out


def _part_of_name(path: str, group: Any) -> Optional[str]:
    return _part_of_file(path, group)


def _part_edges(name: str, links: List[Dict[str, Any]], group: Any) -> Tuple[List, List, List]:
    inbound: Dict[str, int] = {}
    outbound: Dict[str, int] = {}
    for link in links:
        if link["to"] is None:
            continue
        from_part = _part_of_name(link["from"]["file"], group)
        to_part = _part_of_name(link["to"], group)
        if not from_part or not to_part or from_part == to_part:
            continue
        if to_part == name:
            inbound[from_part] = inbound.get(from_part, 0) + 1
        if from_part == name:
            outbound[to_part] = outbound.get(to_part, 0) + 1
    mutual = sorted(set(inbound) & set(outbound))
    return ([{"name": k, "count": v} for k, v in sorted(inbound.items())],
            [{"name": k, "count": v} for k, v in sorted(outbound.items())],
            [{"name": k, "count": min(inbound.get(k, 0), outbound.get(k, 0))} for k in mutual])


def _database(read: MapRead) -> Dict[str, Any]:
    """The database the code declares: every table and view, its columns and its keys, with the file and line
    each came from. Test fixtures are kept out, the same rule the drawings use. Conceptual, logical and physical
    are the same reading seen three ways."""
    from .atlas_tech import table_facts
    tables = table_facts(read)
    return {"tables": tables, "count": len(tables)}


def _apis(read: MapRead) -> List[Dict[str, Any]]:
    apis: List[Dict[str, Any]] = []
    for opened in read.files:
        for route in opened.routes:
            apis.append({"method": route["method"], "path": route["path"], "file": opened.path,
                         "line": route["line"]})
    return apis


def _build(read: MapRead) -> List[Dict[str, Any]]:
    steps: List[Dict[str, Any]] = []
    for opened in read.files:
        for step in opened.steps:
            steps.append({"name": step["name"], "command": step["command"], "file": opened.path,
                          "line": step.get("line")})
    return steps


def _libraries(read: MapRead) -> List[Dict[str, Any]]:
    libraries: List[Dict[str, Any]] = []
    for opened in read.files:
        for library in opened.libraries:
            libraries.append({"name": library["name"], "version": library.get("version"),
                              "section": library.get("section"), "file": opened.path,
                              "line": library.get("line")})
    return libraries


def _docs(read: MapRead) -> List[Dict[str, Any]]:
    return [{"path": opened.path, "title": opened.title} for opened in read.files if opened.kind == "doc"]


def _facts_at(opened: ReadFile, line: int) -> List[Dict[str, Any]]:
    """The facts the reader saw on this one line: an import, a route or a table, each with the file and line."""
    facts: List[Dict[str, Any]] = []
    for found in opened.imports:
        if found["line"] == line:
            facts.append({"kind": "import", "detail": found["to"], "file": opened.path, "line": line})
    for found in opened.routes:
        if found["line"] == line:
            facts.append({"kind": "route", "detail": f"{found['method']} {found['path']}",
                          "file": opened.path, "line": line})
    for found in opened.tables:
        if found["line"] == line:
            facts.append({"kind": "table", "detail": found["name"], "file": opened.path, "line": line})
    return facts