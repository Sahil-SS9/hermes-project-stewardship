"""Round 8 follow-up: large-project coverage in bounded batches, workflow matrix truth, and a third shape.

R8-01: files the 6,000-file core selection leaves out are analysed in bounded batches; coverage counts
tracked, excluded, read and remaining apart from the reading window's own 24 MB code bound.
R8-05: matrix include/exclude, needs, branches, joins and conditions read as GitHub Actions declares them.
"""
from __future__ import annotations

from pathlib import Path

from hermes_project_stewardship.projectmap import atlas as atlas_mod
from hermes_project_stewardship.projectmap import reader as reader_mod
from hermes_project_stewardship.projectmap.atlas import atlas
from hermes_project_stewardship.projectmap.service import ProjectMap, _project_id


class FakeBoard:
    def tasks(self, limit: int = 200):
        return []


def _atlas(place: Path):
    service = ProjectMap(lambda: [str(place)], board=FakeBoard())
    pid = _project_id(str(place))
    return atlas(service, pid), pid, service


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _graphs(data, pid):
    return {g["id"]: g for g in data["drawn"][pid]["graphs"]}


def _project_with_rest(place: Path, rest: int = 5) -> None:
    """A project whose application source is two files and whose tests (the rest) are `rest` files."""
    _write(place / "src" / "core" / "app.py", "from src.core.util import helper\n\ndef run():\n    return helper()\n")
    _write(place / "src" / "core" / "util.py", "def helper():\n    return 1\n")
    for n in range(rest):
        _write(place / "tests" / f"test_{n}.py",
               f"from src.core.app import run\n\ndef test_{n}():\n    assert run()\n")


# ---- R8-01: bounded batches extend coverage past the core selection ---------------------------------- #


def test_files_beyond_the_core_cap_are_analysed_in_bounded_batches(tmp_path, monkeypatch):
    place = tmp_path / "proj"
    _project_with_rest(place, rest=5)
    monkeypatch.setattr(reader_mod, "MAX_FILES", 2)    # the core takes the two source files only
    monkeypatch.setattr(reader_mod, "BATCH_FILES", 2)  # five tests, in batches of two: 2 + 2 + 1
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["source"] == "folder"
    assert cov["readable"] == 7 and cov["tracked"] == 7
    assert cov["core"] == 2
    assert cov["read"] == 7 and cov["unread"] == 0 and cov["remaining"] == 0
    assert cov["truncated"] is None and cov["remaining_reason"] is None
    assert cov["batch"]["count"] == 3
    assert cov["batch"]["files"] == 2
    assert sorted(one.path for one in out.files) == sorted([
        "src/core/app.py", "src/core/util.py", *[f"tests/test_{n}.py" for n in range(5)]])
    # The facts of a file past the core are kept: its import is there to resolve.
    tests_file = next(one for one in out.files if one.path == "tests/test_0.py")
    assert tests_file.imports and tests_file.imports[0]["to"] == "src.core.app"
    # Only the core's text is kept in memory; the batches were let go.
    assert set(out.texts) == {"src/core/app.py", "src/core/util.py"}


def test_a_file_past_the_old_cutoff_changes_a_real_diagram_when_edited(tmp_path, monkeypatch):
    place = tmp_path / "proj"
    _write(place / "src" / "core" / "app.py", "def run():\n    return 1\n")
    _write(place / "src" / "core" / "util.py", "def helper():\n    return 1\n")
    _write(place / "tests" / "test_0.py", "def test_0():\n    assert True\n")
    monkeypatch.setattr(reader_mod, "MAX_FILES", 1)  # src/core/app.py is the core; util.py and the test are rest
    before, pid, _ = _atlas(place)
    simple_before = before["projects"][0]
    graphs_before = _graphs(before, pid)
    link_rows_before = {(row["a"], row["b"]): row["n"] for row in simple_before["links"]}
    assert ("tests", "core") not in link_rows_before, "the test file does not import the app yet"

    # The edit is in tests/test_0.py: a file the 6,000-file core left out.
    _write(place / "tests" / "test_0.py",
           "from src.core.app import run\nfrom src.core.util import helper\n\ndef test_0():\n    assert run() == helper()\n")
    after, pid2, _ = _atlas(place)
    simple_after = after["projects"][0]
    graphs_after = _graphs(after, pid2)
    link_rows_after = {(row["a"], row["b"]): row["n"] for row in simple_after["links"]}
    assert link_rows_after.get(("tests", "core"), 0) == 2, "the edited rest file's imports are in the map"
    assert simple_before["story"] != simple_after["story"]
    assert graphs_after["parts"] != graphs_before["parts"], "the parts drawing follows the edited file"
    assert simple_after["coverage"]["read"] == simple_after["coverage"]["readable"]
    assert "0 readable files were not analysed" not in simple_after["story"]


