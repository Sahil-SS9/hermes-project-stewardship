"""Round 8 project map: coverage, views, component lens, deployment layers, pipeline trail and favourites.

Every fact is read from a project's own folder; these tests pin the new models on disposable fixtures
of different shapes and check the evidence each one keeps.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from hermes_project_stewardship.persistence.store import Store
from hermes_project_stewardship.projectmap import reader as reader_mod
from hermes_project_stewardship.projectmap.atlas import atlas
from hermes_project_stewardship.projectmap.atlas_tech import table_facts
from hermes_project_stewardship.projectmap.errors import MapError, NotThere
from hermes_project_stewardship.projectmap.favourites import DRAWINGS, StoredFavourites
from hermes_project_stewardship.projectmap.service import ProjectMap, _project_id


class FakeBoard:
    def tasks(self, limit: int = 200):
        return []


def _atlas(place: Path):
    service = ProjectMap(lambda: [str(place)], board=FakeBoard(),
                         favourites=None)
    pid = _project_id(str(place))
    data = atlas(service, pid)
    return data, pid, service


def _graphs(data, pid):
    return {g["id"]: g for g in data["drawn"][pid]["graphs"]}


# ---- R8-01: coverage, limits, views and test-schema protection ------------------------------- #


def test_the_reader_reconciles_files_tracked_readers_limits_and_exclusions(tmp_path):
    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "app.py").write_text("def run():\n    return 1\n")
    (place / "docs").mkdir()
    (place / "docs" / "guide.md").write_text("# Guide\n")
    (place / ".env").write_text("SECRET=SYNTHETIC-MARKER-4b12\n")  # secret: left alone
    (place / "key.pem").write_text("not a real key\n")  # secret extension
    (place / "notes.unknownext").write_text("x\n")  # unsupported
    (place / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)  # binary
    (place / "big.py").write_text("x" * (reader_mod.MAX_FILE_BYTES + 1))  # too large
    (place / ".hidden.py").write_text("x = 1\n")  # hidden
    out = reader_mod.read(str(place))
    assert out.ok
    cov = out.coverage
    assert cov["source"] == "folder"
    excluded = cov["excluded"]
    assert excluded["secret"] == 2 and excluded["unsupported"] == 1 and excluded["binary"] == 1
    assert excluded["too_large"] == 1 and excluded["hidden"] == 1
    assert cov["tracked"] == cov["readable"] + sum(excluded.values()), "every file found is accounted for"
    assert cov["read"] == cov["readable"]
    assert cov["unread"] == 0
    assert sorted(one.path for one in out.files) == ["docs/guide.md", "src/core/app.py"]
    assert all(item["why"] != "" for item in out.skipped)


def test_the_file_limit_takes_whole_groups_application_source_first():
    class Out:
        truncated = None

    out = Out()
    inventory = [
        {"path": "tests/test_a.py", "bytes": 1}, {"path": "apps/desktop/a.ts", "bytes": 1},
        {"path": "agent/core.py", "bytes": 1}, {"path": "run_agent.py", "bytes": 1},
        {"path": ".github/workflows/ci.yml", "bytes": 1},
    ]
    old = reader_mod.MAX_FILES
    reader_mod.MAX_FILES = 3
    try:
        chosen = reader_mod._choose(inventory, out)
    finally:
        reader_mod.MAX_FILES = old
    assert [one["path"] for one in chosen] == [".github/workflows/ci.yml", "run_agent.py", "agent/core.py"]
    assert out.truncated == "files"
    assert all(not one["path"].startswith(("tests/", "apps/")) for one in chosen), "later groups wait whole"


def test_database_views_and_virtual_tables_are_read_and_test_schemas_do_not_masquerade(tmp_path):
    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "schema.py").write_text(
        'DDL = """\n'
        "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);\n"
        "CREATE VIEW items_named AS SELECT id, name AS label FROM items;\n"
        "CREATE VIRTUAL TABLE items_search USING fts5(content, tokenize='porter');\n"
        '"""\n')
    (place / "tests").mkdir()
    (place / "tests" / "test_schema.py").write_text(
        'DDL = """\n'
        "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, colour TEXT, size TEXT, shape TEXT);\n"
        "CREATE TABLE test_only (id INTEGER PRIMARY KEY);\n"
        "CREATE VIEW test_view AS SELECT id FROM test_only;\n"
        '"""\n')
    (place / "README.md").write_text("# Shop\n")
    read = reader_mod.read(str(place))
    tables = {row["name"]: row for row in table_facts(read)}
    assert "items" in tables and tables["items"]["file"] == "src/core/schema.py"
    assert len(tables["items"]["columns"]) == 2, "the production declaration, not the test's wider fixture"
    assert "test_only" not in tables and "test_view" not in tables
    view = tables["items_named"]
    assert view["kind"] == "view" and view["file"] == "src/core/schema.py"
    assert [c["name"] for c in view["columns"]] == ["id", "label"]
    assert view["reads"] == ["items"]
    assert tables["items_search"]["kind"] == "virtual"
    assert [c["name"] for c in tables["items_search"]["columns"]] == ["content"]
    data, pid, _ = _atlas(place)
    tech_tables = {t["name"]: t for t in data["tech"][pid]["tables"]}
    assert tech_tables["items_named"]["kind"] == "view"
    assert tech_tables["items"]["kind"] == "table"
    logical = _graphs(data, pid)["logical"]
    logical_names = {n["name"] for n in logical["nodes"]}
    assert "items_named" in logical_names, "a view is drawn beside the tables it reads"
    assert "items_search" in logical_names, "a virtual table is drawn beside the tables"


