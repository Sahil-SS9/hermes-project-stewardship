"""The project map through its real routes and both plugin proxies.

What is pinned here:
- the routes list only the projects Hermes knows, and refuse an unknown one with 404;
- the reads need no permission, and say whether the person asking may write;
- the one write -- making a task from a change -- is refused for a bot and allowed for a signed-in person,
  and the task waits;
- a change that is not a sha, or a body that says more than it is asked, is refused with nothing made;
- the app ships the routes, and both copies of the plugin proxy forward them, project isolation and all.
"""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi import APIRouter, FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from hermes_project_stewardship.api.server import create_app  # noqa: E402
from hermes_project_stewardship.kanban import ReferenceKanbanAdapter  # noqa: E402
from hermes_project_stewardship.persistence.store import Store  # noqa: E402
from hermes_project_stewardship.projectmap.routes import WRITE_CAPABILITY, install  # noqa: E402
from hermes_project_stewardship.projectmap.service import ProjectMap, _project_id  # noqa: E402
from hermes_project_stewardship.projectmap.tasks import WAITS, MapBoard, state_of  # noqa: E402

V = "/stewardship/v1"
ROOT = Path(__file__).parents[1]
PROXIES = [ROOT / "dashboard" / "plugin_api.py",
           ROOT / "hermes_dockyard_plugin" / "dashboard" / "plugin_api.py"]
TOKEN = "synthetic-desktop-token"
HEADERS = {"x-hermes-session-token": TOKEN}
BASE = "/api/plugins/hermes-project-stewardship"
SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"


class FakeBoard:
    """The map's board, answered from a list: enough for the routes, without Hermes."""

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
            return self._by_key[key]
        task = {"id": f"t_{len(self.tasks_list) + 1}", "title": title, "body": body,
                "status": "backlog", "assignee": None, "by": by, "key": key}
        self.tasks_list.append(task)
        self._by_key[key] = task["id"]
        return task["id"]


class FakeGit:
    """One folder's history: enough for the routes, without a repository."""

    def __init__(self, folder) -> None:
        self.folder = str(folder)

    def available(self) -> bool:
        return False

    def head(self):
        return None

    def recent(self, limit: int = 40):
        return []

    def commit(self, sha):
        return None

    def last_touched(self, path):
        return None

    def before_after(self, path, line, sha=None):
        return None

    def blob(self, revision, path):
        return None

    def resolve_commit(self, ref):
        return None


class FakePreferences:
    """Saved display names, in memory: enough for the routes."""

    def __init__(self) -> None:
        self.saved: dict = {}

    def names(self, pid: str) -> dict:
        return dict(self.saved.get(pid, {}))

    def set_name(self, pid: str, part: str, name: str, *, actor: str) -> dict:
        self.saved.setdefault(pid, {})[part] = name
        return self.names(pid)


class FakeFavourites:
    """Starred drawings per person and project, in memory: enough for the routes."""

    def __init__(self) -> None:
        self.saved: dict = {}

    def list(self, pid: str, user: str) -> list:
        return list(self.saved.get((user, pid), []))

    def set(self, pid: str, drawing: str, starred: bool, *, user: str, actor: str) -> list:
        from hermes_project_stewardship.projectmap.favourites import known_drawing
        if not known_drawing(drawing):
            raise ValueError("that is not a drawing this map knows")
        current = self.list(pid, user)
        if starred and drawing not in current:
            current.append(drawing)
        if not starred:
            current = [one for one in current if one != drawing]
        self.saved[(user, pid)] = current
        return current


def make_project(root: Path, name: str) -> Path:
    place = root / name
    (place / "src" / name).mkdir(parents=True)
    (place / "src" / name / "__init__.py").write_text("")
    (place / "src" / name / "service.py").write_text(
        "from .helper import help_me\n\n\n@router.get(\"/x\")\ndef run():\n    return help_me()\n")
    (place / "src" / name / "helper.py").write_text("def help_me():\n    return 1\n")
    (place / "README.md").write_text(f"# {name}\n\nA shop of parts.\n")
    return place


def _authority(human: bool):
    def authority(capability: str) -> str:
        if not human:
            raise HTTPException(403, "only a signed-in person can change the project map")
        if capability != WRITE_CAPABILITY:
            raise HTTPException(403, "that capability is not held")
        return "sahil"
    return authority


@pytest.fixture()
def world(tmp_path):
    first = make_project(tmp_path / "a", "shop_a")
    second = make_project(tmp_path / "b", "shop_b")
    board = FakeBoard()
    preferences = FakePreferences()
    favourites = FakeFavourites()
    project_map = ProjectMap(lambda: [str(first), str(second)], board=board,
                             git=lambda folder: FakeGit(folder), preferences=preferences, favourites=favourites)
    return SimpleNamespace(first=first, second=second, board=board, preferences=preferences,
                           favourites=favourites, map=project_map,
                           pid_first=_project_id(str(first)), pid_second=_project_id(str(second)))


def _client(world, human: bool = True):
    app = FastAPI()
    router = APIRouter()
    install(router, world.map, authority=_authority(human))
    app.include_router(router, prefix=V)
    return TestClient(app)


