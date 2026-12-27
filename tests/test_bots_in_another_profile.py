"""The plugin switched on in a bot's own profile, through Hermes's own loader.

Since Hermes 1.1 one version of it can be on in several profiles. A bot there
then has the tools, and a Kanban worker gets its project's memory, all from the
one Stewardship database in the root profile. The README rests on this.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from .test_project_memory_hook import _dockyard, _projects

ID = "hermes-project-stewardship"
REPO = Path(__file__).resolve().parents[1]
WORKER = """
import json
import importlib.util
if importlib.util.find_spec("dotenv"):
    from hermes_cli.env_loader import load_hermes_dotenv
    load_hermes_dotenv()  # every Hermes program starts with this
from hermes_cli.plugins import discover_plugins, invoke_hook
from tools.registry import registry

discover_plugins(force=True)
turn = dict(session_id="s1", task_id="t_1", turn_id="1", user_message="go", conversation_history=[],
            is_first_turn=True, model="m", platform="cli", parent_session_id="", sender_id="")
print("ANSWER " + json.dumps({
    "memory": [answer["context"] for answer in invoke_hook("pre_llm_call", **turn) if "context" in (answer or {})],
    "status": json.loads(registry.dispatch("steward_status", {"project_id": "alpha"})),
}))
"""


def _require_native():
    try:
        import hermes_cli.plugins  # noqa: F401
        import tools.registry  # noqa: F401
    except ImportError:
        if os.environ.get("STEWARD_REQUIRE_NATIVE_HOST") == "1":
            pytest.fail("Native host lane requires a real pinned Hermes runtime")
        pytest.skip("optional native Hermes runtime not installed")


@pytest.mark.skipif(os.name == "nt", reason="links the plugin into the profile")
@pytest.mark.parametrize("owner", ["default", "a named profile"])
def test_a_worker_in_its_own_profile_gets_the_tools_and_its_projects_memory(tmp_path, owner):
    """Bots look in the default profile. When Project Stewardship runs in a
    named one, a line in the .env of the bot's profile says where."""
    _require_native()
    root = tmp_path / "hermes"
    bot = root / "profiles" / "coder"
    (bot / "plugins").mkdir(parents=True)
    (bot / "plugins" / ID).symlink_to(REPO, target_is_directory=True)
    (bot / "config.yaml").write_text(f"plugins:\n  enabled:\n    - {ID}\n")
    home = root if owner == "default" else root / "profiles" / "boss"
    database = _dockyard(home)
    setting = {}
    if owner != "default":
        if importlib.util.find_spec("dotenv"):  # what Hermes reads its .env with; a bare test environment lacks it
            (bot / ".env").write_text(f"STEWARD_DB_PATH={database}\n")
        else:
            setting = {"STEWARD_DB_PATH": str(database)}
    _projects(root, [("p_1", "alpha", "alpha-board")])

    env = {key: value for key, value in os.environ.items()
           if key not in {"STEWARD_DB_PATH", "DOCKYARD_PLUGIN_DB", "HERMES_DELEGATED_CHILD_CONTEXT"}}
    env.update(HOME=str(tmp_path), HERMES_HOME=str(bot), HERMES_KANBAN_HOME=str(root),
               HERMES_KANBAN_TASK="t_1", HERMES_KANBAN_BOARD="alpha-board",
               PYTHONPATH=os.pathsep.join(path for path in sys.path if path), **setting)
    ran = subprocess.run([sys.executable, "-c", WORKER], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=120)
    answers = [line for line in ran.stdout.splitlines() if line.startswith("ANSWER ")]
    assert answers, ran.stdout[-1500:] + ran.stderr[-3000:]
    answer = json.loads(answers[-1].removeprefix("ANSWER "))

    [memory] = answer["memory"]
    assert "Never push to main" in memory
    assert answer["status"]["settings"]["project_id"] == "alpha"
    assert not (bot / "plugin-data").exists(), "no second database in the bot's profile"
