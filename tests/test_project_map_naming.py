"""Optional, validated naming: only keys and counts go out; only checked names come back; the
deterministic names stand when nothing checks out."""
from __future__ import annotations

import json

from hermes_project_stewardship.projectmap import naming
from hermes_project_stewardship.projectmap.atlas import atlas
from hermes_project_stewardship.projectmap.service import ProjectMap, _project_id


class FakeBoard:
    def tasks(self, limit: int = 200):
        return []


class FakePart:
    def __init__(self, name, files):
        self.name = name
        self.files = files


def _things():
    return [
        {"id": "orders", "name": "orders", "what": "2 tables", "tables": ["orders", "order_items"]},
        {"id": "billing", "name": "billing", "what": "1 table", "tables": ["billing"]},
    ]


def test_the_request_carries_only_keys_and_counts():
    parts = [FakePart("core", ["src/core/db.py", "src/core/service.py"])]
    request = naming.request_for(_things(), parts)
    text = json.dumps(request)
    assert "src/core" not in text and ".py" not in text and "order_items" not in text
    assert request == {"groups": [{"key": "orders", "tables": 2}, {"key": "billing", "tables": 1}],
                       "parts": [{"key": "core", "files": 2}]}


def test_valid_names_are_kept_and_invented_ones_are_refused():
    seen = []

    def ask(request):
        seen.append(request)
        return {
            "groups": {
                "orders": {"name": "Orders", "what": "What was bought and when."},
                "billing": {"name": "Billing", "what": "The orders that were charged."},  # names another group
                "invented": {"name": "Stock", "what": "A group the map never had."},
            },
            "parts": {"core": {"name": "Core logic"}, "nowhere": {"name": "Nope"}},
            "relationships": [["orders", "billing"]],  # not part of the answer shape
        }

    things = _things()
    simple = {"names": {}}
    accepted = naming.enhance(things, [FakePart("core", ["a.py"])], ask)
    naming.apply(things, simple, accepted)
    assert things[0]["title"] == "Orders" and things[0]["what"] == "What was bought and when."
    assert "title" not in things[1], "a sentence that names another group is refused"
    assert simple["names"] == {"core": "Core logic"}
    assert things[0]["name"] == "orders" and things[1]["name"] == "billing", "keys never change"
    assert len(seen) == 1


def test_a_failing_or_silly_answer_leaves_the_deterministic_names_alone():
    things = _things()
    simple = {"names": {}}
    for ask in (None, lambda _r: 1 / 0, lambda _r: {"groups": {"orders": {"name": "x" * 200, "what": "y"}}},
                lambda _r: {"groups": {"orders": {"name": "Orders", "what": "See https://example.com"}}}):
        accepted = naming.enhance(things, [FakePart("core", ["a.py"])], ask)
        naming.apply(things, simple, accepted)
        assert "title" not in things[0] and simple["names"] == {}


def test_the_map_applies_accepted_names_without_changing_any_key(tmp_path):
    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "db.py").write_text(
        "import sqlite3\n\ndef db():\n"
        "    conn = sqlite3.connect(':memory:')\n"
        "    conn.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY, shelf_id INTEGER REFERENCES shelves(id))')\n"
        "    conn.execute('CREATE TABLE shelves (id INTEGER PRIMARY KEY)')\n    return conn\n")
    (place / "README.md").write_text("# Shop\n")

    def ask(request):
        return {"groups": {"orders": {"name": "Orders", "what": "What was bought."}},
                "parts": {"core": {"name": "Core logic"}}}

    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard(), naming=ask)
    pid = _project_id(str(place))
    data = atlas(project_map, pid)
    concept = next(g for g in data["drawn"][pid]["graphs"] if g["id"] == "concept")
    frame = next(f for f in concept["frames"] if f["id"] == "orders")
    assert frame["label"] == "Orders" and frame["id"] == "orders"
    assert data["projects"][0]["names"] == {"core": "Core logic"}
    assert any(n["id"] == "orders" and n["name"] == "orders" and n["title"] == "Orders" for n in concept["nodes"])
    assert data["projects"][0]["naming"] == {"asked": True, "written": True, "why": None}
    assert "written for you by the responder" in data["projects"][0]["story"]


