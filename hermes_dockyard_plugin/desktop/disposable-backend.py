"""Real proxy + backend; disposable SQLite and reference canonical adapter.

Not a vanilla Hermes compatibility test. All state is beneath the caller's
TMPDIR. Never point this server at a live home or database.
"""
import os
from pathlib import Path
import sys
import tempfile

root = Path(tempfile.mkdtemp(prefix="hps-browser-backend-"))
os.environ["HERMES_HOME"] = str(root)
os.environ["HERMES_KANBAN_HOME"] = str(root)
os.environ["DOCKYARD_PLUGIN_DB"] = str(root / "dockyard.db")
os.environ["STEWARD_DB_PATH"] = str(root / "dockyard.db")
os.environ["HERMES_DASHBOARD_SESSION_TOKEN"] = "demo-session-token"
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dashboard"))
# The practice server stays offline, like the pytest suite: every connection
# off this machine and every GitHub CLI run is refused and recorded
# (tests/offline_guard.py). /health reports the refusals and
# run-browser-suite.mjs fails the run if there are any.
import importlib.util as _il  # noqa: E402 (after env setup, like plugin_api below)
_offline_guard_spec = _il.spec_from_file_location(
    "_offline_guard", Path(__file__).resolve().parents[2] / "tests" / "offline_guard.py")
_offline_guard = _il.module_from_spec(_offline_guard_spec)
_offline_guard_spec.loader.exec_module(_offline_guard)  # noqa: E402 (file-path load after env setup)
_offline_guard.install()
import plugin_api
from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship.persistence.service import StewardshipService

store = plugin_api._store
# The practice server has no Hermes behind it (reference adapter), so the
# board model picker gets the same answer as a machine without Hermes. Left
# alone, every canvas open listed this machine's real models: it ran
# `gh auth token` and called provider APIs with the operator's logins.
from hermes_project_stewardship.persistence import hermes_curation_provider  # noqa: E402 (after env setup)
hermes_curation_provider.list_hermes_models = lambda: {"available": False, "default": None, "providers": []}
# Unlinked projects (10/10/2026): Hermes has no project for them, and the real
# host answers every per-project call for one with project_not_found. The
# adapter below does the same for the ids a test unlinks (PUT
# /fixture/unlinked/<id>, DELETE to re-link), so every route answers as it did
# on Sahil's live app, not only the routes a test thinks to mock. Starts empty:
# no other test sees a difference.
_unlinked_host_spec = _il.spec_from_file_location(
    "_unlinked_host", Path(__file__).resolve().parents[2] / "tests" / "unlinked_host.py")
_unlinked_host = _il.module_from_spec(_unlinked_host_spec)
_unlinked_host_spec.loader.exec_module(_unlinked_host)  # noqa: E402 (file-path load after env setup)
# Phase-5 workflow binding validates overrides against discovered profiles
# (P5.2). Declare the fixture team's profiles through the adapter's own
# constructor seam. This is reference-adapter coverage, not vanilla-host proof.
adapter = _unlinked_host.NoHermesProjectAdapter(
    store, profiles=["worker", "reviewer", "fixture-lead", "octacon", "quan"])
service = StewardshipService(store)
# Fixture budget: the whole browser suite shares this one backend, and its
# fixtures and tests open more than the default 5 initiatives in
# payments-relaunch (roadmap fixture 1 + inbox fixtures 2 + E5 test 3).
# Raise that project's cap through its documented policy knob, as
# tests/r2_helpers.py does for the Roadmap tests. No browser test exercises
# the cap; tests/test_service.py::test_concurrency_cap proves it is enforced.
_FIXTURE_VERIFICATION_POLICY = {"payments-relaunch": {"max_open_initiatives": 50}}
for pid in ("payments-relaunch", "mobile-client", "atlas-mobile", "legacy-integration"):
    service.enable(pid, mission=f"Deliver {pid}", lead_profile="fixture-lead",
                   member_profiles=["worker", "reviewer"], autonomy_level=2,
                   verification_policy=_FIXTURE_VERIFICATION_POLICY.get(pid))
    adapter.create_work(pid, kind="task", title=f"Verify {pid}", body="Fixture canonical work",
                        assignee="worker", created_by="fixture")

# R2 Phase C: real Roadmap fixtures. Built through the same services the
# production routes use, so the browser suite exercises the real read model.
from hermes_project_stewardship.persistence.roadmap_service import RoadmapService  # noqa: E402 (needs plugin_api._store above)
_roadmap_fixtures_spec = _il.spec_from_file_location(
    "_roadmap_fixtures", Path(__file__).resolve().parent / "_roadmap_fixtures.py")
_roadmap_fixtures = _il.module_from_spec(_roadmap_fixtures_spec)
_roadmap_fixtures_spec.loader.exec_module(_roadmap_fixtures)  # noqa: E402 (file-path load after env setup)

roadmap = RoadmapService(store, service, adapter)
_roadmap_fixtures.seed_roadmap_fixtures(service, adapter, roadmap)

# Batch D inbox fixtures: pending decisions across both tab states + one
# frozen project for the attention row. Same seam as the roadmap fixtures.
_inbox_fixtures_spec = _il.spec_from_file_location(
    "_inbox_fixtures", Path(__file__).resolve().parent / "_inbox_fixtures.py")
_inbox_fixtures = _il.module_from_spec(_inbox_fixtures_spec)
_inbox_fixtures_spec.loader.exec_module(_inbox_fixtures)  # noqa: E402 (file-path load after env setup)
_inbox_fixtures.seed_inbox_fixtures(service)

