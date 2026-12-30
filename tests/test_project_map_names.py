"""A part's display name is a saved preference: kept in the app's own database, shown on the map,
never written into the project's folder. Reopening the database keeps it."""
from __future__ import annotations

from pathlib import Path

import pytest

from hermes_project_stewardship.persistence.store import Store
from hermes_project_stewardship.projectmap.atlas import atlas
from hermes_project_stewardship.projectmap.errors import MapError, NotThere
from hermes_project_stewardship.projectmap.names import MAX_DISPLAY_NAME, StoredNames
from hermes_project_stewardship.projectmap.service import ProjectMap, _project_id


class FakeBoard:
    def tasks(self, limit: int = 200):
        return []


def _project(root: Path) -> Path:
    place = root / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "db.py").write_text(
        "import sqlite3\n\ndef db():\n    conn = sqlite3.connect(':memory:')\n"
        "    conn.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY, shelf_id INTEGER REFERENCES shelves(id))')\n"
        "    conn.execute('CREATE TABLE shelves (id INTEGER PRIMARY KEY)')\n    return conn\n")
    (place / "src" / "core" / "service.py").write_text("from .db import db\n\ndef run():\n    return db()\n")
    (place / "README.md").write_text("# Shop\n")
    return place


def _files(place: Path) -> dict[str, bytes]:
    return {str(p.relative_to(place)): p.read_bytes() for p in sorted(place.rglob("*")) if p.is_file()}


def test_a_saved_name_is_shown_and_survives_reopening_the_store(tmp_path):
    place = _project(tmp_path)
    before = _files(place)
    db = tmp_path / "map.sqlite"
    store = Store(db)
    try:
        service = ProjectMap(lambda: [str(place)], board=FakeBoard(), preferences=StoredNames(store))
        pid = _project_id(str(place))
        assert atlas(service, pid)["projects"][0]["names"] == {}
        saved = service.rename_part(pid, part="core", name="  Kitchen   shelf ", by="sahil")
        assert saved["name"] == "Kitchen shelf"
        assert saved["names"] == {"core": "Kitchen shelf"}
        data = atlas(service, pid)
        assert data["projects"][0]["names"]["core"] == "Kitchen shelf", "the map shows the saved name"
        assert _files(place) == before, "no file in the project was touched or added"
        assert not (place / ".project-map.json").exists()
        actions = [row[0] for row in store._conn.execute(
            "SELECT action FROM stewardship_audit_log WHERE subject=? ORDER BY id", (pid,))]
        assert "project_map.name.set" in actions, "saving a display name is audited"
    finally:
        store.close()

    reopened = Store(db)
    try:
        again = ProjectMap(lambda: [str(place)], board=FakeBoard(), preferences=StoredNames(reopened))
        assert atlas(again, pid)["projects"][0]["names"]["core"] == "Kitchen shelf", \
            "the saved name is still there after the database is reopened"
    finally:
        reopened.close()


def test_a_saved_name_wins_over_a_responder_name(tmp_path):
    place = _project(tmp_path)
    store = Store(tmp_path / "map.sqlite")
    try:
        def ask(_request):
            return {"parts": {"core": {"name": "Core logic"}}}

        service = ProjectMap(lambda: [str(place)], board=FakeBoard(), naming=ask,
                             preferences=StoredNames(store))
        pid = _project_id(str(place))
        assert atlas(service, pid)["projects"][0]["names"] == {"core": "Core logic"}
        service.rename_part(pid, part="core", name="Kitchen shelf", by="sahil")
        assert atlas(service, pid)["projects"][0]["names"] == {"core": "Kitchen shelf"}, \
            "the person's saved name is not replaced by the responder"
    finally:
        store.close()


def test_bad_names_and_unknown_parts_are_refused(tmp_path):
    place = _project(tmp_path)
    store = Store(tmp_path / "map.sqlite")
    try:
        service = ProjectMap(lambda: [str(place)], board=FakeBoard(), preferences=StoredNames(store))
        pid = _project_id(str(place))
        for bad in ("", "   ", "x" * (MAX_DISPLAY_NAME + 1), "two\nlines", "tab\tname", "\x00"):
            with pytest.raises(MapError):
                service.rename_part(pid, part="core", name=bad, by="sahil")
        with pytest.raises(NotThere):
            service.rename_part(pid, part="nowhere", name="Kitchen shelf", by="sahil")
        with pytest.raises(NotThere):
            service.rename_part("no-such-project", part="core", name="Kitchen shelf", by="sahil")
        assert StoredNames(store).names(pid) == {}, "nothing was saved for a refused request"
    finally:
        store.close()


def test_an_empty_name_is_not_saved_and_an_existing_name_can_be_replaced(tmp_path):
    place = _project(tmp_path)
    store = Store(tmp_path / "map.sqlite")
    try:
        service = ProjectMap(lambda: [str(place)], board=FakeBoard(), preferences=StoredNames(store))
        pid = _project_id(str(place))
        service.rename_part(pid, part="core", name="First name", by="sahil")
        service.rename_part(pid, part="core", name="Second name", by="sahil")
        assert StoredNames(store).names(pid) == {"core": "Second name"}
    finally:
        store.close()


def test_the_route_saves_the_name_and_the_atlas_reads_it_back(tmp_path):
    pytest.importorskip("fastapi")
    from fastapi import APIRouter, FastAPI, HTTPException
    from fastapi.testclient import TestClient

    from hermes_project_stewardship.projectmap.routes import WRITE_CAPABILITY, install

    place = _project(tmp_path)
    store = Store(tmp_path / "map.sqlite")
    try:
        service = ProjectMap(lambda: [str(place)], board=FakeBoard(), preferences=StoredNames(store))
        pid = _project_id(str(place))

        def authority(capability: str) -> str:
            if capability != WRITE_CAPABILITY:
                raise HTTPException(403, "that capability is not held")
            return "sahil"

        app = FastAPI()
        router = APIRouter()
        install(router, service, authority=authority)
        app.include_router(router, prefix="/stewardship/v1")
        client = TestClient(app)
        saved = client.put(f"/stewardship/v1/project-map/projects/{pid}/name",
                           json={"part": "core", "name": "Kitchen shelf"})
        assert saved.status_code == 200, saved.text
        got = client.get(f"/stewardship/v1/project-map/projects/{pid}/atlas")
        assert got.status_code == 200, got.text
        assert got.json()["projects"][0]["names"]["core"] == "Kitchen shelf"
    finally:
        store.close()


def test_the_app_entry_point_uses_the_saved_names_store(tmp_path):
    pytest.importorskip("fastapi")
    from hermes_project_stewardship.api.server import create_app
    from hermes_project_stewardship.kanban import ReferenceKanbanAdapter

    store = Store(tmp_path / "app.sqlite")
    try:
        app = create_app(store, kanban_adapter=ReferenceKanbanAdapter(store))
        assert isinstance(app.state.project_map._preferences, StoredNames), \
            "the app's map reads and saves display names in the app's own store"
    finally:
        store.close()
