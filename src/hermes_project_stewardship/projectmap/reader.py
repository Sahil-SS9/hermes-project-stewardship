"""A project's folder on this computer, read as text within bounds. Nothing in it is run.

What the reader collects, each fact with the file and line it came from:

- the files, their language and their size;
- the links between them -- which file imports which, on which line -- resolved to a file when the project has one,
  and named as an outside library when it does not;
- the database the code declares: tables, columns and keys, read from SQL and from the code that creates them;
- the APIs the code declares: the routes, their method and their path;
- the build: the steps a manifest or a Makefile names;
- the libraries the manifests ask for;
- the docs, and the title of each.

The rules, on top of those every reading of Project Stewardship follows (security/allowlist.py, threat model §4):

- the folder is read as text; no file in it is executed, sourced or imported by this process;
- bounds on depth, on the number of files, and on the bytes of each file and of all of them;
- a folder that looks like a secret -- a key, a password file, an environment file -- is never opened, and only
  says that it was left alone;
- anything that is not text is counted and left alone;
- a folder that cannot be read says so plainly, and the map shows that instead of guessing.
"""
from __future__ import annotations

import collections
import json
import os
import re
import stat
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..security.allowlist import run_allowlisted
from ..security.untrusted import clean_text

# ---- bounds ------------------------------------------------------------------ #

MAX_DEPTH = 16
# The core selection: the whole groups (application source first) that fit this bound are read first.
MAX_FILES = 6000
MAX_FILE_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 160 * 1024 * 1024
MAX_LINKS = 300000
MAX_FACTS_PER_KIND = 5000
# Round 8 follow-up: the readable files the core selection left out (tests, apps, docs, catalogues) are
# read after it in bounded batches: facts kept, text let go with the batch. The batch size and the total
# analysis bounds keep a very large project from being read without end, and anything past them is
# counted as remaining and said so.
BATCH_FILES = 1000
BATCH_BYTES = 16 * 1024 * 1024
MAX_ANALYSED_FILES = 40000
MAX_ANALYSED_BYTES = 384 * 1024 * 1024

# Folders whose files are still real project files, but are not the application's own core: the core
# selection takes them only after the application source, and only whole groups that fit inside
# MAX_FILES. What the core leaves out is read after it in bounded batches, never half a group first.
LATER_GROUPS = frozenset({
    "tests", "test", "tests-js", "tests_js", "__tests__", "e2e", "evals", "examples", "example", "demo",
    "demos", "fixtures", "docs", "doc", "website", "contributors", "plugin-catalog", "optional-skills",
    "skills", "locales", "assets", "apps",
})

# Folders that are never part of a project's own code: generated, installed or the computer's own.
SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", ".conda", "__pycache__", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", ".tox", ".nox", "dist", "build", ".next", ".nuxt", ".output", "target",
    "htmlcov", "site-packages", ".cache", ".idea", ".vscode", ".gradle", "Pods", "DerivedData", ".terraform",
    "vendor", ".bundle", "checkouts", "tmp", ".tmp", ".parcel-cache", ".svelte-kit", ".turbo", ".gradle",
})

# Files that look like a secret are never opened. Only the fact that they were left alone is kept.
SECRET_NAMES = frozenset({
    ".env", ".npmrc", ".pypirc", ".netrc", ".git-credentials", ".htpasswd", "credentials", "secrets",
    "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", ".env.local", ".env.production",
})
SECRET_PREFIXES = (".env", "credentials", "secrets", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", ".git-credentials")
SECRET_EXTS = frozenset({".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx", ".pub", ".gpg", ".age"})

# A line that looks like a secret is shown redacted, never as it is.
# A quoted key counts when its name ends in one of the words, however it is written: "token", "ClientSecret". So does a
# bare name, authToken, when it is given a quoted value without a space.
_SECRET_WORD = r"(?:(?:api|access|private|secret)[_-]?key|secret|passwd|password|token|credential|authorization|bearer)"
_SECRET_LINE = re.compile(
    rf"(?i)(?:(?<![A-Za-z0-9]){_SECRET_WORD}[_-]?\d*|[\"'][\w.-]*{_SECRET_WORD}\\?[\"'])\s*[:=]\s*\S+"
    rf"|{_SECRET_WORD}\d*\s*[:=]\s*[\"'][^\"'\s]{{6,}}[\"']")
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")

# ---- languages ----------------------------------------------------------------- #

# extension -> (language, kind). kind: source, doc, manifest, data, other.
LANGUAGES: Dict[str, Tuple[str, str]] = {
    ".py": ("Python", "source"), ".pyi": ("Python", "source"),
    ".js": ("JavaScript", "source"), ".jsx": ("JavaScript", "source"),
    ".mjs": ("JavaScript", "source"), ".cjs": ("JavaScript", "source"),
    ".ts": ("TypeScript", "source"), ".tsx": ("TypeScript", "source"), ".mts": ("TypeScript", "source"),
    ".rs": ("Rust", "source"), ".go": ("Go", "source"), ".java": ("Java", "source"),
    ".rb": ("Ruby", "source"), ".php": ("PHP", "source"), ".cs": ("C#", "source"),
    ".c": ("C", "source"), ".h": ("C", "source"), ".cpp": ("C++", "source"), ".hpp": ("C++", "source"),
    ".swift": ("Swift", "source"), ".kt": ("Kotlin", "source"), ".scala": ("Scala", "source"),
    ".sql": ("SQL", "source"),
    ".md": ("Markdown", "doc"), ".mdx": ("Markdown", "doc"), ".rst": ("Markdown", "doc"), ".txt": ("Markdown", "doc"),
    ".json": ("JSON", "manifest"), ".toml": ("TOML", "manifest"), ".yaml": ("YAML", "manifest"), ".yml": ("YAML", "manifest"),
    ".ini": ("INI", "manifest"), ".cfg": ("INI", "manifest"),
    ".service": ("INI", "manifest"), ".timer": ("INI", "manifest"),
    ".sh": ("Shell", "source"), ".bash": ("Shell", "source"), ".zsh": ("Shell", "source"), ".ps1": ("Shell", "source"),
    ".html": ("HTML", "source"), ".css": ("CSS", "source"), ".scss": ("CSS", "source"),
    ".csv": ("CSV", "data"), ".lock": ("Lock", "data"), ".log": ("Log", "data"),
}

# Names with no extension that are still read.
NAMED_FILES: Dict[str, Tuple[str, str]] = {
    "Makefile": ("Make", "manifest"), "makefile": ("Make", "manifest"), "Dockerfile": ("Docker", "manifest"),
    "Gemfile": ("Ruby", "manifest"), "Rakefile": ("Ruby", "manifest"), "Cargo.toml": ("TOML", "manifest"),
    "requirements.txt": ("Text", "manifest"),
}

# Extensions that are never text. They are counted and left alone.
BINARY_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp", ".tiff", ".pdf", ".zip", ".gz", ".bz2",
    ".xz", ".tar", ".7z", ".rar", ".woff", ".woff2", ".ttf", ".eot", ".otf", ".mp3", ".mp4", ".wav", ".mov",
    ".avi", ".webm", ".pyc", ".pyd", ".so", ".dll", ".dylib", ".exe", ".o", ".a", ".lib", ".class", ".jar",
    ".war", ".ear", ".db", ".sqlite", ".sqlite3", ".bin", ".dat", ".wasm", ".rlib", ".rmeta", ".d", ".pdb",
    ".snap", ".psd", ".ai", ".sketch", ".fig",
})