# ---- R8-03: Components C Lens --------------------------------------------------------------- #


def _composition_project(root: Path) -> Path:
    place = root / "engine"
    for folder in ("agent", "gateway", "hermes_cli", "tests"):
        (place / folder).mkdir(parents=True)
    (place / "agent" / "__init__.py").write_text('"""Agent internals."""\n')
    for letter in "ABCDE":
        (place / "agent" / f"base_{letter.lower()}.py").write_text(
            f'"""Capability {letter} for the Coordinator."""\n\nclass Base{letter}:\n    pass\n')
    (place / "agent" / "tools.py").write_text('"""Tool schemas."""\n\ndef get_toolset():\n    return 1\n')
    (place / "run_core.py").write_text(
        "from __future__ import annotations\n"
        "from agent.base_a import BaseA\nfrom agent.base_b import BaseB\n"
        "from agent.base_c import BaseC\nfrom agent.base_d import BaseD\n"
        "from agent.base_e import BaseE\nfrom agent.tools import get_toolset\n\n"
        'class Coordinator(BaseA, BaseB, BaseC, BaseD, BaseE):\n'
        '    """Coordinates the capabilities below."""\n\n'
        "    def run(self):\n        return get_toolset()\n")
    (place / "hermes_cli" / "__init__.py").write_text('"""Command line."""\n')
    (place / "hermes_cli" / "util.py").write_text('"""CLI helper."""\n\ndef helper():\n    return 1\n')
    (place / "hermes_cli" / "main.py").write_text("from hermes_cli.util import helper\n\ndef main():\n    return helper()\n")
    (place / "gateway" / "__init__.py").write_text('"""Gateway."""\n')
    (place / "gateway" / "turn.py").write_text(
        '"""Turn handler."""\nfrom run_core import Coordinator\nfrom hermes_cli.util import helper\n\n'
        'def handle():\n    return Coordinator(), helper()\n')
    (place / "tests" / "test_it.py").write_text("class TestThing:\n    pass\n")
    (place / "README.md").write_text("# Engine\n")
    return place


