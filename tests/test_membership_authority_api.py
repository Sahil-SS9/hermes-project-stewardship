"""PM-0111 authority: privileged membership operations require a verified
principal carrying the explicit capability; payload actor strings alone
never authorise (Phase 0 §1.5, locked decision).
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship.domain.constants import Capability
from hermes_project_stewardship.persistence.store import Store
from hermes_project_stewardship.persistence.service import StewardshipService


class _ProfileDiscoveryAdapter:
    def list_profiles(self):
        return [{"slug": "sahil", "available": True}, {"slug": "octacon", "available": True}]


def _client(tmp_path, *, token: str | None = "t0k", principal: str = "sahil",
            is_human: bool = True, capabilities=None):
    store = Store(tmp_path / "authority.db")
    app = create_app(store=store, auth_token=token,
                     auth_principal=principal, auth_principal_is_human=is_human,
                     capabilities=capabilities, kanban_adapter=_ProfileDiscoveryAdapter())
    client = TestClient(app)
    return client, store


AUTH = {"Authorization": "Bearer t0k"}


def test_pm0111_capability_enums_are_wellformed():
    values = {c.value for c in Capability}
    assert values == {
        "membership_admin", "lead_transfer", "bulk_reassignment",
        "project_archive", "managed_file_removal",
    }


def test_pm0111_membership_write_requires_verified_principal(tmp_path):
    """An unauthenticated caller cannot mutate membership (401)."""
    client, store = _client(tmp_path)
    try:
        client.post(
            "/stewardship/v1/projects/demo/enable",
            json={"mission": "m", "lead_profile": "sahil"},
            headers=AUTH,
        )
        r = client.post(
            "/stewardship/v1/projects/demo/members",
            json={"profile_slug": "octacon", "role": "member"},
        )
        assert r.status_code == 401
    finally:
        store.close()


def test_pm0111_payload_actor_is_not_authorisation(tmp_path):
    """A payload actor string never grants membership authority.

    The bearer token verifies a shared (non-human) principal; the payload
    claims a human actor, but authority comes from the verified principal,
    so the write is refused with 403.
    """
    client, store = _client(tmp_path, is_human=False)
    try:
        StewardshipService(store).enable("demo", mission="m", lead_profile="sahil")
        # Attempt with NO verified principal (server composed without one)
        # but a spoofed payload actor.
        r = client.post(
            "/stewardship/v1/projects/demo/members",
            json={"profile_slug": "octacon", "role": "member",
                  "actor": "spoofed-admin"},
            headers=AUTH,
        )
        assert r.status_code == 403  # verified non-human principal: capability denied
    finally:
        store.close()


def test_pm0111_human_without_lead_transfer_capability_exact_403(tmp_path):
    """Fix 6: a verified human lacking lead_transfer gets exactly 403."""
    client, store = _client(tmp_path, capabilities={"membership_admin"})
    try:
        StewardshipService(store).enable("demo", mission="m", lead_profile="sahil")
        r = client.post(
            "/stewardship/v1/projects/demo/members/octacon/lead",
            json={"profile_slug": "octacon", "actor": "sahil"},
            headers=AUTH,
        )
        assert r.status_code == 403
        # membership_admin capability still works for the same principal.
        add = client.post(
            "/stewardship/v1/projects/demo/members",
            json={"profile_slug": "octacon"},
            headers=AUTH,
        )
        assert add.status_code in (200, 201)
    finally:
        store.close()


def test_pm0111_human_without_bulk_reassignment_exact_403(tmp_path):
    """Fix 6: a verified human lacking bulk_reassignment and lead_transfer
    is refused with exactly 403 on the lead route (bulk route lands in
    Phase 4 on the same authority path)."""
    client, store = _client(tmp_path, capabilities=set())
    try:
        StewardshipService(store).enable("demo", mission="m", lead_profile="sahil")
        r = client.post(
            "/stewardship/v1/projects/demo/members/octacon/lead",
            json={"profile_slug": "octacon", "actor": "sahil"},
            headers=AUTH,
        )
        assert r.status_code == 403
    finally:
        store.close()


def test_pm0111_membership_write_requires_verified_principal_exact_401(tmp_path):
    """Unauthenticated membership write is exactly 401 (no capability check first)."""
    client, store = _client(tmp_path)
    try:
        r = client.post(
            "/stewardship/v1/projects/demo/members",
            json={"profile_slug": "octacon", "role": "member"},
        )
        assert r.status_code == 401
    finally:
        store.close()


def test_pm0111_verified_human_can_administer_membership(tmp_path):
    """A verified human principal with membership-admin capability succeeds."""
    client, store = _client(tmp_path)
    try:
        StewardshipService(store).enable("demo", mission="m", lead_profile="sahil")
        r = client.post(
            "/stewardship/v1/projects/demo/members",
            json={"profile_slug": "octacon", "role": "member"},
            headers=AUTH,
        )
        assert r.status_code in (200, 201), r.text
        listing = client.get("/stewardship/v1/projects/demo/members", headers=AUTH)
        assert listing.status_code == 200
        slugs = {m["profile_slug"] for m in listing.json()["members"]}
        assert "octacon" in slugs
    finally:
        store.close()


def _enabled_with_member(store):
    StewardshipService(store).enable(
        "demo", mission="m", lead_profile="sahil", member_profiles=["octacon"]
    )


def test_settings_patch_accepts_echoed_membership_fields(tmp_path):
    """The settings form POSTs the project it read back, membership included.

    Echoing the stored lead/members must not be read as a membership change:
    the PATCH is accepted and the settings it carries are persisted.
    """
    client, store = _client(tmp_path)
    try:
        _enabled_with_member(store)
        before = client.get("/stewardship/v1/projects/demo/settings", headers=AUTH).json()
        owner = before["owner"]
        assert owner["lead_profile"] == "sahil"
        assert owner["member_profiles"] == ["octacon"]

        r = client.patch(
            "/stewardship/v1/projects/demo/settings",
            json={
                "mission": "m",
                "lead_profile": owner["lead_profile"],
                "member_profiles": owner["member_profiles"],
                "autonomy_level": 3,
                "verification_policy": {"max_open_initiatives": 5},
                "release_policy": {"soak_hours": 24},
                "notification_policy": {"severity_threshold": "medium", "digest": "daily"},
            },
            headers=AUTH,
        )
        assert r.status_code == 200, r.text

        after = client.get("/stewardship/v1/projects/demo/settings", headers=AUTH).json()
        assert after["autonomy_level"] == 3
        assert after["policies"]["verification"]["max_open_initiatives"] == 5
        assert after["policies"]["release"]["soak_hours"] == 24
        assert after["policies"]["notification"]["digest"] == "daily"
        # Membership is untouched by the settings route.
        assert after["owner"]["lead_profile"] == "sahil"
        assert after["owner"]["member_profiles"] == ["octacon"]
    finally:
        store.close()


def test_settings_patch_still_refuses_a_membership_change(tmp_path):
    """A real membership change keeps the 409 and its wording, whatever else it carries."""
    client, store = _client(tmp_path)
    try:
        _enabled_with_member(store)
        detail = ("settings PATCH cannot change lead_profile or member_profiles;"
                  " use membership authority endpoints")

        lead = client.patch(
            "/stewardship/v1/projects/demo/settings",
            json={"lead_profile": "someone-else", "autonomy_level": 3},
            headers=AUTH,
        )
        assert lead.status_code == 409
        assert lead.json()["error"]["message"] == detail

        roster = client.patch(
            "/stewardship/v1/projects/demo/settings",
            json={"member_profiles": ["octacon", "third"], "autonomy_level": 3},
            headers=AUTH,
        )
        assert roster.status_code == 409
        assert roster.json()["error"]["message"] == detail

        # Neither refused PATCH left a settings change behind.
        after = client.get("/stewardship/v1/projects/demo/settings", headers=AUTH).json()
        assert after["autonomy_level"] == 0
        assert after["owner"]["lead_profile"] == "sahil"
        assert after["owner"]["member_profiles"] == ["octacon"]
    finally:
        store.close()


def test_settings_patch_echo_rules_whitespace_order_and_null(tmp_path):
    """The echo rules the route promises: surrounding whitespace on the lead,
    a reordered roster and an explicit null are not membership changes; a
    roster that drops or adds a member is."""
    client, store = _client(tmp_path)
    try:
        StewardshipService(store).enable(
            "demo", mission="m", lead_profile="sahil",
            member_profiles=["octacon", "quan"],
        )
        url = "/stewardship/v1/projects/demo/settings"
        for body in (
            {"lead_profile": "  sahil  ", "autonomy_level": 1},
            {"member_profiles": ["quan", " octacon "], "autonomy_level": 2},
            {"lead_profile": None, "member_profiles": None, "autonomy_level": 3},
        ):
            r = client.patch(url, json=body, headers=AUTH)
            assert r.status_code == 200, (body, r.text)
            assert r.json()["autonomy_level"] == body["autonomy_level"]
        for body in (
            {"member_profiles": ["octacon"]},
            {"member_profiles": ["octacon", "quan", "quan2"]},
            {"lead_profile": ""},
        ):
            r = client.patch(url, json={**body, "autonomy_level": 0}, headers=AUTH)
            assert r.status_code == 409, (body, r.text)
        after = client.get(url, headers=AUTH).json()
        assert after["autonomy_level"] == 3
        assert after["owner"]["lead_profile"] == "sahil"
        assert sorted(after["owner"]["member_profiles"]) == ["octacon", "quan"]
    finally:
        store.close()
