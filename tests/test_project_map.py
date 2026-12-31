"""The project map's backend: one project's own folder, read and never run.

What is pinned here:
- the reader stays inside its bounds, and a folder or file that looks like a secret is never opened, nor walked
  into, and only says that it was left alone;
- the parts the folder's shape decides name real folders, and a grouping file that does not check out entirely
  is set aside with its reason kept;
- history is read with git under the safe settings, and the before of a change is the first parent's -- never a
  guess, and never a lie that calls every line a first version;
- a change is linked to a task only in the project that made the task: the same sha in two projects is two
  changes, and a task that names no project links nothing;
- each view reads only its own project's folder;
- a task waits on the map's board, and the same change gives the same task until it is dropped.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from hermes_project_stewardship.projectmap import grouping as grouping_mod
from hermes_project_stewardship.projectmap import reader as reader_mod
from hermes_project_stewardship.projectmap.errors import MapError, NotThere
from hermes_project_stewardship.projectmap.history import Commit, Git
from hermes_project_stewardship.kanban.vanilla_host import HostError
from hermes_project_stewardship.projectmap.service import ProjectMap, _line_at, _project_id
from hermes_project_stewardship.projectmap.source import git_resolver, source_index, source_of
from hermes_project_stewardship.projectmap.tasks import WAITS, MapBoard, state_of
from hermes_project_stewardship.security.allowlist import MAX_OUTPUT_BYTES, CommandResult

SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"  # a commit that exists nowhere


class FakeBoard:
    """The map's board, answered from a list: enough for the service, without Hermes."""

    def __init__(self) -> None:
        self.tasks_list: list = []
        self._by_key: dict = {}

    def tasks(self, limit: int = 200) -> list:
        return list(self.tasks_list)

    def read(self, task_id: str):
        for task in self.tasks_list:
            if str(task.get("id")) == str(task_id):
                return {"id": str(task["id"]), "title": task["title"], "bot": task.get("assignee"),
                        "state": state_of(task.get("status", ""), task.get("assignee"))}
        return None

    def make(self, *, title: str, body: str, key: str, by: str) -> str:
        if key in self._by_key:
            return self._by_key[key]  # the same change gives the same task until it is dropped
        task = {"id": f"t_{len(self.tasks_list) + 1}", "title": title, "body": body,
                "status": WAITS, "assignee": None, "by": by, "key": key}
        self.tasks_list.append(task)
        self._by_key[key] = task["id"]
        return task["id"]


class FakeGit:
    """One folder's history from a list: enough for the service, without a repository."""

    def __init__(self, folder, commits=None, available: bool = True) -> None:
        self.folder = str(folder)
        self._commits = list(commits or [])
        self._available = available

    def available(self) -> bool:
        return self._available

    def head(self):
        return self._commits[0].sha if self._commits else None

    def recent(self, limit: int = 40):
        return list(self._commits)

    def commit(self, sha):
        for one in self._commits:
            if one.sha == sha:
                return one
        return None

    def last_touched(self, path):
        for one in self._commits:
            for changed in one.files:
                if changed.get("path") == path:
                    return one.sha, one.when
        return None

    def before_after(self, path, line, sha=None):
        return None

    def blob(self, revision, path):
        return None

    def resolve_commit(self, ref):
        """What the project's own git answers for a start: the one commit it names, else nothing."""
        found = [one.sha for one in self._commits if one.sha.startswith(ref)]
        return found[0] if len(found) == 1 else None


def make_project(root: Path, name: str = "shop") -> Path:
    """A small project of the shape the grouping decides: one package under src/, a docs folder, a README."""
    place = root / name
    (place / "src" / name).mkdir(parents=True)
    (place / "src" / name / "sub").mkdir()
    (place / "src" / name / "__init__.py").write_text("")
    (place / "src" / name / "service.py").write_text(
        "from .sub.helper import help_me\n\n\ndef run():\n    return help_me()\n")
    (place / "src" / name / "sub" / "helper.py").write_text("def help_me():\n    return 1\n")
    (place / "docs").mkdir()
    (place / "docs" / "guide.md").write_text("# Guide\n\nHow the shop works.\n")
    (place / "README.md").write_text(f"# {name}\n\nA shop of parts.\n")
    return place


# ---- the reader: bounds, secrets, links -----------------------------------------


def test_a_secret_is_never_opened_and_only_said_to_have_been_left(tmp_path):
    place = tmp_path / "shop"
    (place / "src").mkdir(parents=True)
    (place / "src" / "app.py").write_text("import os\n")
    (place / ".env").write_text("FAL_KEY=SYNT-MARKER-9f3a7c\n")
    (place / "key.pem").write_text("not a real key\n")
    (place / "id_rsa").write_text("not a real key either\n")
    (place / "secrets").mkdir()
    (place / "secrets" / "tokens.txt").write_text("tok\n")
    out = reader_mod.read(str(place))
    assert out.ok
    left = {item["path"]: item["why"] for item in out.skipped}
    assert left[".env"] == "left alone: it looks like a secret"
    assert left["key.pem"] == "left alone: it looks like a secret"
    assert left["id_rsa"] == "left alone: it looks like a secret"
    assert left["secrets"] == "left alone: it looks like a secret", "a folder with a secret's name is left alone too"
    assert [one.path for one in out.files] == ["src/app.py"]


def test_the_reader_stays_within_its_byte_bound(tmp_path):
    place = tmp_path / "shop"
    place.mkdir()
    (place / "huge.py").write_text("x" * (reader_mod.MAX_FILE_BYTES + 1))
    (place / "ok.py").write_text("ok = 1\n")
    out = reader_mod.read(str(place))
    reasons = {item["path"]: item["why"] for item in out.skipped}
    assert reasons["huge.py"] == "too large to read"
    assert [one.path for one in out.files] == ["ok.py"]
    assert out.truncated is None


def test_a_folder_deeper_than_the_bound_is_truncated(tmp_path):
    place = tmp_path / "shop"
    deep = place
    for level in range(reader_mod.MAX_DEPTH + 2):
        deep = deep / f"d{level}"
    deep.mkdir(parents=True)
    (deep / "hidden.py").write_text("x = 1\n")
    out = reader_mod.read(str(place))
    assert out.truncated == "depth"
    assert out.files == []


def test_a_link_is_left_alone_and_not_followed(tmp_path):
    place = tmp_path / "shop"
    place.mkdir()
    (place / "real.py").write_text("real = 1\n")
    os.symlink(place / "real.py", place / "alias.py")
    out = reader_mod.read(str(place))
    reasons = {item["path"]: item["why"] for item in out.skipped}
    assert reasons["alias.py"] == "a link, which the reader does not follow"
    assert [one.path for one in out.files] == ["real.py"]


def test_a_line_that_looks_like_a_secret_is_shown_redacted():
    for line in ('api_key="SYNT-MARKER-9f3a7c"', "password: SYNT-MARKER-9f3a7c", "AWS_SECRET_ACCESS_KEY=SYNT-MARKER-9f3a7c",
                 '{"token":"SYNT-MARKER-9f3a7c"}', '"password" : "SYNT-MARKER-9f3a7c",', "'client_secret': 'SYNT-MARKER-9f3a7c'",
                 '"ClientSecret": "SYNT-MARKER-9f3a7c"', '"accessToken":"SYNT-MARKER-9f3a7c"',
                 "SECRET_KEY = 'SYNT-MARKER-9f3a7c'", "STRIPE_SECRET_KEY=SYNT-MARKER-9f3a7c", 'password1 = "SYNT-MARKER-9f3a7c"',
                 "DB_PASSWORD_2=SYNT-MARKER-9f3a7c", 'const authToken = "SYNT-MARKER-9f3a7c"',
                 r'body = "{\"token\":\"SYNT-MARKER-9f3a7c\"}"'):
        assert reader_mod._tidy_line(line) == "[redacted]", line
    for line in ("plain = 1", '"max_tokens": 4096,', "nextToken = tokens[i]", '"tokenizer": "bpe"', "secret_keys = []",
                 'tokenType: "bearer"', 'grant = "refresh_token"'):
        assert reader_mod._tidy_line(line) == line, "an ordinary line stays readable"


