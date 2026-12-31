"""The daily check's ways in and out: the real ``gh`` call, the API, the terminal and the timer."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship.cli import app as cli
from hermes_project_stewardship.daily import github, timer
from hermes_project_stewardship.daily.github import GitHub, GitHubError, gh_json, gh_tail, patient
from hermes_project_stewardship.daily.store import DailyStore
from hermes_project_stewardship.kanban import ReferenceKanbanAdapter
from hermes_project_stewardship.persistence.store import Store

from .daily_fakes import FakeGitHub, ago, daily
from .test_owner_q2_trusted_decisions import BASE as APP, _load_plugin

BASE = "/stewardship/v1/daily-check"

posix_only = pytest.mark.skipif(os.name != "posix", reason="the stand-in for gh is a shell script")


# ---- the real call --------------------------------------------------------------- #

@pytest.fixture()
def tool(tmp_path, monkeypatch):
    """A stand-in for ``gh``: a script that notes its words and answers what the test says.

    It has a name of its own, because the offline guard refuses every program called ``gh``.
    """

    def make(script: str):
        place = tmp_path / "pretend-gh"
        place.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{tmp_path}/words"\n{script}\n')
        place.chmod(0o755)
        monkeypatch.setattr(github, "_tool", lambda: str(place))
        return lambda: (tmp_path / "words").read_text().splitlines()

    return make


@posix_only
def test_it_asks_github_com_and_only_reads(tool):
    words = tool("echo '{\"login\": \"me\"}'")
    assert gh_json("user") == {"login": "me"}
    assert words() == ["api", "--hostname", "github.com", "user"], "no method and no field: a GET"
    gh_json("graphql", query="query { viewer { login } }", fields={"after": "x"})
    assert words()[3:] == ["graphql", "-f", "query=query { viewer { login } }", "-f", "after=x"]


def test_every_question_in_github_py_is_a_query():
    for text in (github._OWNED, github._SHARED, *(github._connection(kind, open_only=True) for kind in github._THREADS)):
        assert "mutation" not in text


@posix_only
@pytest.mark.parametrize("script, code", [
    ("exit 4", "signed_out"),
    ("echo 'gh: Bad credentials (HTTP 401)' >&2; exit 1", "signed_out"),
    ("echo 'gh: API rate limit exceeded for user ID 1. (HTTP 403)' >&2; exit 1", "limit"),
    ("echo 'gh: Not Found (HTTP 404)' >&2; exit 1", "not_found"),
    ("echo 'GraphQL: Could not resolve to a Repository with the name' >&2; exit 1", "not_found"),
    ("echo 'error connecting to api.github.com' >&2; exit 1", "offline"),
    ("echo 'something else, token ghp_secret' >&2; exit 1", "failed"),
    ("echo 'not json'", "failed"),
])
def test_each_failure_is_told_apart_and_its_text_is_dropped(tool, script, code):
    tool(script)
    with pytest.raises(GitHubError) as caught:
        gh_json("user")
    assert caught.value.code == code and "ghp_secret" not in str(caught.value)


@posix_only
def test_a_gh_that_hangs_or_answers_too_much_is_given_up(tool, monkeypatch):
    tool("sleep 5")
    with pytest.raises(GitHubError) as caught:
        gh_json("user", timeout=0.3)
    assert caught.value.code == "offline"
    monkeypatch.setattr(github, "MAX_ANSWER_BYTES", 10)
    tool("echo '{\"login\": \"somebody\"}'")
    with pytest.raises(GitHubError):
        gh_json("user")


def test_without_gh_it_says_so(monkeypatch):
    monkeypatch.setattr(github.shutil, "which", lambda _: None)
    monkeypatch.setattr(github.os.path, "isfile", lambda _: False)
    with pytest.raises(GitHubError) as caught:
        gh_json("user")
    assert caught.value.code == "missing"


@posix_only
def test_only_the_end_of_a_long_log_is_kept(tool, monkeypatch):
    monkeypatch.setattr(github, "LOG_TAIL_BYTES", 100)
    tool("i=0; while [ $i -lt 400 ]; do echo \"line $i\"; i=$((i+1)); done")
    assert gh_tail("log").endswith("line 399\n") and len(gh_tail("log")) == 100


@posix_only
@pytest.mark.parametrize("script", ['case "$*" in *--allow-escape-sequences*) exit 1;; esac; echo log', 'case "$*" in *--allow-escape-sequences*) echo log;; *) exit 1;; esac'])
def test_a_coloured_log_is_read_by_an_old_and_a_new_gh(tool, script):
    tool(script)
    assert gh_tail("log") == "log\n"


def test_when_github_asks_for_patience_it_waits_and_then_gives_up():
    slept, answers = [], [GitHubError("limit"), GitHubError("limit"), {"ok": True}]

    def ask():
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert patient(ask, sleep=slept.append)() == {"ok": True} and slept == [20, 40]
    answers[:] = [GitHubError("limit")] * 3
    with pytest.raises(GitHubError):
        patient(ask, sleep=slept.append)()
    answers[:] = [GitHubError("failed"), {"ok": True}]
    with pytest.raises(GitHubError):
        patient(ask, sleep=slept.append)()


def test_the_last_lines_of_a_log_are_what_the_build_said():
    log = "\n".join(["2026-12-27T01:02:03.4567890Z ##[group]Run npm test", "2026-12-27T01:02:03.5Z shell: /usr/bin/bash -e {0}", "2026-12-27T01:02:04.1Z \x1b[31mError: no such thing\x1b[0m",
                     "2026-12-27T01:02:04.2Z ##[error]Process completed with exit code 1.", "2026-12-27T01:02:05.1Z Post job cleanup."])
    assert GitHub(lambda *_, **__: None, lambda _: log).last_lines("me/shop", 1) == ["Error: no such thing"]

    def gone(_):
        raise GitHubError("failed")

    assert GitHub(lambda *_, **__: None, gone).last_lines("me/shop", 1) == [], "GitHub deletes logs after 90 days"


@pytest.mark.parametrize("text, plain", [("## Hello\n\n**Bold** move, `code` and my_name", "Hello\n\nBold move, code and my_name"), ("> quoted\n* one\n* two", "quoted\n* one\n* two"),
                                         ("see [the docs](https://x.y) <!-- hidden\nnote -->now", "see the docs now"), ("word " * 200, None)])
def test_a_text_from_github_becomes_plain(text, plain):
    got = github._plain(text)
    assert got == plain if plain else (len(got) <= 421 and got.endswith("word…"))


# ---- the API --------------------------------------------------------------------- #

def client(tmp_path, gh, *, capabilities=frozenset({"project_archive"}), person=True):
    store = Store(tmp_path / "app.db")
    app = create_app(store, auth_token="t", auth_principal="owner", auth_principal_is_human=person, capabilities=capabilities, kanban_adapter=ReferenceKanbanAdapter(store))
    app.state.daily_check.github = GitHub(gh, lambda _: "")
    return TestClient(app, headers={"authorization": "Bearer t"}), app.state.daily_check


def wait_for(check, condition):
    until = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < until, "the background work did not end"
        time.sleep(0.02)


def test_from_nothing_to_the_first_page(tmp_path):
    gh = FakeGitHub()
    gh.run(gh.repo("shop", pushed=ago(-3650)), "CI", ago(-1), "failure")
    gh.repo("copy", fork=True, pushed=ago(-3650))
    api, check = client(tmp_path, gh)
    page = api.get(BASE).json()
    assert page["on"] is False and page["looked"] is False and page["can_write"] is True
    assert api.post(f"{BASE}/find").json()["search"]["state"] == "searching"
    wait_for(check, lambda: check._search["state"] != "searching")
    listed = api.get(f"{BASE}/projects").json()
    assert {row["repo"]: (row["watched"], row["fork"]) for row in listed["projects"]} == {"me/shop": (False, False), "me/copy": (False, True)}
    assert api.post(f"{BASE}/start", json={"projects": ["me/nope"]}).status_code == 422
    assert api.post(f"{BASE}/start", json={"projects": ["me/shop"], "time": "06:30"}).json() == {"started": True}
    wait_for(check, lambda: api.get(BASE).json()["looked"])
    page = api.get(BASE).json()
    assert page["on"] and page["settings"]["time"] == "06:30" and page["counts"]["total"] == 1
    one = api.get(f"{BASE}/projects/me/shop").json()
    assert one["name"] == "shop" and len(one["strip"]) == 60
    assert api.get(f"{BASE}/projects/me/nope").status_code == 404
    assert api.get(BASE, params={"day": "yesterday"}).status_code == 422 and api.get(BASE, params={"day": "2001-01-01"}).status_code == 404


@pytest.mark.parametrize("who", [{"capabilities": frozenset()}, {"person": False}])
def test_only_a_person_with_the_permission_changes_something(tmp_path, who):
    """A bot that may do that elsewhere only reads here: watching a project again or bringing a problem back can start a command too."""
    api, _ = client(tmp_path, FakeGitHub(), **who)
    assert api.get(BASE).json()["can_write"] is False
    asked = [("post", "/find", None), ("post", "/start", {"projects": ["a/b"]}), ("post", "/run", None), ("patch", "/settings", {"on": False}),
             ("put", "/projects/a/b", {"watched": True}), ("put", "/problems/1/aside", {"how": "quiet"}), ("delete", "/problems/1/aside", None),
             ("put", "/projects/a/b/own", {"folder": "/x", "command": "make"}), ("post", "/projects/a/b/own/run", None), ("delete", "/projects/a/b/own", None),
             ("post", "/problems/1/task", None), ("put", "/problems/1/task", {"bot": None}), ("post", "/problems/1/task/close", None), ("delete", "/problems/1/task", None)]
    for method, path, body in asked:
        answer = getattr(api, method)(f"{BASE}{path}", **({"json": body} if body is not None else {}))
        assert answer.status_code == 403, path
    writes = [(method, path) for path, methods in api.app.openapi()["paths"].items() if "/daily-check" in path for method in methods if method != "get"]
    assert len(writes) == len(asked), "a new write route belongs in the list above"


def test_the_signed_in_user_of_the_app_is_a_person_without_any_setting(tmp_path, monkeypatch):
    """The backend exactly as Hermes loads it. With a test's own composition this looked fine while the app was locked."""
    module, _, app = _load_plugin(tmp_path, monkeypatch, env_token=False)
    gh, base = FakeGitHub(), f"{APP}/daily-check"
    gh.run(gh.repo("shop", pushed=ago(-3650)), "CI", ago(-1), "failure")
    check = module._app.state.daily_check
    check.github = GitHub(gh, lambda _: "")
    check.find_now()
    assert app.get(base).json()["can_write"] is True
    assert app.patch(f"{base}/settings", json={"wait_days": 4}).status_code == 200
    assert app.put(f"{base}/projects/me/shop/own", json={"folder": str(tmp_path), "command": "make"}).status_code == 422, "it is only the wrong folder"
    assert app.post(f"{base}/start", json={"projects": ["me/shop"]}).json() == {"started": True}
    wait_for(check, lambda: app.get(base).json()["looked"] and check.store.mutex_holder("daily-check") is None)
    assert app.post(f"{base}/run").json() == {"started": True}
    wait_for(check, lambda: check.store.mutex_holder("daily-check") is None)
    direct = TestClient(module._app, headers={"authorization": f"Bearer {module._rpc_token}"})
    refused = direct.post(f"{BASE}/run")
    assert refused.status_code == 403 and "signed-in person" in refused.text, "the same credential without the app's word for the user"