def test_the_analysis_bounds_leave_the_rest_counted_and_said(tmp_path, monkeypatch):
    place = tmp_path / "proj"
    _project_with_rest(place, rest=5)
    monkeypatch.setattr(reader_mod, "MAX_FILES", 2)
    monkeypatch.setattr(reader_mod, "BATCH_FILES", 2)
    monkeypatch.setattr(reader_mod, "MAX_ANALYSED_FILES", 4)  # core 2 + one batch of 2
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["read"] == 4 and cov["unread"] == 3 and cov["remaining"] == 3
    assert cov["batch"]["count"] == 1
    assert cov["truncated"] == "files" and cov["remaining_reason"] == "files"
    data, _, _ = _atlas(place)
    story = data["projects"][0]["story"]
    assert "3 readable files were not analysed" in story
    assert "the file bound" in story
    assert "7 files: 7 readable, 4 analysed" in story


def test_the_analysis_byte_bound_stops_before_a_batch_that_does_not_fit(tmp_path, monkeypatch):
    place = tmp_path / "proj"
    _project_with_rest(place, rest=4)
    size = (place / "tests" / "test_0.py").stat().st_size
    monkeypatch.setattr(reader_mod, "MAX_FILES", 2)
    monkeypatch.setattr(reader_mod, "BATCH_FILES", 2)
    core_bytes = (place / "src" / "core" / "app.py").stat().st_size + (place / "src" / "core" / "util.py").stat().st_size
    monkeypatch.setattr(reader_mod, "MAX_ANALYSED_BYTES", core_bytes + size * 2)  # room for exactly one batch
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["read"] == 4 and cov["unread"] == 2
    assert cov["truncated"] == "bytes" and cov["remaining_reason"] == "bytes"
    assert cov["batch"]["count"] == 1


def test_the_batches_keep_the_secret_link_and_size_protections(tmp_path, monkeypatch):
    place = tmp_path / "proj"
    _project_with_rest(place, rest=2)
    _write(place / "tests" / ".env", "API_KEY=SYNTHETIC-MARKER-R8B\n")           # a secret in the rest
    _write(place / "tests" / "big.py", "x" * (reader_mod.MAX_FILE_BYTES + 1))    # too large, in the rest
    outside = tmp_path / "outside.txt"
    outside.write_text("not part of the project\n")
    (place / "tests" / "linked.txt").symlink_to(outside)                         # a link, in the rest
    monkeypatch.setattr(reader_mod, "MAX_FILES", 2)
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["excluded"]["secret"] == 1
    assert cov["excluded"]["too_large"] == 1
    assert cov["excluded"]["link"] == 1
    assert "tests/.env" not in {one.path for one in out.files}
    assert "tests/big.py" not in {one.path for one in out.files}
    assert "tests/linked.txt" not in {one.path for one in out.files}
    assert cov["read"] == 4  # the two core files and the two real tests only
    assert "SYNTHETIC-MARKER-R8B" not in repr(out.files)


def test_the_story_and_the_code_view_keep_their_bounds_apart(tmp_path):
    place = tmp_path / "proj"
    _project_with_rest(place, rest=3)
    data, pid, service = _atlas(place)
    simple = data["projects"][0]
    assert "5 files: 5 readable, 5 analysed" in simple["story"]
    assert simple["coverage"]["read"] == 5
    code = atlas_mod.atlas_code(service, pid)
    bounds = code["bounds"]
    assert bounds["limit_bytes"] == atlas_mod.CODE_BYTES
    assert bounds["files"] == 5 and bounds["left_out"] == 0
    assert set(code["files"]) == {one.path for one in reader_mod.read(str(place)).files}
    # The coverage bound and the code bound are separate facts, each with its own number.
    assert simple["coverage"]["batch"]["files"] == reader_mod.BATCH_FILES
    assert bounds["limit_bytes"] != simple["coverage"]["batch"]["bytes"]


# ---- R8-05: workflow matrix truth (include, exclude, bounds, conditions) ----------------------------- #


def _flow_project(root: Path, workflow: str) -> Path:
    place = root / "flow"
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    (place / ".github" / "workflows").mkdir(parents=True)
    (place / ".github" / "workflows" / "docker.yml").write_text(workflow)
    return place


_MERGE_WORKFLOW = """name: Docker
on: [push]
jobs:
  merge:
    name: Merge tags
    runs-on: ubuntu-latest
    strategy:
      matrix:
        include:
          - variant: slim
            suffix: ""
          - variant: desktop
            suffix: "-desktop"
    steps:
      - name: Assemble manifest
  publish:
    name: Publish
    needs: [merge]
    runs-on: ubuntu-latest
    steps:
      - name: Push
"""