# The languages whose links, routes, tables and steps the reader reads in detail.
DETAIL_LANGUAGES = frozenset({"Python", "JavaScript", "TypeScript", "Rust", "SQL", "JSON", "TOML", "YAML", "Make", "Text"})

# ---- import patterns ------------------------------------------------------------ #

_PY_FROM = re.compile(r"^\s*from\s+([.\w]+)\s+import\s+(.+?)\s*(?:#.*)?$")
_PY_IMPORT = re.compile(r"^\s*import\s+([\w.]+)")
# What stands between the word and ``from`` ends at the next import or export, so a long line of them is read once.
_JS_IMPORT_FROM = re.compile(
    r"""(?:import|export)\b(?:(?!(?:import|export)\b)[^'"])*?from\s*['"]([^'"]+)['"]""")
_JS_IMPORT_BARE = re.compile(r"""^\s*import\s*['"]([^'"]+)['"]""")
_JS_REQUIRE = re.compile(r"""\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)""")
_RUST_USE = re.compile(r"^\s*(?:pub\s+)?use\s+(crate|super|self)::?([\w:{}]*)")
_RUST_MOD = re.compile(r"^\s*(?:pub\s+)?mod\s+(\w+)\s*;")

# A route decorator: @app.get("/x"), @router.post("/y", ...), @app.route("/z", methods=[...]).
_PY_ROUTE = re.compile(
    r"""@\s*\w+\s*\.\s*(get|post|put|patch|delete|head|options|route)\s*\(\s*(?:["']([^"']*)["']|([^\s,)]+))""",
    re.IGNORECASE)
_PY_METHODS = re.compile(r"""methods\s*=\s*\[([^\]]*)\]""")
_JS_ROUTE = re.compile(r"""\.\s*(get|post|put|patch|delete|all)\s*\(\s*['"]([^'"]+)['"]""")

# The keys of a CREATE TABLE, in SQL and in the strings of code.
_PK = re.compile(r"""(PRIMARY\s+KEY|UNIQUE)\s*\(([^)]*)\)""", re.IGNORECASE)
_FK = re.compile(r"""FOREIGN\s+KEY\s*\(\s*(\w+)\s*\)\s*REFERENCES\s+(\w+)\s*\(\s*(\w+)\s*\)""", re.IGNORECASE)

# Libraries.
_DEP_LINE = re.compile(r"""^\s*["']?([A-Za-z0-9@._/-]+)["']?\s*[=<>~!]{1,2}\s*([A-Za-z0-9._-]+)?""")


@dataclass
class ReadFile:
    """One file the reader opened, and what it could see in it."""

    path: str  # repo-relative, posix
    language: str
    kind: str
    lines: int
    bytes: int
    read: bool
    skipped: Optional[str] = None  # why it was not opened, when it was not
    imports: List[Dict[str, Any]] = field(default_factory=list)  # {to, line, relative, bare}
    routes: List[Dict[str, Any]] = field(default_factory=list)  # {method, path, line}
    tables: List[Dict[str, Any]] = field(default_factory=list)  # {name, line, columns, keys, kind}
    views: List[Dict[str, Any]] = field(default_factory=list)  # {name, line, columns, reads, sql}
    steps: List[Dict[str, Any]] = field(default_factory=list)  # {name, command, line}
    libraries: List[Dict[str, Any]] = field(default_factory=list)  # {name, version, line}
    title: Optional[str] = None


@dataclass
class MapRead:
    """Everything the reader could see of one folder, within bounds."""

    root: str
    ok: bool
    trouble: Optional[str] = None  # why the folder could not be read, when it could not
    files: List[ReadFile] = field(default_factory=list)
    inventory: List[Dict[str, Any]] = field(default_factory=list)  # every readable file found, read or not
    truncated: Optional[str] = None  # a bound was reached: "files", "depth", "bytes"
    skipped: List[Dict[str, str]] = field(default_factory=list)  # {path, why} for files left alone on purpose
    totals: Dict[str, Any] = field(default_factory=dict)
    coverage: Dict[str, Any] = field(default_factory=dict)
    links_truncated: bool = False  # the link bound was reached: some imports are not in the list
    texts: Dict[str, str] = field(default_factory=dict, repr=False)  # one decode per core file per read, bounded

    def file(self, path: str) -> Optional[ReadFile]:
        for one in self.files:
            if one.path == path:
                return one
        return None

    def paths(self) -> List[str]:
        """Every readable file path the reader found, read or not; the shape of the parts uses all of them."""
        if self.inventory:
            return [one["path"] for one in self.inventory]
        return [one.path for one in self.files]

    def by_language(self, language: str) -> List[ReadFile]:
        return [one for one in self.files if one.language == language]