def test_the_app_lets_every_address_of_the_daily_check_through(tmp_path, monkeypatch):
    """The app's own backend forwards only addresses it knows by name; a new one belongs on both sides."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "hermes_dockyard_plugin" / "dashboard"))
    import plugin_api

    def addresses(paths, prefix):
        return {(method, path.removeprefix(prefix)) for path, methods in paths.items() if path.startswith(f"{prefix}/daily-check") for method in methods}

    app = FastAPI()
    app.include_router(plugin_api.router)
    api, _ = client(tmp_path, FakeGitHub())
    assert addresses(app.openapi()["paths"], "") == addresses(api.app.openapi()["paths"], "/stewardship/v1")


def test_requests_that_make_no_sense_are_refused(tmp_path):
    gh = FakeGitHub()
    gh.run(gh.repo("shop"), "CI", ago(-1), "failure")
    api, check = client(tmp_path, gh)
    assert api.post(f"{BASE}/run").status_code == 409, "it is off"
    assert api.patch(f"{BASE}/settings", json={"time": "25:00"}).status_code == 422
    assert api.patch(f"{BASE}/settings", json={"actor": "me"}).status_code == 422
    assert api.put(f"{BASE}/problems/99/aside", json={"how": "quiet"}).status_code == 404
    assert api.put(f"{BASE}/problems/99/aside", json={"how": "forever"}).status_code == 422


# ---- the terminal ------------------------------------------------------------------ #

def test_the_terminal_starts_runs_and_stops_it(tmp_path, monkeypatch, capsys):
    gh = FakeGitHub()
    gh.run(gh.repo("shop", pushed=ago(-3650)), "CI", ago(-1), "failure")
    monkeypatch.setattr(github, "gh_json", gh)
    monkeypatch.setattr(GitHub.__init__, "__defaults__", (gh, lambda _: ""))
    words = ["--db", str(tmp_path / "cli.db"), "daily-check"]
    assert cli.main([*words, "status"]) == cli.EXIT_OK and "is off" in capsys.readouterr().out
    assert cli.main([*words, "run"]) == cli.EXIT_REFUSED
    capsys.readouterr()
    assert cli.main([*words, "start"]) == cli.EXIT_OK and "Checking 1 project every day at 07:00" in capsys.readouterr().out
    assert cli.main([*words, "status", "--json"]) == cli.EXIT_OK and json.loads(capsys.readouterr().out)["counts"]["total"] == 1
    gh.down = "signed_out"
    assert cli.main([*words, "run"]) == cli.EXIT_ERROR and "gh auth login" in capsys.readouterr().err
    assert cli.main([*words, "stop"]) == cli.EXIT_OK and "Nothing was deleted" in capsys.readouterr().out


# ---- the timer ---------------------------------------------------------------------- #

@pytest.fixture()
def timers(monkeypatch):
    """Timers switched on for one test, and none left behind."""
    monkeypatch.setenv("STEWARD_DAILY_TIMER", "1")
    monkeypatch.setattr(timer, "_timers", {})
    monkeypatch.setattr(timer, "_waiting", set())
    yield timer._timers
    for one in timer._timers.values():
        one.stop()


def test_the_timer_runs_the_check_when_it_is_due_and_survives_a_mistake(tmp_path):
    gh = FakeGitHub()
    gh.repo("shop")
    check = daily(tmp_path, gh)
    tries, right = [], check.run
    check.run = lambda: tries.append(1) or (1 / 0 if len(tries) == 1 else right())
    one = timer.DailyTimer(check, every=0.02)
    one.start()
    one.start()
    wait_for(check, lambda: (check.db.day("2026-12-27") or {}).get("state") == "done")
    assert sum(thread.name == "daily-check-timer" for thread in threading.enumerate()) == 1
    one.stop()
    wait_for(check, lambda: not one._thread.is_alive())
    assert len(tries) == 2, "once it is done it waits for tomorrow"


def test_one_timer_per_database_and_none_when_switched_off(tmp_path, timers, monkeypatch):
    gh = FakeGitHub()
    gh.repo("shop")
    check = daily(tmp_path, gh)
    assert timer.keep_time(check) is timer.keep_time(check) and len(timers) == 1
    monkeypatch.setenv("STEWARD_DAILY_TIMER", "0")
    assert timer.keep_time(check) is None


def test_an_app_keeps_time_once_the_check_is_on_whoever_switches_it_on(tmp_path, timers, monkeypatch):
    monkeypatch.setattr(timer, "LOOK_AGAIN_SECONDS", 0.02)
    client(tmp_path, FakeGitHub())
    time.sleep(0.1)
    assert not timers
    DailyStore(Store(tmp_path / "app.db")).save_settings({"on": True, "time": "23:59"}, actor="the terminal")
    wait_for(None, lambda: timers)
    assert list(timers) == [str(tmp_path / "app.db")]


class Host:
    def __init__(self, role):
        self._role = role

    def process_role(self):
        return self._role


@pytest.mark.parametrize("role, keeps_time", [("gateway", True), ("serve", True), ("cli", False), ("tui", False), ("worker", False)])
def test_only_a_process_that_keeps_running_keeps_time(role, keeps_time):
    assert timer.stays_running(Host(role)) is keeps_time and timer.stays_running(object()) is False


def test_a_gateway_waits_until_the_check_is_on_and_creates_no_database(tmp_path, timers, monkeypatch):
    path = tmp_path / "app.db"
    monkeypatch.setenv("STEWARD_DB_PATH", str(path))
    monkeypatch.setattr(timer, "LOOK_AGAIN_SECONDS", 0.02)
    timer.start_with_host(Host("gateway"))
    timer.start_with_host(Host("gateway"))
    time.sleep(0.1)
    assert not path.exists() and not timers and len(timer._waiting) == 1
    store = Store(path)
    time.sleep(0.1)
    assert not timers, "the database is there, but nobody switched it on"
    DailyStore(store).save_settings({"on": True, "time": "23:59"}, actor="owner")
    wait_for(None, lambda: timers and not timer._waiting)
    assert list(timers) == [str(path)]


def test_a_broken_database_never_stops_hermes_from_loading_the_plugin(tmp_path, timers, monkeypatch):
    path = tmp_path / "app.db"
    path.write_bytes(b"not a database at all")
    monkeypatch.setenv("STEWARD_DB_PATH", str(path))
    assert timer._switched_on(path) is False
    timer.start_with_host(Host("gateway"))


# ---- the database -------------------------------------------------------------------- #

def test_going_back_a_version_leaves_no_trace(tmp_path):
    from hermes_project_stewardship.persistence.migrations import MIGRATIONS

    store = Store(tmp_path / "app.db")
    DailyStore(store).save_settings({"on": True}, actor="owner")
    ours = [migration for migration in MIGRATIONS if "daily check" in migration.name]
    store.close()
    with sqlite3.connect(tmp_path / "app.db") as conn:
        for migration in sorted(ours, key=lambda migration: -migration.version):
            conn.executescript(migration.downgrade_sql)
        left = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE name LIKE '%daily%'")]
        assert left == [] and conn.execute("SELECT COUNT(*) FROM dockyard_app_settings").fetchone()[0] == 0


def test_days_and_closed_problems_are_kept_for_a_year(tmp_path):
    gh = FakeGitHub()
    gh.run(gh.repo("shop"), "CI", ago(30), "failure")
    gh.run("me/shop", "CI", ago(20))
    gh.run(gh.repo("open"), "CI", ago(20), "failure")
    check = daily(tmp_path, gh)
    check.run()
    check.store._clock.pass_time(days=300)
    check.store.prune()
    assert len(check.db.problems("1=1")) == 2 and check.db.day("2026-12-27")
    check.store._clock.pass_time(days=80)
    check.store.prune()
    assert [row["repo"] for row in check.db.problems("1=1")] == ["me/open"] and check.db.day("2026-12-27") is None


def test_a_strangers_text_cannot_keep_hermes_busy():
    """Anybody can write to a public project. The whole of Hermes waits while a text is made plain."""
    begun = time.process_time()
    assert github._plain("[" * 20_000).startswith("[[[")
    assert time.process_time() - begun < 1


def test_a_repository_that_vanishes_between_thread_pages_is_left_out():
    github_client = GitHub(lambda *_, **__: None, lambda _: "")
    calls = []

    def repositories(repos, part):
        calls.append((list(repos), part))
        if len(calls) == 1:
            return {"me/shop": {
                "me": "me",
                "issues": {"pageInfo": {"hasNextPage": True, "endCursor": "next"}, "nodes": []},
                "pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
            }}
        return {}

    github_client._repositories = repositories
    assert github_client.threads(["me/shop"]) == {}
    assert len(calls) == 2