# ---- the routes ------------------------------------------------------------------


def test_the_routes_list_only_projects_hermes_knows(world):
    listing = _client(world).get(f"{V}/project-map/projects").json()
    assert [one["id"] for one in listing["projects"]] == [world.pid_first, world.pid_second]
    assert [one["name"] for one in listing["projects"]] == ["shop_a", "shop_b"]
    assert listing["can_write"] is True


def test_an_unknown_project_is_refused(world):
    client = _client(world)
    assert client.get(f"{V}/project-map/projects/nope").status_code == 404
    assert client.get(f"{V}/project-map/projects/nope/technical").status_code == 404


def test_the_two_views_of_a_project(world):
    client = _client(world)
    view = client.get(f"{V}/project-map/projects/{world.pid_first}")
    assert view.status_code == 200, view.text
    body = view.json()
    assert body["project"]["id"] == world.pid_first
    assert body["state"] == "ready"
    assert body["can_write"] is True
    technical = client.get(f"{V}/project-map/projects/{world.pid_first}/technical")
    assert technical.status_code == 200, technical.text
    assert technical.json()["state"] == "ready"


def test_the_drills_of_a_project(world):
    client = _client(world)
    part = client.get(f"{V}/project-map/projects/{world.pid_first}/part", params={"name": "shop_a"})
    assert part.status_code == 200, part.text
    assert part.json()["part"]["name"] == "shop_a"
    opened = client.get(f"{V}/project-map/projects/{world.pid_first}/file",
                        params={"path": "src/shop_a/service.py"})
    assert opened.status_code == 200, opened.text
    line = client.get(f"{V}/project-map/projects/{world.pid_first}/line",
                      params={"path": "src/shop_a/service.py", "line": 1})
    assert line.status_code == 200, line.text
    assert line.json()["line"]["text"] == "from .helper import help_me"
    missing = client.get(f"{V}/project-map/projects/{world.pid_first}/file", params={"path": "ghost.py"})
    assert missing.status_code == 404


def test_a_bot_cannot_make_a_task_and_a_person_can(world):
    bot = _client(world, human=False)
    assert bot.get(f"{V}/project-map/projects").json()["can_write"] is False
    refused = bot.post(f"{V}/project-map/projects/{world.pid_first}/task", json={"sha": SHA})
    assert refused.status_code == 403
    assert world.board.tasks_list == [], "nothing was made"
    person = _client(world)
    made = person.post(f"{V}/project-map/projects/{world.pid_first}/task", json={"sha": SHA})
    assert made.status_code == 200, made.text
    assert made.json() == {"task_id": "t_1", "board": "Project map", "state": "waiting"}
    assert len(world.board.tasks_list) == 1


def test_a_change_that_is_not_a_sha_is_refused(world):
    client = _client(world)
    assert client.get(f"{V}/project-map/projects/{world.pid_first}/change",
                      params={"sha": "not-a-sha"}).status_code == 422
    assert client.post(f"{V}/project-map/projects/{world.pid_first}/task",
                       json={"sha": "zz"}).status_code == 422
    assert world.board.tasks_list == []


def test_a_body_that_says_more_than_it_is_asked_is_refused(world):
    client = _client(world)
    assert client.post(f"{V}/project-map/projects/{world.pid_first}/task",
                       json={"sha": SHA, "actor": "someone"}).status_code == 422
    assert world.board.tasks_list == []


def test_the_task_route_opens_the_task_a_change_names(tmp_path):
    place = make_project(tmp_path / "c", "shop_c")

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True,
                              text=True).stdout.strip()

    run("init", "-q")
    run("config", "user.email", "map@test")
    run("config", "user.name", "Map")
    (place / "README.md").write_text("# shop_c\n\nfirst\n")
    run("add", "README.md")
    run("commit", "-qm", "first")
    first = run("rev-parse", "HEAD")
    (place / "README.md").write_text("# shop_c\n\nsecond\n")
    run("add", "README.md")
    run("commit", "-qm", "second")
    second = run("rev-parse", "HEAD")

    board = FakeBoard()
    pid = _project_id(str(place))
    title = f"From the project map: change {second[:12]}"
    board.tasks_list = [
        {"id": "t1", "title": title, "status": WAITS, "assignee": None,
         "body": f"Project: {pid}\n\nCommit: {second}\n"},
    ]
    project_map = ProjectMap(lambda: [str(place)], board=board)
    app = FastAPI()
    router = APIRouter()
    install(router, project_map, authority=_authority(True))
    app.include_router(router, prefix=V)
    client = TestClient(app)

    opened = client.get(f"{V}/project-map/projects/{pid}/task", params={"task": "t1", "change": second[:12]})
    assert opened.status_code == 200, opened.text
    assert opened.json()["task"] == {"id": "t1", "title": title, "bot": None, "state": "waiting"}
    assert client.get(f"{V}/project-map/projects/{pid}/task", params={"task": "t1"}).status_code == 200
    other = client.get(f"{V}/project-map/projects/{pid}/task", params={"task": "t1", "change": first[:12]})
    assert other.status_code == 404, "a task that names another change is not opened by this one"
    assert client.get(f"{V}/project-map/projects/{pid}/task",
                      params={"task": "zz", "change": second[:12]}).status_code == 404
    assert client.get(f"{V}/project-map/projects/{pid}/task",
                      params={"task": "t1", "change": "nope"}).status_code == 422