def _is_secret(name: str) -> bool:
    low = name.lower()
    if low in SECRET_NAMES or low in SECRET_EXTS or PurePosixPath(low).suffix in SECRET_EXTS:
        return True
    return low.startswith(SECRET_PREFIXES)


def _language_of(name: str) -> Optional[Tuple[str, str]]:
    if name in NAMED_FILES:
        return NAMED_FILES[name]
    suffix = PurePosixPath(name).suffix.lower()
    if suffix in BINARY_EXTS:
        return ("", "other")
    return LANGUAGES.get(suffix)


_PLATFORM = os.name
_FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_HAS_DIR_FD = (os.open in os.supports_dir_fd and hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW"))


def open_within(folder: Path | str, rel: str, *, limit: int = MAX_FILE_BYTES) -> Optional[bytes]:
    """Read one regular file inside ``folder`` as bytes, within ``limit``, without following a link.

    On a platform with directory handles (POSIX), every name is opened relative to the directory handle
    opened for the step before it (``dir_fd``), each step with ``O_NOFOLLOW``: the parents stay pinned to
    the folders they were when walked, so a link swapped in after a check cannot redirect the read. On
    Windows (no directory handles, no ``O_NOFOLLOW``) the same rule is kept as far as that platform allows:
    every step is checked with ``lstat`` and refused if it is a link or a reparse point, the final file is
    opened and its handle is compared with the file that was checked (same device, inode, size and time),
    and it is refused if it is not a regular file or is larger than ``limit``. The Windows path is weaker
    against a parent folder swapped between the check and the open; that remains an honest gap for a
    physical Windows trial. Any other platform that cannot pin directories gets None: refused, not trusted.
    """
    if not rel or rel.startswith(("/", "-")) or "\x00" in rel or "\\" in rel:
        return None
    parts = Path(rel).parts
    if ".." in parts or not parts:
        return None
    if _PLATFORM == "nt":
        return _open_windows(folder, parts, limit)
    if not _HAS_DIR_FD:
        return None
    return _open_pinned(folder, parts, limit)


def _open_pinned(folder: Path | str, parts: Tuple[str, ...], limit: int) -> Optional[bytes]:
    """POSIX: walk with dir_fd and O_NOFOLLOW so every parent stays pinned."""
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
        return None
    cloexec = getattr(os, "O_CLOEXEC", 0)
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | cloexec
    current = None
    handle = None
    try:
        current = os.open(str(folder), os.O_RDONLY | os.O_DIRECTORY | cloexec)
        for part in parts[:-1]:
            nxt = os.open(part, directory, dir_fd=current)
            os.close(current)
            current = nxt
        handle = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | cloexec, dir_fd=current)
    except OSError:
        return None
    finally:
        if current is not None:
            os.close(current)
    try:
        info = os.fstat(handle)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return None
        stream = os.fdopen(handle, "rb")
        handle = None
    except OSError:
        return None
    finally:
        if handle is not None:
            os.close(handle)
    with stream:
        data = stream.read(limit + 1)
    return data if len(data) <= limit else None


