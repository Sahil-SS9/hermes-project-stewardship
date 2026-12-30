"""The behaviour, API, deployment and recorded-run drawings, read from a project's own files.

Pins:
- a recorded run is read only from ``.hps/runs.json``, and an entry whose part or file is not the project's
  own is dropped, never repaired;
- states come from the values a column's own declaration allows and the moves the code makes between them;
- events come from the sends and listens the code holds, with their carried fields;
- API and data come from each route's handler, the functions it calls and the statements they hold;
- deployment comes from Dockerfiles, a compose file and systemd units — and a project with none has none.
"""
from __future__ import annotations

import json
from pathlib import Path

from hermes_project_stewardship.projectmap.atlas import atlas
from hermes_project_stewardship.projectmap.service import ProjectMap, _project_id


class FakeBoard:
    def tasks(self, limit: int = 200):
        return []

    def make(self, *, title, body, key, by):
        return "t_1"


def _atlas(place: Path):
    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard())
    pid = _project_id(str(place))
    return atlas(project_map, pid), pid


def shop(tmp_path: Path) -> Path:
    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "web").mkdir(parents=True)
    (place / "src" / "core" / "__init__.py").write_text("")
    (place / "src" / "web" / "__init__.py").write_text("")
    (place / "src" / "core" / "db.py").write_text(
        "import sqlite3\n\n\ndef db():\n    conn = sqlite3.connect('shop.db')\n"
        "    conn.execute(\"\"\"CREATE TABLE orders (\n"
        "        id INTEGER PRIMARY KEY,\n"
        "        status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','paid','shipped')),\n"
        "        total INTEGER\n"
        "    )\"\"\")\n"
        "    conn.execute(\"\"\"CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)\"\"\")\n"
        "    return conn\n")
    (place / "src" / "core" / "service.py").write_text(
        "from .db import db\n\n\ndef pay(oid):\n"
        "    db().execute(\"UPDATE orders SET status='paid' WHERE status='new' AND id=?\", (oid,))\n\n\n"
        "def ship(oid):\n"
        "    db().execute(\"UPDATE orders SET status='shipped' WHERE status='paid' AND id=?\", (oid,))\n\n\n"
        "def add(name):\n"
        "    db().execute(\"INSERT INTO items (name) VALUES (?)\", (name,))\n\n\n"
        "def count():\n"
        "    return db().execute(\"SELECT count(*) FROM items\").fetchone()\n")
    (place / "src" / "core" / "events.py").write_text(
        "def announce(bus):\n"
        "    bus.emit('order.paid', {'order': 1, 'total': 5})\n"
        "    bus.emit('order.silent', {'x': 2})\n")
    (place / "src" / "web" / "listen.py").write_text(
        "def watch(bus):\n    bus.on('order.paid', lambda _event: None)\n")
    (place / "src" / "web" / "routes.py").write_text(
        "from fastapi import APIRouter\nfrom core.service import pay, count\n\nrouter = APIRouter()\n\n\n"
        "@router.post('/orders/{id}/pay')\ndef pay_order(id: int):\n    pay(id)\n\n\n"
        "@router.get('/items/count')\ndef count_items():\n    return count()\n\n\n"
        "@router.get('/health')\ndef health():\n    return {'ok': True}\n")
    (place / "Dockerfile").write_text("FROM python:3.12-slim\nEXPOSE 8000\nCMD [\"uvicorn\", \"app:app\"]\n")
    (place / "docker-compose.yml").write_text(
        "services:\n  web:\n    build: .\n    ports:\n      - \"8000:8000\"\n    depends_on:\n      - db\n"
        "  db:\n    image: postgres:16\n")
    (place / "README.md").write_text("# Shop\n\nA shop.\n")
    return place


def with_recorded(place: Path) -> Path:
    (place / ".hps").mkdir(exist_ok=True)
    (place / ".hps" / "runs.json").write_text(json.dumps({"runs": [{
        "title": "Pay an order", "test": "tests/test_orders.py::test_pay",
        "end": "The order is marked paid.",
        "steps": [
            {"from": "web", "to": "core", "calls": [["pay_order", "with an id", "src/web/routes.py", 8]]},
            {"from": "core", "to": "core", "calls": [["pay", "marks it paid", "src/core/service.py", 5]]},
            {"from": "core", "to": "web", "calls": [["pay", "now paid", "src/core/service.py", 5]]},
        ],
    }, {
        "title": "Made up", "test": "tests/none.py", "end": "Should be dropped.",
        "steps": [{"from": "nowhere", "to": "core", "calls": [["x", "y", "src/core/service.py", 5]]}],
    }, {
        "title": "Bad line", "test": "tests/none.py", "end": "Should be dropped.",
        "steps": [{"from": "web", "to": "core", "calls": [["x", "y", "src/core/service.py", 9999]]}],
    }]}))
    return place