def test_components_lens_shows_the_composition_core_tests_apart_and_internal_packages_resolved(tmp_path):
    place = _composition_project(tmp_path)
    data, pid, _ = _atlas(place)
    graphs = _graphs(data, pid)
    lens = graphs["parts"]
    assert lens["how"] == "lens" and lens["boundary"].endswith("core / Python")
    assert lens["hub"] == "class:Coordinator"
    names = {n["name"] for n in lens["nodes"]}
    assert {"gateway", "Coordinator"} <= names
    assert not any(name in names for name in ("tests", "test_it.py", "TestThing", "test_it"))
    # Default: hub + nearest importer + four capabilities; Show all: every base class
    assert sum(1 for n in lens["nodes"] if n.get("role") == "hub") == 1
    assert any(e["how"] == "imports" and e["b"] == "class:Coordinator" for e in lens["edges"])
    includes = [e for e in lens["edges"] if e["how"] == "includes"]
    assert 1 <= len(includes) <= 4
    assert any(any(p[0] == "run_core.py" and "class Coordinator" in p[2] for p in e["proof"]) for e in includes)
    importer = next(e for e in lens["edges"] if e["how"] == "imports")
    assert any(p[0] == "gateway/turn.py" and p[1] == 2 for p in importer["proof"])
    assert "parts:all" in graphs, "Show all is a second, wider sheet with every capability"
    all_nodes = {n["name"] for n in graphs["parts:all"]["nodes"]}
    assert {"Coordinator", "BaseA", "BaseB", "BaseC", "BaseD", "BaseE", "gateway"} <= all_nodes
    assert len(graphs["parts:all"]["nodes"]) == 7
    assert all(("x" in n and n["w"] > 0 and n["h"] > 0) for n in graphs["parts:all"]["nodes"])
    # __future__ and the project's own packages are not outside services
    context = graphs["context"]
    systems = {n["name"] for n in context["nodes"] if n["kind"] == "system"}
    assert not ({"__future__", "agent", "gateway", "hermes_cli"} & systems)
    # gateway -> hermes_cli resolves inside the project
    uses = data["tech"][pid]["files"]["gateway/turn.py"]["uses"]
    assert any(one[0] == "hermes_cli/util.py" for one in uses)
    assert any(one[0] == "run_core.py" for one in uses)
    # every proof stands at the line it names
    for graph in (lens, graphs["parts:all"]):
        for holder in list(graph["nodes"]) + list(graph["edges"]):
            for file, line, text in holder.get("proof") or []:
                assert (place / file).read_text().splitlines()[line - 1].strip() == text, (file, line)


# ---- R8-04: Deployment B Layers ------------------------------------------------------------- #


def _compose_project(root: Path) -> Path:
    place = root / "stack"
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    (place / "docker-compose.yml").write_text(
        "services:\n"
        "  gateway:\n    image: hermes-agent\n    container_name: hermes\n    network_mode: host\n"
        "    volumes:\n      - ~/.hermes:/opt/data\n    command: [\"gateway\", \"run\"]\n"
        "  dashboard:\n    image: hermes-agent\n    container_name: hermes-dashboard\n    network_mode: host\n"
        "    depends_on:\n      - gateway\n    volumes:\n      - ~/.hermes:/opt/data\n"
        "    command: [\"dashboard\", \"--host\", \"127.0.0.1\", \"--no-open\"]\n")
    (place / "README.md").write_text("# Stack\n")
    return place