def _open_windows(folder: Path | str, parts: Tuple[str, ...], limit: int) -> Optional[bytes]:
    """Windows: check every step for a link or reparse point, open without blocking, then compare handles."""
    cloexec = getattr(os, "O_CLOEXEC", 0)
    binary = getattr(os, "O_BINARY", 0)
    try:
        current = Path(folder)
        if current.is_symlink() or not current.is_dir():
            return None
        checked: Optional[os.stat_result] = None
        for index, part in enumerate(parts):
            current = current / part
            info = os.lstat(current)
            if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0)
                                              & _FILE_ATTRIBUTE_REPARSE_POINT):
                return None
            last = index == len(parts) - 1
            if last:
                if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                    return None
                checked = info
            elif not stat.S_ISDIR(info.st_mode):
                return None
        if checked is None:
            return None
        handle = os.open(str(current), os.O_RDONLY | binary | cloexec)
    except OSError:
        return None
    try:
        info = os.fstat(handle)
        if getattr(info, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
            return None
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return None
        # The file opened must be the very file that was checked: same volume, same file on it, same size.
        if (info.st_dev != checked.st_dev or info.st_size != checked.st_size
                or (info.st_ino and checked.st_ino and info.st_ino != checked.st_ino)):
            return None
        if getattr(info, "st_mtime_ns", None) != getattr(checked, "st_mtime_ns", None):
            return None
        stream = os.fdopen(handle, "rb")
        handle = -1
    except OSError:
        return None
    finally:
        if handle >= 0:
            os.close(handle)
    with stream:
        data = stream.read(limit + 1)
    return data if len(data) <= limit else None


def text_in(read: MapRead, path: str) -> Optional[str]:
    """One file's text, from the read's own bounded cache when it has it; otherwise a fresh bounded read."""
    if path in read.texts:
        return read.texts[path]
    data = open_within(read.root, path)
    if data is None:
        return None
    text = data.decode("utf-8", "replace")
    read.texts[path] = text
    return text


@lru_cache(maxsize=8)
def _lines_of(folder: str, rel: str, _stamp: Tuple[int, ...]) -> Optional[Tuple[str, ...]]:
    data = open_within(folder, rel)
    return None if data is None else tuple(data.decode("utf-8", "replace").splitlines())


def lines_within(folder: Path | str, rel: str) -> Optional[Tuple[str, ...]]:
    """A project file's lines, or None when it may not be read. A drawing asks for many single lines of the same few
    files, so the last ones stay at hand until they change. The stamp says only that: what may be read is decided by
    ``open_within``."""
    try:
        info = os.stat(os.path.join(folder, rel))
    except (OSError, ValueError):
        return None
    return _lines_of(str(folder), rel, (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))


def _tidy_line(line: str) -> str:
    """A line of a project's file, safe to show: control characters gone, secrets redacted."""
    clean = clean_text(line[:4000], 400).rstrip("\n")
    if _PRIVATE_KEY.search(clean) or _SECRET_LINE.search(clean):
        return "[redacted]"
    return clean


def _path_category(rel: str) -> Tuple[Optional[str], Optional[Tuple[str, str]]]:
    """Why a project path is left out before opening, or the language and kind it is read as."""
    parts = PurePosixPath(rel).parts
    if not parts:
        return "hidden", None
    for part in parts[:-1]:
        if _is_secret(part):
            return "secret", None
        if part in SKIP_DIRS:
            return "skipped_folder", None
        if part.startswith(".") and part != ".github":
            return "hidden", None
    name = parts[-1]
    if _is_secret(name):
        return "secret", None
    if name.startswith(".") and name not in (".gitignore", ".gitattributes"):
        return "hidden", None
    kind = _language_of(name)
    if kind is None:
        return "unsupported", None
    if kind[1] == "other":
        return "binary", None
    return None, kind


GIT_ONLY = frozenset({"git"})
# Every git reading of the map carries these, so a project's own git config cannot start a monitor, a signer or a
# diff tool.
GIT_SAFE = ("-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", "diff.external=")
MAX_LIST_BYTES = 16 * 1024 * 1024  # git's list of a project's files: some 300,000 names


def _git_tracked(place: Path) -> Optional[List[str]]:
    """The files git tracks in this folder, read-only; None when this folder is not its own git checkout."""

    def ask(*argv: str) -> Optional[str]:
        done = run_allowlisted(["git", "--no-optional-locks", *GIT_SAFE, *argv], cwd=place, allowlist=GIT_ONLY,
                               timeout_seconds=30, max_output_bytes=MAX_LIST_BYTES)
        return done.stdout if done.ok and not done.truncated else None

    try:
        top = ask("rev-parse", "--show-toplevel")
        if top is None or Path(top.strip()).resolve() != place.resolve():
            return None  # a folder inside another repository is not this project's own history
        listed = ask("ls-files", "-z")
    except Exception:  # noqa: BLE001 -- the gate refusing, or a git that cannot be run, means no tracked list
        return None
    return None if listed is None else [piece for piece in listed.split("\0") if piece]


def _walk(place: Path, out: MapRead) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Walk the folder breadth-first, recording what is left alone and every readable candidate file.

    No file is opened here: candidates are parsed later, after the whole folder has been sized, so the
    important application source is read first instead of whatever the file system happens to list first.
    """
    candidates: List[Dict[str, Any]] = []
    counts = {"skipped_folder": 0, "hidden": 0}
    queue: collections.deque = collections.deque([(place, 0, "")])
    while queue:
        current, depth, prefix = queue.popleft()
        try:
            entries = sorted(os.scandir(current), key=lambda entry: entry.name)
        except OSError:
            continue
        for entry in entries:
            name, rel = entry.name, f"{prefix}{entry.name}"
            if _is_secret(name):
                # A folder or file with a secret's name is never opened nor walked into, whatever it is named;
                # only the fact that it was left alone is kept.
                out.skipped.append({"path": rel, "why": "left alone: it looks like a secret"})
                continue
            if name in SKIP_DIRS:
                counts["skipped_folder"] += 1
                continue
            if name.startswith(".") and name not in (".github", ".gitignore", ".gitattributes"):
                counts["hidden"] += 1
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
                is_link = entry.is_symlink()
            except OSError:
                continue
            if is_link:
                out.skipped.append({"path": rel, "why": "a link, which the reader does not follow"})
                continue
            if is_dir:
                if depth + 1 > MAX_DEPTH:
                    out.truncated = out.truncated or "depth"
                    continue
                queue.append((Path(entry.path), depth + 1, f"{rel}/"))
                continue
            if not entry.is_file(follow_symlinks=False):
                continue
            kind = _language_of(name)
            if kind is None:
                out.skipped.append({"path": rel, "why": "not a text the reader knows"})
                continue
            language, file_kind = kind
            if file_kind == "other":
                out.skipped.append({"path": rel, "why": "not text"})
                continue
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                size = 0
            if size > MAX_FILE_BYTES:
                out.skipped.append({"path": rel, "why": "too large to read"})
                continue
            candidates.append({"path": rel, "language": language, "kind": file_kind, "bytes": size})
    return candidates, counts


def _size_tracked(place: Path, tracked: List[str]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Classify every tracked path for the coverage account, keeping the readable ones as the inventory."""
    excluded = {"skipped_folder": 0, "hidden": 0, "secret": 0, "unsupported": 0, "binary": 0,
                "too_large": 0, "link": 0, "missing": 0}
    inventory: List[Dict[str, Any]] = []
    for rel in tracked:
        category, kind = _path_category(rel)
        if category:
            excluded[category] = excluded.get(category, 0) + 1
            continue
        if len(PurePosixPath(rel).parts) > MAX_DEPTH + 1:
            excluded["missing"] = excluded.get("missing", 0) + 1
            continue
        try:
            info = os.lstat(place / rel)
        except OSError:
            excluded["missing"] += 1
            continue
        if stat.S_ISLNK(info.st_mode):
            excluded["link"] += 1
            continue
        if not stat.S_ISREG(info.st_mode):
            excluded["missing"] += 1
            continue
        if info.st_size > MAX_FILE_BYTES:
            excluded["too_large"] += 1
            continue
        language, file_kind = kind or ("", "other")
        inventory.append({"path": rel, "language": language, "kind": file_kind, "bytes": info.st_size})
    return inventory, excluded


def _tier_of(path: str) -> int:
    """0: top-level files and workflows; 1: the application's own folders; 2: tests, apps, docs and the rest."""
    parts = PurePosixPath(path).parts
    if len(parts) == 1:
        return 0
    if parts[0] == ".github":
        return 0
    return 2 if parts[0] in LATER_GROUPS else 1


def _choose(inventory: List[Dict[str, Any]], out: MapRead) -> List[Dict[str, Any]]:
    """Take whole groups in order while they fit the file and byte bounds. Never half a group."""
    groups: Dict[int, List[Dict[str, Any]]] = {}
    for item in inventory:
        groups.setdefault(_tier_of(item["path"]), []).append(item)
    chosen: List[Dict[str, Any]] = []
    used = 0
    for tier in sorted(groups):
        group = sorted(groups[tier], key=lambda one: one["path"])
        size = sum(one["bytes"] for one in group)
        if len(chosen) + len(group) > MAX_FILES or used + size > MAX_TOTAL_BYTES:
            out.truncated = out.truncated or ("files" if len(chosen) + len(group) > MAX_FILES else "bytes")
            break
        chosen.extend(group)
        used += size
    return chosen


def read(folder: str | os.PathLike) -> MapRead:
    """Read ``folder`` as text within bounds. Never runs anything in it."""
    place = Path(folder)
    if not place.is_absolute() or not place.is_dir():
        return MapRead(str(folder), False, trouble="that folder isn't on this computer")
    out = MapRead(str(place.resolve()), True)
    walked, counts = _walk(place, out)
    tracked = _git_tracked(place)
    if tracked is not None:
        inventory, excluded = _size_tracked(place, tracked)
        total_files = len(tracked)
        source = "git"
    else:
        inventory = walked
        reasons = {"left alone: it looks like a secret": "secret", "too large to read": "too_large",
                   "not a text the reader knows": "unsupported", "not text": "binary",
                   "a link, which the reader does not follow": "link", "could not be opened": "missing"}
        excluded = {key: 0 for key in ("skipped_folder", "hidden", "secret", "unsupported", "binary",
                                       "too_large", "link", "missing")}
        excluded["skipped_folder"] = counts.get("skipped_folder", 0)
        excluded["hidden"] = counts.get("hidden", 0)
        for item in out.skipped:
            key = reasons.get(item["why"])
            if key:
                excluded[key] += 1
        total_files = len(inventory) + sum(excluded.values())
        source = "folder"
    inventory.sort(key=lambda one: one["path"])
    walked_stop = out.truncated  # a depth cut, when the walk made one (folder projects)
    chosen = _choose(inventory, out)
    out.truncated = None  # the core choice says where reading starts, not where it stops
    core_paths = {one["path"] for one in chosen}
    rest = sorted((one for one in inventory if one["path"] not in core_paths),
                  key=lambda one: (_tier_of(one["path"]), one["path"]))
    total = 0
    parsed: List[ReadFile] = []
    stop: Optional[str] = None
    # Core pass first: the application source, with the text kept for proof lines and the reading screens.
    # The analysed byte bound covers the core too: an item is refused before it is read, and again if the
    # bytes actually read are more than the scan counted (a file that grew since).
    for item in sorted(chosen, key=lambda one: one["path"]):
        if total + item["bytes"] > MAX_ANALYSED_BYTES:
            stop = "bytes"
            break
        data = open_within(place, item["path"], limit=MAX_FILE_BYTES)
        if data is None:
            out.skipped.append({"path": item["path"], "why": "could not be opened"})
            continue
        if total + len(data) > MAX_ANALYSED_BYTES:
            stop = "bytes"
            break
        text = data.decode("utf-8", "replace")
        total += len(data)
        parsed.append(_collect(item["path"], item["language"], item["kind"], text, len(data)))
        out.texts[item["path"]] = text
    core_read = len(parsed)
    # Then everything the core left out, in bounded batches: facts kept, the text let go with the batch.
    batches = 0
    at = 0
    while at < len(rest) and stop is None:
        if len(parsed) >= MAX_ANALYSED_FILES:
            stop = "files"
            break
        if total >= MAX_ANALYSED_BYTES:
            stop = "bytes"
            break
        batch: List[Dict[str, Any]] = []
        size = 0
        while at < len(rest) and len(batch) < BATCH_FILES:
            item = rest[at]
            if size + item["bytes"] > BATCH_BYTES:
                break
            if len(parsed) + len(batch) >= MAX_ANALYSED_FILES:
                break
            if total + size + item["bytes"] > MAX_ANALYSED_BYTES:
                break
            batch.append(item)
            size += item["bytes"]
            at += 1
        if not batch:
            stop = "files" if len(parsed) >= MAX_ANALYSED_FILES else "bytes"
            break
        batches += 1
        for item in batch:
            data = open_within(place, item["path"], limit=MAX_FILE_BYTES)
            if data is None:
                out.skipped.append({"path": item["path"], "why": "could not be opened"})
                continue
            if total + len(data) > MAX_ANALYSED_BYTES:
                stop = "bytes"
                break
            text = data.decode("utf-8", "replace")
            total += len(data)
            parsed.append(_collect(item["path"], item["language"], item["kind"], text, len(data)))
        del batch  # the batch's text goes out of scope with it; nothing is kept past the core
    unread = max(0, len(inventory) - len(parsed))
    out.files = parsed
    out.inventory = inventory
    out.truncated = walked_stop or (stop if unread else None)
    out.coverage = {
        "source": source, "tracked": total_files, "readable": len(inventory), "read": len(parsed),
        "core": core_read, "limit": MAX_FILES, "unread": unread, "remaining": unread,
        "excluded": excluded, "truncated": out.truncated, "remaining_reason": stop if unread else None,
        "batch": {"files": BATCH_FILES, "bytes": BATCH_BYTES, "count": batches},
        "analysed_limit": {"files": MAX_ANALYSED_FILES, "bytes": MAX_ANALYSED_BYTES},
        "bytes": total,
    }
    out.totals = {
        "files": len(out.files), "left_alone": len(out.skipped),
        "by_language": _tally(one.language for one in out.files),
    }
    return out


def _tally(values: Iterable[str]) -> Dict[str, int]:
    tally: Dict[str, int] = {}
    for value in values:
        tally[value] = tally.get(value, 0) + 1
    return tally


def _collect(path: str, language: str, kind: str, text: str, size: int) -> ReadFile:
    lines = text.splitlines()
    opened = ReadFile(path=path, language=language, kind=kind, lines=len(lines), bytes=size, read=True)
    if language == "Python":
        _python(opened, lines)
        _schema_at(opened, text)
    elif language in ("JavaScript", "TypeScript"):
        _js_ts(opened, lines)
        _schema_at(opened, text)
    elif language == "Rust":
        _rust(opened, lines)
        _schema_at(opened, text)
    elif language == "SQL":
        _schema_at(opened, text)
    elif language == "JSON":
        _json_manifest(opened, text)
    elif language == "TOML":
        _toml_manifest(opened, lines)
    elif language == "Make":
        _make(opened, lines)
    elif language == "Text" and PurePosixPath(path).name.lower().startswith("requirements"):
        _requirements(opened, lines)
    if kind == "doc" and language == "Markdown":
        opened.title = _markdown_title(lines) or PurePosixPath(path).name
    return opened


# ---- per-language reading ------------------------------------------------------- #


def _python(opened: ReadFile, lines: List[str]) -> None:
    for number, line in enumerate(lines, start=1):
        found = _PY_FROM.match(line)
        if found:
            module, rest = found[1], found[2].strip().strip("()")
            if module.endswith("."):
                # ``from . import b`` and ``from .. import b as c`` name submodules, not the package itself.
                named = 0
                for one in rest.split(","):
                    name = one.strip().split(" as ")[0].strip()
                    if not name or name == "*" or not re.match(r"^\w+$", name):
                        continue
                    opened.imports.append({"to": module + name, "line": number, "relative": True, "bare": False})
                    named += 1
                if named:
                    continue
            opened.imports.append({"to": module, "line": number, "relative": module.startswith("."), "bare": False})
            continue
        found = _PY_IMPORT.match(line)
        if found:
            for module in found[1].split(","):
                module = module.strip().split(" as ")[0].strip()
                if module:
                    opened.imports.append({"to": module, "line": number, "relative": False, "bare": False})
            continue
        found = _PY_ROUTE.search(line)
        if found:
            verb, quoted, bare = found[1].lower(), found[2], found[3]
            if verb == "route":
                methods = _PY_METHODS.search(line)
                shown = [m.strip().strip('"\'').upper() for m in methods[1].split(",")] if methods else ["GET"]
            else:
                shown = [verb.upper()]
            opened.routes.append({"method": shown[0] if shown else "GET", "path": quoted or bare or "", "line": number})


def _js_ts(opened: ReadFile, lines: List[str]) -> None:
    for number, line in enumerate(lines, start=1):
        for word, pattern in (("from", _JS_IMPORT_FROM), ("import", _JS_IMPORT_BARE), ("require", _JS_REQUIRE)):
            found = pattern.search(line) if word in line else None
            if found:
                specifier = found[1]
                opened.imports.append({"to": specifier, "line": number, "relative": specifier.startswith((".", "/")),
                                        "bare": not specifier.startswith(".")})
                break
        found = _JS_ROUTE.search(line)
        if found:
            opened.routes.append({"method": found[1].upper(), "path": found[2], "line": number})


def _rust(opened: ReadFile, lines: List[str]) -> None:
    for number, line in enumerate(lines, start=1):
        found = _RUST_USE.match(line)
        if found:
            root, rest = found[1], found[2]
            opened.imports.append({"to": f"{root}::{rest}" if rest else root, "line": number,
                                    "relative": root in ("crate", "super", "self"), "bare": root not in ("crate", "super", "self")})
            continue
        found = _RUST_MOD.match(line)
        if found:
            opened.imports.append({"to": found[1], "line": number, "relative": True, "bare": False})


def _split_defs(body: str) -> List[str]:
    """One CREATE TABLE body cut at the commas that are not inside brackets or quotes."""
    out: List[str] = []
    current: List[str] = []
    depth = 0
    quote = ""
    for ch in body:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"`":
            quote = ch
            current.append(ch)
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            out.append("".join(current))
            current = []
            continue
        current.append(ch)
    if "".join(current).strip():
        out.append("".join(current))
    return out


_TYPE_WORD = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\s*(\([^)]*\))?")
_INLINE_REF = re.compile(r"REFERENCES\s+[\"'`\[]?(\w+)[\"'`\]]?\s*\(\s*[\"'`\[]?(\w+)", re.IGNORECASE)
_ON_DELETE = re.compile(r"ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|SET\s+DEFAULT|NO\s+ACTION)", re.IGNORECASE)
_DEFAULT_VALUE = re.compile(r"DEFAULT\s+('(?:[^']|'')*'|\"[^\"]*\"|[^\s,)]+)", re.IGNORECASE)
_CHECK_IN = re.compile(r"CHECK\s*\(\s*[\"'`]?(\w+)[\"'`]?\s+IN\s*\(([^)]*)\)", re.IGNORECASE)
_CONSTRAINT = re.compile(r"^(PRIMARY\s+KEY|FOREIGN\s+KEY|UNIQUE|CHECK|CONSTRAINT)\b", re.IGNORECASE)
_COLUMN_NAME = re.compile(r"^[\"'`\[]?(\w+)[\"'`\]]?\s+(.*)$", re.DOTALL)


