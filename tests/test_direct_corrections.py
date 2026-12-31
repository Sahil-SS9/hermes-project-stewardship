"""Regression tests for the direct correction lane."""
from __future__ import annotations

import sys
from types import ModuleType

from fastapi.testclient import TestClient

from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship.domain.constants import Capability
from hermes_project_stewardship.persistence.service import StewardshipService
from hermes_project_stewardship.persistence.store import Store


def _client(tmp_path, *, human=False, capabilities=None):
    store = Store(tmp_path / "dockyard.db")
    service = StewardshipService(store)
    service.enable("demo", mission="original")
    app = create_app(
        store,
        auth_token="secret",
        auth_principal="sahil" if human else "agent",
        auth_principal_is_human=human,
        capabilities=capabilities,
    )
    return store, service, TestClient(app)


def test_lifecycle_mutations_deny_zero_capability_principal_without_write(tmp_path):
    store, service, client = _client(tmp_path, human=False, capabilities=set())
    try:
        headers = {"Authorization": "Bearer secret"}
        disabled = client.post("/stewardship/v1/projects/demo/disable", headers=headers)
        assert disabled.status_code == 403
        enabled = store._conn.execute(
            "SELECT enabled, mission FROM project_stewardship WHERE project_id='demo'"
        ).fetchone()
        assert (enabled["enabled"], enabled["mission"]) == (1, "original")
    finally:
        store.close()


def test_lifecycle_mutations_allow_explicit_capability_and_verified_audit_actor(tmp_path):
    store, service, client = _client(
        tmp_path, human=True, capabilities={Capability.PROJECT_ARCHIVE.value}
    )
    try:
        headers = {"Authorization": "Bearer secret"}
        response = client.post("/stewardship/v1/projects/demo/disable", headers=headers)
        assert response.status_code == 200, response.text
        row = store._conn.execute(
            "SELECT enabled FROM project_stewardship WHERE project_id='demo'"
        ).fetchone()
        assert row["enabled"] == 0
        audit = store._conn.execute(
            "SELECT actor FROM stewardship_audit_log WHERE action='stewardship.disabled' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert audit["actor"] == "sahil"
    finally:
        store.close()


def test_enable_requires_lifecycle_capability(tmp_path):
    store, service, client = _client(tmp_path, human=True, capabilities=set())
    try:
        response = client.post(
            "/stewardship/v1/projects/demo/enable",
            headers={"Authorization": "Bearer secret"},
            json={"mission": "spoofed"},
        )
        assert response.status_code == 403
        row = store._conn.execute(
            "SELECT enabled, mission FROM project_stewardship WHERE project_id='demo'"
        ).fetchone()
        assert (row["enabled"], row["mission"]) == (1, "original")
    finally:
        store.close()


def test_env_token_and_default_shared_principal_cannot_mutate(tmp_path, monkeypatch):
    store = Store(tmp_path / "env.db")
    StewardshipService(store).enable("demo", mission="original")
    monkeypatch.setenv("STEWARD_RPC_TOKEN", "secret")
    app = create_app(
        store,
        auth_token=None,
        auth_principal="shared-agent",
        auth_principal_is_human=False,
        capabilities=None,
    )
    try:
        response = TestClient(app).post(
            "/stewardship/v1/projects/demo/disable",
            headers={"Authorization": "Bearer secret"},
        )
        assert response.status_code == 403
        assert store._conn.execute(
            "SELECT enabled FROM project_stewardship WHERE project_id='demo'"
        ).fetchone()["enabled"] == 1
    finally:
        store.close()


def test_a_backend_on_its_own_takes_its_token_from_the_active_profile(tmp_path, monkeypatch):
    """With Hermes in the process, the profile's own value counts and never another's from the shared environment.
    Without Hermes, that environment is all there is."""
    monkeypatch.setenv("STEWARD_RPC_TOKEN", "from-the-environment")
    scope = ModuleType("agent.secret_scope")
    setattr(scope, "get_secret", {"STEWARD_RPC_TOKEN": "this-profiles-own"}.get)

    def let_in(name, module):
        monkeypatch.setitem(sys.modules, "agent", ModuleType("agent"))
        monkeypatch.setitem(sys.modules, "agent.secret_scope", module)
        store = Store(tmp_path / f"{name}.db")
        try:
            client = TestClient(create_app(store))
            return {token: client.get("/stewardship/v1/projects", headers={"Authorization": f"Bearer {token}"}).status_code
                    for token in ("this-profiles-own", "from-the-environment")}
        finally:
            store.close()

    assert let_in("with-hermes", scope) == {"this-profiles-own": 200, "from-the-environment": 401}
    assert let_in("without-hermes", None) == {"this-profiles-own": 401, "from-the-environment": 200}


def test_plugin_proxy_uses_private_credential_after_host_auth(tmp_path, monkeypatch):
    import asyncio
    import importlib.util
    from pathlib import Path
    from .dashboard_host import authenticated_host

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("STEWARD_DB_PATH", str(tmp_path / "plugin.db"))
    monkeypatch.setenv("STEWARD_RPC_TOKEN", "standalone-only")
    monkeypatch.setenv("STEWARD_RPC_PRINCIPAL", "human")
    monkeypatch.setenv("STEWARD_RPC_PRINCIPAL_KIND", "human")
    monkeypatch.setenv("STEWARD_RPC_CAPABILITIES", "project_archive")
    path = Path(__file__).parents[1] / "hermes_dockyard_plugin/dashboard/plugin_api.py"
    spec = importlib.util.spec_from_file_location("corrections_proxy", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    StewardshipService(module._store).enable("demo", mission="original")
    host = authenticated_host(module.router, prefix="/plugin")
    try:
        with TestClient(host, cookies={"hermes_session_at": "accepted-cookie"}) as client:
            response = client.post("/plugin/projects/demo/disable")
            assert response.status_code == 200, response.text
            assert response.json()["enabled"] is False
            client.cookies.clear()
            assert client.post("/plugin/projects/demo/re-enable").status_code == 401
        with TestClient(module._app) as direct:
            assert direct.get("/stewardship/v1/notifications",
                              headers={"Authorization": "Bearer standalone-only"}).status_code == 401
    finally:
        asyncio.run(module._client.aclose())
        module._store.close()