def test_the_line_reading_stays_inside_the_project_and_within_bounds(tmp_path):
    place = tmp_path / "shop"
    place.mkdir()
    (place / "small.py").write_text("one = 1\ntwo = 2\n")
    (place / "big.py").write_text("x" * (reader_mod.MAX_FILE_BYTES + 1))
    outside = tmp_path / "outside.py"
    outside.write_text("secret_marker = 1\n")
    assert _line_at(str(place), "small.py", 2) == "two = 2"
    assert _line_at(str(place), "big.py", 1) == "", "a file that outgrew the bound is not read without bound"
    assert _line_at(str(place), "../outside.py", 1) == "", "the reading never leaves the project"
    assert _line_at(str(place), str(outside), 1) == "", "an absolute path is not the project's"


def test_the_technical_view_keeps_commits_and_imports_out_of_traces(tmp_path):
    """A commit is a change to files, not a recorded run; an import is a link, not a runtime flow."""
    place = make_project(tmp_path)
    commits = [Commit(sha=SHA, author="Map", when="2026-12-28T00:00:00Z", subject="change",
                      files=[{"path": "src/shop/service.py"}])]
    world = ProjectMap(lambda: [str(place)], board=FakeBoard(), git=lambda folder: FakeGit(folder, commits=commits))
    pid = world.projects()["projects"][0]["id"]
    tech = world.technical(pid)
    assert tech["changes"] == [commits[0].as_dict()]
    assert tech["sequences"]["available"] is False and tech["sequences"]["runs"] == []
    assert "no run" in tech["sequences"]["why"]
    assert tech["flows"]["available"] is False and tech["flows"]["runs"] == []
    assert "not runtime flows" in tech["flows"]["why"]
    assert tech["links"] and all("line" in link["from"] for link in tech["links"])


# ---- the parts -----------------------------------------------------------------


def test_the_determined_parts_name_real_folders(tmp_path):
    place = make_project(tmp_path)
    files = ["README.md", "docs/guide.md", "src/shop/__init__.py", "src/shop/service.py",
             "src/shop/sub/helper.py"]
    group = grouping_mod.determine(place, files)
    by_name = {part.name: part for part in group.parts}
    assert group.top == "src/shop"
    assert by_name["sub"].paths == ["src/shop/sub"]
    assert by_name["docs"].paths == ["docs"], "a part off the project's top names its own folder"
    assert by_name["shop"].paths == [], "files directly in the package: no prefix singles them out"
    assert by_name["(top level)"].paths == []
    assert by_name["shop"].files == ["src/shop/__init__.py", "src/shop/service.py"]


def test_a_part_holding_the_grouping_folder_itself_gets_no_prefix(tmp_path):
    place = tmp_path / "multi"
    (place / "src" / "alpha").mkdir(parents=True)
    (place / "src" / "beta").mkdir()
    (place / "src" / "alpha" / "one.py").write_text("x = 1\n")
    (place / "src" / "beta" / "two.py").write_text("y = 2\n")
    (place / "src" / "loose.py").write_text("z = 3\n")
    files = ["src/alpha/one.py", "src/beta/two.py", "src/loose.py"]
    group = grouping_mod.determine(place, files)
    by_name = {part.name: part for part in group.parts}
    assert group.top == "src"
    assert by_name["alpha"].paths == ["src/alpha"]
    assert by_name["beta"].paths == ["src/beta"]
    assert by_name["src"].paths == [], "a prefix here would cover the grouping folder too"


def test_a_grouping_file_that_checks_out_is_used(tmp_path):
    place = make_project(tmp_path)
    (place / ".project-map.json").write_text(json.dumps({"parts": [
        {"name": "readme", "paths": ["README.md"]},
        {"name": "docs", "paths": ["docs"]},
        {"name": "code", "paths": ["src"]},
    ]}))
    files = ["README.md", "docs/guide.md", "src/shop/__init__.py", "src/shop/service.py",
             "src/shop/sub/helper.py"]
    group = grouping_mod.load(place, files)
    assert group.used_file is True
    assert group.file_reason is None
    assert [part.name for part in group.parts] == ["readme", "docs", "code"]
    assert group.part("code").files == ["src/shop/__init__.py", "src/shop/service.py", "src/shop/sub/helper.py"]


def test_a_grouping_file_that_points_outside_the_project_is_set_aside(tmp_path):
    place = make_project(tmp_path)
    (place / ".project-map.json").write_text(json.dumps({"parts": [{"name": "escape", "paths": ["../outside"]}]}))
    group = grouping_mod.load(place, ["README.md"])
    assert group.used_file is False
    assert "do not check out" in group.file_reason


def test_a_grouping_file_that_points_at_nothing_is_set_aside(tmp_path):
    place = make_project(tmp_path)
    (place / ".project-map.json").write_text(json.dumps({"parts": [{"name": "ghost", "paths": ["ghost"]}]}))
    group = grouping_mod.load(place, ["README.md"])
    assert group.used_file is False
    assert "not in the project" in group.file_reason


def test_a_grouping_file_that_misses_a_file_is_set_aside(tmp_path):
    place = make_project(tmp_path)
    (place / ".project-map.json").write_text(json.dumps({"parts": [{"name": "docs", "paths": ["docs"]}]}))
    group = grouping_mod.load(place, ["README.md", "docs/guide.md"])
    assert group.used_file is False
    assert "README.md" in group.file_reason


def test_a_grouping_file_that_covers_a_file_twice_is_set_aside(tmp_path):
    place = make_project(tmp_path)
    (place / ".project-map.json").write_text(json.dumps({"parts": [
        {"name": "shop", "paths": ["src/shop"]},
        {"name": "src", "paths": ["src"]},
    ]}))
    files = ["src/shop/__init__.py", "src/shop/service.py", "src/shop/sub/helper.py"]
    group = grouping_mod.load(place, files)
    assert group.used_file is False
    assert "both" in group.file_reason


# ---- history -------------------------------------------------------------------


def _git_repo(root: Path) -> Path:
    place = root / "repo"
    place.mkdir(parents=True)

    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True, text=True)
        return done.stdout.strip()

    git("init", "-q")
    git("config", "user.email", "map@test")
    git("config", "user.name", "Map")
    (place / "line.py").write_text("alpha = 1\nbeta = 2\ngamma = 3\n")
    (place / "only_first.py").write_text("first = 1\n")
    git("add", "-A")
    git("commit", "-qm", "first")
    (place / "line.py").write_text("alpha = 1\nbeta = BETA\ngamma = 3\n")
    git("add", "-A")
    git("commit", "-qm", "second")
    return place


def test_history_is_read_with_git_and_the_before_is_the_first_parents(tmp_path):
    place = _git_repo(tmp_path)
    git = Git(place)
    assert git.available() is True
    head = git.head()
    assert head and len(head) == 40
    assert [one.subject for one in git.recent()] == ["second", "first"]
    compared = git.before_after("line.py", 2)
    assert compared is not None
    assert compared["before"] == "beta = 2"
    assert compared["after"] == "beta = BETA"
    assert compared["first_version"] is False
    assert compared["sha"] == git.last_touched("line.py")[0]
    first_version = git.before_after("only_first.py", 1)
    assert first_version["first_version"] is True
    assert first_version["before"] is None


def test_every_reading_runs_git_with_the_safe_settings_and_nothing_else(tmp_path):
    asked: list = []

    def runner(argv):
        asked.append(argv)
        return CommandResult(ok=True, exit_code=0, timed_out=False, stdout="true\n", stderr="",
                             duration_ms=1, command=list(argv), truncated=False)

    git = Git(tmp_path, runner=runner)
    assert git.available() is True
    assert asked[-1][0] == "git"
    assert "core.fsmonitor=false" in asked[-1]
    assert "log.showSignature=false" in asked[-1]
    assert "diff.external=" in asked[-1]