_CREATE_HEAD = re.compile(
    r"CREATE\s+(?:TEMPORARY\s+|TEMP\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"']?(\w+)[\"']?\s*\(",
    re.IGNORECASE)
_CREATE_VIRTUAL = re.compile(
    r"CREATE\s+VIRTUAL\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"']?(\w+)[\"']?\s+USING\s+(\w+)\s*\(",
    re.IGNORECASE)
_CREATE_VIEW = re.compile(
    r"CREATE\s+VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"']?(\w+)[\"']?\s*(?:\(([^)]*)\))?\s+AS\b",
    re.IGNORECASE)


def _bracket_end(text: str, start: int) -> int:
    """The index of the bracket that closes the one just before ``start``, or the end of the text."""
    depth, quote, index = 1, "", start
    while index < len(text) and depth:
        ch = text[index]
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"`":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                break
        index += 1
    return index


def _bodies(head_pattern: "re.Pattern[str]", text: str) -> Iterable[Tuple["re.Match[str]", str, int]]:
    """Each statement ``head_pattern`` finds, with the body inside its own brackets and where that ends.

    The body runs to the bracket that matches the one the statement opens, so a column that carries its own
    brackets -- ``REFERENCES project_stewardship(project_id)``, ``CHECK (x IN (0, 1))`` -- stays whole. A bracket that
    never closes runs to the end of the text. A few of those are read; a file full of them is not worth its price."""
    room = 4 * len(text)
    for head in head_pattern.finditer(text):
        start = head.end()  # just inside the opening bracket
        index = _bracket_end(text, start)
        yield head, text[start:index], index
        room -= index - start
        if room < 0:
            return


