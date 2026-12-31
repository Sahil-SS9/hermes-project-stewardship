"""The Kanban host never writes process-global environment (catalog review, PR #136752).

`os.environ` is shared by every thread in the Hermes process. While the plugin
scoped a Kanban call it used to set HERMES_KANBAN_HOME, so core's own Kanban
reads/writes (and the delegation fence) followed the plugin's value. The host
now scopes only through the context-local `set_hermes_home_override`, and when
no Kanban home is pinned it lets core resolve the shared board root.
"""
import ast
from pathlib import Path
import os
import sys
import threading
from types import ModuleType, SimpleNamespace

import pytest

from hermes_project_stewardship.kanban.vanilla_host import ProjectKanbanHost


def _isolated_home(tmp_path: Path, monkeypatch) -> None:
    # Core treats any HERMES_HOME under ~/.hermes as the user's real root, and
    # pytest's tmp dir can live there. Give every test its own fake home.
    monkeypatch.setenv("HOME", str(tmp_path / "fake-user-home"))


def _native():
    try:
        from hermes_cli import kanban_db
    except ImportError:
        if os.environ.get("STEWARD_REQUIRE_NATIVE_HOST") == "1":
            pytest.fail("Native host lane requires a real pinned Hermes runtime")
        pytest.skip("optional native Hermes runtime not installed")
    return kanban_db


def test_scope_leaves_the_process_environment_untouched(tmp_path: Path, monkeypatch):
    _native()
    _isolated_home(tmp_path, monkeypatch)
    monkeypatch.delenv("HERMES_KANBAN_HOME", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "root"))
    host = ProjectKanbanHost(hermes_home=tmp_path / "root")
    before = dict(os.environ)
    with host._scope():
        inside = dict(os.environ)
    assert inside == before, "the host changed os.environ while scoping a Kanban call"
    assert dict(os.environ) == before
    assert "HERMES_KANBAN_HOME" not in os.environ


def test_a_profile_process_uses_cores_shared_board_root_not_the_profile(tmp_path: Path, monkeypatch):
    kanban_db = _native()
    _isolated_home(tmp_path, monkeypatch)
    root = tmp_path / "data"
    profile = root / "profiles" / "coder"
    profile.mkdir(parents=True)
    monkeypatch.delenv("HERMES_KANBAN_HOME", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(profile))
    host = ProjectKanbanHost(hermes_home=profile)
    assert host.kanban_home == kanban_db.kanban_home() == root
    with host._scope():
        assert kanban_db.kanban_home() == root
        assert kanban_db.kanban_db_path("default") == root / "kanban.db"
    assert host._work_parents.path == root / "dockyard" / "work-parents.db"


def test_a_pinned_kanban_home_in_the_test_environment_still_wins(tmp_path: Path, monkeypatch):
    kanban_db = _native()
    pinned = tmp_path / "pinned"
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(pinned))
    host = ProjectKanbanHost(hermes_home=tmp_path / "hermes")
    assert host.kanban_home == kanban_db.kanban_home() == pinned


def test_another_thread_never_sees_the_plugins_scope(tmp_path: Path, monkeypatch):
    kanban_db = _native()
    _isolated_home(tmp_path, monkeypatch)
    monkeypatch.delenv("HERMES_KANBAN_HOME", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "root"))
    host = ProjectKanbanHost(hermes_home=tmp_path / "elsewhere")
    seen: list = []
    entered, release = threading.Event(), threading.Event()

    def plugin_call():
        with host._scope():
            entered.set()
            release.wait(5)

    worker = threading.Thread(target=plugin_call)
    worker.start()
    try:
        assert entered.wait(5)
        seen.append(os.environ.get("HERMES_KANBAN_HOME"))
        seen.append(kanban_db.kanban_home())
    finally:
        release.set()
        worker.join(5)
    assert seen == [None, tmp_path / "root"]


def test_a_command_for_another_home_is_started_again_for_it(tmp_path: Path, monkeypatch):
    """`--hermes-home` never changes this process's environment, not even while the command runs."""
    from hermes_project_stewardship import own_process, runtime
    from hermes_project_stewardship.cli import app

    mine, other = tmp_path / "mine", str(tmp_path / "other")
    monkeypatch.setenv("HERMES_HOME", str(mine))
    for name in ("STEWARD_DB_PATH", "DOCKYARD_PLUGIN_DB"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(runtime, "default_location_allowed", lambda: True)
    before, seen = dict(os.environ), {}

    def child(command, *, env, check):
        seen.update(command=command, env=env, meanwhile=dict(os.environ))
        return SimpleNamespace(returncode=7)

    monkeypatch.setattr(own_process.subprocess, "run", child)
    argv = ["workflows", "tick", "--hermes-home", other]
    assert app.main(argv) == 7, "the exit code is the command's own"
    assert seen["command"] == [sys.executable, "-P", "-m", "hermes_project_stewardship.cli.app", *argv]
    database = mine / "plugin-data" / "hermes-dockyard" / "dockyard.db"
    assert seen["env"] == {**before, "HERMES_HOME": other, "STEWARD_DB_PATH": str(database),
                           "PYTHONPATH": os.pathsep.join(folder for folder in sys.path if folder)}, \
        "the board is the other home's; which database it is for stays this process's answer"
    assert seen["meanwhile"] == before == dict(os.environ)


@pytest.mark.parametrize("spelled", ["{home}", "{home}/", "{home}/../mine", "mine"])
def test_naming_the_home_this_process_already_has_starts_nothing(tmp_path: Path, monkeypatch, spelled):
    from hermes_project_stewardship import own_process
    from hermes_project_stewardship.cli import app

    (tmp_path / "mine").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "mine"))
    monkeypatch.setattr(own_process.subprocess, "run", lambda *_, **__: pytest.fail("a second process was started"))
    monkeypatch.setattr(app, "_dispatch", lambda *_: 0)
    argv = ["--db", str(tmp_path / "s.db"), "workflows", "tick", "--hermes-home", spelled.format(home=tmp_path / "mine")]
    assert app.main(argv) == 0