def test_the_before_is_read_from_the_first_parent_and_only_git_is_asked(tmp_path):
    asked: list = []

    def runner(argv):
        asked.append(argv)
        stdout = "content\n" if "show" in argv else "abc123def456\n"
        return CommandResult(ok=True, exit_code=0, timed_out=False, stdout=stdout, stderr="",
                             duration_ms=1, command=list(argv), truncated=False)

    git = Git(tmp_path, runner=runner)
    assert git.blob("abc123def456^", "line.py") == "content\n"
    shown = [argv for argv in asked if "show" in argv]
    assert shown and "abc123def456^:line.py" in shown[0]


def test_blob_refuses_paths_that_are_not_the_projects_own(tmp_path):
    asked: list = []

    def runner(argv):
        asked.append(argv)
        return CommandResult(ok=True, exit_code=0, timed_out=False, stdout="true\n", stderr="",
                             duration_ms=1, command=list(argv), truncated=False)

    git = Git(tmp_path, runner=runner)
    assert git.blob("abc123def456", "../outside.py") is None
    assert git.blob("abc123def456", "-flag") is None
    assert git.blob("abc123def456", "/etc/passwd") is None
    assert asked == [], "nothing is run for a path that is not the project's own"


# ---- the source of a change ------------------------------------------------------


def test_a_task_links_its_change_only_in_the_project_it_was_made_from():
    sha = "abc123def456abc123def456abc123def456abc123"
    tasks = [
        {"id": "t1", "title": f"From the project map: change {sha[:12]}", "status": WAITS,
         "body": f"Made from the project map of shop.\nProject: aaaaaaaaaaaa\n\nCommit: {sha}\n"},
        {"id": "t2", "title": f"From the project map: change {sha[:12]}", "status": WAITS,
         "body": f"Made from the project map of other.\nProject: bbbbbbbbbbbb\n\nCommit: {sha}\n"},
        {"id": "t3", "title": "Hand made", "status": WAITS, "body": f"Commit: {sha}\n"},
    ]
    assert source_of(source_index(tasks, "aaaaaaaaaaaa"), sha)["id"] == "t1"
    assert source_of(source_index(tasks, "bbbbbbbbbbbb"), sha)["id"] == "t2"
    assert source_of(source_index(tasks, "cccccccccccc"), sha) == {"kind": "unknown"}, \
        "a task that belongs to no project links nothing"


def test_the_project_line_names_the_project_and_is_not_read_as_a_commit():
    tasks = [{"id": "t1", "title": "x", "status": WAITS, "body": "Project: deadbeefdead\n"}]
    assert source_index(tasks, "deadbeefdead") == {}


def test_the_first_task_to_name_a_change_is_the_link_until_it_is_dropped():
    sha = "abc123def456"
    tasks = [
        {"id": "t1", "title": f"change {sha}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"},
        {"id": "t2", "title": f"change {sha}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"},
    ]
    assert source_of(source_index(tasks, "aaaaaaaaaaaa"), sha)["id"] == "t1"
    assert source_of(source_index(tasks[1:], "aaaaaaaaaaaa"), sha)["id"] == "t2"


# ---- the service: isolation and tasks ----------------------------------------------


def test_each_view_reads_only_its_own_project(tmp_path):
    first = make_project(tmp_path / "a", "shop_a")
    second = make_project(tmp_path / "b", "shop_b")
    asked: list = []

    def git_for(folder):
        asked.append(str(folder))
        return FakeGit(folder)

    world = ProjectMap(lambda: [str(first), str(second)], board=FakeBoard(), git=git_for)
    listing = world.projects()["projects"]
    assert [one["state"] for one in listing] == ["ready", "ready"]
    pid_first, _pid_second = (one["id"] for one in listing)
    view = world.simple(pid_first)
    assert view["project"]["id"] == pid_first
    assert view["state"] == "ready"
    assert asked == [str(first)], "only the project's own folder is asked for"
    with pytest.raises(NotThere):
        world.simple("deadbeefdead")


def test_a_folder_that_is_not_there_says_so(tmp_path):
    gone = tmp_path / "gone"
    world = ProjectMap(lambda: [str(gone)], board=FakeBoard(), git=lambda folder: FakeGit(folder))
    listing = world.projects()["projects"]
    assert listing[0]["state"] == "unavailable"
    assert listing[0]["why"] == "that folder isn't on this computer"


def test_the_same_change_makes_a_different_task_in_each_project(tmp_path):
    first = make_project(tmp_path / "a", "shop_a")
    second = make_project(tmp_path / "b", "shop_b")
    board = FakeBoard()
    commits = [Commit(sha=SHA, author="Map", when="2026-12-28T00:00:00Z", subject="change",
                      files=[{"path": "src/shop_a/service.py"}])]
    world = ProjectMap(lambda: [str(first), str(second)], board=board,
                       git=lambda folder: FakeGit(folder, commits=commits))
    pid_first, pid_second = (one["id"] for one in world.projects()["projects"])
    made_first = world.make_task(pid_first, sha=SHA, by="sahil")
    made_second = world.make_task(pid_second, sha=SHA, by="sahil")
    assert made_first["state"] == "waiting"
    assert made_first["task_id"] != made_second["task_id"], "the same change, two projects, two tasks"
    assert f"Project: {pid_first}" in board.tasks_list[0]["body"]
    change_first = world.change(pid_first, SHA)
    change_second = world.change(pid_second, SHA)
    assert change_first["source"] == {"kind": "task", "id": made_first["task_id"],
                                      "title": f"From the project map: change {SHA[:12]}", "state": WAITS}
    assert change_second["source"] == {"kind": "task", "id": made_second["task_id"],
                                       "title": f"From the project map: change {SHA[:12]}", "state": WAITS}
    assert change_second["source"]["id"] != change_first["source"]["id"], \
        "each project's change links only the task made from that project"


def test_the_same_change_gives_the_same_task_until_it_is_dropped(tmp_path):
    place = make_project(tmp_path)
    board = FakeBoard()
    world = ProjectMap(lambda: [str(place)], board=board, git=lambda folder: FakeGit(folder))
    pid = world.projects()["projects"][0]["id"]
    first = world.make_task(pid, sha=SHA, by="sahil")
    again = world.make_task(pid, sha=SHA, by="sahil")
    assert first["task_id"] == again["task_id"]
    assert len(board.tasks_list) == 1


def test_a_task_takes_the_name_chosen_on_the_map(tmp_path):
    place = make_project(tmp_path)
    board = FakeBoard()
    world = ProjectMap(lambda: [str(place)], board=board, git=lambda folder: FakeGit(folder))
    pid = world.projects()["projects"][0]["id"]
    world.make_task(pid, sha=SHA, title="Fix the login redirect", by="sahil")
    assert board.tasks_list[0]["title"] == "Fix the login redirect"


def test_a_task_needs_a_change_or_a_place(tmp_path):
    place = make_project(tmp_path)
    world = ProjectMap(lambda: [str(place)], board=FakeBoard(), git=lambda folder: FakeGit(folder))
    pid = world.projects()["projects"][0]["id"]
    with pytest.raises(MapError):
        world.make_task(pid, by="sahil")


def test_without_a_board_the_map_says_there_is_nowhere_to_make_a_task(tmp_path):
    place = make_project(tmp_path)
    world = ProjectMap(lambda: [str(place)], git=lambda folder: FakeGit(folder))
    pid = world.projects()["projects"][0]["id"]
    with pytest.raises(MapError):
        world.make_task(pid, sha=SHA, by="sahil")


# ---- the board --------------------------------------------------------------------


def test_state_of_reads_a_task_the_way_the_map_shows_it():
    assert state_of("done", None) == "done"
    assert state_of("backlog", None) == "waiting"
    assert state_of("backlog", "octacon") == "waiting"
    assert state_of("ready", "octacon") == "queued"
    assert state_of("running", "octacon") == "working"
    assert state_of("blocked", "octacon") == "stuck"
    assert state_of("review", "octacon") == "review"
    assert state_of("ready", None) == "waiting"


def test_the_real_board_says_plainly_when_hermes_is_not_reachable(tmp_path, monkeypatch):
    """A board that cannot be opened says so in plain words; nothing is half-made."""
    from hermes_project_stewardship.projectmap import tasks as tasks_mod

    def unreachable(*args, **kwargs):
        raise RuntimeError("no Hermes here")

    monkeypatch.setattr(tasks_mod, "ProjectKanbanHost", unreachable)
    board = MapBoard(lambda: tmp_path / "hermes")
    assert board.folders() == []
    assert board.tasks() == []
    with pytest.raises(MapError):
        board.make(title="t", body="b", key="k", by="sahil")