# C2 Kanban fixtures: linked work, an initiative with an objective, a milestone,
# mixed labels and far-past/far-future due dates. All in atlas-mobile.
_kanban_fixtures_spec = _il.spec_from_file_location(
    "_kanban_fixtures", Path(__file__).resolve().parent / "_kanban_fixtures.py")
_kanban_fixtures = _il.module_from_spec(_kanban_fixtures_spec)
_kanban_fixtures_spec.loader.exec_module(_kanban_fixtures)  # noqa: E402 (file-path load after env setup)
_PRINCIPAL = "demo-owner"  # who the Desktop is signed in as; the backend binds every action to it
_kanban_fixtures.seed_kanban_fixtures(service, adapter, roadmap, owner=_PRINCIPAL)
for _pid in ("legacy-integration",):
    service.disable(_pid, actor="fixture", interface="fixture")
plugin_api._app = create_app(store, kanban_adapter=adapter,
    # The proxy mints its own private credential and injects it itself (the
    # #27 fix); a replacement backend must accept exactly that credential, or
    # every proxied call the browser suite makes is refused 401.
    auth_token=plugin_api._rpc_token, auth_principal=_PRINCIPAL,
    auth_principal_is_human=True, capabilities=frozenset({"workflow_revision_approval", "project_archive"}))
# The Daily check reads a made-up GitHub here; the offline guard would refuse and count the real one.
_daily_fixtures_spec = _il.spec_from_file_location(
    "_daily_fixtures", Path(__file__).resolve().parent / "_daily_fixtures.py")
_daily_fixtures = _il.module_from_spec(_daily_fixtures_spec)
_daily_fixtures_spec.loader.exec_module(_daily_fixtures)  # noqa: E402 (file-path load after env setup)
_daily_github = _daily_fixtures.stand_in(plugin_api._app.state.daily_check, root)
plugin_api._client = plugin_api.httpx.AsyncClient(
    transport=plugin_api.httpx.ASGITransport(app=plugin_api._app), base_url="http://dockyard.test")
app = FastAPI()
app.include_router(plugin_api.plugin_api, prefix="/api/plugins/hermes-project-stewardship")

@app.get("/desktop")
def desktop():
    return HTMLResponse('<!doctype html><html><body><div id="root"></div><script type="module" src="/bundle.js"></script></body></html>')

@app.get("/bundle.js")
def bundle():
    return FileResponse(os.environ["HPS_BROWSER_BUNDLE"], media_type="text/javascript")

@app.get("/health")
def health():
    return {"state": str(root), "adapter": "reference", "backend": "real",
            "offline_refusals": list(_offline_guard.ATTEMPTS)}

@app.put("/fixture/unlinked/{project_id}")
def unlink_fixture_project(project_id: str):
    adapter.missing.add(project_id)
    return {"unlinked": sorted(adapter.missing)}

@app.delete("/fixture/unlinked/{project_id}")
def relink_fixture_project(project_id: str):
    adapter.missing.discard(project_id)
    return {"unlinked": sorted(adapter.missing)}

@app.put("/fixture/daily/{what}")
def change_daily_fixture(what: str):
    """What happens on the made-up GitHub between two checks."""
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if what == "shop-fixed":
        _daily_github.run("me/shop", "Tests", now)
    elif what == "weather-breaks":
        _daily_github.run("me/weather", "CI", now, "failure")
    elif what == "forgotten":  # nothing of it is left for the test files that come after
        with store.tx() as cx:
            for table in ("daily_projects", "daily_problems", "daily_facts", "daily_told", "daily_runs", "daily_own_checks"):
                cx.execute(f"DELETE FROM {table}")
            cx.execute("DELETE FROM notifications WHERE kind='daily_check'")
            cx.execute("DELETE FROM dockyard_app_settings WHERE key='daily_check'")
    elif what == "shop-tests-pass":
        (root / "copies" / "shop" / "ok").touch()
    elif what == "weather-fixed":
        _daily_github.run("me/weather", "CI", now)
    elif what == "a-day-later":  # for what is over: it closed the day before
        with store.tx() as cx:
            cx.execute("UPDATE daily_problems SET first_day=date(first_day, '-1 day'), closed_day=date(closed_day, '-1 day') WHERE closed_day IS NOT NULL")
    elif what == "blog-fails-again":
        _daily_github.run("me/blog", "Pages", now, "failure")
    elif what == "a-new-morning":  # nobody has looked yet today
        with store.tx() as cx:
            cx.execute("UPDATE daily_runs SET day='x' || day")
            cx.execute("UPDATE daily_runs SET day=date(substr(day, 2), '-1 day'), done_at=strftime('%Y-%m-%dT%H:%M:%SZ', done_at, '-1 day')")
    elif what == "new-project":
        _daily_github.repo("brand-new")
    elif what == "offline":
        _daily_github.down = "offline"
    elif what == "online":
        _daily_github.down = None
    elif what == "bot-finished":
        board = plugin_api._app.state.daily_check.board
        for number, task in board.tasks.items():
            if task["state"] == "queued":
                board.finish(number, "Prices now include tax.\n<img src=x onerror=alert(1)>")
    return {"done": what}

if __name__ == "__main__":
    import uvicorn
    try:
        uvicorn.run(app, host="127.0.0.1", port=int(os.environ["HPS_BROWSER_PORT"]), log_level="error")
    finally:
        import shutil
        store.close()
        shutil.rmtree(root)
