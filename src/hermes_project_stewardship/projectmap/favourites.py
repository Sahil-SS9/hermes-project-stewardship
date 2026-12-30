"""A person's starred drawings for one project, kept as a preference in the app's own database.

Stars live in Project Stewardship's ``dockyard_app_settings`` row under ``project_map_favourites``, keyed
by the signed-in person and then by project id. They are never written into the project's folder and never
kept in browser storage. A drawing id is one of the stable screen ids the map already has, so a star keeps
pointing at the same drawing after a reload or a map update.
"""
from __future__ import annotations

from typing import Any, Dict, List

from ..persistence.store import iso

SETTINGS_KEY = "project_map_favourites"
MAX_FAVOURITES = 60
# The stable ids of every drawing the map offers: the Simple screen and the 17 Technical views.
DRAWINGS = ("simple", "context", "blocks", "parts", "links", "concept", "logical", "physical",
            "dataflow", "flows", "states", "events", "api", "calls", "runs", "build", "libs", "docs")


def known_drawing(drawing: Any) -> bool:
    return isinstance(drawing, str) and drawing in DRAWINGS


def _clean_list(value: Any) -> List[str]:
    if not isinstance(value, list):
        return []
    out: List[str] = []
    for one in value:
        if known_drawing(one) and one not in out:
            out.append(one)
        if len(out) >= MAX_FAVOURITES:
            break
    return out


class StoredFavourites:
    """Starred drawings per person and project, kept in the app's settings row (never browser storage)."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def _read(self) -> Dict[str, Any]:
        row = self._store._conn.execute(
            "SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
        stored = self._store._uj(row["value_json"], {}) if row is not None else {}
        return stored if isinstance(stored, dict) else {}

    def list(self, pid: str, user: str) -> List[str]:
        """The starred drawing ids for one person and project, in the order they were starred."""
        mine = self._read().get(str(user or ""))
        if not isinstance(mine, dict):
            return []
        return _clean_list(mine.get(pid))

    def set(self, pid: str, drawing: str, starred: bool, *, user: str, actor: str) -> List[str]:
        """Star or unstar one drawing and return this person's starred ids for the project."""
        if not known_drawing(drawing):
            raise ValueError("that is not a drawing this map knows")
        who = str(user or "")
        with self._store.tx() as cx:
            row = cx.execute(
                "SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
            stored = self._store._uj(row["value_json"], {}) if row is not None else {}
            people = stored if isinstance(stored, dict) else {}
            mine = people.get(who) if isinstance(people.get(who), dict) else {}
            current = _clean_list(mine.get(pid))
            if starred:
                if drawing not in current:
                    current.append(drawing)
            else:
                current = [one for one in current if one != drawing]
            current = current[:MAX_FAVOURITES]
            mine = dict(mine)
            mine[pid] = current
            people = dict(people)
            people[who] = mine
            now = iso(self._store._clock())
            cx.execute(
                "INSERT INTO dockyard_app_settings(key, value_json, updated_at, updated_by)"
                " VALUES(?, ?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,"
                " updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                (SETTINGS_KEY, self._store._j(people), now, actor),
            )
            cx.execute(
                "INSERT INTO stewardship_audit_log(ts, actor, interface, action, subject, detail_json)"
                " VALUES(?,?,?,?,?,?)",
                (now, actor, "service", "project_map.favourite.set", pid,
                 self._store._j({"project_id": pid, "drawing": drawing, "starred": bool(starred), "user": who})),
            )
            return current
