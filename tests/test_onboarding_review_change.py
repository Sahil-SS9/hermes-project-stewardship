"""A corrected onboarding review must stay onboardable.

The desktop wizard used to send one fixed idempotency key per project
(``dockyard-onboard:<project_id>``). The API binds a key to the exact request
it first carried and answers ``409 idempotency_conflict`` when a later request
under that key differs, so a first attempt that died before completing
poisoned every corrected retry: "Validate with host" kept passing and
"Onboard project" kept 409ing with no way out of the wizard.

The wizard now derives its key from the reviewed preflight token (a hash of
the payload + membership revision the commit is already gated on), so an
unchanged resubmit keeps its key and any edit mints a fresh one. These tests
pin both halves of that contract.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship.kanban.bridge import BoardCard, KanbanAdapter
from hermes_project_stewardship.kanban.host_adapter import KanbanAdapterError, create_project_kanban_adapter
from hermes_project_stewardship.persistence.service import ServiceError
from hermes_project_stewardship.persistence.store import Store

ONBOARD = "/stewardship/v1/onboard"
PREFLIGHT = "/stewardship/v1/onboard/preflight"


class ProvisioningAdapter(KanbanAdapter):
    def __init__(self, store: Store) -> None:
        self.store = store
        self.calls: list[dict] = []

    def ensure_board(self, project_id: str, slug: str) -> str:
        return slug

    def add_card(self, board_id: str, card: BoardCard) -> str:
        raise AssertionError("not used")

    def move_card(self, board_id: str, card_id: str, column: str) -> None:
        raise AssertionError("not used")

    def list_profiles(self) -> list[dict]:
        return [
            {"name": "default", "is_default": True},
            {"name": "octacon", "is_default": False},
            {"name": "crew", "is_default": False},
        ]

    def validate_project(self, **payload):
        return dict(payload)

    def provision_project(self, **payload):
        self.calls.append(dict(payload))
        return {
            "status": "complete",
            "idempotency_key": payload["idempotency_key"],
            "replayed": False,
            "project": {
                "id": "p_native_accountability",
                "slug": payload["slug"],
                "name": payload["name"],
                "board_slug": payload["board_slug"],
            },
            "board": {
                "slug": payload["board_slug"],
                "project_id": "p_native_accountability",
            },
        }

    def create_work(self, *args, **kwargs):
        raise AssertionError("not used")

    def list_work(self, *args, **kwargs):
        return []

    def get_work(self, *args, **kwargs):
        raise ValueError("not found")

    def transition_work(self, *args, **kwargs):
        raise AssertionError("not used")


def _payload(
    repo: Path,
    mission: str,
    *,
    key: str,
    contract: dict | None = None,
    extra: dict | None = None,
) -> dict:
    """Exactly the fields the desktop wizard posts (it sends no display name)."""
    body = {
        "project_id": "accountability-app",
        "slug": "accountability-app",
        "repo_path": str(repo),
        "mission": mission,
        "lead_profile": "octacon",
        "member_profiles": ["crew"],
        "idempotency_key": key,
        "autonomy_level": 2,
        "actor_id": "sahil",
    }
    if contract is not None:
        body["expected_membership_revision"] = contract["membership_revision"]
        body["preflight_token"] = contract["token"]
    if extra:
        body.update(extra)
    return body


def _reviewed_key(
    repo: Path, client: TestClient, mission: str, extra: dict | None = None
) -> tuple[str, dict]:
    """Exactly what the wizard does: preflight, then key + contract from it."""
    reviewed = client.post(
        PREFLIGHT,
        json={
            "project_id": "accountability-app",
            "slug": "accountability-app",
            "repo_path": str(repo),
            "mission": mission,
            "lead_profile": "octacon",
            "member_profiles": ["crew"],
            **(extra or {}),
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    contract = reviewed.json()["preflight"]
    return f"dockyard-onboard:accountability-app:{contract['token']}", contract


@contextmanager
def _receipt_fails(store, monkeypatch):
    """An attempt in here makes the Hermes project and then fails."""
    audit = store.audit

    def fail_receipt(*args, **kwargs):
        if kwargs.get("action") == "project.onboarded":
            raise RuntimeError("injected receipt failure")
        return audit(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(store, "audit", fail_receipt)
        yield


@pytest.fixture()
def harness(tmp_path, monkeypatch):
    repo = tmp_path / "accountability-app"
    repo.mkdir()
    store = Store(tmp_path / "dockyard.db")
    adapter = ProvisioningAdapter(store)
    client = TestClient(create_app(store, kanban_adapter=adapter), raise_server_exceptions=False)

    # Attempt 1 dies after the host provisioned but before the receipt landed,
    # leaving the key bound to an "incomplete" operation — the state every
    # real 409 in the wild started from.
    with _receipt_fails(store, monkeypatch):
        first = client.post(
            ONBOARD,
            json=_payload(repo, "Ship the accountability app", key="dockyard-onboard:accountability-app"),
        )
    assert first.status_code == 500, first.text
    assert store._conn.execute(
        "SELECT state FROM onboarding_operations WHERE idempotency_key=?",
        ("dockyard-onboard:accountability-app",),
    ).fetchone()["state"] == "incomplete"

    yield client, store, adapter, repo
    store.close()


def test_changed_review_after_incomplete_attempt_onboards_with_reviewed_key(harness):
    client, store, adapter, repo = harness
    changed_mission = "Accountability group plus async video"
    key, contract = _reviewed_key(repo, client, changed_mission)

    response = client.post(
        ONBOARD,
        json=_payload(repo, changed_mission, key=key, contract=contract),
    )
    assert response.status_code == 200, response.text
    assert adapter.calls[-1]["description"] == changed_mission
    assert store._conn.execute(
        "SELECT mission FROM project_stewardship WHERE project_id='accountability-app'"
    ).fetchone()["mission"] == changed_mission


def test_legacy_fixed_key_with_changed_review_is_the_409_that_trapped_it(harness):
    """The old fixed key: a corrected review can never be committed."""
    client, _store, adapter, repo = harness
    before = len(adapter.calls)

    response = client.post(
        ONBOARD,
        json=_payload(
            repo,
            "Accountability group plus async video",
            key="dockyard-onboard:accountability-app",
        ),
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "idempotency_conflict"
    assert len(adapter.calls) == before


def _without_a_key(repo, client, mission):
    """What the browser dashboard and simple API clients send."""
    _key, contract = _reviewed_key(repo, client, mission)
    body = _payload(repo, mission, key="", contract=contract)
    del body["idempotency_key"]
    return body


def _mission(store):
    return store._conn.execute(
        "SELECT mission FROM project_stewardship WHERE project_id='accountability-app'").fetchone()["mission"]


def _operations(store):
    return {row["idempotency_key"]: row["state"] for row in store._conn.execute(
        "SELECT idempotency_key, state FROM onboarding_operations")}


def test_without_a_key_a_corrected_request_goes_through_after_failed_ones(harness, monkeypatch):
    """The key was one per project, so after a first attempt that failed every
    corrected one was refused, for good."""
    client, store, adapter, repo = harness
    with _receipt_fails(store, monkeypatch):
        assert client.post(ONBOARD, json=_without_a_key(repo, client, "A second try that fails")).status_code == 500

    corrected = client.post(ONBOARD, json=_without_a_key(repo, client, "Accountability group plus async video"))
    assert corrected.status_code == 200, corrected.text
    assert _mission(store) == "Accountability group plus async video"
    # Hermes keeps the key it made a project under, so it hears of the others.
    assert {call["idempotency_key"] for call in adapter.calls} <= set(adapter.calls[-1]["earlier_keys"])


def test_a_new_request_with_its_own_key_does_not_take_over_a_finished_setup(harness):
    client, store, adapter, repo = harness
    key, contract = _reviewed_key(repo, client, "Accountability group plus async video")
    body = _payload(repo, "Accountability group plus async video", key=key, contract=contract)
    done = client.post(ONBOARD, json=body)
    assert done.status_code == 200, done.text
    provisioned = len(adapter.calls)

    key, contract = _reviewed_key(repo, client, "Something else entirely")
    other = client.post(ONBOARD, json=_payload(repo, "Something else entirely", key=key, contract=contract))

    assert other.status_code == 409, other.text
    assert other.json()["error"]["code"] == "idempotency_conflict"
    assert "already set up" in other.json()["error"]["message"]
    assert len(adapter.calls) == provisioned
    assert _mission(store) == "Accountability group plus async video"
    again = client.post(ONBOARD, json=body)
    assert again.status_code == 200 and again.json() == done.json(), "the finished request itself still replays"
    # Nor does the attempt that failed first, when it is sent once more.
    late = client.post(ONBOARD, json=_payload(repo, "Ship the accountability app", key="dockyard-onboard:accountability-app"))
    assert late.status_code == 409 and "already set up" in late.json()["error"]["message"]
    assert _mission(store) == "Accountability group plus async video"


def test_of_two_requests_at_the_same_moment_one_sets_the_project_up(harness):
    """The team's revision decides: the other one is refused, whoever is first."""
    client, store, adapter, repo = harness
    bodies = {mission: _without_a_key(repo, client, mission) for mission in ("First of two", "Second of two")}
    answers = {}

    def send(mission):
        answers[mission] = client.post(ONBOARD, json=bodies[mission])

    second = threading.Thread(target=send, args=("Second of two",))
    provision = adapter.provision_project

    def meanwhile(**payload):
        if payload["description"] == "First of two":
            second.start()
            second.join(timeout=20)
        return provision(**payload)

    adapter.provision_project = meanwhile
    send("First of two")
    second.join(timeout=20)

    [winner] = [mission for mission, answer in answers.items() if answer.status_code == 200]
    assert sorted(answer.status_code for answer in answers.values()) == [200, 409]
    assert _mission(store) == winner