def test_a_responder_that_cannot_be_reached_keeps_the_maps_own_names_and_says_so(tmp_path):
    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "db.py").write_text(
        "import sqlite3\n\ndef db():\n    conn = sqlite3.connect(':memory:')\n"
        "    conn.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY)')\n    return conn\n")
    (place / "README.md").write_text("# Shop\n")

    def unreachable(_request):
        raise RuntimeError("no model here")

    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard(), naming=unreachable)
    pid = _project_id(str(place))
    data = atlas(project_map, pid)
    assert data["projects"][0]["naming"] == {"asked": True, "written": False,
                                             "why": "the responder could not be reached"}
    assert "the project's own: the responder could not be reached" in data["projects"][0]["story"]
    assert next(t for t in data["drawn"][pid]["graphs"] if t["id"] == "concept")["nodes"][0]["title"] == "orders"


def test_the_app_entry_point_wires_the_namer_only_when_asked_for(tmp_path, monkeypatch):
    pytest = __import__("pytest")
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from hermes_project_stewardship.api.server import create_app
    from hermes_project_stewardship.kanban import ReferenceKanbanAdapter
    from hermes_project_stewardship.persistence.hermes_naming_responder import HermesNamingResponder
    from hermes_project_stewardship.persistence.store import Store

    monkeypatch.delenv("HPS_MAP_NAMING", raising=False)
    store = Store(tmp_path / "off.db")
    try:
        off = create_app(store, kanban_adapter=ReferenceKanbanAdapter(store))
        assert off.state.project_map._naming is None, "nothing is asked for unless the host asks"
    finally:
        store.close()

    seen = []

    class Controlled(HermesNamingResponder):
        def __init__(self) -> None:  # no Hermes runtime in the tests: the answer is controlled, offline
            self.model_id, self.provider_id = "test-model", "test"

        def __call__(self, request):
            seen.append(request)
            return {"groups": {one["key"]: {"name": "Orders", "what": "What was sold and kept."}
                               for one in request["groups"]},
                    "parts": {one["key"]: {"name": "Core logic"} for one in request["parts"]
                              if one["key"] == "core"}}

    monkeypatch.setenv("HPS_MAP_NAMING", "hermes")
    monkeypatch.setattr("hermes_project_stewardship.persistence.hermes_naming_responder."
                        "HermesNamingResponder", Controlled)
    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "db.py").write_text(
        "import sqlite3\n\ndef db():\n    conn = sqlite3.connect(':memory:')\n"
        "    conn.execute('CREATE TABLE orders (id INTEGER PRIMARY KEY)')\n    return conn\n")
    (place / "README.md").write_text("# Shop\n")

    store = Store(tmp_path / "on.db")
    app = create_app(store, kanban_adapter=ReferenceKanbanAdapter(store))
    try:
        assert isinstance(app.state.project_map._naming, Controlled)
        app.state.project_map._folders = lambda: [str(place)]
        app.state.project_map._board = FakeBoard()
        client = TestClient(app)
        pid = _project_id(str(place))
        got = client.get(f"/stewardship/v1/project-map/projects/{pid}/atlas")
        assert got.status_code == 200, got.text
        body = got.json()
        assert seen and seen[0] == {"groups": [{"key": "orders", "tables": 1}],
                                    "parts": [{"key": "(top level)", "files": 1},
                                              {"key": "core", "files": 1}]}, "keys and counts only"
        assert body["projects"][0]["naming"] == {"asked": True, "written": True, "why": None}
        assert body["projects"][0]["names"] == {"core": "Core logic"}
        concept = next(g for g in body["drawn"][pid]["graphs"] if g["id"] == "concept")
        assert any(n["id"] == "orders" and n["title"] == "Orders" for n in concept["nodes"])
    finally:
        store.close()
