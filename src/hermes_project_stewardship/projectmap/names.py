"""A part's display name, saved as a preference in the app's own database.

The signed-off Map screens let a person rename a part on the screen ("Your name is kept, even when the
map updates"). That name is a preference: it lives in Project Stewardship's ``dockyard_app_settings``
row under ``project_map_names``, keyed by project id and part key. It never writes into the project's
folder -- the project's own grouping file and the optional naming responder are untouched -- and it
never changes a part key or which files belong to a part. Only one plain line, up to 40 characters, is
kept; every save is audited.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from ..persistence.store import iso

SETTINGS_KEY = "project_map_names"
MAX_DISPLAY_NAME = 40
_BAD = re.compile(r"[\x00-\x1f\x7f]")


def clean_name(text: Any) -> Optional[str]:
    """One line of plain text up to 40 characters, whitespace collapsed; None when it is not that."""
    if not isinstance(text, str) or _BAD.search(text):
        return None
    clean = " ".join(text.split())
    if not clean or len(clean) > MAX_DISPLAY_NAME:
        return None
    return clean


def _saved(value: Any) -> Dict[str, str]:
    if not isinstance(value, dict):
        return {}
    out: Dict[str, str] = {}
    for key, raw in value.items():
        if isinstance(key, str) and key:
            name = clean_name(raw)
            if name:
                out[key] = name
    return out


class StoredNames:
    """Saved display names for the map, kept in the app's settings row (never browser storage)."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def names(self, pid: str) -> Dict[str, str]:
        """The saved names for one project, or an empty map."""
        row = self._store._conn.execute(
            "SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
        stored = self._store._uj(row["value_json"], {}) if row is not None else {}
        return _saved(stored.get(pid)) if isinstance(stored, dict) else {}

    def set_name(self, pid: str, part: str, name: str, *, actor: str) -> Dict[str, str]:
        """Save one part's display name and return this project's saved names."""
        clean = clean_name(name)
        if clean is None:
            raise ValueError("a part name must be one line of plain text, up to 40 characters")
        with self._store.tx() as cx:
            row = cx.execute(
                "SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
            stored = self._store._uj(row["value_json"], {}) if row is not None else {}
            projects = stored if isinstance(stored, dict) else {}
            current = _saved(projects.get(pid))
            if current.get(part) == clean:
                return current
            current[part] = clean
            projects[pid] = current
            now = iso(self._store._clock())
            cx.execute(
                "INSERT INTO dockyard_app_settings(key, value_json, updated_at, updated_by)"
                " VALUES(?, ?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,"
                " updated_at=excluded.updated_at, updated_by=excluded.updated_by",
                (SETTINGS_KEY, self._store._j(projects), now, actor),
            )
            cx.execute(
                "INSERT INTO stewardship_audit_log(ts, actor, interface, action, subject, detail_json)"
                " VALUES(?,?,?,?,?,?)",
                (now, actor, "service", "project_map.name.set", pid,
                 self._store._j({"project_id": pid, "part": part, "name": clean})),
            )
            return current