def test_every_new_drawing_is_built_from_the_projects_own_files(tmp_path):
    place = with_recorded(shop(tmp_path))
    data, pid = _atlas(place)
    graphs = {g["id"]: g for g in data["drawn"][pid]["graphs"]}

    # recorded runs: only the valid run survives, and only calls that name a real line of a real file
    flows = data["flows"][pid]
    assert [flow["title"] for flow in flows] == ["Pay an order"]
    assert data["drawn"][pid]["tests"] == 1
    assert flows[0]["steps"][0]["calls"] == [["pay_order", "with an id", "src/web/routes.py", 8]]

    # states: the three allowed values and the two moves the code makes, with their own lines as proof
    states = [g for gid, g in graphs.items() if gid.startswith("states:")]
    assert [g["id"] for g in states] == ["states:orders.status"]
    sheet = states[0]
    assert {n["name"] for n in sheet["nodes"] if n["kind"] == "state"} == {"new", "paid", "shipped"}
    assert any(n["kind"] == "start" for n in sheet["nodes"])
    moves = {(e["a"], e["b"]) for e in sheet["edges"] if e["how"] == "seen"}
    assert ("new", "paid") in moves and ("paid", "shipped") in moves
    for edge in sheet["edges"]:
        for file, line, text in edge["proof"]:
            assert (place / file).read_text().splitlines()[line - 1].strip() == text

    # events: sent, carried fields, and who listens; the one nobody listens to is marked quiet
    events = graphs["events"]
    by_name = {n["name"]: n for n in events["nodes"] if n["kind"] == "event"}
    assert by_name["order.paid"]["carries"] == ["order", "total"] and by_name["order.paid"]["quiet"] is False
    assert by_name["order.silent"]["quiet"] is True
    hears = [e for e in events["edges"] if e["how"] == "hears"]
    assert any(e["a"] == "event:order.paid" and e["b"] == "to:web" for e in hears)
    assert not any(e["a"] == "event:order.silent" for e in hears if e["how"] == "hears")

    # API and data: the order route reaches the UPDATE through pay(), the item route the SELECT through count()
    api = data["drawn"][pid]["api"]
    groups = {g["name"]: g for g in api["groups"]}
    assert groups["orders"]["data"].get("orders") == "U"
    assert groups["items"]["data"].get("items") == "R"
    assert "health" not in groups, "a route whose code names no table is not a data group"
    assert api["seen"] == 2

    # deployment: the two compose services on the declared host, with depends_on as a startup arrow
    runs = graphs["runs"]
    names = {n["name"] for n in runs["nodes"]}
    assert {"web", "db"} <= names
    assert any(n["name"] == "web" and "8000" in " ".join(n.get("binding") or []) for n in runs["nodes"])
    assert any(e["a"] == "svc:db" and e["b"] == "svc:web" and e["says"] == "starts first" for e in runs["edges"])
    assert any(f["id"] == "host" and "Docker host" in f["label"] for f in runs["frames"])

    for graph in data["drawn"][pid]["graphs"]:
        for node in graph["nodes"]:
            assert "x" in node and node["w"] > 0 and node["h"] > 0, f"{graph['id']} / {node['id']}"
            for file, line, text in node.get("proof", []):
                assert (place / file).read_text().splitlines()[line - 1].strip() == text


def test_a_project_without_evidence_has_genuine_no_data_views(tmp_path):
    place = tmp_path / "bare"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "app.py").write_text("def run():\n    return 1\n")
    (place / "README.md").write_text("# Bare\n")
    data, pid = _atlas(place)
    graphs = {g["id"] for g in data["drawn"][pid]["graphs"]}
    assert not any(gid.startswith("states:") for gid in graphs)
    assert "events" not in graphs and "runs" not in graphs and not any(gid.startswith("build") for gid in graphs)
    assert data["flows"][pid] == []
    assert data["drawn"][pid]["api"]["seen"] == 0 and data["drawn"][pid]["api"]["groups"] == []


def test_a_recorded_run_with_a_bad_file_is_not_read(tmp_path):
    place = shop(tmp_path)
    (place / ".hps").mkdir()
    (place / ".hps" / "runs.json").write_text(json.dumps({"runs": [{
        "title": "Escape", "test": "t", "end": "e",
        "steps": [{"from": "web", "to": "core", "calls": [["x", "y", "../outside.py", 1]]}]}]}))
    data, pid = _atlas(place)
    assert data["flows"][pid] == []


def test_a_systemd_unit_is_read_as_a_running_piece(tmp_path):
    place = tmp_path / "svc"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "app.py").write_text("def run():\n    return 1\n")
    (place / "shop.service").write_text("[Unit]\nDescription=Shop worker\n[Service]\nExecStart=/usr/bin/shop serve\n")
    (place / "README.md").write_text("# Svc\n")
    data, pid = _atlas(place)
    runs = next(g for g in data["drawn"][pid]["graphs"] if g["id"] == "runs")
    node = next(n for n in runs["nodes"] if n["id"] == "unit:0")
    assert node["name"] == "Shop worker" and node["tech"] == "/usr/bin/shop serve"
    assert any(f["label"] == "shop.service" for f in runs["frames"])
