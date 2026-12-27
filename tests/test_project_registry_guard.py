"""A project id the Hermes registry does not know is refused, not written.

A near-miss id (one character off the registry's id) survived as a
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
    RegistryUnreadable,
    known_project_check,
    project_folder,
    registry_path_for,
)
from hermes_project_stewardship.persistence.service import (
    ServiceError,
    StewardshipService,
)
from hermes_project_stewardship.persistence.store import Store

CANONICAL = "p_0a1b2c3d"
NEAR_MISS = "p_0a1b2d3d"
SLUG = "example-shop"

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
        assert svc.enable(CANONICAL, mission="shop", lead_profile="lead")["enabled"] is True
        assert svc.enable(SLUG, mission="shop by slug", lead_profile="lead")["enabled"] is True
    finally:
        store.close()


def test_an_archived_registry_project_is_still_known(tmp_path: Path) -> None:
    store_db = hermes_home(tmp_path / "home", rows=(("p_archived", "old-idea", 1),))
    store = Store(store_db)
    try:
        assert StewardshipService(store).enable("p_archived", mission="restore")["enabled"] is True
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


# ---- rows that already exist are not judged ------------------------------------


def _legacy_row(store: Store, project_id: str = NEAR_MISS, enabled: int = 1) -> None:
    """A stewardship row the registry does not know, exactly as older versions
    (or a project created before Hermes had a registry) left it."""
    with store.tx() as cx:
        cx.execute(
            "INSERT INTO project_stewardship (project_id, enabled, mission,"
            " member_profiles_json, autonomy_level, verification_policy_json,"
            " release_policy_json, notification_policy_json, phase,"
            " created_at, updated_at)"
            " VALUES (?,?,'legacy','[]',1,'{}','{}','{}','active','t','t')",
            (project_id, enabled),
        )


def test_a_row_that_predates_the_guard_keeps_working(tmp_path: Path) -> None:
    """Refusing writes to existing rows would turn every project created before
    the registry existed into a read-only ghost on upgrade. Only a NEW id is
    judged; an existing row keeps its settings, objectives and cycles."""
    from hermes_project_stewardship.cycles.engine import CycleEngine

    store = Store(hermes_home(tmp_path / "home"))
    try:
        _legacy_row(store)
        svc = StewardshipService(store)
        svc.update_settings(NEAR_MISS, mission="still mine")
        svc.add_objective(NEAR_MISS, name="G1", evaluator_type="manual", target=">=1")
        assert svc.settings(NEAR_MISS)["mission"] == "still mine"
        CycleEngine(svc).run_cycle(NEAR_MISS)
        assert count(store, "project_cycles") == 1
    finally:
        store.close()


def test_enable_re_enables_an_existing_row_the_registry_does_not_know(tmp_path: Path) -> None:
    store = Store(hermes_home(tmp_path / "home"))
    try:
        _legacy_row(store, "payments-relaunch", enabled=0)
        svc = StewardshipService(store)
        assert svc.enable("payments-relaunch", mission="back")["enabled"] is True
        assert svc.re_enable("payments-relaunch")["enabled"] is True
    finally:
        store.close()


def test_a_registry_created_after_start_up_is_used_without_a_restart(tmp_path: Path) -> None:
    """A fresh profile: the store exists before Hermes's projects.db does. The
    first onboarding creates the registry while the service is running; from
    then on a typo'd id is refused, with no restart (#48 review)."""
    root = tmp_path / "home"
    (root / "plugin-data" / "hermes-dockyard").mkdir(parents=True)
    store = Store(root / "plugin-data" / "hermes-dockyard" / "dockyard.db")
    try:
        svc = StewardshipService(store)
        # No registry yet: nothing to judge by, so ids pass as before.
        svc.enable(NEAR_MISS, mission="pre-registry", lead_profile="lead")
        hermes_home(root)  # Hermes creates projects.db (CANONICAL only)
        svc.enable(CANONICAL, mission="real", lead_profile="lead")
        with pytest.raises(ServiceError, match="unknown project 'p_typo0000'"):
            svc.enable("p_typo0000", mission="typo", lead_profile="lead")
    finally:
        store.close()


@pytest.mark.parametrize("shared", [True, False], ids=["hermes_1_1", "older_hermes"])
def test_a_named_profile_is_judged_by_the_list_hermes_keeps(tmp_path, shared):
    """Since Hermes 1.1 all profiles share the root's list, and one an older
    Hermes left in the profile goes stale: a real project was refused."""
    root = tmp_path / "hermes"
    home = root / "profiles" / "alpha"
    store_db = home / "plugin-data" / "hermes-dockyard" / "dockyard.db"
    store_db.parent.mkdir(parents=True)
    for folder, project in ((root, "p_new"), (home, "p_old")):
        with sqlite3.connect(folder / "projects.db") as listing:
            listing.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, slug TEXT, primary_path TEXT)")
            listing.execute("INSERT INTO projects VALUES(?,?,?)", (project, project[2:], f"/srv/{project}"))
            if shared and folder == root:
                listing.execute("CREATE TABLE project_agents(project_id TEXT, profile TEXT)")
    known = known_project_check(store_db)
    kept, other = ("p_new", "p_old") if shared else ("p_old", "p_new")
    assert known(kept) and known(kept[2:]) and not known(other) and not known("p_typo")
    assert project_folder(store_db, kept) == f"/srv/{kept}"
    assert project_folder(store_db, "p_typo") is None


def test_a_shared_list_that_cannot_be_read_is_not_swapped_for_the_stale_one(tmp_path):
    """The list an older Hermes left in the profile names the old folder and
    does not know new projects. While the shared one cannot be read, no folder
    is given and no id is refused (PR #49 review)."""
    root = tmp_path / "hermes"
    home = root / "profiles" / "alpha"
    store_db = home / "plugin-data" / "hermes-dockyard" / "dockyard.db"
    store_db.parent.mkdir(parents=True)
    with sqlite3.connect(home / "projects.db") as listing:
        listing.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, slug TEXT, primary_path TEXT)")
        listing.execute("INSERT INTO projects VALUES('p_shop','shop','/srv/old-folder')")
    (root / "projects.db").write_bytes(b"not a database at all" * 200)
    known = known_project_check(store_db)  # starting up needs no readable list
    assert known("p_shop") and known("p_new")
    with pytest.raises(RegistryUnreadable, match="project list"):
        project_folder(store_db, "p_shop")
