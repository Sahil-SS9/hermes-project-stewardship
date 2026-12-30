"""Optional, validated naming for the map's groups and parts.

The map's own grouping is deterministic: a thing is the tables sharing the first word of their name, and a
part is a folder under the project's source. With a responder configured (an AI, or a test's controlled
answer), a plain request is made for a better name and one short sentence for each group and part.

What may be sent: the keys the map already computed (group keys, part names) and how many tables or files
each holds. Nothing else: no file paths, no file text, no commit messages, no secrets, no user, project or
account names. A part's name is the project's own folder name.

What may come back, and what is refused:

- only a group or part key the request named -- an unknown key is dropped;
- a name of plain words, at most 60 characters, no control characters;
- a sentence of at most 200 characters, with no web address;
- a sentence that names another group's key (a word like ``billing`` for the ``orders`` group) is refused,
  because that would claim a relationship the map never read from the code.

Nothing about which table is in which group, or which part holds which file, can be changed by the answer.
Every entry that does not check out is dropped; when nothing checks out the deterministic names stand.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, List, Optional

MAX_NAME = 60
MAX_WHAT = 200
_NAME_BAD = re.compile(r"[\x00-\x1f\x7f]")
_WEB = re.compile(r"(https?://|www\.)", re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z0-9_]+")


def request_for(things: Iterable[Dict[str, Any]], parts: Iterable[Any]) -> Dict[str, Any]:
    """The smallest question that can be asked: keys and counts only."""
    return {
        "groups": [{"key": thing["id"], "tables": len(thing["tables"])} for thing in things],
        "parts": [{"key": part.name, "files": len(part.files)} for part in parts],
    }


def _plain(text: Any, limit: int) -> Optional[str]:
    if not isinstance(text, str):
        return None
    clean = " ".join(text.split())
    if not clean or len(clean) > limit or _NAME_BAD.search(clean) or _WEB.search(clean):
        return None
    return clean


def _mentions_other_group(what: str, own: str, keys: Iterable[str]) -> bool:
    words = {word.lower() for word in _WORD.findall(what)}
    for key in keys:
        if key != own and key.lower() in words:
            return True
    return False


def validate_proposal(answer: Any, request: Dict[str, Any]) -> Dict[str, Any]:
    """The entries of an answer that check out, and nothing else."""
    out: Dict[str, Any] = {"groups": {}, "parts": {}}
    if not isinstance(answer, dict):
        return out
    group_keys = {one["key"] for one in request.get("groups", [])}
    part_keys = {one["key"] for one in request.get("parts", [])}
    groups = answer.get("groups")
    if isinstance(groups, dict):
        for key, entry in groups.items():
            if key not in group_keys or not isinstance(entry, dict):
                continue
            name = _plain(entry.get("name"), MAX_NAME)
            what = _plain(entry.get("what"), MAX_WHAT)
            if not name or not what:
                continue
            if _mentions_other_group(what, key, group_keys) or _mentions_other_group(name, key, group_keys):
                continue
            out["groups"][key] = {"name": name, "what": what}
    parts = answer.get("parts")
    if isinstance(parts, dict):
        for key, entry in parts.items():
            if key not in part_keys or not isinstance(entry, dict):
                continue
            name = _plain(entry.get("name"), MAX_NAME)
            if name:
                out["parts"][key] = {"title": name}
    return out


def enhance(things: List[Dict[str, Any]], parts: Iterable[Any],
            ask: Optional[Callable[[Dict[str, Any]], Any]]) -> Dict[str, Any]:
    """Ask the responder for names, keep only what checks out, and never fail the map."""
    if ask is None:
        return {"groups": {}, "parts": {}}
    request = request_for(things, parts)
    try:
        answer = ask(request)
    except Exception:  # noqa: BLE001 -- a responder that fails leaves the deterministic names in place
        return {"groups": {}, "parts": {}, "why": "the responder could not be reached"}
    accepted = validate_proposal(answer, request)
    if not accepted["groups"] and not accepted["parts"]:
        accepted["why"] = "none of the responder's names checked out"
    return accepted


def report(accepted: Dict[str, Any]) -> Dict[str, Any]:
    """What the map says about the names it shows: whether they were written for it, and if not, why."""
    written = bool(accepted.get("groups") or accepted.get("parts"))
    return {"written": written, "why": None if written else accepted.get("why")}


def apply(things: List[Dict[str, Any]], simple: Dict[str, Any], accepted: Dict[str, Any]) -> None:
    """Put the accepted names on the things and parts, keeping every key the screens join on unchanged."""
    for thing in things:
        found = accepted.get("groups", {}).get(thing["id"])
        if found:
            thing["title"] = found["name"]
            thing["what"] = found["what"]
    names = simple.setdefault("names", {})
    for key, found in accepted.get("parts", {}).items():
        if found.get("title"):
            names[key] = found["title"]