def test_the_task_route_verifies_a_real_commit_when_the_change_is_omitted(tmp_path):
    place = make_project(tmp_path / "c", "shop_c")

    def run(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=str(place), check=True, capture_output=True,
                              text=True).stdout.strip()

    run("init", "-q")
    run("config", "user.email", "map@test")
    run("config", "user.name", "Map")
    (place / "README.md").write_text("# shop_c\n\nfirst\n")
    run("add", "README.md")
    run("commit", "-qm", "first")
    first = run("rev-parse", "HEAD")
    (place / "README.md").write_text("# shop_c\n\nsecond\n")
    run("add", "README.md")
    run("commit", "-qm", "second")
    second = run("rev-parse", "HEAD")

    board = FakeBoard()
    pid = _project_id(str(place))
    board.tasks_list = [
        {"id": "t_bad", "title": "look", "status": WAITS, "assignee": None,
         "body": f"Project: {pid}\n123456789\n"},
        {"id": "t_ok", "title": f"change {second[:12]}", "status": WAITS, "assignee": None,
         "body": f"Project: {pid}\n\nCommit: {second}\n"},
    ]
    project_map = ProjectMap(lambda: [str(place)], board=board)
    app = FastAPI()
    router = APIRouter()
    install(router, project_map, authority=_authority(True))
    app.include_router(router, prefix=V)
    client = TestClient(app)

    assert client.get(f"{V}/project-map/projects/{pid}/task",
                      params={"task": "t_bad"}).status_code == 404, \
        "a task naming no commit of this project is not opened without a change"
    assert client.get(f"{V}/project-map/projects/{pid}/task",
                      params={"task": "t_bad", "change": "123456789"}).status_code == 404
    opened = client.get(f"{V}/project-map/projects/{pid}/task", params={"task": "t_ok"})
    assert opened.status_code == 200, opened.text
    assert opened.json()["task"]["id"] == "t_ok"
    assert client.get(f"{V}/project-map/projects/{pid}/task",
                      params={"task": "t_ok", "change": second[:12]}).status_code == 200
    assert client.get(f"{V}/project-map/projects/{pid}/task",
                      params={"task": "t_ok", "change": first[:12]}).status_code == 404


# ---- saved part display names ------------------------------------------------------


def test_the_rename_route_saves_a_display_name_and_refuses_a_bot(world):
    bot = _client(world, human=False)
    refused = bot.put(f"{V}/project-map/projects/{world.pid_first}/name",
                      json={"part": "shop_a", "name": "Kitchen shelf"})
    assert refused.status_code == 403

    client = _client(world)
    saved = client.put(f"{V}/project-map/projects/{world.pid_first}/name",
                       json={"part": "shop_a", "name": "  Kitchen   shelf "})
    assert saved.status_code == 200, saved.text
    assert saved.json()["name"] == "Kitchen shelf"
    assert saved.json()["names"] == {"shop_a": "Kitchen shelf"}
    assert world.preferences.saved[world.pid_first] == {"shop_a": "Kitchen shelf"}
    assert client.put(f"{V}/project-map/projects/{world.pid_first}/name",
                      json={"part": "nowhere", "name": "Kitchen shelf"}).status_code == 404
    assert client.put(f"{V}/project-map/projects/{world.pid_first}/name",
                      json={"part": "shop_a", "name": "x" * 41}).status_code == 422
    assert client.put(f"{V}/project-map/projects/{world.pid_first}/name",
                      json={"part": "shop_a", "name": "Two\nlines"}).status_code == 422
    assert client.put(f"{V}/project-map/projects/{world.pid_first}/name",
                      json={"part": "shop_a", "name": "Kitchen shelf", "actor": "someone"}).status_code == 422


# ---- the app and both proxies ----------------------------------------------------


def test_the_app_ships_the_map_routes(tmp_path):
    store = Store(tmp_path / "map.db")
    app = create_app(store, kanban_adapter=ReferenceKanbanAdapter(store))
    try:
        # Asked for, not read off app.routes: an included router is mounted there as one lazy entry, so the
        # only honest check that the app ships the map is that its routes answer a request.
        client = TestClient(app)
        listing = client.get(f"{V}/project-map/projects")
        assert listing.status_code == 200, listing.text
        body = listing.json()
        assert "projects" in body and "can_write" in body
        assert body["can_write"] is False, "no signed-in person here, so nothing may be written"
    finally:
        store.close()


