"""A project's webhook secret is never shown, and a report never names its folder.

Reading the settings always masked the secret. Reports, which people download
and pass on, ``steward_status``, whose answer goes to a language model, and the
answers of six other routes returned it as stored (24/12/2026).
"""

from __future__ import annotations

import json

import pytest

from fastapi.testclient import TestClient

from hermes_project_stewardship import plugin
from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship.dockyard import Actor, ActorKind
from hermes_project_stewardship.kanban import ReferenceKanbanAdapter
from hermes_project_stewardship.persistence.canonical_work_service import CanonicalWorkService
from hermes_project_stewardship.persistence.dockyard_service import DockyardService

SECRET = "synthetic-webhook-secret"


@pytest.fixture()
def project(store, svc, enabled):
    svc.update_settings(enabled, verification_policy={
        "webhook_secret": SECRET, "repo_path": "/srv/private/shop", "max_open_initiatives": 3})
    return enabled


def test_a_report_lists_the_rules_only(store, project):
    work = CanonicalWorkService(store, ReferenceKanbanAdapter(store))
    report = DockyardService(store, canonical_work=work).report_generate(
        project, report_type="full", actor=Actor(id="owner", display_name="owner", kind=ActorKind.HUMAN))
    text = json.dumps(report, default=str)
    assert "- Verification policy: Max open initiatives: 3" in text
    assert SECRET not in text and "ebhook secret" not in text
    assert "/srv/private/shop" not in text


def rules_as_0_3_wrote_them(rules):
    return json.dumps(rules, sort_keys=True).replace("|", "\\|").replace("`", "\\`")


@pytest.mark.parametrize("rules", [
    f"Repo path: /srv/private/shop; Require tests: yes; Webhook secret: {SECRET}; x",
    rules_as_0_3_wrote_them({"repo_path": "/srv/private/shop", "require_tests": True, "webhook_secret": SECRET}),
    rules_as_0_3_wrote_them({"webhook_secret": SECRET}),
    rules_as_0_3_wrote_them({"repo_path": "/srv/private/shop"}),
], ids=["words", "json", "json_secret_only", "json_folder_only"])
def test_a_report_saved_by_an_older_version_hides_it_too(store, project, rules):
    """Up to 0.5.8 a report was saved with the secret and the folder on this
    line: in words since 0.4, as JSON before that (PR #49 review)."""
    old = f"# Shop\n\n- Autonomy: 2\n- Verification policy: {rules}\n- Release policy: Default settings\n"
    service = DockyardService(store)
    service.dy.report_save({
        "report_id": "rep_old", "project_id": project, "report_type": "full", "title": "Old", "content": old,
        "options": {}, "generated_by": "owner", "generated_at": "2026-11-30T00:00:00+00:00"})
    with TestClient(create_app(store)) as client:
        text = client.get(f"/stewardship/v1/projects/{project}/reports/rep_old").text
    assert SECRET not in text and "/srv/private/shop" not in text
    assert "- Autonomy: 2" in text and "- Release policy: Default settings" in text


def test_an_old_report_with_nothing_private_is_left_as_it_was(store, project):
    old = f"# Shop\n\n- Verification policy: {rules_as_0_3_wrote_them({'require_tests': True})}\n"
    service = DockyardService(store)
    service.dy.report_save({
        "report_id": "rep_old", "project_id": project, "report_type": "full", "title": "Old", "content": old,
        "options": {}, "generated_by": "owner", "generated_at": "2026-08-25T00:00:00+00:00"})
    assert service.report_get(project, "rep_old")["content"] == old


def test_a_bot_never_reads_the_secret(store, project):
    plugin.PluginState.reset()
    plugin.PluginState.db_path = store.db_path
    try:
        answer = plugin.tool_steward_status(project)
    finally:
        plugin.PluginState.reset()
        plugin.PluginState.db_path = None
    assert SECRET not in json.dumps(answer, default=str)
    verification = answer["settings"]["policies"]["verification"]
    assert verification["webhook_secret"] == "***"  # set, and masked like the settings route
    assert verification["repo_path"] == "/srv/private/shop"  # a bot works there, so it may know


@pytest.mark.parametrize("method,path,body", [
    ("get", "settings", None), ("patch", "settings", {"mission": "New mission"}), ("patch", "settings", {}),
    ("post", "pause", None), ("post", "resume", None), ("post", "freeze", None),
    ("post", "archive", None), ("post", "restore", None),
], ids=["read", "save", "save_nothing", "pause", "resume", "freeze", "archive", "restore"])
def test_no_answer_returns_it(store, project, method, path, body):
    app = create_app(store, auth_token="t", auth_principal="owner", auth_principal_is_human=True,
                     capabilities=frozenset({"project_archive"}), kanban_adapter=ReferenceKanbanAdapter(store))
    client = TestClient(app, headers={"Authorization": "Bearer t"})
    if path == "restore":
        assert client.post(f"/stewardship/v1/projects/{project}/archive").status_code == 200
    answer = getattr(client, method)(f"/stewardship/v1/projects/{project}/{path}",
                                     **({} if body is None else {"json": body}))
    assert answer.status_code == 200, answer.text
    assert SECRET not in answer.text


def test_saving_settings_keeps_the_real_secret(svc, project):
    """The merge starts from the stored policy, so the mask is never saved over it."""
    svc.update_settings(project, mission="New mission", verification_policy={"require_tests": False})
    assert svc.webhook_secret(project) == SECRET
    svc.update_settings(project, verification_policy={"webhook_secret": "rotated"})
    assert svc.webhook_secret(project) == "rotated"


@pytest.mark.parametrize("way", ["save", "enable_again"])
def test_sending_back_the_mask_changes_nothing(svc, project, way):
    """A client that reads the settings and saves them whole sends the mask.
    Stored, "***" would be a secret anyone can guess."""
    read = svc.settings(project)["policies"]["verification"]
    if way == "save":
        svc.update_settings(project, verification_policy={**read, "require_tests": False})
        assert svc.settings(project)["policies"]["verification"]["require_tests"] is False
    else:
        svc.enable(project, mission="m", lead_profile="lead", verification_policy=read)
    assert svc.webhook_secret(project) == SECRET


def test_the_mask_is_never_a_first_secret(svc):
    svc.enable("fresh", mission="m", lead_profile="lead", verification_policy={"webhook_secret": "***"})
    assert svc.webhook_secret("fresh") is None