def test_the_command_started_again_really_runs_as_that_home(tmp_path: Path, monkeypatch, capfd):
    """A real second process, with a stand-in for Hermes that says which home it was asked for. Both are found through
    sys.path alone, as in `hermes stewardship`: Hermes adds the plugin's folder there when it loads it."""
    from hermes_project_stewardship.cli import app

    stand_in = tmp_path / "stand-in"
    (stand_in / "hermes_cli").mkdir(parents=True)
    for name in ("hermes_constants.py", "hermes_cli/__init__.py", "hermes_cli/projects_db.py"):
        (stand_in / name).write_text("", encoding="utf-8")
    (stand_in / "hermes_cli" / "kanban_db.py").write_text(
        "import os\n\ndef kanban_home():\n    print('asked as', os.environ['HERMES_HOME'], flush=True)\n    raise ImportError('a stand-in')\n",
        encoding="utf-8")
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setattr(sys, "path", [str(stand_in), *sys.path])
    monkeypatch.setitem(sys.modules, "hermes_constants", ModuleType("hermes_constants"))
    home = tmp_path / "other"
    assert app.main(["--db", str(tmp_path / "s.db"), "workflows", "tick", "--hermes-home", str(home)]) == app.EXIT_ERROR
    assert f"asked as {home}" in capfd.readouterr().out


def test_nothing_that_ships_writes_the_process_environment():
    """Read from the code itself, so a new write is found before it reaches a Hermes that serves several profiles."""
    root = Path(__file__).resolve().parents[1]
    shipped = [root / "__init__.py", *root.glob("dashboard/*.py"), *root.glob("src/**/*.py"),
               *(one for one in root.glob("hermes_dockyard_plugin/**/*.py") if "node_modules" not in one.parts)]
    writes = {"os.environ.update", "os.environ.setdefault", "os.environ.pop", "os.environ.clear", "os.putenv", "os.unsetenv"}
    found = []
    for file in shipped:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            changed = node.targets if isinstance(node, (ast.Assign, ast.Delete)) else [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else []
            if (any(isinstance(one, ast.Subscript) and ast.unparse(one.value) == "os.environ" for one in changed)
                    or isinstance(node, ast.Call) and ast.unparse(node.func) in writes):
                found.append(f"{file.relative_to(root)}:{node.lineno}")
    assert len(shipped) > 100 and found == []


def test_conftest_pops_the_dispatcher_worker_env_before_any_host_is_built():
    """Regression (testboards cleanup, 15/10/2026): the dispatcher hands every
    worker a board handoff in the environment (HERMES_KANBAN_DB pins the live
    board DB, honoured FIRST by kanban_db_path; HERMES_KANBAN_TASK pins the
    live write-guard). A worker running pytest inherits them, so tests/conftest
    must pop the whole injection family BEFORE any host is constructed."""
    for name in ("HERMES_KANBAN_BOARD", "HERMES_KANBAN_DB", "HERMES_KANBAN_TASK",
                 "HERMES_KANBAN_WORKSPACES_ROOT", "HERMES_TENANT"):
        assert name not in os.environ, (
            f"{name} leaked from the launching shell into the pytest process; "
            "tests/conftest.py must pop the dispatcher injection family at import"
        )


def test_core_sees_every_disposable_home_as_its_own_root(tmp_path: Path):
    """Regression (gate, 17/10/2026): core counts any path under its native
    home (~/.hermes) as the operator's install, and the Hermes runtime keeps
    TMPDIR there. A core that resolves explicit homes then mapped each test's
    Hermes home to the live root, so hosts built on synthetic profiles listed
    the machine's real ones. tests/conftest.py must move core's native home
    into the disposable root at import, before any host is built."""
    hermes_constants = pytest.importorskip("hermes_constants")
    assert hermes_constants.get_default_hermes_root() == Path(os.environ["HERMES_HOME"]), (
        "this pytest process resolves a Hermes root outside its disposable state root"
    )
    home = tmp_path / "hermes-home"
    try:
        root = hermes_constants.get_default_hermes_root(home=home)
    except TypeError:  # an older core resolves no explicit home; the host applies the rule
        return
    assert root == home, f"core put a disposable home under the live root {root}"
