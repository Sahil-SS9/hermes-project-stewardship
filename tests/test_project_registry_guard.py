"""A project id the Hermes registry does not know is refused, not written.

The near-miss ``p_da94d452`` (the registry's id is ``p_da94f452``) survived as a
full parallel project - mission, objectives, membership, cycles, evaluations -
because nothing checked the caller's id against the profile's ``projects.db``:
``_require`` only asked whether a ``project_stewardship`` row existed. These
tests pin the guard, and the three environments it must behave differently in:

* a store inside a Hermes home whose registry knows the id: accepted;
* the same store with an id the registry does not know: refused, nothing written;
* a store with no registry (tests, demos, an explicit ``--db``): inert, because
  there is nothing to judge the id against and guessing is worse than silence.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from hermes_project_stewardship.persistence.project_registry import (
    known_project_check,
    registry_path_for,
)
from hermes_project_stewardship.persistence.service import (
    ServiceError,
    StewardshipService,
)
from hermes_project_stewardship.persistence.store import Store

CANONICAL = "p_da94f452"
NEAR_MISS = "p_da94d452"
SLUG = "shop-roryskagenart-com"

REGISTRY_DDL = """
CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    archived INTEGER NOT NULL DEFAULT 0
)
"""


def hermes_home(root: Path, *, rows=((CANONICAL, SLUG, 0),)) -> Path:
    """A Hermes home laid out the way Hermes lays one out: registry beside plugin-data."""
    (root / "plugin-data" / "hermes-dockyard").mkdir(parents=True, exist_ok=True)
    registry = root / "projects.db"
    with sqlite3.connect(registry) as conn:
        conn.execute(REGISTRY_DDL)
        conn.executemany("INSERT INTO projects (id, slug, archived) VALUES (?,?,?)", rows)
    return root / "plugin-data" / "hermes-dockyard" / "dockyard.db"


def count(store: Store, table: str) -> int:
    return store._conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


# ---- Resolution ----------------------------------------------------------------


def test_registry_is_found_beside_the_store_only(tmp_path: Path) -> None:
    store_db = hermes_home(tmp_path / "home")
    assert registry_path_for(store_db) == tmp_path / "home" / "projects.db"
    # Same store layout, no registry on disk: no owner, nothing to check.
    assert registry_path_for(tmp_path / "solo" / "plugin-data" / "hermes-dockyard" / "x.db") is None
    # A standalone store is not inside a Hermes home at all.
    assert registry_path_for(tmp_path / "stewardship.db") is None
    assert known_project_check(tmp_path / "stewardship.db") is None


# ---- enable() ------------------------------------------------------------------


def test_enable_refuses_an_id_the_registry_does_not_know(tmp_path: Path) -> None:
    store = Store(hermes_home(tmp_path / "home"))
    try:
        svc = StewardshipService(store)
        with pytest.raises(ServiceError, match=f"unknown project '{NEAR_MISS}'"):
            svc.enable(NEAR_MISS, mission="typo", lead_profile="lead")
        # Not one row: no project, no membership, no audit trail of a typo.
        assert count(store, "project_stewardship") == 0
        assert count(store, "project_members") == 0
        assert count(store, "stewardship_audit_log") == 0
    finally:
        store.close()


def test_enable_accepts_a_registry_id_and_its_slug(tmp_path: Path) -> None:
    store = Store(hermes_home(tmp_path / "home"))
    try:
        svc = StewardshipService(store)
        assert svc.enable(CANONICAL, mission="shop", lead_profile="rio-hps")["enabled"] is True
        assert svc.enable(SLUG, mission="shop by slug", lead_profile="rio-hps")["enabled"] is True
    finally:
        store.close()


def test_an_archived_registry_project_is_still_known(tmp_path: Path) -> None:
    store_db = hermes_home(tmp_path / "home", rows=(("p_archived", "old-idea", 1),))
    store = Store(store_db)
    try:
        assert StewardshipService(store).enable("p_archived", mission="restore")["enabled"] is True
    finally:
        store.close()


# ---- the mutation funnel -------------------------------------------------------


def test_mutating_an_orphan_row_is_refused(tmp_path: Path) -> None:
    """A row that predates the guard cannot grow: objectives are refused too."""
    store = Store(hermes_home(tmp_path / "home"))
    try:
        svc = StewardshipService(store)
        with store.tx() as cx:  # the orphan exactly as the old code left it
            cx.execute(
                "INSERT INTO project_stewardship (project_id, enabled, mission,"
                " member_profiles_json, autonomy_level, verification_policy_json,"
                " release_policy_json, notification_policy_json, phase,"
                " created_at, updated_at)"
                " VALUES (?,1,'orphan','[]',1,'{}','{}','{}','active','t','t')",
                (NEAR_MISS,),
            )
        with pytest.raises(ServiceError, match=f"unknown project '{NEAR_MISS}'"):
            svc.add_objective(NEAR_MISS, name="G1", evaluator_type="integration",
                              target=">= 1", integration="github")
        assert count(store, "project_objectives") == 0
        with pytest.raises(ServiceError, match=f"unknown project '{NEAR_MISS}'"):
            svc.freeze(NEAR_MISS)
    finally:
        store.close()


# ---- standalone stores stay inert ---------------------------------------------


def test_a_store_with_no_registry_is_not_guarded(tmp_path: Path) -> None:
    store = Store(tmp_path / "stewardship.db")
    try:
        svc = StewardshipService(store)
        svc.enable("anything", mission="standalone")
        svc.add_objective("anything", name="G1", evaluator_type="integration",
                          target=">= 1", integration="github")
    finally:
        store.close()


# ---- explicit predicate --------------------------------------------------------


def test_a_caller_supplied_registry_wins(tmp_path: Path) -> None:
    store = Store(tmp_path / "stewardship.db")
    try:
        svc = StewardshipService(store, project_registry=lambda pid: pid == "p_known")
        assert svc.enable("p_known", mission="ok")["enabled"] is True
        with pytest.raises(ServiceError, match="unknown project 'p_other'"):
            svc.enable("p_other", mission="no")
    finally:
        store.close()


def test_an_unreadable_registry_does_not_stop_the_operator(tmp_path: Path) -> None:
    """A damaged projects.db is a reason to stop guessing, not to stop working."""
    store_db = hermes_home(tmp_path / "home")
    (tmp_path / "home" / "projects.db").write_bytes(b"not a database at all" * 100)
    store = Store(store_db)
    try:
        # Logged, then let through: the guard never invents a refusal either.
        assert StewardshipService(store).enable("p_whatever", mission="m")["enabled"] is True
    finally:
        store.close()