def _create_tables(text: str) -> List[Tuple[str, str, int, int]]:
    """Every CREATE TABLE in ``text``: its name, its body, and where it starts and ends."""
    return [(head[1], body, head.start(), index) for head, body, index in _bodies(_CREATE_HEAD, text)]


def _virtual_tables(text: str) -> List[Tuple[str, str, List[str], int, int]]:
    """FTS and other virtual tables declared by a project: their name, module, columns and span."""
    out: List[Tuple[str, str, List[str], int, int]] = []
    for head, body, index in _bodies(_CREATE_VIRTUAL, text):
        columns: List[str] = []
        for raw in _split_defs(body):
            definition = raw.strip()
            if not definition or "=" in definition:
                continue  # an fts5 option such as content='messages_fts_src', not a column
            found = re.match(r"[\"'`\[]?(\w+)", definition)
            if found and found[1].lower() not in ("tokenize", "prefix"):
                columns.append(found[1])
        out.append((head[1], head[2], columns, head.start(), index))
    return out


def _select_columns(select: str) -> List[Dict[str, Any]]:
    """The names a SELECT list gives its columns: aliases where stated, the last name in the expression else."""
    found = re.search(r"\bFROM\b", select, re.IGNORECASE)
    head = select[:found.start()] if found else select
    columns: List[Dict[str, Any]] = []
    for raw in _split_defs(head):
        expression = raw.strip()
        if not expression or expression == "*":
            continue
        alias = re.search(r"\bAS\s+[\"'`\[]?(\w+)[\"'`\]]?\s*$", expression, re.IGNORECASE)
        name = alias[1] if alias else ""
        if not name:
            last = re.findall(r"[A-Za-z_]\w*", expression)
            name = last[-1] if last else ""
        if name and name.upper() not in ("DISTINCT", "END", "CASE") and name not in [c["name"] for c in columns]:
            columns.append({"name": name, "type": "", "must": False})
    return columns