def test_deployment_layers_show_declared_compose_topology_bindings_and_shared_storage(tmp_path):
    place = _compose_project(tmp_path)
    data, pid, service = _atlas(place)
    runs = _graphs(data, pid)["runs"]
    assert runs["how"] == "layers" and runs["declared"] is True and runs["observed"] is False
    assert "Docker host" in runs["frames"][0]["label"] and "host network" in runs["frames"][0]["label"]
    by_name = {n["name"]: n for n in runs["nodes"]}
    assert set(by_name) == {"gateway", "dashboard", "Shared folder"}
    assert by_name["gateway"]["tech"] == "hermes"
    assert "host network" in by_name["gateway"]["binding"]
    assert "host network" in by_name["dashboard"]["binding"] and "127.0.0.1 only" in by_name["dashboard"]["binding"]
    assert by_name["Shared folder"]["tech"] == "~/.hermes"
    assert "Both containers mount the same host folder at /opt/data." == by_name["Shared folder"]["what"]
    dep = next(e for e in runs["edges"] if e["how"] == "needs")
    assert dep["a"] == "svc:gateway" and dep["b"] == "svc:dashboard" and dep["says"] == "starts first"
    mounts = [e for e in runs["edges"] if e["how"] == "mount"]
    assert len(mounts) == 2 and all(e["b"] == "vol:~/.hermes" for e in mounts)
    # every proof stands where it says
    for holder in runs["nodes"] + runs["edges"]:
        for file, line, text in holder.get("proof") or []:
            assert (place / file).read_text().splitlines()[line - 1].strip() == text, (file, line)

    # An optional recorded observation is shown beside the declaration, never as live status
    (place / ".hps").mkdir()
    (place / ".hps" / "deployment.json").write_text(
        '{"services": [{"name": "gateway", "state": "running", "health": "healthy"}]}')
    data2, pid2, _ = _atlas(place)
    runs2 = _graphs(data2, pid2)["runs"]
    assert runs2["observed"] is True
    gw = next(n for n in runs2["nodes"] if n["id"] == "svc:gateway")
    assert gw["observed"] is True and gw["observed_state"]["state"] == "running"
    assert any("observed: running" in b for b in gw["binding"])
    assert next(n for n in runs2["nodes"] if n["id"] == "svc:dashboard")["observed"] is False


def test_a_compose_project_with_no_recorded_run_still_draws_declared_topology(tmp_path):
    place = _compose_project(tmp_path)
    data, pid, _ = _atlas(place)
    runs = _graphs(data, pid)["runs"]
    assert runs["observed"] is False and runs["declared"] is True
    assert len(runs["nodes"]) == 3 and runs["edges"]


def test_editing_an_input_file_changes_the_drawn_topology(tmp_path):
    place = _compose_project(tmp_path)
    data, pid, _ = _atlas(place)
    assert len(_graphs(data, pid)["runs"]["nodes"]) == 3
    compose = place / "docker-compose.yml"
    compose.write_text(compose.read_text() + (
        "  cache:\n    image: redis:7\n    depends_on:\n      - gateway\n"))
    data2, pid2, _ = _atlas(place)
    runs2 = _graphs(data2, pid2)["runs"]
    names2 = {n["name"] for n in runs2["nodes"]}
    assert "cache" in names2 and len(runs2["nodes"]) == 4
    assert any(e["a"] == "svc:gateway" and e["b"] == "svc:cache" for e in runs2["edges"]), "the new startup edge follows the file"


def test_a_project_with_import_cycles_draws_each_direction_and_keeps_its_proofs(tmp_path):
    place = tmp_path / "cycle"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "docs").mkdir(parents=True)
    (place / "src" / "core" / "__init__.py").write_text("")
    (place / "src" / "core" / "a.py").write_text("from . import b\n\ndef use_b():\n    return b.go()\n")
    (place / "src" / "core" / "b.py").write_text("from . import a\n\ndef go():\n    return 1\n\ndef back():\n    return a.use_b()\n")
    (place / "src" / "docs" / "guide.py").write_text("from core.a import use_b\n\ndef start():\n    return use_b()\n")
    (place / "README.md").write_text("# Cycle\n")
    data, pid, _ = _atlas(place)
    parts = _graphs(data, pid)["parts"]
    assert parts["how"] == "lens" and parts["nodes"]
    assert len(parts["edges"]) >= 2
    assert all(e.get("proof") for e in parts["edges"])
    for holder in list(parts["nodes"]) + list(parts["edges"]):
        for file, line, text in holder.get("proof") or []:
            assert (place / file).read_text().splitlines()[line - 1].strip() == text, (file, line)