def test_include_only_matrix_entries_become_the_legs_github_would_run(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod
    from hermes_project_stewardship.projectmap import atlas_tech

    place = _flow_project(tmp_path, _MERGE_WORKFLOW)
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    merge = next(job for job in facts[0]["jobs"] if job["id"] == "merge")
    assert merge["include_count"] == 2 and merge["exclude_count"] == 0
    parts = wf_mod.expand_job(merge)
    assert [one["label"] for one in parts] == ["Slim", "Desktop"]
    assert atlas_tech._matrix_combos(merge) == 2
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    main = [sheet for sheet in sheets if not sheet.get("all_jobs")][0]
    assert main["expanded"] == "merge"
    names = {node["name"] for node in main["nodes"]}
    assert {"Slim", "Desktop", "publish"} <= names
    legs = [node["id"] for node in main["nodes"] if node["id"].startswith("merge::")]
    assert len(legs) == 2
    needs = {(edge["a"], edge["b"]) for edge in main["edges"]}
    assert all((leg, "publish") in needs for leg in legs), "both merge legs feed publish"


def test_matrix_axes_with_include_and_exclude_follow_github(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    job = {"id": "build", "name": "Build", "matrix": {"os": ["linux", "macos"], "arch": ["amd64", "arm64"]},
           "include": [{"os": "linux", "runner": "big"}, {"os": "windows", "runner": "win"}],
           "exclude": [{"os": "macos", "arch": "amd64"}]}
    parts = wf_mod.expand_job(job)
    combos = [one["parts"] for one in parts]
    assert len(combos) == 4, "4 base combos, minus one exclude, plus one new include value"
    assert {"os": "macos", "arch": "amd64"} not in combos, "the excluded combination is gone"
    linux = [c for c in combos if c.get("os") == "linux"]
    assert all(c.get("runner") == "big" for c in linux), "an include adds keys to matching combos only"
    assert {"os": "windows", "runner": "win"} in combos, "an include that cannot match adds a combination"
    assert any(one["label"] == "Windows" for one in parts)


def test_an_oversized_matrix_is_counted_without_being_materialised():
    import time

    from hermes_project_stewardship.projectmap import workflows as wf_mod

    huge = {"id": "huge", "name": "Huge", "matrix": {f"axis{i}": [f"v{j}" for j in range(10)] for i in range(12)},
            "include": [], "exclude": []}
    started = time.monotonic()
    parts = wf_mod.expand_job(huge)
    assert time.monotonic() - started < 2.0, "the product is counted, never built"
    assert len(parts) == 1 and parts[0]["legs"] == 10 ** 12 and parts[0]["id"] == "huge"
    seven = {"id": "seven", "name": "Seven", "matrix": {"slice": list(range(7))}, "include": [], "exclude": []}
    assert wf_mod.expand_job(seven)[0]["legs"] == 7, "more than six legs stays one job with its count"
    six = {"id": "six", "name": "Six", "matrix": {"slice": list(range(6))}, "include": [], "exclude": []}
    assert len(wf_mod.expand_job(six)) == 6


def test_yaml_lite_reads_flow_mappings_in_list_items(tmp_path):
    from hermes_project_stewardship.projectmap import yaml_lite
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    doc = yaml_lite.parse("- { os: linux, runner: small }\n- { os: windows, runner: big }\n")
    assert doc == [{"os": "linux", "runner": "small"}, {"os": "windows", "runner": "big"}]
    flow = (
        "name: Legs\non: [push]\njobs:\n  legs:\n    runs-on: ubuntu-latest\n    strategy:\n      matrix:\n"
        "        include:\n"
        "          - { os: linux, runner: blacksmith-small }\n"
        "          - { os: macos, runner: mac }\n"
        "          - { os: windows, runner: win }\n"
        "    steps:\n      - name: Run\n"
    )
    place = _flow_project(tmp_path, flow)
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    legs = next(job for job in facts[0]["jobs"] if job["id"] == "legs")
    assert legs["include_count"] == 3
    assert legs["include"][0] == {"os": "linux", "runner": "blacksmith-small"}
    assert [one["label"] for one in wf_mod.expand_job(legs)] == ["Linux", "Macos", "Windows"]


def test_conditions_are_classified_from_their_own_words():
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    assert wf_mod._path_of("github.event_name == 'push' && github.ref == 'refs/heads/main'") == "main"
    assert wf_mod._path_of("github.ref == 'refs/heads/main'") == "main_ref"
    assert wf_mod._path_of("github.event_name == 'pull_request'") == "pr"
    assert wf_mod._path_of("github.event_name != 'pull_request' && github.event_name != 'pull_request_target'") == "not_pr"
    assert wf_mod._path_of("needs.mode.outputs.phase == 'publish'") == "release"
    assert wf_mod._path_of("always() && inputs.release-phase != ''") == "release"
    assert wf_mod._path_of("") == "any"
    assert wf_mod._path_of("needs.mode.result == 'success' && needs.mode.outputs.build == 'true'") == "any"
    assert wf_mod._path_of("github.ref == 'refs/heads/release' && github.event_name == 'push'") == "any", \
        "a push to another branch is not a push to main"


def test_the_opening_pipeline_is_the_workflow_that_runs_on_pull_requests(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod
    from hermes_project_stewardship.projectmap import atlas_tech

    place = tmp_path / "multi"
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    flows = place / ".github" / "workflows"
    flows.mkdir(parents=True)
    (flows / "docker.yml").write_text(
        "name: Docker\non:\n  pull_request:\n  push:\n    branches: [main]\njobs:\n"
        "  build:\n    runs-on: ubuntu-latest\n    strategy:\n      matrix:\n        arch: [amd64, arm64]\n"
        "    steps:\n      - name: Build\n"
        "  publish:\n    needs: [build]\n    runs-on: ubuntu-latest\n    steps:\n      - name: Push\n")
    (flows / "release.yml").write_text(
        "name: Release\non:\n  workflow_call:\njobs:\n"
        "  one:\n    runs-on: ubuntu-latest\n    steps:\n      - name: A\n"
        "  two:\n    needs: [one]\n    runs-on: ubuntu-latest\n    steps:\n      - name: B\n"
        "  three:\n    needs: [two]\n    runs-on: ubuntu-latest\n    steps:\n      - name: C\n"
        "  four:\n    needs: [three]\n    runs-on: ubuntu-latest\n    steps:\n      - name: D\n")
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    primary = [sheet for sheet in sheets if sheet.get("primary")]
    assert len(primary) == 1
    assert primary[0]["workflow"].endswith("docker.yml"), "the pull-request build opens, not a call-only release"
    release = next(sheet for sheet in sheets if sheet["workflow"].endswith("release.yml"))
    assert len(release["edges"]) > len(primary[0]["edges"]), "even though the release workflow has more needs edges"


def test_a_huge_matrix_job_draws_as_one_node_with_its_count(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod
    from hermes_project_stewardship.projectmap import atlas_tech

    axes = "\n".join(f"        a{i}: [v0, v1, v2, v3, v4, v5, v6, v7]" for i in range(6))
    workflow = (
        "name: Huge\non: [push]\njobs:\n  big:\n    runs-on: ubuntu-latest\n    strategy:\n      matrix:\n"
        + axes + "\n    steps:\n      - name: Run\n  after:\n    needs: [big]\n    runs-on: ubuntu-latest\n"
        "    steps:\n      - name: Done\n"
    )
    place = _flow_project(tmp_path, workflow)
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    big = next(job for job in facts[0]["jobs"] if job["id"] == "big")
    assert atlas_tech._matrix_combos(big) == 8 ** 6
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    node = next(n for n in sheets[0]["nodes"] if n["id"] == "big")
    assert node["legs"] == 8 ** 6 and sheets[0]["expanded"] == "", "too many legs to draw: one node, counted"
    assert len(sheets[0]["nodes"]) == 2


# ---- R8-07: a structurally different project (Rust, SQL, an include-only workflow) -------------------- #


def test_a_rust_sql_workflow_project_draws_its_own_shapes(tmp_path):
    place = tmp_path / "engine"
    (place / "crates" / "core" / "src").mkdir(parents=True)
    (place / "crates" / "core" / "Cargo.toml").write_text('[package]\nname = "core"\nversion = "0.1.0"\n')
    (place / "crates" / "core" / "src" / "lib.rs").write_text("mod util;\n\npub use crate::util::helper;\n")
    (place / "crates" / "core" / "src" / "util.rs").write_text("pub fn helper() -> u32 {\n    1\n}\n")
    (place / "modules").mkdir()
    (place / "modules" / "schema.sql").write_text(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL);\n"
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id));\n")
    (place / ".github" / "workflows").mkdir(parents=True)
    (place / ".github" / "workflows" / "platforms.yml").write_text(
        "name: platforms\non:\n  workflow_dispatch:\njobs:\n  test:\n    name: test\n"
        "    runs-on: ${{ matrix.os }}\n    strategy:\n      matrix:\n        include:\n"
        "          - { name: linux-x64, os: ubuntu-24.04 }\n"
        "          - { name: linux-arm64, os: ubuntu-24.04-arm }\n"
        "          - { name: windows-x64, os: windows-2025 }\n"
        "          - { name: macos-arm64, os: macos-15 }\n"
        "    steps:\n      - name: run tests\n")
    (place / "README.md").write_text("# Engine\nA small Rust engine.\n")
    data, pid, _ = _atlas(place)
    graphs = _graphs(data, pid)
    tables = {t["name"] for t in data["tech"][pid]["tables"]}
    assert {"users", "notes"} <= tables, "the SQL schema is read into the database drawings"
    assert "logical" in graphs and any(gid.startswith("physical:") for gid in graphs)
    sheet = graphs["build:platforms"]
    assert sheet["expanded"] == "test"
    assert [node["name"] for node in sheet["nodes"]] == ["Linux-x64", "Linux-arm64", "Windows-x64", "Macos-arm64"]
    assert sheet["nodes"][0]["proof"], "each branch keeps the line it came from"
    story = data["projects"][0]["story"]
    assert "readable" in story and "analysed" in story
    assert data["projects"][0]["coverage"]["unread"] == 0


# ---- R8-01 review corrections: the analysed byte bound holds before every item ----------------------- #


def _two_small_files(tmp_path: Path) -> Path:
    place = tmp_path / "tiny"
    place.mkdir()
    (place / "a.py").write_bytes(b"a = 1\n#\n")
    (place / "b.py").write_bytes(b"b = 2\n#\n")
    assert (place / "a.py").stat().st_size == 8 and (place / "b.py").stat().st_size == 8
    return place


def test_the_analysed_byte_limit_holds_before_accepting_the_first_item_of_a_batch(tmp_path, monkeypatch):
    place = _two_small_files(tmp_path)
    monkeypatch.setattr(reader_mod, "MAX_FILES", 1)            # two top-level files are one group: the core takes none
    monkeypatch.setattr(reader_mod, "MAX_ANALYSED_BYTES", 12)  # one 8-byte file fits; two do not
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["core"] == 0 and cov["read"] == 1
    assert cov["bytes"] == 8, "only the file that fitted is counted as read"
    assert cov["unread"] == 1 and cov["remaining"] == 1
    assert cov["truncated"] == "bytes" and cov["remaining_reason"] == "bytes"
    assert cov["batch"]["count"] == 1
    data, _, _ = _atlas(place)
    assert "were not analysed: the batches stopped at the byte bound" in data["projects"][0]["story"]


def test_the_analysed_byte_limit_fits_exactly_and_refuses_one_byte_over(tmp_path, monkeypatch):
    place = _two_small_files(tmp_path)
    monkeypatch.setattr(reader_mod, "MAX_FILES", 1)
    monkeypatch.setattr(reader_mod, "MAX_ANALYSED_BYTES", 16)  # exactly the two files
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["read"] == 2 and cov["bytes"] == 16
    assert cov["remaining"] == 0 and cov["remaining_reason"] is None and cov["truncated"] is None
    monkeypatch.setattr(reader_mod, "MAX_ANALYSED_BYTES", 15)  # one byte short
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["read"] == 1 and cov["bytes"] == 8
    assert cov["remaining"] == 1 and cov["remaining_reason"] == "bytes" and cov["truncated"] == "bytes"


def test_the_analysed_byte_limit_holds_across_the_core_read_too(tmp_path, monkeypatch):
    place = _two_small_files(tmp_path)
    monkeypatch.setattr(reader_mod, "MAX_FILES", 2)            # both files are the core selection
    monkeypatch.setattr(reader_mod, "MAX_ANALYSED_BYTES", 12)
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["core"] == 1 and cov["read"] == 1 and cov["bytes"] == 8
    assert cov["remaining"] == 1 and cov["remaining_reason"] == "bytes"


def test_a_file_that_grew_since_the_scan_cannot_pass_the_byte_bound(tmp_path, monkeypatch):
    place = _two_small_files(tmp_path)
    real = reader_mod.open_within

    def grown(folder, rel, *, limit=reader_mod.MAX_FILE_BYTES):
        data = real(folder, rel, limit=limit)
        return None if data is None else data + b"x"

    monkeypatch.setattr(reader_mod, "open_within", grown)
    monkeypatch.setattr(reader_mod, "MAX_FILES", 2)
    monkeypatch.setattr(reader_mod, "MAX_ANALYSED_BYTES", 16)  # the scan's 8 + 8 would fit exactly
    out = reader_mod.read(str(place))
    cov = out.coverage
    assert cov["read"] == 1 and cov["bytes"] == 9, "the bytes actually read are what the bound counts"
    assert cov["remaining"] == 1 and cov["remaining_reason"] == "bytes"


# ---- R8-05 review corrections: the whole matrix list counts, excludes first, honest unknowns ---------- #


def _include_workflow(place: Path, entries: int, job_if: str = "") -> None:
    rows = "\n".join(f"          - os: runner{n}" for n in range(entries))
    cond = f"    if: {job_if}\n" if job_if else ""
    (place / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (place / "src").mkdir(parents=True, exist_ok=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    (place / ".github" / "workflows" / "example.yml").write_text(
        "name: Example\non: [push, pull_request]\njobs:\n  example:\n    runs-on: ubuntu-latest\n"
        "    strategy:\n      matrix:\n        include:\n" + rows + "\n" + cond + "    steps:\n      - name: Run\n")


def test_a_matrix_longer_than_the_kept_rows_is_counted_and_expanded_from_the_whole_list(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod
    from hermes_project_stewardship.projectmap import atlas_tech

    place = tmp_path / "flow"
    _include_workflow(place, 25)
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    job = facts[0]["jobs"][0]
    assert job["include_count"] == 25
    assert len(job["include"]) == wf_mod.LIST_KEEP, "the rows the facts keep stay bounded"
    parts = wf_mod.expand_job(job)
    assert len(parts) == 1 and parts[0]["legs"] == 25, "every declared combination is counted, not just the kept rows"
    assert atlas_tech._matrix_combos(job) == 25
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    example = next(n for n in sheets[0]["nodes"] if n["id"] == "example")
    assert example["legs"] == 25


def test_excludes_beyond_the_kept_rows_are_applied_too(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    place = tmp_path / "flow"
    (place / ".github" / "workflows").mkdir(parents=True)
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    axes = ", ".join(f"w{n}" for n in range(30))
    drops = "\n".join(f"          - os: w{n}" for n in range(2, 30))
    (place / ".github" / "workflows" / "big.yml").write_text(
        "name: Big\non: [push]\njobs:\n  many:\n    runs-on: ubuntu-latest\n    strategy:\n      matrix:\n"
        f"        os: [{axes}]\n        exclude:\n{drops}\n    steps:\n      - name: Run\n")
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    job = facts[0]["jobs"][0]
    assert job["exclude_count"] == 28 and len(job["exclude"]) == wf_mod.LIST_KEEP
    parts = wf_mod.expand_job(job)
    assert [one["label"] for one in parts] == ["W0", "W1"], "all 28 excludes were applied, not the first 24"


def test_exclusions_apply_before_inclusions_so_an_explicitly_restored_leg_survives():
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    job = {"id": "build", "name": "Build", "matrix": {"os": ["linux", "win"]},
           "exclude": [{"os": "win"}], "include": [{"os": "win", "special": "yes"}]}
    plan = wf_mod.matrix_plan(job)
    assert plan["count"] == 2
    assert {"os": "linux"} in plan["combos"]
    assert {"os": "win", "special": "yes"} in plan["combos"], "an include entry can add back an excluded combination"
    assert len(wf_mod.expand_job(job)) == 2


def test_a_choice_between_push_and_pull_request_is_not_main_only(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod
    from hermes_project_stewardship.projectmap import atlas_tech

    condition = "github.event_name == 'push' || github.event_name == 'pull_request'"
    assert wf_mod._path_of(condition) == "any", "a job that also runs on pull requests is not main-only"
    assert wf_mod._path_of("github.event_name == 'push'") == "any", "a bare push does not say which branch"
    assert wf_mod._path_of("github.event_name == 'push' && github.ref == 'refs/heads/main'") == "main"
    assert wf_mod._path_of("github.event_name == 'pull_request'") == "pr"
    assert wf_mod._path_of("github.ref == 'refs/heads/main'") == "main_ref"
    assert wf_mod._path_of("github.event_name != 'pull_request'") == "not_pr"
    assert wf_mod._path_of("inputs.release-phase == 'publish'") == "release"
    assert wf_mod._path_of("github.repository == 'someone/repo'") == "any", "an unknown condition is not narrowed"
    assert wf_mod._path_of("github.ref == 'refs/heads/main' && (github.event_name == 'schedule' || github.event_name == 'workflow_dispatch')") == "main_ref", \
        "the main branch still narrows a job whose events are a choice"
    assert wf_mod._path_of("(github.event_name == 'push' || github.event_name == 'pull_request') && github.ref == 'refs/heads/main'") == "main_ref"
    place = tmp_path / "flow"
    _include_workflow(place, 2, job_if=condition)
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    job = facts[0]["jobs"][0]
    assert job["path"] == "any"
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    node = next(n for n in sheets[0]["nodes"] if n["job"] == "example")
    assert node["path_words"] == "when its condition holds"
    assert "push to main" not in node["path_words"]


def test_long_matrix_targets_get_distinct_ids_and_distinct_labels():
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    job = {"id": "test", "name": "Test",
           "matrix": {"target": ["long-platform-identifier-one", "long-platform-identifier-two"]},
           "include": [], "exclude": []}
    parts = wf_mod.expand_job(job)
    assert len(parts) == 2
    assert len({one["id"] for one in parts}) == 2, "two branches never share an id"
    assert len({one["label"] for one in parts}) == 2, "the two labels tell the branches apart"
    assert [one["parts"]["target"] for one in parts] == ["long-platform-identifier-one",
                                                        "long-platform-identifier-two"]


def test_long_matrix_branches_both_feed_the_job_that_needs_them(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod
    from hermes_project_stewardship.projectmap import atlas_tech

    place = tmp_path / "flow"
    (place / ".github" / "workflows").mkdir(parents=True)
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    (place / ".github" / "workflows" / "long.yml").write_text(
        "name: Long targets\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    strategy:\n"
        "      matrix:\n        target: [long-platform-identifier-one, long-platform-identifier-two]\n"
        "    steps:\n      - name: Run\n  ship:\n    needs: [test]\n    runs-on: ubuntu-latest\n"
        "    steps:\n      - name: Ship\n")
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    sheet = sheets[0]
    assert sheet["expanded"] == "test"
    legs = [n for n in sheet["nodes"] if n["job"] == "test"]
    assert len(legs) == 2 and len({n["id"] for n in legs}) == 2 and len({n["name"] for n in legs}) == 2
    assert all(n["branch"] and n["branch"].get("target") for n in legs), "each branch carries its own combination"
    needs = {(e["a"], e["b"]) for e in sheet["edges"]}
    assert all((leg["id"], "ship") in needs for leg in legs), "both branches feed the job that needs them"


def test_an_unknown_matrix_count_is_not_shown_as_a_known_zero(tmp_path):
    from hermes_project_stewardship.projectmap import workflows as wf_mod
    from hermes_project_stewardship.projectmap import atlas_tech

    dynamic = {"id": "dyn", "name": "Dynamic", "matrix": {"os": ["${{ fromJson(needs.setup.outputs.os) }}"]},
               "include": [], "exclude": []}
    assert wf_mod.matrix_plan(dynamic)["count"] is None and wf_mod.matrix_plan(dynamic)["bounded"] == "dynamic"
    assert wf_mod.expand_job(dynamic)[0]["legs"] is None, "an unknown count is not reported as zero"
    assert atlas_tech._matrix_combos(dynamic) is None
    place = tmp_path / "flow"
    (place / ".github" / "workflows").mkdir(parents=True)
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    (place / ".github" / "workflows" / "dyn.yml").write_text(
        "name: Dyn\non: [push]\njobs:\n  dyn:\n    runs-on: ubuntu-latest\n    strategy:\n      matrix:\n"
        "        os: ${{ fromJson(needs.setup.outputs.os) }}\n    steps:\n      - name: Run\n")
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    job = facts[0]["jobs"][0]
    assert job["plan"]["count"] is None
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    node = next(n for n in sheets[0]["nodes"] if n["id"] == "dyn")
    assert node["legs"] is None, "the job keeps an unknown count as unknown"


def _condition_project(place: Path, conditions: dict) -> Path:
    (place / "src").mkdir(parents=True, exist_ok=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    lines = ["name: Conditions", "on: [push, pull_request, workflow_dispatch]", "jobs:"]
    for name, condition in conditions.items():
        lines.extend(["  " + name + ":", "    if: " + condition, "    runs-on: ubuntu-latest",
                      "    steps:", "      - name: Run"])
    workflow = place / ".github" / "workflows" / "conditions.yml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text("\n".join(lines) + "\n")
    return place


def test_a_condition_that_excludes_or_permits_other_runs_is_not_called_main_only(tmp_path):
    from hermes_project_stewardship.projectmap import atlas_tech
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    conditions = {
        "exceptmain": "github.ref != 'refs/heads/main'",
        "mainorpr": "github.ref == 'refs/heads/main' || github.event_name == 'pull_request'",
        "differentbranch": "github.ref == 'refs/heads/main-fix'",
        "pushmain": "github.event_name == 'push' && github.ref == 'refs/heads/main'",
        "requiredmain": ("github.ref == 'refs/heads/main' && "
                         "(github.event_name == 'push' || github.event_name == 'workflow_dispatch')"),
        "mainonly": "github.ref == 'refs/heads/main'",
        "hyphenated": ("${{ !cancelled() && needs.deploy-docs.result == 'success' && "
                       "github.ref == 'refs/heads/main' && "
                       "(github.event_name == 'push' || github.event_name == 'workflow_dispatch') }}"),
    }
    place = _condition_project(tmp_path / "conditions", conditions)
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    job = {j["id"]: j for j in facts[0]["jobs"]}
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    node = {n["job"]: n for n in sheets[0]["nodes"]}
    for name, expected in (("exceptmain", "when its condition holds"), ("mainorpr", "when its condition holds"),
                           ("differentbranch", "when its condition holds")):
        assert job[name]["path"] == "any", f"{name}: {job[name]['if']} is not main-only"
        assert node[name]["path_words"] == expected, f"{name} says {node[name]['path_words']!r}"
        assert "only on the main branch" not in node[name]["path_words"]
    assert job["pushmain"]["path"] == "main"
    assert node["pushmain"]["path_words"] == "only on a push to main"
    assert job["requiredmain"]["path"] == "main_ref"
    assert node["requiredmain"]["path_words"] == "only on the main branch"
    assert job["mainonly"]["path"] == "main_ref"
    assert node["mainonly"]["path_words"] == "only on the main branch"
    assert job["hyphenated"]["path"] == "main_ref", "a hyphenated context name does not stop the condition being read"
    assert node["hyphenated"]["path_words"] == "only on the main branch"
    assert wf_mod._path_of(conditions["hyphenated"]) == "main_ref"
    assert wf_mod._path_of("!(github.ref == 'refs/heads/main')") == "any"
    assert wf_mod._path_of("github.ref == 'refs/heads/main' && github.event_name != 'push'") == "main_ref"
    assert wf_mod._path_of("github.ref == 'refs/heads/main' && github.event_name == 'push' && !cancelled()") == "main"
    assert wf_mod._path_of("github.ref == 'refs/heads/main' && contains(github.event.head_commit.message, 'skip') ? true") == "any", \
        "an expression the reader does not know stays neutral"


def _matrix_project(place: Path) -> Path:
    (place / "src").mkdir(parents=True, exist_ok=True)
    (place / "src" / "app.py").write_text("x = 1\n")
    lines = ["name: Matrices", "on: [push]", "jobs:"]

    def job(name: str, axis: int, additions: int, match: bool = False) -> None:
        lines.extend(["  " + name + ":", "    runs-on: ubuntu-latest", "    strategy:", "      matrix:"])
        if axis:
            lines.append("        target: [" + ", ".join(f"axis{i}" for i in range(axis)) + "]")
        lines.append("        include:")
        if match:
            lines.extend(["          - target: axis7", "            extra: yes"])
        else:
            lines.extend("          - target: extra" + str(i) for i in range(additions))
        lines.extend(["    steps:", "      - name: Run"])

    job("boundary", 0, 64)
    job("includeonly", 0, 65)
    job("plusone", 64, 1)
    job("match", 64, 1, match=True)
    workflow = place / ".github" / "workflows" / "matrices.yml"
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text("\n".join(lines) + "\n")
    return place


def test_a_plan_never_keeps_more_than_the_matrix_limit(tmp_path):
    from hermes_project_stewardship.projectmap import atlas_tech
    from hermes_project_stewardship.projectmap import workflows as wf_mod

    place = _matrix_project(tmp_path / "matrices")
    read = reader_mod.read(str(place))
    facts = wf_mod.workflow_facts(str(place), read)
    jobs = {j["id"]: j for j in facts[0]["jobs"]}
    sheets = atlas_tech.build_pipeline(str(place), {"build": facts})
    nodes = {n["job"]: n for n in sheets[0]["nodes"]}
    for name, expected in (("boundary", 64), ("includeonly", 65), ("plusone", 65), ("match", 64)):
        plan = jobs[name]["plan"]
        retained = len(plan["combos"] or [])
        assert plan["count"] == expected, name
        assert retained <= wf_mod.MAX_MATRIX_PRODUCT, f"{name} keeps {retained} combinations"
        assert nodes[name]["legs"] == expected
        assert wf_mod.expand_job(jobs[name])[0]["legs"] == expected
    assert len(jobs["boundary"]["plan"]["combos"]) == 64, "a matrix at the limit is still listed in full"
    assert len(jobs["match"]["plan"]["combos"]) == 64
    assert jobs["includeonly"]["include_count"] == 65
    assert len(jobs["includeonly"]["include"]) == wf_mod.LIST_KEEP
    assert jobs["plusone"]["include_count"] == 1
    assert jobs["includeonly"]["plan"]["combos"] is None
    assert jobs["plusone"]["plan"]["combos"] is None