def _statement(text: str, start: int, end: int) -> str:
    """The beginning of one SQL statement as it is shown, line by line under the map's own rule."""
    return "\n".join(_tidy_line(row) for row in text[start:min(end, start + 40_000)].splitlines())[:4000]


def _views_at(opened: ReadFile, text: str) -> None:
    """Every CREATE VIEW in ``text``: its name, columns, the tables it reads and its own SQL."""
    for head in _CREATE_VIEW.finditer(text):
        if len(opened.views) >= MAX_FACTS_PER_KIND:
            return
        line = text[:head.start()].count("\n") + 1
        end = text.find(";", head.end())
        if end < 0 or end - head.end() > 4000:
            end = min(len(text), head.end() + 2000)
        body = text[head.end():end].strip()
        columns: List[Dict[str, Any]] = []
        if head[2]:
            columns = [{"name": part.strip().strip('"\'`[]'), "type": "", "must": False}
                       for part in head[2].split(",") if part.strip()]
        if not columns:
            columns = _select_columns(body)
        reads = []
        for table in re.findall(r"\b(?:FROM|JOIN)\s+[\"'`\[]?(\w+)", body, re.IGNORECASE):
            if table not in reads and table.lower() not in ("select", "where"):
                reads.append(table)
        opened.views.append({"name": head[1], "line": line, "columns": columns, "reads": reads,
                             "sql": _statement(text, head.start(), end)})