def test_the_write_itself_refuses_a_setup_that_another_request_just_finished(harness):
    """Reviewed and sent while the other one was finishing, a request has the
    right revision and has passed the first check (review of #53)."""
    client, store, _adapter, repo = harness
    assert client.post(ONBOARD, json=_without_a_key(repo, client, "Accountability group")).status_code == 200
    svc = client.app.state.svc
    late = store._conn.execute(
        "SELECT * FROM onboarding_operations WHERE state='incomplete'").fetchone()  # the first, failed attempt
    with store.tx() as cx:
        cx.execute("UPDATE onboarding_operations SET local_applied_revision=NULL WHERE idempotency_key=?",
                   (late["idempotency_key"],))
    with pytest.raises(ServiceError, match="already set up"):
        svc.accept_onboarding_membership(
            "accountability-app", idempotency_key=late["idempotency_key"],
            expected_revision=store._conn.execute("SELECT revision FROM membership_revisions").fetchone()["revision"],
            mission="Something else", lead_profile="octacon", member_profiles=["crew"], autonomy_level=2)
    assert _mission(store) == "Accountability group"


@pytest.fixture()
def on_real_hermes(tmp_path, monkeypatch):
    """The API on a disposable real Hermes: (client, store, repo)."""
    try:
        import hermes_constants
        from hermes_cli import kanban_db  # noqa: F401
    except ImportError:
        if os.environ.get("STEWARD_REQUIRE_NATIVE_HOST") == "1":
            pytest.fail("Native host lane requires a real pinned Hermes runtime")
        pytest.skip("optional native Hermes runtime not installed")
    monkeypatch.delenv("HERMES_DELEGATED_CHILD_CONTEXT", raising=False)
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(tmp_path / "kanban-root"))
    home = tmp_path / "hermes"
    repo = tmp_path / "accountability-app"
    repo.mkdir()
    token = hermes_constants.set_hermes_home_override(home)
    store = Store(tmp_path / "dockyard.db")
    try:
        app = create_app(store, kanban_adapter=create_project_kanban_adapter(hermes_home=home))
        yield TestClient(app, raise_server_exceptions=False), store, repo
    finally:
        store.close()
        hermes_constants.reset_hermes_home_override(token)