def test_a_board_refusal_is_a_plain_message_and_a_missing_task_is_not_there(tmp_path, monkeypatch):
    from hermes_project_stewardship.projectmap import tasks as tasks_mod

    class Refusing:
        def __init__(self, **kwargs):
            pass

        def create_task(self, **kwargs):
            raise HostError("write_conflict", "busy")

        def get_task(self, task_id, **kwargs):
            raise HostError("task_not_found", "gone")

    monkeypatch.setattr(tasks_mod, "ProjectKanbanHost", Refusing)
    board = MapBoard(lambda: tmp_path / "hermes")
    with pytest.raises(MapError):
        board.make(title="t", body="b", key="k", by="sahil")
    assert board.read("t1") is None


def test_a_task_made_from_the_map_waits_on_the_real_board_for_a_person(tmp_path, monkeypatch):
    """On Hermes's own board a task made from the map waits, for a person: Hermes's own minute-by-minute
    pass (an AI taking what is new, and what is unblocked going ready) leaves it where it is."""
    try:
        from gateway.kanban_watchers_dispatcher import _KanbanDispatcher
        from hermes_cli import kanban_db, kanban_decompose
    except ImportError:
        if os.environ.get("STEWARD_REQUIRE_NATIVE_HOST") == "1":
            pytest.fail("Native host lane requires a real pinned Hermes runtime")
        pytest.skip("optional native Hermes runtime not installed")
    from types import SimpleNamespace

    from hermes_project_stewardship.kanban.vanilla_host import ProjectKanbanHost

    home = tmp_path / "home"
    (home / "profiles" / "octacon").mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(home))
    board = MapBoard(lambda: home)
    task = board.make(title="From the project map: change abc1234", body=f"Project: p1\n\nCommit: {SHA}",
                      key="project-map:p1:abc1234", by="sahil")
    assert board.read(task)["state"] == "waiting" and board.read(task)["bot"] is None
    asked = []
    monkeypatch.setattr(kanban_decompose, "decompose_task",
                        lambda task_id, **_: asked.append(task_id) or SimpleNamespace(ok=False, reason="only looking"))
    for _ in range(3):
        _KanbanDispatcher(kanban_db, None).auto_decompose_tick(3)
        host = ProjectKanbanHost(hermes_home=home, board="project-map")
        with host._kanban("project-map") as (_, conn, _board):
            kanban_db.recompute_ready(conn)
    assert asked == [], "Hermes never takes a waiting task by itself"
    assert board.read(task) == {"id": task, "title": "From the project map: change abc1234", "bot": None,
                                "state": "waiting"}, "it is still waiting for a person to hand it on"

# ---- one text rule for today's line, history and changes; no links, ever -------

SYNTHETIC_SECRET = "SYNT-MARKER-9f3a7c"


def _git_repo_with_secrets(root: Path) -> Path:
    """Two real commits whose line carries a synthetic secret marker, changed once."""
    place = root / "secret-repo"
    place.mkdir(parents=True)

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True, text=True)

    git("init", "-q")
    git("config", "user.email", "map@test")
    git("config", "user.name", "Map")
    (place / "settings.py").write_text(
        "def greet():\n"
        "    return \"hello\"\n"
        "API_KEY = \"SYNT-MARKER-9f3a7c\"\n"
        "DEBUG = True\n"
    )
    git("add", "settings.py")
    git("commit", "-qm", "first")
    (place / "settings.py").write_text(
        "def greet():\n"
        "    return \"hello there\"\n"
        "API_KEY = \"SYNT-MARKER-9f3a7c\"\n"
        "DEBUG = False\n"
    )
    git("add", "settings.py")
    git("commit", "-qm", "rotate the key api_key=SYNT-MARKER-9f3a7c")
    return place


def _commit_all(place: Path) -> None:
    for args in (["init", "-q"], ["config", "user.email", "map@test"], ["config", "user.name", "Map"],
                 ["add", "-A"], ["commit", "-qm", "first"]):
        subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True)


@pytest.mark.skipif(os.name != "posix", reason="the stand-in helper is a shell script")
def test_opening_a_map_never_starts_the_projects_own_git_helper(tmp_path):
    """A checkout's git config can name a monitor that git starts by itself, with everything Hermes holds in its
    environment. A plain listing shows that the stand-in works; the map must not start it."""
    place = make_project(tmp_path)
    ran, helper = tmp_path / "ran", tmp_path / "helper.sh"
    helper.write_text(f"#!/bin/sh\ntouch '{ran}'\n")
    helper.chmod(0o755)
    _commit_all(place)
    subprocess.run(["git", "config", "core.fsmonitor", str(helper)], cwd=str(place), check=True, capture_output=True)
    subprocess.run(["git", "ls-files"], cwd=str(place), check=True, capture_output=True)
    if not ran.exists():
        pytest.skip("this git does not start the helper for a listing")
    ran.unlink()
    read = reader_mod.read(str(place))
    assert read.coverage["source"] == "git" and read.paths()
    assert not ran.exists(), "reading the project started its helper"


def test_a_large_projects_files_still_come_from_git(tmp_path):
    """Of a check's output 64 KB are kept. Cut short like that, a long file list would send the map to scan the folder
    instead, where files git does not track are read as the project's own."""
    place = tmp_path / "large"
    deep = place / "src" / ("long-folder-name-" * 5)
    deep.mkdir(parents=True)
    for n in range(750):
        (deep / f"module_{n:04d}.py").write_text("")
    _commit_all(place)
    (place / "untracked.py").write_text("mine = True\n")
    listed = reader_mod._git_tracked(place)
    assert listed is not None and len(listed) == 750
    assert len("\0".join(listed)) > MAX_OUTPUT_BYTES, "the list is longer than what is kept of a check"
    read = reader_mod.read(str(place))
    assert read.coverage["source"] == "git" and "untracked.py" not in read.paths()


def test_every_revision_and_change_shown_is_redacted_by_one_rule(tmp_path):
    place = _git_repo_with_secrets(tmp_path)
    folders = [str(place)]
    service = ProjectMap(lambda: folders, board=FakeBoard())
    pid = service.projects()["projects"][0]["id"]
    head = service.technical(pid)["history"]["head"]
    payloads = {
        "simple": service.simple(pid),
        "technical": service.technical(pid),
        "change": service.change(pid, head),
        "secret_now": service.line(pid, "settings.py", 3),
        "safe_now": service.line(pid, "settings.py", 4),
        "safe_before": service.line(pid, "settings.py", 2),
    }
    dumped = json.dumps(payloads, ensure_ascii=False)
    assert SYNTHETIC_SECRET not in dumped, "a secret marker reached a payload"
    secret = payloads["secret_now"]["line"]
    assert secret["text"] == "[redacted]"
    assert secret["before"] == "[redacted]" and secret["after"] == "[redacted]", "both revisions of the old line are redacted"
    safe_now = payloads["safe_now"]["line"]
    assert safe_now["text"] == "DEBUG = False"
    assert safe_now["before"] == "DEBUG = True" and safe_now["after"] == "DEBUG = False", "safe text survives both revisions"
    greeting = payloads["safe_before"]["line"]
    assert greeting["text"] == "    return \"hello there\""
    assert greeting["before"] == "    return \"hello\"" and greeting["after"] == "    return \"hello there\""
    assert payloads["change"]["change"]["subject"] == "[redacted]", "a change title that looks like a secret is redacted too"


def test_the_history_blob_refuses_a_secret_named_file(tmp_path):
    place = _git_repo_with_secrets(tmp_path)
    (place / ".env").write_text("OPENAI_API_KEY=SYNT-MARKER-9f3a7c\n")
    subprocess.run(["git", "add", ".env"], cwd=str(place), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "env"], cwd=str(place), check=True, capture_output=True)
    git = Git(place)
    head = git.head()
    assert head
    assert git.blob(head, ".env") is None
    assert git.blob(head, "config/.env.local") is None
    assert git.before_after(".env", 1) is None


