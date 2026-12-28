"""A project's own check: one command a person allowed, run in the project's folder on this computer.

The rules, on top of those every command of Project Stewardship follows (security/allowlist.py, threat model §4):

- only a signed-in person can add or start one (daily/routes.py), and it says what to run word for word: no shell, a known tool;
- the folder has to be a copy of that very project;
- it gets the tools the person's own terminal finds, but none of the keys Hermes holds;
- ten minutes at most, and one at a time, whichever process of Hermes starts it;
- it never outlives Hermes (``turn``).

A command that could not run at all (the folder is gone, the tool is not there) is no failure of the project.
"""
from __future__ import annotations

import _thread
import json
import os
import re
import shlex
import signal
import sqlite3
import subprocess
import sys
import threading
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional
from urllib.parse import urlsplit

from ..security.allowlist import DEFAULT_ALLOWLIST, CommandNotPermitted, run_allowlisted
from ..security.untrusted import clean_text
from .errors import DailyCheckError
from .github import _CREATE_NO_WINDOW, REPO

MINUTES = 10
TESTS = {"Python": "python -m pytest", "JavaScript": "npm test", "TypeScript": "npm test", "Rust": "cargo test"}
_HOSTS = frozenset({"github.com", "www.github.com", "ssh.github.com"})
_SHORT = re.compile(r"(?:[\w.-]+@)?([\w.-]+):(.+)")  # git@github.com:owner/name.git
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_WINDOWS = os.name == "nt"
# What test tools expect to know about the person's computer, and what a process needs to start here. No keys: Hermes keeps
# those in its environment.
_PERSON = ("HOME", "USER", "LANG", "USERPROFILE", "APPDATA", "LOCALAPPDATA")
_SYSTEM = ("PATH", "LD_LIBRARY_PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT")


def _git_config(folder: Path) -> Optional[Path]:
    """Where git keeps the settings of the copy in ``folder``, a linked worktree included."""
    git = folder / ".git"
    if git.is_file():
        found = re.match(r"gitdir:\s*(.+)", git.read_text("utf-8", "replace"))
        if not found:
            return None
        git = (folder / found[1].strip()).resolve()
        common = git / "commondir"
        if common.is_file():
            git = (git / common.read_text("utf-8", "replace").strip()).resolve()
    config = git / "config"
    return config if config.is_file() else None


def _remotes(config: str) -> List[str]:
    """The addresses a copy was made from. Those of its submodules are other projects."""
    addresses, section = [], ""
    for line in map(str.strip, config.splitlines()):
        if line.startswith("["):
            section = line.lower()
        elif section.startswith("[remote ") and re.match(r"url\s*=", line, re.IGNORECASE):
            addresses.append(line.split("=", 1)[1].strip().strip('"'))
    return addresses


def _repo_at(address: str) -> Optional[str]:
    """``owner/name`` in small letters when the address is on GitHub itself, and not one that only mentions it."""
    short = None if "://" in address else _SHORT.fullmatch(address)
    try:
        host, path = (short[1], short[2]) if short else (urlsplit(address).hostname or "", urlsplit(address).path)
    except ValueError:
        return None
    path = path.strip("/").removesuffix(".git").lower()
    return path if host.lower() in _HOSTS and REPO.fullmatch(path) else None


def is_copy_of(folder: Path, *repos: str) -> bool:
    """Whether the folder was made from one of these projects, as git on this computer has it."""
    try:
        config, names = _git_config(folder), {repo.lower() for repo in repos}
        return bool(config) and any(_repo_at(address) in names for address in _remotes(config.read_text("utf-8", "replace")))
    except OSError:
        return False


def folder_for(repo: str, known: Iterable[str]) -> Optional[str]:
    """A copy of the project among the folders Hermes knows, or beside one of them."""
    name, folders = repo.split("/", 1)[1], [Path(path) for path in known if path]
    for folder in folders + [folder.parent / name for folder in folders]:
        if folder.is_absolute() and is_copy_of(folder, repo):
            return str(folder)
    return None


def read(repo: str, folder: str, command: str) -> Dict[str, Any]:
    """The check as it will run, or a :class:`DailyCheckError` that says what is wrong with it."""
    place = Path(folder.strip()).expanduser()
    if not place.is_absolute() or not place.is_dir():
        raise DailyCheckError("that folder isn't on this computer. Give its full path.")
    if not is_copy_of(place, repo):
        raise DailyCheckError(f"that folder is not a copy of {repo}")
    try:
        words = _split(clean_text(command, 500).replace("\n", " "))
    except ValueError:
        raise DailyCheckError("that command has a quote that is never closed") from None
    if not words or words[0] not in DEFAULT_ALLOWLIST:
        raise DailyCheckError(f"it has to start with one of these: {', '.join(sorted(set(TESTS[key].split()[0] for key in TESTS) | {'pytest', 'make', 'npx'}))}")
    return {"folder": str(place.resolve()), "command": words}