@pytest.mark.parametrize("known_as", ["id", "slug"])
def test_a_change_made_in_a_chat_with_the_project_offers_that_chat(real_host, tmp_path, known_as):
    """On a real Hermes, through the app: the map knows a project by its folder, the chat links by the name it was set up
    under here, which is Hermes's id for it or its short name."""
    world, _ = real_host
    place = make_project(tmp_path / "work", "shop")
    native = world.adapter.host.provision_project(
        idempotency_key="shop", name="Shop", slug="shop", board_slug="shop", description="A shop of parts",
        lead_profile="default", repo_path=str(place))["project"]
    name = world.project(str(native[known_as]))
    with world.store.tx() as cx:
        cx.execute("INSERT INTO project_chat_links(project_id, profile, created_by, created_at, expires_at, session_id, claimed_at)"
                   " VALUES (?, 'default', 'sahil', '2026-12-31', '2026-12-31', 'chat-1', '2026-12-31')", (name,))
    for args in (["init", "-q"], ["config", "user.email", "map@test"], ["config", "user.name", "Map"], ["add", "-A"],
                 ["commit", "-qm", "Add the shop\n\nProject-Chat: chat-1"]):
        subprocess.run(["git", *args], cwd=place, check=True, capture_output=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=place, check=True, capture_output=True, text=True).stdout.strip()
    client = TestClient(create_app(world.store, kanban_adapter=world.adapter))
    change = client.get(f"{V}/project-map/projects/{_project_id(str(place))}/change", params={"sha": sha})
    assert change.status_code == 200, change.text
    assert change.json()["source"]["kind"] == "chat" and change.json()["source"]["id"] == "chat-1", change.text


@pytest.mark.parametrize("known_as", ["p-1", "shop"])
def test_the_app_finds_a_folders_chats_by_id_or_short_name(tmp_path, monkeypatch, known_as):
    from hermes_project_stewardship.persistence.chat_links import ChatLinkService

    monkeypatch.setattr(MapBoard, "project_keys", lambda self: [("/work/other", ("p-2", "other")), ("/work/shop", ("p-1", "shop"))])
    monkeypatch.setattr(ChatLinkService, "claimed", lambda self, name: {f"chat of {name}": {}} if name in (known_as, "p-2") else {})
    store = Store(tmp_path / "map-chat.db")
    try:
        chats = create_app(store, kanban_adapter=ReferenceKanbanAdapter(store)).state.project_map._chats_for
        assert chats(_project_id("/work/shop")) == {f"chat of {known_as}": {}}, "its own chats, and no other project's"
        assert chats(_project_id("/work/unknown")) == {}
    finally:
        store.close()


def _proxy_client(proxy: Path, name: str, tmp_path, monkeypatch, world):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(tmp_path))
    monkeypatch.setenv("STEWARD_DB_PATH", str(tmp_path / "db.sqlite"))
    monkeypatch.setenv("DOCKYARD_ACTOR_ID", "trusted-desktop")
    monkeypatch.delenv("STEWARD_RPC_TOKEN", raising=False)
    monkeypatch.setenv("HERMES_DASHBOARD_SESSION_TOKEN", TOKEN)
    spec = importlib.util.spec_from_file_location(name, proxy)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = create_app(module._store, kanban_adapter=ReferenceKanbanAdapter(module._store),
                     auth_principal="trusted-desktop", auth_principal_is_human=True,
                     capabilities=[WRITE_CAPABILITY])
    project_map = app.state.project_map
    project_map._folders = lambda: [str(world.first), str(world.second)]
    project_map._board = world.board
    project_map._git = getattr(world, "git", None) or (lambda folder: FakeGit(folder))
    project_map._preferences = getattr(world, "preferences", None)
    module._app = app
    module._client = module.httpx.AsyncClient(
        transport=module.httpx.ASGITransport(app=app), base_url="http://dockyard.test")
    host = FastAPI()
    host.include_router(module.plugin_api, prefix=BASE)
    return TestClient(host)


@pytest.mark.parametrize("proxy", PROXIES, ids=["root", "dockyard"])
def test_both_proxies_forward_the_map(proxy, tmp_path, monkeypatch, world):
    client = _proxy_client(proxy, f"map_proxy_{proxy.parent.name}", tmp_path, monkeypatch, world)
    listing = client.get(f"{BASE}/project-map/projects", headers=HEADERS)
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert [one["id"] for one in body["projects"]] == [world.pid_first, world.pid_second]
    made = client.post(f"{BASE}/project-map/projects/{world.pid_first}/task",
                      headers=HEADERS, json={"sha": SHA, "title": "Fix the shop"})
    assert made.status_code == 200, made.text
    assert made.json()["state"] == "waiting"
    assert world.board.tasks_list[-1]["title"] == "Fix the shop"
    view = client.get(f"{BASE}/project-map/projects/{world.pid_second}", headers=HEADERS)
    assert view.status_code == 200, view.text
    assert view.json()["project"]["id"] == world.pid_second, "each project is read on its own"


