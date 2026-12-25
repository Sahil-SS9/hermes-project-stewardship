"""Does a project id exist in the Hermes project registry that owns this store?

Hermes keeps its project registry in ``projects.db``: up to Hermes 1.0 one per
profile, beside that profile's ``plugin-data/`` directory, and since 1.1 one in
the root home that every profile shares. Project Stewardship is keyed on the ids
in that registry, but nothing in the store enforced it: a typo'd id wrote a whole
parallel project - its own mission, objectives, members, cycles and evaluations
- and the next cycle ran against it happily. A one-character slip in an id
is enough, and nothing ever reported it.

``known_project_check`` returns a read-only predicate over that registry, or
``None`` when the store does not live in a Hermes home (tests, demos, an
explicit ``--db`` path). ``None`` means the service cannot judge ids and must
not pretend to: the guard stays inert there rather than failing every call. In
a Hermes home with no registry yet, ids pass until the registry appears.

Rules the predicate keeps:

* read-only - the registry is opened ``mode=ro`` and never created, migrated or
  written;
* id or slug - the rest of the plugin already resolves a project by either
  (``bot_context`` and the Kanban adapter), so a slug is not a typo;
* archived rows still exist - archiving a project must not make its stewardship
  row unreachable;
* an unreadable registry logs once and lets the call through, because a locked
  or damaged ``projects.db`` is a reason to stop guessing, not a reason to stop
  the operator's work.
"""
from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

REGISTRY_FILENAME = "projects.db"


def registry_path_for(store_db: Path) -> Optional[Path]:
    """The registry that owns ``store_db``, or ``None``.

    Only a store in the canonical Hermes layout
    (``<hermes-home>/plugin-data/hermes-dockyard/dockyard.db``) has an owner:
    anything else - a pytest temp store, a demo, an explicit path - is
    standalone, and its ids are the operator's business, not the registry's.
    """
    candidate = _registry_location(store_db)
    if candidate is not None and candidate.is_file():
        return candidate
    return None


def _registry_location(store_db: Path) -> Optional[Path]:
    """Where the owning registry lives (or will live) for a Hermes-layout store."""
    db = Path(store_db)
    if db.parent.name == "hermes-dockyard" and db.parent.parent.name == "plugin-data":
        home = db.parent.parent.parent
        return shared_registry(home) or home / REGISTRY_FILENAME
    return None


def shared_registry(home: Path) -> Optional[Path]:
    """The one list all profiles share since Hermes 1.1, for a named profile's home.

    ``None`` for the root home, whose own list it is, and on older Hermes. The
    table that attaches projects to profiles tells the two apart. A list left in
    the profile by an older Hermes is no longer kept up to date.
    """
    if home.parent.name != "profiles":
        return None
    path = home.parent.parent / REGISTRY_FILENAME
    marker = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_agents'"
    return path if _first_row(path, marker, ()) else None


def _first_row(path: Path, sql: str, params: tuple):
    """One row, read-only; ``None`` when there is none or it cannot be read."""
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            return conn.execute(sql, params).fetchone()
    except (sqlite3.Error, ValueError):
        return None


def project_folder(store_db: Path, project_id: str) -> Optional[str]:
    """Where Hermes says the project's folder is now, or ``None`` if it cannot say."""
    path = _registry_location(store_db)
    row = path and _first_row(
        path, "SELECT primary_path FROM projects WHERE id=? OR slug=? LIMIT 1", (project_id, project_id))
    return str(row[0]) if row and row[0] else None


def known_project_check(store_db: Path) -> Optional[Callable[[str], bool]]:
    """A predicate ``project_id -> exists in the owning registry``, or ``None``.

    ``None`` only for a standalone store. A store in the Hermes layout always
    gets a predicate, even before ``projects.db`` exists: a fresh profile's
    first onboarding creates the registry while this service is already
    running, and the guard must start judging ids then, not after a restart
    (#48 review). Until the file exists there is nothing to judge by, so ids
    pass, exactly as before.
    """
    if _registry_location(store_db) is None:
        return None

    def known(project_id: str) -> bool:
        path = _registry_location(store_db)
        if path is None or not path.is_file():
            return True
        try:
            uri = path.resolve().as_uri() + "?mode=ro"
        except ValueError:  # pragma: no cover - non-filesystem path
            return True
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
                row = conn.execute(
                    "SELECT 1 FROM projects WHERE id=? OR slug=? LIMIT 1",
                    (project_id, project_id),
                ).fetchone()
        except sqlite3.Error:
            logger.warning(
                "project registry %s is unreadable; stewardship id check skipped",
                path, exc_info=True,
            )
            return True
        return row is not None

    return known