@pytest.mark.parametrize("sends_a_key", [False, True], ids=["browser dashboard", "desktop"])
def test_a_corrected_request_finishes_on_a_real_hermes(on_real_hermes, monkeypatch, sends_a_key):
    """Hermes keeps the key it made a project under. A corrected request has
    another one, so Hermes refused it once a failed attempt had got that far."""
    client, store, repo = on_real_hermes
    team = {"lead_profile": "default", "member_profiles": []}

    def send(mission):
        key, contract = _reviewed_key(repo, client, mission, extra=team)
        body = _payload(repo, mission, key=key, contract=contract, extra=team)
        if not sends_a_key:
            del body["idempotency_key"]
        return client.post(ONBOARD, json=body)

    with _receipt_fails(store, monkeypatch):
        for mission in ("Ship the accountability app", "A second try that fails"):
            assert send(mission).status_code == 500
    corrected = send("Accountability group plus async video")
    assert corrected.status_code == 200, corrected.text
    assert send("Something else entirely").status_code == 409, "a finished setup is not taken over"
    assert _mission(store) == "Accountability group plus async video"


def test_without_a_key_the_same_request_counts_once_and_another_does_not_overwrite_the_project(harness):
    client, store, adapter, repo = harness
    body = _without_a_key(repo, client, "Accountability group plus async video")
    first = client.post(ONBOARD, json=body)
    assert first.status_code == 200, first.text
    provisioned = len(adapter.calls)

    again = client.post(ONBOARD, json=body)
    assert again.status_code == 200 and again.json() == first.json()

    other = client.post(ONBOARD, json=_without_a_key(repo, client, "Something else entirely"))
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "idempotency_conflict"
    assert "already set up" in other.json()["error"]["message"]
    assert len(adapter.calls) == provisioned, "set up once"
    assert _mission(store) == "Accountability group plus async video"