@pytest.mark.parametrize("proxy", PROXIES, ids=["root", "dockyard"])
def test_both_proxies_verify_task_ownership_when_the_change_is_omitted(proxy, tmp_path, monkeypatch, world):
    class LiveGit(FakeGit):
        def available(self) -> bool:
            return True

        def head(self):
            return SHA

        def resolve_commit(self, ref):
            text = str(ref or "").strip().lower()
            return SHA if len(text) >= 7 and SHA.startswith(text) else None

    world.git = lambda folder: LiveGit(folder)
    world.board.tasks_list = [
        {"id": "t_bad", "title": "look", "status": WAITS, "assignee": None,
         "body": f"Project: {world.pid_first}\n123456789\n"},
        {"id": "t_ok", "title": f"change {SHA[:12]}", "status": WAITS, "assignee": None,
         "body": f"Project: {world.pid_first}\n\nCommit: {SHA}\n"},
    ]
    client = _proxy_client(proxy, f"map_proxy_{proxy.parent.name}", tmp_path, monkeypatch, world)
    base = f"{BASE}/project-map/projects/{world.pid_first}/task"
    assert client.get(base, headers=HEADERS, params={"task": "t_bad"}).status_code == 404
    assert client.get(base, headers=HEADERS,
                      params={"task": "t_bad", "change": "123456789"}).status_code == 404
    ok = client.get(base, headers=HEADERS, params={"task": "t_ok"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["task"]["id"] == "t_ok"
    assert client.get(base, headers=HEADERS,
                      params={"task": "t_ok", "change": SHA[:12]}).status_code == 200


@pytest.mark.parametrize("proxy", PROXIES, ids=["root", "dockyard"])
def test_both_proxies_forward_the_display_name_save(proxy, tmp_path, monkeypatch, world):
    client = _proxy_client(proxy, f"map_proxy_{proxy.parent.name}", tmp_path, monkeypatch, world)
    base = f"{BASE}/project-map/projects/{world.pid_first}/name"
    saved = client.put(base, headers=HEADERS, json={"part": "shop_a", "name": "Kitchen shelf"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["names"] == {"shop_a": "Kitchen shelf"}
    assert world.preferences.saved[world.pid_first] == {"shop_a": "Kitchen shelf"}
    assert client.put(base, headers=HEADERS,
                      json={"part": "nowhere", "name": "Kitchen shelf"}).status_code == 404

def test_favourites_routes_star_unstar_isolate_and_refuse_bots(world):
    client = _client(world)
    base = f"{V}/project-map/projects/{world.pid_first}/favourites"
    assert client.get(base).status_code == 200 and client.get(base).json()["favourites"] == []
    saved = client.put(base, json={"drawing": "parts", "starred": True})
    assert saved.status_code == 200, saved.text
    assert saved.json()["favourites"] == ["parts"]
    assert client.get(base).json()["favourites"] == ["parts"]
    assert client.get(f"{V}/project-map/projects/{world.pid_second}/favourites").json()["favourites"] == [], "per project"
    removed = client.put(base, json={"drawing": "parts", "starred": False})
    assert removed.status_code == 200 and removed.json()["favourites"] == []
    assert client.put(base, json={"drawing": "not-a-drawing", "starred": True}).status_code == 422
    assert client.put(base, json={"drawing": "simple", "starred": True, "actor": "someone"}).status_code == 422
    assert client.put(f"{V}/project-map/projects/nope/favourites",
                      json={"drawing": "simple", "starred": True}).status_code == 404
    bot = _client(world, human=False)
    assert bot.put(base, json={"drawing": "simple", "starred": True}).status_code == 403, "a bot may not star"
    assert bot.get(base).json()["favourites"] == []


@pytest.mark.parametrize("proxy", PROXIES, ids=["root", "dockyard"])
def test_both_proxies_forward_favourites(proxy, tmp_path, monkeypatch, world):
    client = _proxy_client(proxy, f"fav_proxy_{proxy.parent.name}", tmp_path, monkeypatch, world)
    base = f"{BASE}/project-map/projects/{world.pid_first}/favourites"
    assert client.get(base, headers=HEADERS).json()["favourites"] == []
    saved = client.put(base, headers=HEADERS, json={"drawing": "simple", "starred": True})
    assert saved.status_code == 200, saved.text
    assert saved.json()["favourites"] == ["simple"]
    assert client.get(base, headers=HEADERS).json()["favourites"] == ["simple"], "persisted through the app store"
    assert client.put(base, headers=HEADERS, json={"drawing": "nope", "starred": True}).status_code == 422
    removed = client.put(base, headers=HEADERS, json={"drawing": "simple", "starred": False})
    assert removed.status_code == 200 and removed.json()["favourites"] == []


class SecretGit(FakeGit):
    """A host whose history answers with a raw secret in both revisions of one line."""

    MARKER = "SYNT-MARKER-9f3a7c"

    def available(self) -> bool:
        return True

    def head(self):
        return SHA

    def last_touched(self, path):
        return SHA, "2026-12-28T00:00:00+00:00"

    def before_after(self, path, line, sha=None):
        if path.endswith("service.py") and line == 4:
            return {"sha": SHA, "when": "2026-12-28T00:00:00+00:00",
                    "before": f'API_KEY = "{self.MARKER}"', "after": f'API_KEY = "{self.MARKER}"',
                    "first_version": False}
        return None

    def recent(self, limit: int = 40):
        from hermes_project_stewardship.projectmap.history import Commit

        return [Commit(sha=SHA, author="Map", when="2026-12-28T00:00:00+00:00",
                       subject=f"key api_key={self.MARKER}", files=[{"status": "M", "path": "src/shop_a/service.py"}])]

    def commit(self, sha):
        if sha != SHA:
            return None
        return self.recent()[0]


def test_no_revision_of_a_line_leaves_the_routes_with_a_secret(tmp_path):
    place = make_project(tmp_path / "c", "shop_a")
    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard(), git=lambda folder: SecretGit(folder))
    shared = SimpleNamespace(map=project_map, pid=_project_id(str(place)))
    client = _client(shared)
    payloads = [
        client.get(f"{V}/project-map/projects/{shared.pid}"),
        client.get(f"{V}/project-map/projects/{shared.pid}/technical"),
        client.get(f"{V}/project-map/projects/{shared.pid}/line",
                   params={"path": "src/shop_a/service.py", "line": 4}),
        client.get(f"{V}/project-map/projects/{shared.pid}/change", params={"sha": SHA}),
    ]
    for response in payloads:
        assert response.status_code == 200, response.text
        assert SecretGit.MARKER not in response.text, "a secret marker reached a route reply"
    line = payloads[2].json()["line"]
    assert line["before"] == "[redacted]" and line["after"] == "[redacted]"
    assert line["text"], "the current line still shows, by the same rule"


@pytest.mark.parametrize("proxy", PROXIES, ids=["root", "dockyard"])
def test_both_proxies_forward_a_redacted_history_line(proxy, tmp_path, monkeypatch):
    place = make_project(tmp_path / "d", "shop_a")
    other = make_project(tmp_path / "e", "shop_b")
    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard(), git=lambda folder: SecretGit(folder))
    shared = SimpleNamespace(first=place, second=other, board=FakeBoard(), map=project_map,
                             pid_first=_project_id(str(place)), pid_second=_project_id(str(other)),
                             git=lambda folder: SecretGit(folder))
    client = _proxy_client(proxy, f"map_proxy_{proxy.parent.name}", tmp_path, monkeypatch, shared)
    forwarded = client.get(f"{BASE}/project-map/projects/{shared.pid_first}/line",
                           headers=HEADERS, params={"path": "src/shop_a/service.py", "line": 4})
    assert forwarded.status_code == 200, forwarded.text
    assert SecretGit.MARKER not in forwarded.text
    assert forwarded.json()["line"]["before"] == "[redacted]"


def test_the_atlas_is_built_from_the_projects_own_files_with_proofs_that_hold(tmp_path):
    import subprocess

    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "store.py").write_text(
        'import sqlite3\n\ndef db():\n    conn = sqlite3.connect("shop.db")\n'
        '    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")\n    return conn\n')
    (place / "src" / "core" / "service.py").write_text(
        "from .store import db\nimport json\n\ndef add(name):\n    return db()\n")
    (place / "README.md").write_text("# Shop\nA shop.\n")
    for args in (["init", "-q"], ["config", "user.email", "map@test"], ["config", "user.name", "Map"],
                 ["add", "-A"], ["commit", "-qm", "Add the shop"]):
        subprocess.run(["git", *args], cwd=place, check=True, capture_output=True)

    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard())
    pid = _project_id(str(place))
    client = _client(SimpleNamespace(map=project_map, pid=pid))
    got = client.get(f"{V}/project-map/projects/{pid}/atlas")
    assert got.status_code == 200, got.text
    data = got.json()
    project = data["projects"][0]
    assert {part["name"] for part in project["parts"]} >= {"core"}
    assert project["path"], "at least one main part makes the bold path"
    assert {zone["name"] for zone in project["zones"]}
    assert project["base"]["parts"] is not None
    graphs = {g["id"]: g for g in data["drawn"][pid]["graphs"]}
    assert {"context", "blocks", "parts"} <= set(graphs)
    for graph in graphs.values():
        for node in graph["nodes"]:
            assert "x" in node and node["w"] > 0 and node["h"] > 0, node["id"]
        for edge in graph["edges"]:
            for path, line, text in edge["proof"]:
                lines = (place / path).read_text().splitlines()
                assert lines[line - 1].strip() == text, f"{path}:{line} proof does not match the file"
    code = client.get(f"{V}/project-map/projects/{pid}/atlas/code")
    assert code.status_code == 200 and "src/core/store.py" in code.json()["files"]
    tech = data["tech"][pid]
    assert all("name" in route for route in tech["routes"]), "each endpoint names its handler"
    assert tech["docs"] and all(isinstance(d["at"], int) and isinstance(d["since"], int) for d in tech["docs"]), \
        "each document says when it last changed and how many changes landed since"
    assert all({"name", "want", "kind", "parts"} <= set(lib) for lib in tech["libs"])