def _split(command: str) -> List[str]:
    """The words of a command. A backslash belongs to a path on Windows, and is an escape elsewhere."""
    lexer = shlex.shlex(command, posix=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    if _WINDOWS:
        lexer.escape = ""
    return list(lexer)


def shown(command: List[str]) -> str:
    """The command as somebody would type it on this computer."""
    return subprocess.list2cmdline(command) if _WINDOWS else shlex.join(command)


def _lock(database: Path, seconds: float) -> Optional[sqlite3.Connection]:
    """The lock for one command, or nothing when it isn't free within ``seconds``.

    It is one of the operating system, which SQLite takes on an empty file of its own. It ends with the process that has it,
    and lasts while the computer sleeps: a lease would run out then, although the command is only paused.
    """
    lock = sqlite3.connect(f"{database}.own", timeout=seconds, isolation_level=None)
    try:
        lock.execute("BEGIN EXCLUSIVE")
        return lock
    except sqlite3.OperationalError as error:
        lock.close()
        if error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY:
            raise
        return None


@contextmanager
def turn(database: Path) -> Iterator[Callable[[Dict[str, Any]], Dict[str, Any]]]:
    """Wait until no command runs, and let no other one start. Gives ``run`` for one command.

    A process of its own has both the lock and the command (``_serve``). When Hermes is gone, however suddenly, it stops the
    command first, and only then the next one gets its turn.
    """
    code = f"import sys; sys.path.insert(0, sys.argv[1]); from {__name__} import _serve; _serve(sys.argv[2])"
    try:
        other = subprocess.Popen(  # -I: nothing gets into it from the folder it starts in
            [sys.executable, "-I", "-c", code, str(Path(__file__).resolve().parents[2]), str(database)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=_known(*_PERSON, *_SYSTEM),
            start_new_session=not _WINDOWS, creationflags=_CREATE_NO_WINDOW)
    except OSError as error:
        refused = _not_run(f"This computer refused to run it: {clean_text(str(error), 200)}")
        yield lambda check: refused
        return
    orders, answers = other.stdin, other.stdout
    assert orders and answers  # both are pipes

    def ask(check: Dict[str, Any]) -> Dict[str, Any]:
        try:
            print(json.dumps(check), file=orders, flush=True)
            return json.loads(answers.readline())
        except (OSError, ValueError):
            return _not_run("Something on this computer stopped it before it was done.")

    try:
        answers.readline()  # it has the turn
        yield ask
    finally:
        with suppress(OSError):
            orders.close()
        other.wait()
        answers.close()


def _serve(database: str) -> None:
    """What the process of its own does: wait for the turn, say so, and run the command it is told.

    It keeps the turn until the other end is closed, by Hermes or because Hermes is gone.
    """
    for one in (signal.SIGINT, signal.SIGTERM):  # both stop the command first, even if Hermes was started without Ctrl-C
        signal.signal(one, signal.default_int_handler)
    while (lock := _lock(Path(database), 1)) is None:
        pass
    print("ready", flush=True)
    check = sys.stdin.readline()
    watch = threading.Thread(target=_until_closed, daemon=True)
    watch.start()
    with suppress(KeyboardInterrupt):
        if check:
            print(json.dumps(run(json.loads(check))), flush=True)
        watch.join()
    lock.close()


def _until_closed() -> None:
    """Interrupt the main thread when the other end is closed. That is what stops a command (security/allowlist.py)."""
    sys.stdin.read()
    if _WINDOWS:
        _thread.interrupt_main()
    else:
        signal.pthread_kill(threading.main_thread().ident or 0, signal.SIGINT)


def busy(database: Path) -> bool:
    """Whether a command runs right now, in whichever process of Hermes."""
    lock = _lock(database, 0)
    if lock:
        lock.close()
    return lock is None


def _search_path(folder: Path) -> str:
    """The project's own tools, then what the person's terminal finds; an app started from a menu knows fewer places."""
    inside = "Scripts" if _WINDOWS else "bin"
    home = Path.home()
    places = [folder / ".venv" / inside, folder / "venv" / inside, folder / "node_modules" / ".bin"]
    places += [Path(entry) for entry in os.environ.get("PATH", "").split(os.pathsep) if entry]
    places += [home / ".local/bin", home / ".cargo/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/usr/bin"), Path("/bin")]
    return os.pathsep.join(dict.fromkeys(str(place) for place in places if place.is_absolute() and place.is_dir()))


def _known(*names: str) -> Dict[str, str]:
    return {name: os.environ[name] for name in names if os.environ.get(name)}


def _not_run(trouble: str) -> Dict[str, Any]:
    return {"ok": None, "lines": [], "trouble": trouble}


def run(check: Dict[str, Any], *, seconds: float = MINUTES * 60) -> Dict[str, Any]:
    """``{ok, lines, trouble}``. ``ok`` is ``None`` when the command could not run at all, and ``trouble`` says why."""
    folder = Path(check["folder"])
    if not folder.is_dir():
        return _not_run("Its folder isn’t there any more.")
    # Allowed for that project, so never for what lies there now. A new name on GitHub changes nothing in the folder.
    if not is_copy_of(folder, check["repo"], check["copy_of"]):
        return _not_run("Its folder isn’t a copy of this project any more.")
    try:
        done = run_allowlisted(list(check["command"]), cwd=folder, allowlist=DEFAULT_ALLOWLIST, timeout_seconds=int(seconds) or 1,
                               env_extra={**_known(*_PERSON), "CI": "true"}, search_path=_search_path(folder))
    except (CommandNotPermitted, OSError) as error:
        return _not_run(f"This computer refused to run it: {clean_text(str(error), 200)}")
    if done.exit_code is None and not done.timed_out:
        return _not_run(f"“{check['command'][0]}” isn’t on this computer.")
    said = [_tidy(done.stdout)[-5:], _tidy(done.stderr)[-3:]]
    lines = said[0] + said[1] + ([f"It didn’t finish within {MINUTES} minutes, so it was stopped."] if done.timed_out else [])
    return {"ok": done.ok, "lines": [] if done.ok else lines, "trouble": None}


def _tidy(text: str) -> List[str]:
    lines = [clean_text(_ANSI.sub("", line), 400).rstrip() for line in text.splitlines()]
    return [line if len(line) <= 230 else line[:228] + "…" for line in lines if line.strip(" -=")]