def test_a_line_read_never_follows_a_link_that_stands_in_for_a_file(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("OUTSIDE CONTENT\n")
    place = make_project(tmp_path)
    target = place / "src" / "shop" / "service.py"
    target.unlink()
    os.symlink(outside, target)
    assert _line_at(str(place), "src/shop/service.py", 1) == "", "a symlink substituted for a file is not read"
    read = reader_mod.read(str(place))
    assert read.file("src/shop/service.py") is None
    assert any(one["path"] == "src/shop/service.py" for one in read.skipped)


def test_a_link_to_a_folder_is_not_walked_into(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "leak.py").write_text("leaked = True\n")
    place = make_project(tmp_path)
    os.symlink(outside, place / "linked")
    read = reader_mod.read(str(place))
    assert read.file("linked/leak.py") is None
    assert any(one["path"] == "linked" for one in read.skipped)


def test_a_file_bigger_than_the_bound_is_not_read_by_the_line_reader(tmp_path):
    big = "x" * (reader_mod.MAX_FILE_BYTES + 10)
    place = make_project(tmp_path)
    (place / "src" / "shop" / "big.py").write_text(big)
    assert _line_at(str(place), "src/shop/big.py", 1) == ""


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX mkfifo")
def test_a_special_file_is_refused_without_blocking(tmp_path):
    place = make_project(tmp_path)
    fifo = place / "src" / "shop" / "pipe.py"
    os.mkfifo(fifo)
    started = __import__("time").monotonic()
    assert _line_at(str(place), "src/shop/pipe.py", 1) == ""
    assert reader_mod.open_within(place, "src/shop/pipe.py") is None
    assert __import__("time").monotonic() - started < 2, "a special file must not block the read"


@pytest.mark.skipif(os.name != "posix", reason="needs POSIX directory handles")
def test_every_step_of_a_read_is_pinned_to_its_directory(tmp_path, monkeypatch):
    """open_within walks with dir_fd handles: every open after the root names a relative path with dir_fd."""
    place = make_project(tmp_path)
    calls: list = []
    real_open = os.open

    def traced(path, flags, *, dir_fd=None, **rest):
        calls.append((str(path), dir_fd))
        return real_open(path, flags, dir_fd=dir_fd, **rest)

    monkeypatch.setattr(os, "open", traced)
    monkeypatch.setattr(os, "supports_dir_fd", os.supports_dir_fd | {traced})
    data = reader_mod.open_within(place, "src/shop/service.py")
    assert data and b"from .sub.helper import help_me" in data
    relative = [(path, fd) for path, fd in calls if not os.path.isabs(path)]
    assert [(path, fd is not None) for path, fd in relative] == [
        ("src", True), ("shop", True), ("service.py", True)
    ], calls


def _git_repo_three_versions_of_one_line(root: Path) -> tuple[Path, list[str]]:
    """Three commits, the same line changed twice: two changes a person can pick between."""
    place = root / "three"
    place.mkdir(parents=True)
    shas: list[str] = []

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "map@test")
    git("config", "user.name", "Map")
    for value in ("1", "2", "3"):
        (place / "value.py").write_text(f"value = {value}\nother = keep\n")
        git("add", "value.py")
        git("commit", "-qm", f"value {value}")
        shas.append(git("rev-parse", "HEAD"))
    return place, shas


def test_the_change_picked_is_the_one_compared_not_the_latest(tmp_path):
    place, (_, second, third) = _git_repo_three_versions_of_one_line(tmp_path)
    folders = [str(place)]
    service = ProjectMap(lambda: folders, board=FakeBoard())
    pid = service.projects()["projects"][0]["id"]
    latest = service.line(pid, "value.py", 1)["line"]
    assert latest["before"] == "value = 2" and latest["after"] == "value = 3"
    assert latest["sha"] == third and latest["selected"] is False
    picked = service.line(pid, "value.py", 1, sha=second)["line"]
    assert picked["before"] == "value = 1" and picked["after"] == "value = 2", picked
    assert picked["sha"] == second and picked["selected"] is True
    with pytest.raises(NotThere):
        service.line(pid, "value.py", 1, sha=SHA), "a change that is not this project's is refused, not swapped for the latest"


def test_a_selected_change_that_did_not_touch_the_file_still_compares_that_change(tmp_path):
    place, (first, second, _) = _git_repo_three_versions_of_one_line(tmp_path)
    (place / "untouched.py").write_text("kept = yes\n")
    subprocess.run(["git", "add", "untouched.py"], cwd=str(place), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "add untouched"], cwd=str(place), check=True, capture_output=True)
    folders = [str(place)]
    service = ProjectMap(lambda: folders, board=FakeBoard())
    pid = service.projects()["projects"][0]["id"]
    picked = service.line(pid, "value.py", 1, sha=first)["line"]
    assert picked["sha"] == first, "the picked change is carried through, not swapped"
    assert picked["first_version"] is True

# ---- attribution: unambiguous commits, exact references, verified chats ---------------


def _sha(prefix: str, tail: str) -> str:
    return (prefix + tail * 64)[:40]


def _settled(*shas):
    """What the project's own git answers for these commits: the one a start names, else nothing."""
    def resolve(ref):
        found = [one for one in shas if one.startswith(ref)]
        return found[0] if len(found) == 1 else None
    return resolve