def test_the_atlas_draws_the_data_models_the_build_and_the_libraries_from_the_code(tmp_path):
    """Every technical drawing the approved screens offer is built from the project's own files, and each
    line and key it claims stands where it says it does."""
    place = tmp_path / "shop"
    (place / "src" / "shop").mkdir(parents=True)
    (place / "src" / "shop" / "__init__.py").write_text("")
    (place / "src" / "shop" / "store.py").write_text(
        "import sqlite3\n\n\ndef db():\n    conn = sqlite3.connect('shop.db')\n"
        "    conn.execute(\"\"\"CREATE TABLE items (\n"
        "        id INTEGER PRIMARY KEY,\n"
        "        name TEXT NOT NULL,\n"
        "        shelf_id INTEGER REFERENCES shelves(id) ON DELETE CASCADE\n"
        "    )\"\"\")\n"
        "    conn.execute(\"CREATE TABLE shelves (id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT)\")\n"
        "    return conn\n")
    (place / "src" / "shop" / "service.py").write_text(
        "from .store import db\n\n\ndef add(name):\n"
        "    db().execute(\"INSERT INTO items (name) VALUES (?)\", (name,))\n"
        "    return db().execute(\"SELECT name FROM items\").fetchall()\n")
    (place / "package.json").write_text(
        '{"name": "shop", "scripts": {"build": "vite build", "test": "vitest run"},\n'
        ' "dependencies": {"left-pad": "^1.3.0"}}\n')
    (place / ".github" / "workflows").mkdir(parents=True)
    (place / ".github" / "workflows" / "ci.yml").write_text(
        "name: Shop checks\non:\n  pull_request:\n  push:\n    branches: [main]\njobs:\n"
        "  build:\n    name: Build and test\n    strategy:\n      matrix:\n        python: ['3.11', '3.12']\n"
        "    steps:\n      - name: Check out\n      - name: Run tests\n"
        "  ship:\n    name: Publish image\n    needs: [build]\n    if: github.event_name == 'push'\n"
        "    steps:\n      - name: Push image\n")
    (place / "requirements.txt").write_text("pyyaml>=6,<7\n")
    (place / "README.md").write_text("# Shop\n\nA shop.\n")
    for args in (["init", "-q"], ["config", "user.email", "map@test"], ["config", "user.name", "Map"],
                 ["add", "-A"], ["commit", "-qm", "Add the shop"]):
        import subprocess
        subprocess.run(["git", *args], cwd=place, check=True, capture_output=True)

    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard())
    pid = _project_id(str(place))
    client = _client(SimpleNamespace(map=project_map, pid=pid))
    data = client.get(f"{V}/project-map/projects/{pid}/atlas").json()
    drawn = data["drawn"][pid]
    graphs = {g["id"]: g for g in drawn["graphs"]}
    assert {"context", "blocks", "parts", "concept", "logical", "dataflow"} <= set(graphs)
    assert any(gid.startswith("physical:") for gid in graphs), "one physical sheet per thing"

    # the conceptual model: one box per thing, and the declared key that joins them
    concept = graphs["concept"]
    assert {t["name"] for t in concept["things"]} == {"items", "shelves"}
    assert concept["edges"], "the declared key joins the two things"
    assert concept["edges"][0]["how"] == "declared"
    assert concept["edges"][0]["keys"] == ["items.shelf_id \u2192 shelves.id"]

    # the logical model: the same tables with their keys and the line that declares the key
    logical = graphs["logical"]
    items = next(n for n in logical["nodes"] if n["id"] == "items")
    assert ["key", "id"] in items["keys"] and ["fk", "shelf_id"] in items["keys"]
    edge = next(e for e in logical["edges"] if e["a"] == "shelves" and e["b"] == "items")
    assert edge["ends"] == ["maybe", "many"], "a null column may point at none"
    path, line, text = edge["proof"][0]
    assert "shelf_id" in (place / path).read_text().splitlines()[line - 1], "the proof is the column's own line"

    # the physical sheet: every column with its type, whether it must be there, and where it points
    sheet = next(g for g in drawn["graphs"] if g["id"] == "physical:items")
    table = next(n for n in sheet["nodes"] if n["id"] == "items")
    shelf = next(c for c in table["cols"] if c["name"] == "shelf_id")
    assert shelf["to"] == ["shelves"] and shelf["type"] == "integer" and shelf["must"] is False
    assert next(c for c in table["cols"] if c["name"] == "name")["must"] is True

    # the reading payload: the columns' rules, the statement that names the table, and who writes and reads it
    reading = data["tech"][pid]["tables"]
    items_read = next(t for t in reading if t["name"] == "items")
    assert {"name", "type", "must", "key"} <= set(items_read["columns"][0])
    assert items_read["sql"].startswith("CREATE TABLE items")
    verbs = {line[3] for line in items_read["lines"]}
    assert {"insert", "select"} <= verbs
    assert items_read["writes"] and items_read["reads"]

    # the data flow: a line per place the project's own code writes or reads a table
    flow = graphs["dataflow"]
    assert {n["id"] for n in flow["nodes"]} >= {"in:shop", "data:items", "out:shop"}
    assert all(e["proof"] and "items" in e["proof"][0][2] for e in flow["edges"])

    # the build pipeline and the libraries: the workflow's jobs, its needs edges and its matrix branches
    build = next(g for g in drawn["graphs"] if g["id"].startswith("build:") and not g.get("all_jobs"))
    job_nodes = [n for n in build["nodes"] if n["kind"] == "job"]
    assert any(n.get("job") == "build" and "Run tests" in n["steps"] for n in job_nodes)
    ship = next(n for n in build["nodes"] if n.get("job") == "ship")
    assert ship["steps"] == ["Push image"]
    assert any(e["b"] == ship["id"] and e["a"].startswith("build::") for e in build["edges"])
    assert build["edges"] and all(e["how"] == "needs" for e in build["edges"])
    listed = {lib["name"]: lib for lib in data["tech"][pid]["libs"]}
    assert listed["left-pad"]["want"] == "^1.3.0" and listed["pyyaml"]["kind"] == "runs"
    libs = graphs.get("libs")
    if libs is not None:  # drawn only for the libraries a part actually imports
        assert any(n["id"] == "lib:pyyaml" and n["tech"] == ">=6,<7" for n in libs["nodes"])
        assert any(e["a"] == "part:shop" and e["b"] == "lib:pyyaml" for e in libs["edges"])

    # nothing here says a run happened: the recorded-only drawings stay out, and the screens name them
    assert drawn["api"]["seen"] == 0 and data["flows"][pid] == []
    for graph in drawn["graphs"]:
        for node in graph["nodes"]:
            assert "x" in node and node["w"] > 0 and node["h"] > 0, f"{graph['id']} / {node['id']}"
            for path, line, text in node.get("proof", []):
                assert (place / path).read_text().splitlines()[line - 1].strip() == text