def test_without_a_key_an_attempt_from_an_earlier_version_is_continued(harness):
    """Before 0.6.0 it was stored under the project's one key."""
    client, store, adapter, repo = harness
    assert _operations(store) == {"dockyard-onboard:accountability-app": "incomplete"}

    response = client.post(ONBOARD, json=_without_a_key(repo, client, "Ship the accountability app"))

    assert response.status_code == 200, response.text
    assert _operations(store) == {"dockyard-onboard:accountability-app": "completed"}
    assert {call["idempotency_key"] for call in adapter.calls} == {"dockyard-onboard:accountability-app"}


class HostedProjectAdapter(ProvisioningAdapter):
    """The native host's connect semantics: an existing record is connectable
    only when the request agrees with the name/path/board it already stored."""

    def __init__(self, store, hosted: dict) -> None:
        super().__init__(store)
        self.hosted = dict(hosted)

    def list_existing_projects(self) -> dict:
        return {"projects": [dict(self.hosted)], "profiles": self.list_profiles()}

    def provision_project(self, **payload):
        self.calls.append(dict(payload))
        if (
            payload["name"] != self.hosted["name"]
            or payload["board_slug"] != self.hosted["board_slug"]
            or payload["repo_path"] != self.hosted["repo_path"]
        ):
            raise KanbanAdapterError(
                "idempotency_conflict", "Project slug is already in use"
            )
        return {
            "status": "complete",
            "replayed": True,
            "project": {
                "id": "p_native_accountability",
                "slug": self.hosted["slug"],
                "name": self.hosted["name"],
                "board_slug": self.hosted["board_slug"],
            },
            "board": {
                "slug": self.hosted["board_slug"],
                "project_id": "p_native_accountability",
            },
        }


def _hosted_harness(tmp_path):
    repo = tmp_path / "accountability-app"
    repo.mkdir()
    store = Store(tmp_path / "dockyard.db")
    hosted = {
        "id": "p_4b5b14e5",
        "slug": "accountability-app",
        "name": "Accountability__App",
        "board_slug": "accountability-app",
        "repo_path": str(repo),
    }
    adapter = HostedProjectAdapter(store, hosted)
    client = TestClient(create_app(store, kanban_adapter=adapter), raise_server_exceptions=False)
    return client, store, adapter, repo


def test_connect_existing_adopts_the_host_record_name(tmp_path):
    """The wizard sends no display name; a hosted record under another name
    must still be connectable instead of 409 "slug is already in use"."""
    client, store, adapter, repo = _hosted_harness(tmp_path)
    mission = "Accountability group plus async video"
    key, contract = _reviewed_key(repo, client, mission)

    response = client.post(
        ONBOARD,
        json=_payload(repo, mission, key=key, contract=contract),
    )

    assert response.status_code == 200, response.text
    assert adapter.calls[-1]["name"] == "Accountability__App"
    assert store._conn.execute(
        "SELECT COUNT(*) AS n FROM project_stewardship WHERE project_id='accountability-app'"
    ).fetchone()["n"] == 1
    store.close()


def test_an_explicit_mismatched_name_is_still_a_real_conflict(tmp_path):
    client, store, adapter, repo = _hosted_harness(tmp_path)
    mission = "Accountability group plus async video"
    extra = {"name": "Somebody Else"}
    key, contract = _reviewed_key(repo, client, mission, extra=extra)
    body = _payload(repo, mission, key=key, contract=contract, extra=extra)

    response = client.post(ONBOARD, json=body)

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "idempotency_conflict"
    store.close()