def test_a_short_start_that_two_changes_share_names_neither():
    shas = [_sha("abc1234", "a"), _sha("abc1234", "b"), _sha("abc1234", "c")]
    tasks = [{"id": "t1", "title": "change abc1234", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]
    index = source_index(tasks, "aaaaaaaaaaaa")
    assert [source_of(index, sha, resolve=_settled(*shas)) for sha in shas] == [{"kind": "unknown"}] * 3, \
        "three changes that share a start must not all be given to the one task"


def test_an_exact_reference_names_its_change_even_beside_a_shared_start():
    shas = [_sha("abc1234", "a"), _sha("abc1234", "b"), _sha("abc1234", "c")]
    tasks = [
        {"id": "t1", "title": "change abc1234", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"},
        {"id": "t2", "title": f"change {shas[1]}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"},
    ]
    index = source_index(tasks, "aaaaaaaaaaaa")
    assert source_of(index, shas[0], resolve=_settled(*shas)) == {"kind": "unknown"}, "the shared start names none"
    assert source_of(index, shas[1], resolve=_settled(*shas))["id"] == "t2", "the exact sha names its own change"
    assert source_of(index, shas[2], resolve=_settled(*shas)) == {"kind": "unknown"}


def test_an_exact_reference_needs_no_lookup_at_all():
    sha = _sha("abc1234", "a")
    tasks = [{"id": "t1", "title": f"change {sha}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]

    def nothing_settles(_ref):
        raise AssertionError("an exact full sha names its own commit without asking git")

    got = source_of(source_index(tasks, "aaaaaaaaaaaa"), sha, resolve=nothing_settles)
    assert got["id"] == "t1"


def test_a_short_start_names_a_change_when_it_is_the_only_match():
    shas = [_sha("abc1234", "a"), _sha("def5678", "b")]
    tasks = [{"id": "t1", "title": "change abc1234", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]
    index = source_index(tasks, "aaaaaaaaaaaa")
    assert source_of(index, shas[0], resolve=_settled(*shas))["id"] == "t1"
    assert source_of(index, shas[1], resolve=_settled(*shas)) == {"kind": "unknown"}


def test_a_short_start_is_not_followed_without_the_projects_own_commits():
    sha = _sha("abc1234", "a")
    tasks = [{"id": "t1", "title": "change abc1234", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]
    assert source_of(source_index(tasks, "aaaaaaaaaaaa"), sha) == {"kind": "unknown"}, \
        "without the commits a short start cannot be checked for another match"


def test_a_conflicting_change_outside_the_displayed_window_still_refuses_the_start():
    """The map displays the newest 40 changes; the project's git answers for the whole history."""
    recent = Commit(sha=_sha("abc1234", "a"), author="Map", when="2026-01-01T00:00:00+00:00",
                    subject="newest", files=[{"path": "README.md"}])
    older = Commit(sha=_sha("abc1234", "b"), author="Map", when="2025-01-01T00:00:00+00:00",
                   subject="far outside the window", files=[{"path": "README.md"}])

    class WholeHistory(FakeGit):
        def recent(self, limit: int = 40):
            return [recent]  # only one of the two is ever displayed

        def resolve_commit(self, ref):
            found = [one.sha for one in (recent, older) if one.sha.startswith(ref)]  # git sees both
            return found[0] if len(found) == 1 else None

    tasks = [{"id": "t1", "title": "change abc1234", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]
    index = source_index(tasks, "aaaaaaaaaaaa")
    git = WholeHistory("somewhere")
    assert source_of(index, recent.sha, resolve=git_resolver(git)) == {"kind": "unknown"}, \
        "the older commit is not displayed, but it still makes the start ambiguous"


def test_the_projects_whole_history_settles_a_start_the_displayed_window_never_shows(tmp_path):
    """A start naming a commit older than the displayed window is still settled by the project's git."""
    place = tmp_path / "long"
    place.mkdir(parents=True)

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True, text=True).stdout.strip()

    run("init", "-q")
    run("config", "user.email", "map@test")
    run("config", "user.name", "Map")
    shas: list[str] = []
    for n in range(45):
        (place / "log.txt").write_text(f"line {n}\n")
        run("add", "log.txt")
        run("commit", "-qm", f"entry {n}")
        shas.append(run("rev-parse", "HEAD"))
    oldest = shas[1]
    git = Git(str(place))
    assert oldest not in [one.sha for one in (git.recent() or [])], "the commit is older than the displayed window"
    assert git.resolve_commit(oldest[:7]) == oldest, "the project's git settles it over the whole history"

    tasks = [{"id": "t1", "title": f"change {oldest[:7]}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]
    index = source_index(tasks, "aaaaaaaaaaaa")
    got = source_of(index, oldest, resolve=git_resolver(git))
    assert got["id"] == "t1", "the task that names the old commit still names it"
    assert source_of(index, shas[-1], resolve=git_resolver(git)) == {"kind": "unknown"}


def test_a_commit_outside_the_projects_own_history_names_nothing(tmp_path):
    """Another branch's commit is in git's objects, but not in this project's history: refused."""
    place = tmp_path / "branchy"
    place.mkdir(parents=True)

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True, text=True).stdout.strip()

    run("init", "-q")
    run("config", "user.email", "map@test")
    run("config", "user.name", "Map")
    (place / "a.txt").write_text("main\n")
    run("add", "a.txt")
    run("commit", "-qm", "main")
    main = run("rev-parse", "HEAD")
    run("checkout", "-q", "-b", "elsewhere")
    (place / "b.txt").write_text("elsewhere\n")
    run("add", "b.txt")
    run("commit", "-qm", "on another branch")
    branch = run("rev-parse", "HEAD")
    run("checkout", "-q", "-")
    git = Git(str(place))
    assert git.resolve_commit(branch[:7]) is None, "not in this project's own history"
    assert git.resolve_commit(main[:7]) == main

    tasks = [{"id": "t1", "title": f"change {branch[:7]}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]
    assert source_of(source_index(tasks, "aaaaaaaaaaaa"), branch, resolve=git_resolver(git)) == {"kind": "unknown"}


def test_git_refuses_an_ambiguous_start_without_naming_any_commit(tmp_path):
    """An abbreviation matching two objects names neither; resolve_commit fails closed on that answer."""
    place = tmp_path / "ambig"
    place.mkdir()
    seen = []
    one = "abc1234" + "a" * 33
    two = "abc1234" + "b" * 33

    def runner(argv):
        seen.append(list(argv))
        if any(part.startswith("--disambiguate=") for part in argv):
            return CommandResult(ok=True, exit_code=0, timed_out=False, stdout=f"{one}\n{two}\n",
                                 stderr="", duration_ms=1, command=list(argv))
        return CommandResult(ok=False, exit_code=1, timed_out=False, stdout="", stderr="unexpected",
                             duration_ms=1, command=list(argv))

    git = Git(str(place), runner=runner)
    assert git.resolve_commit("abc1234") is None
    assert not any("merge-base" in call for call in seen), "an unsettled start is never carried further"
    assert not any("^{commit}" in " ".join(call) for call in seen), "a symbolic revision is never asked for"


def _one_commit_repo(root: Path, name: str = "tagged") -> tuple[Path, str]:
    place = root / name
    place.mkdir(parents=True)

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True,
                              text=True).stdout.strip()

    run("init", "-q")
    run("config", "user.email", "map@test")
    run("config", "user.name", "Map")
    (place / "README.md").write_text("# Shop\n")
    run("add", "README.md")
    run("commit", "-qm", "first")
    return place, run("rev-parse", "HEAD")


def test_a_hex_tag_name_is_not_a_commit_reference(tmp_path):
    """A tag whose name looks like a short sha is a revision name, never an object id prefix."""
    place, head = _one_commit_repo(tmp_path)
    assert not head.startswith("deadbee")
    git = Git(str(place))
    assert git.resolve_commit("deadbee") is None
    subprocess.run(["git", "tag", "deadbee"], cwd=str(place), check=True, capture_output=True)
    assert git.resolve_commit("deadbee") is None, "the tag name is not resolved as a revision"
    assert git.commit("deadbee") is None, "a change lookup does not resolve a tag name either"
    assert git.resolve_commit(head) == head, "the full hash still names its commit"
    assert git.resolve_commit(head[:7]) == head, "the legitimate short hash still names its commit"

    pid = _project_id(str(place))
    board = FakeBoard()
    board.tasks_list.append({"id": "t1", "title": "change deadbee", "body": f"Project: {pid}\n\ndeadbee\n",
                             "status": WAITS, "assignee": None})
    service = ProjectMap(lambda: [str(place)], board=board)
    assert service.change(pid, head)["source"] == {"kind": "unknown"}, \
        "a task naming a hex-shaped tag is not attributed to the tagged commit"


def test_a_hex_branch_name_is_not_a_commit_reference(tmp_path):
    place, head = _one_commit_repo(tmp_path, "branchy")
    git = Git(str(place))
    subprocess.run(["git", "branch", "deadbee"], cwd=str(place), check=True, capture_output=True)
    assert git.resolve_commit("deadbee") is None, "the branch name is not resolved as a revision"
    assert git.commit("deadbee") is None
    assert git.resolve_commit(head) == head
    assert git.resolve_commit(head[:12]) == head


def test_an_object_prefix_that_is_not_a_commit_or_does_not_match_names_nothing(tmp_path):
    """The object database answer must carry the prefix and be a commit object, not a blob or tag."""
    place = tmp_path / "objects"
    place.mkdir()
    seen = []
    real = "abc1234" + "c" * 33

    def runner(kind: str, returned: str):
        def run(inner):
            seen.append(list(inner))
            if any(part.startswith("--disambiguate=") for part in inner):
                return CommandResult(ok=True, exit_code=0, timed_out=False, stdout=returned + "\n",
                                     stderr="", duration_ms=1, command=list(inner))
            if "cat-file" in inner:
                return CommandResult(ok=True, exit_code=0, timed_out=False, stdout=kind + "\n",
                                     stderr="", duration_ms=1, command=list(inner))
            return CommandResult(ok=False, exit_code=1, timed_out=False, stdout="", stderr="unexpected",
                                 duration_ms=1, command=list(inner))
        return run

    # A returned object id that does not begin with the asked prefix.
    other = "ffffff" + "d" * 34
    assert Git(str(place), runner=runner("", other)).resolve_commit("abc1234") is None
    # A returned object that is not a commit.
    seen.clear()
    git = Git(str(place), runner=runner("blob", real))
    assert git.resolve_commit("abc1234") is None
    assert not any("merge-base" in call for call in seen), "a non-commit is never carried to the ancestry check"


def test_an_ambiguous_object_id_in_a_real_project_names_no_commit(tmp_path):
    """A commit whose prefix matches more than one object in the object database is refused."""
    place, head = _one_commit_repo(tmp_path, "ambiguous")
    other = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=str(place), input="another object\n",
                           check=True, capture_output=True, text=True).stdout.strip()
    assert other != head
    # Simulate git reporting both objects for a seven-character prefix.
    prefix = head[:7]
    seen = []

    def runner(argv):
        seen.append(list(argv))
        if any(part.startswith("--disambiguate=") for part in argv):
            stdout = f"{head}\n{other}\n" if argv[[i for i, p in enumerate(argv) if p.startswith("--disambiguate=")][0]] == f"--disambiguate={prefix}" else ""
            return CommandResult(ok=True, exit_code=0, timed_out=False, stdout=stdout, stderr="",
                                 duration_ms=1, command=list(argv))
        return CommandResult(ok=False, exit_code=1, timed_out=False, stdout="", stderr="unexpected",
                             duration_ms=1, command=list(argv))

    git = Git(str(place), runner=runner)
    assert git.resolve_commit(prefix) is None
    assert Git(str(place)).resolve_commit(head) == head, "a full hash still resolves with the real git"


def test_a_task_that_names_no_real_commit_is_not_opened_without_a_change(tmp_path):
    place, shas = _git_repo_three_versions_of_one_line(tmp_path)
    pid = _project_id(str(place))
    board = FakeBoard()
    board.tasks_list = [{"id": "t1", "title": "look", "body": f"Project: {pid}\n123456789\n",
                         "status": WAITS, "assignee": None}]
    service = ProjectMap(lambda: [str(place)], board=board)
    with pytest.raises(NotThere):
        service.task(pid, task_id="t1"), "the hex word names no commit of this project"
    with pytest.raises(NotThere):
        service.task(pid, task_id="t1", change="123456789")


def test_a_task_naming_a_real_commit_is_opened_without_a_change(tmp_path):
    place, shas = _git_repo_three_versions_of_one_line(tmp_path)
    pid = _project_id(str(place))
    board = FakeBoard()
    board.tasks_list = [
        {"id": "t1", "title": f"change {shas[1][:7]}", "body": f"Project: {pid}\n", "status": WAITS,
         "assignee": None},
        {"id": "t2", "title": "full", "body": f"Project: {pid}\n\nCommit: {shas[2]}\n", "status": WAITS,
         "assignee": None},
    ]
    service = ProjectMap(lambda: [str(place)], board=board)
    assert service.task(pid, task_id="t1")["task"]["id"] == "t1"
    assert service.task(pid, task_id="t2")["task"]["id"] == "t2"
    with pytest.raises(NotThere):
        service.task(pid, task_id="t1", change=shas[0][:12]), "it names another change"


def test_another_projects_task_never_names_this_change():
    sha = _sha("abc1234", "a")
    tasks = [{"id": "t1", "title": f"change {sha}", "status": WAITS, "body": "Project: bbbbbbbbbbbb\n"}]
    assert source_of(source_index(tasks, "aaaaaaaaaaaa"), sha, resolve=_settled(sha)) == {"kind": "unknown"}


def test_competing_tasks_for_one_change_keep_the_first_in_board_order():
    sha = _sha("abc1234", "a")
    tasks = [
        {"id": "t1", "title": f"change {sha}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"},
        {"id": "t2", "title": f"again {sha}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"},
    ]
    assert source_of(source_index(tasks, "aaaaaaaaaaaa"), sha, resolve=_settled(sha))["id"] == "t1"


def test_a_change_names_its_chat_only_when_the_project_recorded_that_chat():
    sha = _sha("abc1234", "a")
    chats = {"chat-1": {"id": "chat-1", "title": "chat-1"}}
    line = "Fix the shelf\n\nProject-Chat: chat-1\n"
    assert source_of({}, sha, resolve=_settled(sha), message=line, chats=chats) == \
        {"kind": "chat", "id": "chat-1", "title": "chat-1"}
    assert source_of({}, sha, resolve=_settled(sha), message="Fix it\n\nProject-Chat: chat-2\n", chats=chats) == \
        {"kind": "unknown"}, "a chat of another project is never claimed"
    assert source_of({}, sha, resolve=_settled(sha), message="Fix it\n", chats=chats) == {"kind": "unknown"}
    assert source_of({}, sha, resolve=_settled(sha), message=line, chats=None) == {"kind": "unknown"}


def test_a_task_that_names_a_change_wins_over_a_chat_recorded_with_it():
    sha = _sha("abc1234", "a")
    tasks = [{"id": "t1", "title": f"change {sha}", "status": WAITS, "body": "Project: aaaaaaaaaaaa\n"}]
    index = source_index(tasks, "aaaaaaaaaaaa")
    chats = {"chat-1": {"id": "chat-1", "title": "chat-1"}}
    got = source_of(index, sha, resolve=_settled(sha), message="Project-Chat: chat-1\n", chats=chats)
    assert got["kind"] == "task" and got["id"] == "t1", "the task comes first in the agreed order"


def test_the_service_reads_a_chat_from_a_commit_that_names_one_of_this_projects_chats(tmp_path):
    place = make_project(tmp_path / "a", "shop_a")
    sha = _sha("abc1234", "a")
    commit = Commit(sha=sha, author="Map", when="2026-01-01T00:00:00+00:00", subject="Add the shelf",
                    files=[{"path": "README.md"}])

    class ChatGit(FakeGit):
        def __init__(self, folder, messages):
            super().__init__(folder, [commit], available=True)
            self.messages = messages

        def message(self, one):
            return self.messages.get(one)

    git = ChatGit(place, {sha: "Add the shelf\n\nProject-Chat: chat-1\n"})
    pid = _project_id(str(place))
    chats = {pid: {"chat-1": {"id": "chat-1", "title": "chat-1"}}}
    mapped = ProjectMap(lambda: [str(place)], board=FakeBoard(), git=lambda folder: git,
                        chats=lambda asked: chats.get(asked, {}))
    got = mapped.change(pid, sha)
    assert got["source"] == {"kind": "chat", "id": "chat-1", "title": "chat-1"}
    touched = mapped.simple(pid)["touched"]
    assert touched[0]["source"]["kind"] == "chat"

    # the same commit, seen through a map that knows no chats of this project: genuinely unknown
    alone = ProjectMap(lambda: [str(place)], board=FakeBoard(), git=lambda folder: git)
    assert alone.change(pid, sha)["source"] == {"kind": "unknown"}


def test_a_change_opens_only_the_task_that_names_it(tmp_path):
    place, shas = _git_repo_three_versions_of_one_line(tmp_path)
    folders = [str(place)]
    pid = _project_id(str(place))
    board = FakeBoard()
    board.tasks_list = [
        {"id": "t1", "title": f"change {shas[1][:7]}", "body": f"Project: {pid}\n", "status": WAITS,
         "assignee": None},
        {"id": "t2", "title": f"another {shas[2]}", "body": "Project: bbbbbbbbbbbb\n", "status": WAITS,
         "assignee": None},
    ]
    service = ProjectMap(lambda: folders, board=board)
    got = service.task(pid, task_id="t1", change=shas[1][:12])
    assert got["project"]["id"] == pid
    assert got["task"] == {"id": "t1", "title": f"change {shas[1][:7]}", "bot": None, "state": "waiting"}
    assert service.task(pid, task_id="t1")["task"]["id"] == "t1", "this project's task can be opened by its own id"
    with pytest.raises(NotThere):
        service.task(pid, task_id="t1", change=shas[0][:12]), "it names another change"
    with pytest.raises(NotThere):
        service.task(pid, task_id="t2", change=shas[2][:12]), "another project's task is never shown here"
    with pytest.raises(NotThere):
        service.task(pid, task_id="t1", change="deadbeef"), "not a change of this project"
    with pytest.raises(NotThere):
        service.task(pid, task_id="t9", change=shas[1][:12]), "not on the board"
    with pytest.raises(NotThere):
        service.task(pid, task_id="t2"), "a task that names no change of this project is not shown"

def test_the_code_payload_carries_each_change_hunk_redacted_for_the_reading_screens(tmp_path):
    """The file's "What changed" tab renders the patch itself: hunks carry their lines, never a secret."""
    place, shas = _git_repo_three_versions_of_one_line(tmp_path)
    (place / "value.py").write_text("value = 4\nother = keep\napi_key = \"SYNT-HUNK-7c1d\"\n")
    subprocess.run(["git", "commit", "-am", "value 4 with a key"], cwd=str(place), check=True, capture_output=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(place), check=True, capture_output=True,
                          text=True).stdout.strip()
    folders = [str(place)]
    service = ProjectMap(lambda: folders, board=FakeBoard())
    pid = service.projects()["projects"][0]["id"]
    from hermes_project_stewardship.projectmap.atlas import atlas_code
    code = atlas_code(service, pid)
    cid = head[:12]
    assert cid in code["changes"], "the newest change is in the code payload"
    files = code["changes"][cid]["files"]
    assert [one["path"] for one in files] == ["value.py"]
    hunks = files[0]["hunks"]
    assert hunks and len(hunks[0]) == 5, "each hunk is [old start, new start, section, colour map, lines]"
    old_at, new_at, where, colour, text = hunks[0]
    assert isinstance(old_at, int) and isinstance(new_at, int) and where == "" and colour == ""
    rows = text.split("\n")
    assert any(row.startswith("+value = 4") for row in rows), rows
    assert any(row.startswith("-value = 3") for row in rows), "the line it replaced is in the patch"
    assert "SYNT-HUNK-7c1d" not in json.dumps(code), "a secret in a changed line never leaves the backend"
    assert any(row == "+[redacted]" for row in rows), rows
    assert files[0]["add"] >= 2 and files[0]["del"] >= 1


def test_a_deleted_file_still_appears_in_its_commit_change(tmp_path):
    """With the lines that went, under the same rules as any other file: no secret file, nothing that is not text."""
    from hermes_project_stewardship.projectmap.atlas import atlas_code

    place = _git_repo_with_secrets(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True, text=True).stdout.strip()

    (place / "keep.py").write_text("keep = 1\n")
    (place / ".env").write_text("TOKEN=SYNT-GONE-4c2e\n")
    (place / "logo.png").write_bytes(b"\x89PNG")
    git("add", "-A")
    git("commit", "-qm", "more files")
    git("rm", "-q", "settings.py", ".env", "logo.png")
    (place / "keep.py").write_text("keep = 2\n")
    git("commit", "-aqm", "remove settings")
    service = ProjectMap(lambda: [str(place)], board=FakeBoard())
    code = atlas_code(service, _project_id(str(place)))
    files = {one["path"]: one for one in code["changes"][git("rev-parse", "HEAD")[:12]]["files"]}
    assert set(files) == {"keep.py", "settings.py"}
    gone = files["settings.py"]
    assert (gone["how"], gone["add"], gone["del"]) == ("deleted", 0, 4) and "how" not in files["keep.py"]
    assert "-DEBUG = False" in gone["hunks"][0][4] and "SYNT-" not in json.dumps(code)


AWKWARD = {
    "words.js": "import export " * 20_000,
    "blank.py": "\n" * 100_000 + "X = 1\n",
    "keys.sql": "CREATE TABLE t (\n id INT,\n UNIQUE '" + "UNIQUE(" * 40_000 + "'\n);\n",
    "open.sql": "CREATE TABLE t (\n" * 8_000,
    "virtual.sql": "CREATE VIRTUAL TABLE x USING fts5(" * 3_000,
    "classes.py": "class A(\n" * 14_000,
    "routes.py": '@app.get("/x")\n' * 14_000,
    "requirements.txt": "".join(f"lib{n}==1\n" for n in range(40_000)),
    "package.json": json.dumps({"dependencies": {f"lib{n}": "1" for n in range(12_000)}}),
    "nested.json": "[" * 100_000,  # as in the test files of many JSON readers; it kept the whole map from opening
}


@pytest.mark.parametrize("name", sorted(AWKWARD))
def test_an_awkward_file_does_not_hold_up_the_map(tmp_path, name):
    """Hermes waits while a project is read. Each of these is under the size limit, and took from 14 seconds to minutes
    when a file was read again for every fact in it, or a pattern started over at every word."""
    from hermes_project_stewardship.projectmap.atlas import atlas

    place = make_project(tmp_path)
    (place / name).write_text(AWKWARD[name])
    service = ProjectMap(lambda: [str(place)])
    begun = time.process_time()
    drawn = atlas(service, _project_id(str(place)))
    assert time.process_time() - begun < 8
    assert "src/shop/service.py" in json.dumps(drawn), "the rest of the project is drawn as ever"


def test_long_and_unfinished_code_still_gives_its_facts(tmp_path):
    """What keeps an awkward file cheap takes nothing from an ordinary one."""
    place = tmp_path / "kept"
    place.mkdir()
    (place / "bundle.js").write_text('export{a};export const b=1;import{c as d}from"./c.js";' + "x();" * 3_000 + "\n")
    (place / "store.py").write_text(
        'NOTE = "CREATE TABLE unfinished ("\n\nSCHEMA = """\nCREATE TABLE orders (\n    id INTEGER PRIMARY KEY,\n'
        '    shop_id INTEGER REFERENCES shops(id),\n    UNIQUE (shop_id, id)\n);\n"""\n\n\n  \nEVENT = "order.made"\n')
    read = reader_mod.read(str(place))
    files = {one.path: one for one in read.files}
    assert [one["to"] for one in files["bundle.js"].imports] == ["./c.js"]
    tables = {one["name"]: one for one in files["store.py"].tables}
    assert [one["name"] for one in tables["orders"]["columns"]] == ["id", "shop_id"]
    assert {(one["kind"], one["column"]) for one in tables["orders"]["keys"]} >= {("unique", "shop_id"), ("unique", "id")}
    from hermes_project_stewardship.projectmap import atlas_behaviour
    assert [found.groups() for found in atlas_behaviour._CONSTANT.finditer(read.texts["store.py"])] == [("EVENT", "order.made")]


@pytest.mark.skipif(os.name != "posix", reason="needs a symbolic link")
def test_a_line_is_read_again_once_its_file_has_changed(tmp_path):
    from hermes_project_stewardship.projectmap.atlas_tech import text_of

    place = make_project(tmp_path)
    file = place / "src" / "shop" / "service.py"
    file.write_text("first = 1\nsecond = 2\n")
    assert [text_of(str(place), "src/shop/service.py", n) for n in (1, 2, 3)] == ["first = 1", "second = 2", None]
    file.write_text("changed = 1\n")
    assert text_of(str(place), "src/shop/service.py", 1) == "changed = 1"
    if os.name != "nt":  # Windows tells no time of the last change, only size and date
        was = file.stat()
        file.write_text("another = 1\n")
        os.utime(file, ns=(was.st_atime_ns, was.st_mtime_ns))  # as long as before, and dated as before
        assert file.stat().st_size == was.st_size
        assert text_of(str(place), "src/shop/service.py", 1) == "another = 1"
    outside = tmp_path / "outside.py"
    outside.write_text("private = 1\n")
    file.unlink()
    file.symlink_to(outside)
    assert text_of(str(place), "src/shop/service.py", 1) is None, "what was read before opens no way out of the project"


def test_files_outside_the_reading_cost_one_question_per_change(tmp_path):
    """A change can touch thousands of files that are gone or outside the reading window. Asking git about each of them
    would keep the page waiting for minutes."""
    from hermes_project_stewardship.projectmap.atlas import atlas_code

    place = tmp_path / "moved"
    (place / "old").mkdir(parents=True)
    for n in range(30):
        (place / "old" / f"part_{n}.py").write_text(f"part = {n}\n" * 4)
    _commit_all(place)
    subprocess.run(["git", "mv", "old", "new"], cwd=str(place), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "move them"], cwd=str(place), check=True, capture_output=True)
    asked = []

    class Counting(Git):
        def _run(self, argv):
            asked.append(argv)
            return super()._run(argv)

    service = ProjectMap(lambda: [str(place)], board=FakeBoard(), git=lambda folder: Counting(folder))
    code = atlas_code(service, _project_id(str(place)))
    assert [len(change["files"]) for change in code["changes"].values()] == [30], "only the move has files to show"
    assert len([argv for argv in asked if "show" in argv]) <= 32, "30 for the files shown, one for each change"