def test_the_atlas_redacts_secrets_and_keeps_the_reading_limits(tmp_path):
    import json
    import subprocess

    secret = "sk-live-SYNT-9f3a7c-not-a-real-key"
    outside = tmp_path / "outside.py"
    outside.write_text(f"TOKEN = '{secret}-outside'\n")
    place = tmp_path / "shop"
    (place / "src" / "core").mkdir(parents=True)
    (place / "src" / "core" / "config.py").write_text(
        f'API_KEY = "{secret}"\nTIMEOUT = 30\nname = "shop"\n')
    (place / "src" / "core" / "settings.json").write_text(
        json.dumps({"token": secret, "ClientSecret": secret, "timeout": 30}, indent=1))
    (place / "src" / "core" / "big.py").write_text("# large\n" * 90000)  # ~540 KB, above the read bound
    (place / "src" / "core" / "link.py").symlink_to(outside)
    (place / "README.md").write_text("# Shop\nA shop.\n")
    for args in (["init", "-q"], ["config", "user.email", "map@test"], ["config", "user.name", "Map"],
                 ["add", "src/core/config.py", "src/core/settings.json", "src/core/big.py", "README.md"],
                 ["commit", "-qm", "Add the shop"]):
        subprocess.run(["git", *args], cwd=place, check=True, capture_output=True)

    project_map = ProjectMap(lambda: [str(place)], board=FakeBoard())
    pid = _project_id(str(place))
    client = _client(SimpleNamespace(map=project_map, pid=pid))
    atlas = client.get(f"{V}/project-map/projects/{pid}/atlas")
    assert atlas.status_code == 200, atlas.text
    body = json.dumps(atlas.json())
    assert secret not in body, "the atlas response carries a secret"
    assert "SYNT-9f3a7c" not in body
    code = client.get(f"{V}/project-map/projects/{pid}/atlas/code").json()
    config = code["files"]["src/core/config.py"]
    assert "[redacted]" in config and secret not in config, config
    assert "TIMEOUT = 30" in config, "ordinary lines are kept as they are"
    settings = code["files"]["src/core/settings.json"]
    assert settings.count("[redacted]") == 2 and '"timeout": 30' in settings, settings
    assert "src/core/big.py" not in code["files"], "a file above the read bound is refused, not truncated silently"
    assert "src/core/link.py" not in code["files"], "a link is never followed"
    assert "SYNT-9f3a7c" not in json.dumps(code)
    # the proof text of a graph edge follows the same rule
    proofs = [p for g in atlas.json()["drawn"][pid]["graphs"] for e in g["edges"] for p in e["proof"]]
    assert all(secret not in p[2] for p in proofs)


def test_a_short_name_that_is_another_projects_id_opens_none_of_its_chats(tmp_path, monkeypatch):
    projects = [{"id": "p-1", "slug": "p-2", "repo_path": "/work/shop"}, {"id": "p-2", "slug": "other", "repo_path": "/work/other"}]
    host = SimpleNamespace(list_existing_projects=lambda: {"projects": projects})
    monkeypatch.setattr(MapBoard, "_ask", lambda self, ask: ask(host))
    assert MapBoard(lambda: tmp_path).project_keys() == [("/work/shop", ("p-1",)), ("/work/other", ("p-2", "other"))]


def test_no_project_is_named_when_hermes_does_not_answer(tmp_path):
    assert MapBoard(lambda: tmp_path / "no-hermes-here").project_keys() == []
