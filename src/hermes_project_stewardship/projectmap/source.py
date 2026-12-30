"""Which task or chat a change came from, when something that names it says so.

A change is linked to a task only when a task on the map's board names that change's commit itself, in its title
or its body. The map never guesses a link from dates, names or similarity: a change with no task naming it is
shown as its source unknown, with a button to make a task that names it. From then on the task is the link.

A task names a commit with the commit's own sha, or the start of it when that start is unambiguous among this
project's own commits: seven characters or more, and no other commit of the project begins with it. A short
start that two commits share names neither of them.

A change can also come from a chat. That link is claimed only when the commit itself names the chat (a
``Project-Chat: <session id>`` line in its message) and that chat is one of this project's own recorded chats.
A chat of another project, a chat the records do not know, or no line at all, links nothing.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional

_SHA_WORD = re.compile(r"\b[0-9a-f]{7,64}\b")
_PROJECT_LINE = re.compile(r"^Project:[ \t]*(\S+)[ \t]*$", re.MULTILINE)
_CHAT_LINE = re.compile(r"^Project-Chat:[ \t]*(\S+)[ \t]*$", re.MULTILINE)
_MIN_PREFIX = 7


def source_index(tasks: List[Dict[str, Any]], pid: str) -> Dict[str, Dict[str, Any]]:
    """Every commit reference the tasks of one project name, in the board's order, with the task that names it.

    A task belongs to the project its body's Project line names; a task that names no project, or another
    project's, links nothing here -- the same sha in two projects is two changes. A task names a commit when
    its title or body carries a hex word of seven or more characters, anywhere except the Project line: that
    line names a project, and is never read as a commit. The first task in the board's order to name a
    reference is kept; resolution against real commits happens in :func:`source_of`.
    """
    index: Dict[str, Dict[str, Any]] = {}
    for task in tasks:  # in the board's order; the first to name a reference is kept
        body = task.get("body", "") or ""
        named = _PROJECT_LINE.search(body)
        if named is None or named[1] != pid:
            continue
        text = f"{task.get('title', '')}\n{_PROJECT_LINE.sub('', body)}"
        for found in _SHA_WORD.findall(text):
            ref = found.lower()
            if ref not in index:
                index[ref] = {"kind": "task", "id": task.get("id", ""), "title": task.get("title", ""),
                              "state": task.get("status", "")}
    return index


def _names_change(ref: str, sha: str, resolve: Optional[Callable[[str], Optional[str]]]) -> bool:
    """Whether one reference a task wrote names this commit, and this commit alone, in this project.

    ``resolve`` is the project's own git answer for the whole history, never the window of newest
    entries the map happens to display: a start that two commits share (whenever they were made) settles
    nothing and is refused. Without a way to settle it, a start is not followed.
    """
    if ref == sha:
        return True
    if len(ref) < _MIN_PREFIX or resolve is None:
        return False
    try:
        return resolve(ref) == sha
    except Exception:  # noqa: BLE001 -- a lookup that fails settles nothing
        return False


def git_resolver(git: Any) -> Callable[[str], Optional[str]]:
    """A lookup from a reference a task wrote to the one commit it names, asked of the project's git once
    per distinct reference and remembered for this reading."""
    seen: Dict[str, Optional[str]] = {}

    def resolve(ref: str) -> Optional[str]:
        if ref not in seen:
            try:
                seen[ref] = git.resolve_commit(ref)
            except Exception:  # noqa: BLE001 -- the same fail-closed rule as above
                seen[ref] = None
        return seen[ref]

    return resolve


def task_naming(index: Dict[str, Dict[str, Any]], sha: str,
                resolve: Optional[Callable[[str], Optional[str]]] = None) -> Optional[Dict[str, Any]]:
    """The task that names this commit, or None. Exact references win; then a start the project's whole
    history settles to this one commit."""
    key = (sha or "").lower()
    if not key:
        return None
    for ref, task in index.items():
        if ref == key:
            return task
    for ref, task in index.items():
        if _names_change(ref, key, resolve):
            return task
    return None


def chat_of(message: str,
                        chats: Optional[Dict[str, Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """The chat a change came from, when its message names one of this project's own recorded chats."""
    if not chats or not message:
        return None
    found = _CHAT_LINE.search(message)
    if found is None:
        return None
    chat = chats.get(found[1])
    if not chat:
        return None
    return {"kind": "chat", "id": chat.get("id") or found[1], "title": chat.get("title") or found[1]}


def source_of(index: Dict[str, Dict[str, Any]], sha: str, *,
              resolve: Optional[Callable[[str], Optional[str]]] = None, message: Optional[str] = None,
              chats: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The source of one change: the task that names it, a verified chat it names, or genuinely unknown.

    ``resolve`` answers what a reference a task wrote names in this project's whole git history (see
    :func:`git_resolver`): a short reference is only followed when it names this commit and nothing else,
    whenever the other commit was made and whether or not the map displays it. ``chats`` is the project's
    own recorded chats, by session id; a message naming a chat that is not one of them links nothing.
    """
    named = task_naming(index, sha, resolve)
    if named:
        return dict(named)
    chat = chat_of(message or "", chats)
    if chat:
        return chat
    return {"kind": "unknown"}