# ---- R8-05: Pipeline A Trail ---------------------------------------------------------------- #


def _workflow_project(root: Path) -> Path:
    place = root / "pipeline"
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    (place / ".github" / "workflows").mkdir(parents=True)
    (place / ".github" / "workflows" / "docker.yml").write_text(
        "name: Docker Build, Test, and Publish\n"
        "on:\n  pull_request:\n  push:\n    branches: [main]\n  workflow_call:\n    inputs:\n      release-phase:\n        type: string\n"
        "jobs:\n"
        "  mode:\n    name: Decide whether to build\n    runs-on: ubuntu-latest\n    steps:\n      - name: Resolve phase\n"
        "  build:\n    name: Build and test image\n    needs: [mode]\n"
        "    strategy:\n      matrix:\n        arch: [amd64, arm64]\n        variant: [slim, desktop]\n"
        "    steps:\n      - name: Build image\n      - name: Run docker integration tests\n"
        "  publish:\n    name: Publish by digest\n    needs: [mode, build]\n"
        "    if: github.event_name == 'push' && github.ref == 'refs/heads/main'\n"
        "    steps:\n      - name: Push by digest\n"
        "  merge:\n    name: Merge tags\n    needs: [mode, publish]\n"
        "    if: github.event_name == 'push' && github.ref == 'refs/heads/main'\n"
        "    steps:\n      - name: Assemble manifest list\n"
        "  release-publish:\n    name: Publish tested image\n"
        "    if: inputs.release-phase == 'publish'\n    needs: [mode]\n"
        "    steps:\n      - name: Push version tags\n")
    (place / "README.md").write_text("# Pipeline\n")
    return place


def test_pipeline_trail_draws_jobs_real_needs_edges_matrix_branches_and_release_split(tmp_path):
    place = _workflow_project(tmp_path)
    data, pid, _ = _atlas(place)
    graphs = _graphs(data, pid)
    mains = [g for g in graphs.values() if g["id"].startswith("build:") and not g.get("all_jobs")]
    assert len(mains) == 1
    main = mains[0]
    assert main["workflow"] == ".github/workflows/docker.yml" and main["primary"] is True
    assert main["starts"] == ["every pull request", "every push to main", "when another workflow calls it"]
    names = [n["name"] for n in main["nodes"]]
    assert {"mode", "Slim · AMD64", "Slim · ARM64", "Desktop · AMD64", "Desktop · ARM64", "publish", "merge"} <= set(names)
    assert all(n["kind"] == "job" for n in main["nodes"]), "steps belong inside jobs, not as nodes"
    ids = {n["id"] for n in main["nodes"]}
    needs = {(e["a"], e["b"]) for e in main["edges"]}
    assert ("mode", "publish") in needs and ("mode", "merge") in needs
    build_ids = [n["id"] for n in main["nodes"] if "::" in n["id"]]
    assert len(build_ids) == 4
    assert all((b, "publish") in needs for b in build_ids)
    assert all(("mode", b) in needs for b in build_ids)
    assert ("publish", "merge") in needs
    assert all(e["how"] == "needs" and e["proof"] for e in main["edges"])
    build = next(n for n in main["nodes"] if n["id"].startswith("build::"))
    assert "Run docker integration tests" in build["steps"], "steps live inside the job"
    publish = next(n for n in main["nodes"] if n["id"] == "publish")
    assert publish["path"] == "main" and "push to main" in publish["path_words"]
    assert "Pull requests stop" in main["note"]
    assert main["release_count"] == 1 and "release-publish" not in ids
    all_sheet = graphs[f"{main['id']}:all"]
    assert "release-publish" in {n["id"] for n in all_sheet["nodes"]}
    assert any(e["b"] == "release-publish" for e in all_sheet["edges"])
    # proof lines stand in the workflow file at the named line
    for edge in main["edges"]:
        for file, line, text in edge["proof"]:
            assert (place / file).read_text().splitlines()[line - 1].strip() == text, (file, line)