def _schema_at(opened: ReadFile, text: str) -> None:
    """Read every table, virtual table and view the text declares, keeping the file and line for each."""
    _table_at(opened, text)
    for name, module, columns, offset, closed in _virtual_tables(text):
        if len(opened.tables) >= MAX_FACTS_PER_KIND:
            break
        line = text[:offset].count("\n") + 1
        if any(one["name"] == name for one in opened.tables):
            continue
        sql = _statement(text, offset, closed + 1)
        opened.tables.append({"name": name, "line": line, "kind": "virtual",
                              "columns": [{"name": col, "type": "", "must": False} for col in columns],
                              "keys": [], "sql": sql, "module": module})
    _views_at(opened, text)


def _table_at(opened: ReadFile, text: str) -> None:
    """Read every CREATE TABLE in ``text``, with columns and keys.

    A column keeps the words that matter to a reader: its type, whether it must be there, its default, the
    table and column it points at, and the values a CHECK allows. One definition is cut at its own commas
    first, so a ``DEFAULT 0 CHECK (x IN (0, 1))`` never leaks into the column's type."""
    for name, body, offset, closed in _create_tables(text):
        line = text[:offset].count("\n") + 1
        statement = _statement(text, offset, closed + 1)
        columns: List[Dict[str, Any]] = []
        keys: List[Dict[str, Any]] = []
        for raw in _split_defs(body):
            definition = raw.strip()
            if not definition:
                continue
            if _CONSTRAINT.match(definition):
                primary = _PK.search(definition, 0, 2000)
                if primary:
                    for part in primary[2].split(","):
                        keys.append({"kind": "primary" if primary[1].upper().startswith("PRIMARY") else "unique",
                                     "column": part.strip().strip('"'), "line": line})
                foreign = _FK.search(definition)
                if foreign:
                    keys.append({"kind": "foreign", "column": foreign[1],
                                 "references": f"{foreign[2]}.{foreign[3]}", "line": line})
                continue
            column = _COLUMN_NAME.match(definition)
            if not column:
                continue
            cname, rest = column[1], column[2]
            typed = _TYPE_WORD.match(rest.strip())
            row: Dict[str, Any] = {"name": cname, "type": (typed[1].lower() if typed else ""), "must": False}
            upper = rest.upper()
            if "NOT NULL" in upper:
                row["must"] = True
            if "PRIMARY KEY" in upper:
                row["key"] = "primary"
                keys.append({"kind": "primary", "column": cname, "line": line})
            elif "UNIQUE" in upper:
                keys.append({"kind": "unique", "column": cname, "line": line})
            default = _DEFAULT_VALUE.search(rest)
            if default:
                row["default"] = default[1].strip("'\"")
            ref = _INLINE_REF.search(rest)
            if ref:
                row["key"] = "foreign"
                row["to"] = f"{ref[1]}.{ref[2]}"
                row["on_delete"] = _on_delete(rest)
                keys.append({"kind": "foreign", "column": cname, "references": f"{ref[1]}.{ref[2]}",
                             "on_delete": row["on_delete"], "line": line})
            columns.append(row)
        for table_check in _CHECK_IN.finditer(body):
            allowed = [piece.strip().strip("'\"") for piece in table_check[2].split(",") if piece.strip()]
            for column in columns:
                if column["name"] == table_check[1]:
                    column["allowed"] = allowed
        if len(opened.tables) < MAX_FACTS_PER_KIND:
            opened.tables.append({"name": name, "line": line, "kind": "table", "columns": columns, "keys": keys,
                                  "sql": statement})


def _on_delete(rest: str) -> str:
    found = _ON_DELETE.search(rest)
    return " ".join(found[1].upper().split()) if found else "NO ACTION"


def _json_manifest(opened: ReadFile, text: str) -> None:
    name = PurePosixPath(opened.path).name
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):  # not JSON, or nested deeper than anything a person writes
        return
    if not isinstance(data, dict):
        return
    if name == "package.json":
        for key, value in (data.get("scripts") or {}).items():
            opened.steps.append({"name": str(key), "command": str(value), "line": None})
        for section in ("dependencies", "devDependencies"):
            for lib, version in (data.get(section) or {}).items():
                opened.libraries.append({"name": str(lib), "version": str(version), "section": section, "line": None})
    elif name in ("tsconfig.json", "jsconfig.json"):
        opened.steps.append({"name": "types", "command": "tsc --noEmit", "line": None})


def _toml_manifest(opened: ReadFile, lines: List[str]) -> None:
    name = PurePosixPath(opened.path).name
    section = ""
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("["):
            section = stripped.strip("[]")
            continue
        if name == "Cargo.toml" and section == "dependencies":
            found = _DEP_LINE.match(stripped)
            if found:
                opened.libraries.append({"name": found[1], "version": found[2], "section": section, "line": number})
        elif name == "pyproject.toml" and section.startswith("project") and "dependencies" in section:
            found = re.match(r'"([^"]+)"', stripped)
            if found:
                opened.libraries.append({"name": found[1], "version": None, "section": section, "line": number})
        elif name == "pyproject.toml" and section == "build-system":
            found = re.match(r'requires\s*=\s*\[([^\]]*)\]', stripped)
            if found:
                for req in re.findall(r'"([^"]+)"', found[1]):
                    opened.libraries.append({"name": req, "version": None, "section": "build", "line": number})


def _make(opened: ReadFile, lines: List[str]) -> None:
    for number, line in enumerate(lines, start=1):
        found = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
        if found and not line.startswith("\t") and found[1].upper() not in (".PHONY", "SUFFIXES"):
            opened.steps.append({"name": found[1], "command": found[1], "line": number})


def _requirements(opened: ReadFile, lines: List[str]) -> None:
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "-")):
            continue
        found = _DEP_LINE.match(stripped)
        if found:
            opened.libraries.append({"name": found[1], "version": found[2], "section": "requirements", "line": number})


def _markdown_title(lines: List[str]) -> Optional[str]:
    for line in lines:
        if line.startswith("#"):
            return clean_text(line.lstrip("#").strip(), 120) or None
    return None