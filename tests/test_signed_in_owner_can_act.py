"""The person signed in to Hermes owns their projects (owner decision 24/12/2026).

A standard install names no capabilities, and the dashboard proxy read that as
"none": the app showed Vision and Memory as read-only and refused every goal,
memory rule, pause and resume, while approving an initiative, the weightier
action, worked. Hermes only routes a signed-in user to the proxy, so without a
setting that user now has the project-owner capability. Everything else still
needs an explicit grant, and naming the setting, even empty, is obeyed exactly.
"""

from __future__ import annotations

import pytest

from .test_owner_q2_trusted_decisions import BASE, _load_plugin

OWNER_ACTIONS = [
    ("post", "goals", {"title": "Checkout works", "description": "", "objective_ids": []}),
    ("post", "memory", {"kind": "rule", "text": "Never push to main"}),
    ("post", "pause", None),
    ("post", "resume", None),
    ("post", "archive", None),
    ("post", "restore", None),
    ("post", "disable", None),
]
# Who is on the team, who leads it, and moving many tasks at once.
STILL_EXPLICIT = [
    ("post", "members", {"profile_slug": "someone"}),
    ("post", "members/worker/lead", {}),
    ("post", "transfers/preview", {"from_profile": "worker", "to_profile": "lead"}),
]


def call(client, method, path, body):
    return getattr(client, method)(f"{BASE}/projects/p1/{path}", **({} if body is None else {"json": body}))


def test_the_signed_in_owner_can_act_on_a_standard_install(tmp_path, monkeypatch):
    module, _svc, client = _load_plugin(tmp_path, monkeypatch, env_token=False)
    assert client.get(f"{BASE}/roadmap", params={"project_id": "p1"}).json()["can_write"] is True
    assert client.get(f"{BASE}/projects/p1/memory").json()["can_write"] is True
    for method, path, body in OWNER_ACTIONS:
        done = call(client, method, path, body)
        assert done.status_code == 200, (path, done.text)
    actors = {row["actor"] for row in module._store._conn.execute(
        "SELECT actor FROM stewardship_audit_log WHERE action IN ('goal.created','project.archived')")}
    assert actors == {"desk-owner"}  # the proxy's configured user, never a request field
    module._store.close()


@pytest.mark.parametrize("method,path,body", STILL_EXPLICIT, ids=[row[1] for row in STILL_EXPLICIT])
def test_team_changes_still_need_an_explicit_grant(tmp_path, monkeypatch, method, path, body):
    module, _svc, client = _load_plugin(tmp_path, monkeypatch, env_token=False)
    refused = call(client, method, path, body)
    assert refused.status_code == 403, refused.text
    assert module._rpc_capabilities == {"project_archive"}
    module._store.close()


@pytest.mark.parametrize("named", ["", "lead_transfer"])
def test_a_named_grant_is_obeyed_exactly(tmp_path, monkeypatch, named):
    """An operator of a shared dashboard can still switch the default off."""
    original = monkeypatch.delenv
    monkeypatch.setattr(monkeypatch, "delenv", lambda name, raising=True: (
        monkeypatch.setenv(name, named) if name == "STEWARD_RPC_CAPABILITIES" else original(name, raising)))
    module, _svc, client = _load_plugin(tmp_path, monkeypatch, env_token=False)
    assert module._rpc_capabilities == set(filter(None, [named]))
    assert client.get(f"{BASE}/projects/p1/memory").json()["can_write"] is False
    for method, path, body in OWNER_ACTIONS:
        assert call(client, method, path, body).status_code == 403, path
    module._store.close()