# ---- R8-06: Favourites ---------------------------------------------------------------------- #


def _tiny_project(root: Path) -> Path:
    place = root / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "app.py").write_text("def run():\n    return 1\n")
    (place / "README.md").write_text("# Shop\n")
    return place


def test_favourites_are_stable_ids_per_person_and_project_audited_and_never_in_the_folder(tmp_path):
    place = _tiny_project(tmp_path)
    pid = _project_id(str(place))
    other_pid = "another-project"
    before = {str(p.relative_to(place)): p.read_bytes() for p in sorted(place.rglob("*")) if p.is_file()}
    store = Store(tmp_path / "fav.sqlite")
    try:
        favs = StoredFavourites(store)
        assert favs.list(pid, "sahil") == []
        assert favs.set(pid, "parts", True, user="sahil", actor="sahil") == ["parts"]
        assert favs.set(pid, "simple", True, user="sahil", actor="sahil") == ["parts", "simple"]
        assert favs.list(pid, "sahil") == ["parts", "simple"]
        assert favs.list(pid, "someone-else") == [], "stars are per person"
        assert favs.list(other_pid, "sahil") == [], "stars are per project"
        favs.set(other_pid, "context", True, user="sahil", actor="sahil")
        assert favs.list(pid, "sahil") == ["parts", "simple"]
        assert favs.list(other_pid, "sahil") == ["context"]
        with pytest.raises(ValueError):
            favs.set(pid, "not-a-drawing", True, user="sahil", actor="sahil")
        assert favs.set(pid, "parts", False, user="sahil", actor="sahil") == ["simple"], "removal works"
        actions = [row[0] for row in store._conn.execute(
            "SELECT action FROM stewardship_audit_log ORDER BY id")]
        assert "project_map.favourite.set" in actions
        assert set(DRAWINGS) >= {"simple", "parts", "runs", "build", "docs"}
    finally:
        store.close()
    reopened = Store(tmp_path / "fav.sqlite")
    try:
        assert StoredFavourites(reopened).list(pid, "sahil") == ["simple"], "survives reopening the store"
    finally:
        reopened.close()
    assert before == {str(p.relative_to(place)): p.read_bytes() for p in sorted(place.rglob("*")) if p.is_file()}
    assert not (place / ".project-map.json").exists()


def test_the_service_favourites_route_shape_and_refusals(tmp_path):
    place = _tiny_project(tmp_path)
    pid = _project_id(str(place))
    store = Store(tmp_path / "fav.sqlite")
    try:
        service = ProjectMap(lambda: [str(place)], board=FakeBoard(), favourites=StoredFavourites(store))
        assert service.favourites(pid, "sahil")["favourites"] == []
        saved = service.set_favourite(pid, drawing="simple", starred=True, user="sahil", by="sahil")
        assert saved["favourites"] == ["simple"] and saved["starred"] is True
        assert service.favourites(pid, "sahil")["favourites"] == ["simple"]
        with pytest.raises(MapError):
            service.set_favourite(pid, drawing="nope", starred=True, user="sahil", by="sahil")
        with pytest.raises(NotThere):
            service.favourites("missing", "sahil")
        with pytest.raises(NotThere):
            service.set_favourite("missing", drawing="simple", starred=True, user="sahil", by="sahil")
    finally:
        store.close()
    # no store: reads are empty, writes say so plainly instead of pretending
    plain = ProjectMap(lambda: [str(place)], board=FakeBoard())
    assert plain.favourites(pid, "sahil")["favourites"] == []
    with pytest.raises(MapError):
        plain.set_favourite(pid, drawing="simple", starred=True, user="sahil", by="sahil")
