"""A project's own check: what may run, where, with what, and what its result means."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from contextlib import contextmanager

import pytest

from hermes_project_stewardship.daily import own
from hermes_project_stewardship.daily.errors import DailyCheckError
from hermes_project_stewardship.daily.view import View
from hermes_project_stewardship.security import allowlist

from .daily_fakes import FakeGitHub, ago, daily

posix_only = pytest.mark.skipif(os.name != "posix", reason="made of a small shell-free POSIX project")
SHOP = {"repo": "me/shop", "copy_of": "me/shop"}


@pytest.fixture()
def copy(tmp_path):
    """A copy of me/shop with a test that fails until the file ``ok`` is there."""
    folder = tmp_path / "copies" / "shop"
    (folder / ".git").mkdir(parents=True)
    (folder / ".git" / "config").write_text('[core]\n\tbare = false\n[remote "origin"]\n\turl = https://github.com/Me/shop.git\n')
    (folder / "check.py").write_text('import pathlib, sys\nprint("\\x1b[31m2 of 3 passed\\x1b[0m")\nsys.exit(0 if pathlib.Path("ok").exists() else "FAILED test_total")\n')
    return folder


@pytest.fixture()
def check(tmp_path, copy):
    gh = FakeGitHub()
    gh.repo("shop", builds=False)
    gh.repo("blog", builds=False)
    one = daily(tmp_path, gh)
    one.board.places = [copy]
    one.run()
    return one


@pytest.fixture()
def before_it_runs(monkeypatch):
    """``hook(check)`` is called when it is a command's turn, right before it starts."""

    def use(hook):
        right = own.turn

        @contextmanager
        def turn(database):
            with right(database) as run:
                yield lambda one: (hook(one), run(one))[1]

        monkeypatch.setattr(own, "turn", turn)

    return use


def settle(check, *repos):
    until = time.monotonic() + 30
    while any(check.own_busy(repo) for repo in repos or ("me/shop",)):
        assert time.monotonic() < until
        time.sleep(0.01)


def add(check, copy, command="python3 check.py"):
    check.add_own("me/shop", str(copy), command, actor="owner")
    settle(check)


def later(check, **passed):
    check.store._clock.pass_time(**passed)
    assert check.run()


# ---- what may be added -------------------------------------------------------------- #

@pytest.mark.parametrize("command, says", [("bash -c 'rm -rf /'", "start with one of these"), ("/usr/bin/python3 check.py", "start with one of these"), ("", "start with one of these"),
                                           ("python 'never closed", "quote"), ("./run.sh", "start with one of these")])
def test_only_known_tools_and_no_shell(check, copy, command, says):
    with pytest.raises(DailyCheckError, match=says):
        check.add_own("me/shop", str(copy), command, actor="owner")
    assert check.db.own_checks() == {}


def test_a_backslash_belongs_to_the_path_on_windows(copy, monkeypatch):
    typed = r'pytest tests\test_cart.py -k "fast and not slow"'
    monkeypatch.setattr(own, "_WINDOWS", False)
    assert own.read("me/shop", str(copy), typed)["command"][1] == "teststest_cart.py", "elsewhere it is an escape, as in every shell"
    monkeypatch.setattr(own, "_WINDOWS", True)
    command = own.read("me/shop", str(copy), typed)["command"]
    assert command == ["pytest", r"tests\test_cart.py", "-k", "fast and not slow"] and own.shown(command) == typed


def test_the_folder_has_to_be_a_copy_of_that_project(check, copy, tmp_path):
    for folder, says in ((tmp_path / "nowhere", "isn't on this computer"), ("relative/shop", "isn't on this computer"), (tmp_path, "not a copy of me/shop")):
        with pytest.raises(DailyCheckError, match=says):
            check.add_own("me/shop", str(folder), "make test", actor="owner")
    with pytest.raises(DailyCheckError, match="not a copy of me/blog"):
        check.add_own("me/blog", str(copy), "make test", actor="owner")


@pytest.mark.parametrize("url, same", [("https://github.com/me/shop", True), ("git@github.com:me/shop.git", True), ("ssh://git@github.com/me/shop.git/", True), ("https://token@github.com/me/shop.git", True),
                                       ("https://evilgithub.com/me/shop.git", False), ("https://mirror.example/github.com/me/shop.git", False),
                                       ("https://github.com.example/me/shop.git", False), ("git@mirror.example:github.com/me/shop.git", False), ("ssh://git@ssh.github.com:443/me/shop.git", True), ("https://github.com/me/shop-two.git", False), ("https://gitlab.com/me/shop.git", False)])
def test_which_copy_it_is(copy, url, same):
    (copy / ".git" / "config").write_text(f'[remote "origin"]\n\turl = {url}\n')
    assert own.is_copy_of(copy, "me/shop") is same


def test_a_submodule_does_not_make_it_a_copy_of_that_project(copy):
    (copy / ".git" / "config").write_text('[remote "origin"]\n\turl = git@github.com:me/big.git\n[submodule "shop"]\n\turl = git@github.com:me/shop.git\n')
    assert own.is_copy_of(copy, "me/big") and not own.is_copy_of(copy, "me/shop")


def test_a_linked_worktree_is_a_copy_too(tmp_path, copy):
    place, kept = tmp_path / "tree", copy / ".git" / "worktrees" / "tree"
    place.mkdir()
    kept.mkdir(parents=True)
    (place / ".git").write_text(f"gitdir: {kept}\n")
    (kept / "commondir").write_text("../..\n")
    assert own.is_copy_of(place, "me/shop")
    (place / ".git").write_text("nonsense")
    assert not own.is_copy_of(place, "me/shop")


def test_it_proposes_the_folder_hermes_knows_and_the_usual_command(check, copy):
    assert check.own_hint("me/shop") == {"folder": str(copy), "command": "python -m pytest"}
    assert check.own_hint("me/blog")["folder"] == ""
    neighbour = copy.parent / "blog"
    (neighbour / ".git").mkdir(parents=True)
    (neighbour / ".git" / "config").write_text('[remote "origin"]\n\turl = git@github.com:me/blog.git\n')
    assert check.own_hint("me/blog")["folder"] == str(neighbour), "it lies beside a folder Hermes knows"


# ---- what it runs with ---------------------------------------------------------------- #

@posix_only
def test_it_gets_the_persons_tools_and_none_of_the_keys(tmp_path, copy, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("GH_TOKEN", "ghp_secret")
    (copy / ".venv" / "bin").mkdir(parents=True)
    (copy / ".venv" / "bin" / "python").symlink_to(sys.executable)
    (copy / "look.py").write_text("import os, sys\nprint(sorted(os.environ))\nprint(os.environ['PATH'].split(':')[0])\nprint(os.getcwd())\nsys.exit(1)\n")
    result = own.run({**SHOP, "folder": str(copy), "command": ["python", "look.py"]})
    names, first, place = result["lines"][-3:]
    assert result["ok"] is False and "OPENAI_API_KEY" not in names and "GH_TOKEN" not in names and "'HOME'" in names and "'CI'" in names
    assert first == str(copy / ".venv" / "bin") and place == str(copy), "the project's own environment comes first"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_the_process_that_starts_it_has_none_of_the_keys_either(tmp_path, copy, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    (copy / "look.py").write_text("import os, sys\nprint('sk-secret' in open(f'/proc/{os.getppid()}/environ').read())\nsys.exit(1)\n")
    with own.turn(tmp_path / "app.db") as run:
        assert run({**SHOP, "folder": str(copy), "command": ["python3", "look.py"]})["lines"] == ["False"]


@posix_only
def test_a_check_that_never_ends_is_stopped_and_counts_as_failing(copy):
    (copy / "slow.py").write_text("import time\nprint('started', flush=True)\ntime.sleep(60)\n")
    begun = time.monotonic()
    result = own.run({**SHOP, "folder": str(copy), "command": ["python3", "slow.py"]}, seconds=1)
    assert time.monotonic() - begun < 20 and result["ok"] is False and result["lines"][-1].startswith("It didn’t finish within")


def test_what_cannot_run_says_nothing_about_the_project(copy, tmp_path, monkeypatch):
    assert own.run({**SHOP, "folder": str(tmp_path / "gone"), "command": ["python3", "x"]}) == {"ok": None, "lines": [], "trouble": "Its folder isn’t there any more."}
    (copy.parent / "other" / ".git").mkdir(parents=True)
    assert own.run({**SHOP, "folder": str(copy.parent / "other"), "command": ["python3", "x"]})["trouble"] == "Its folder isn’t a copy of this project any more."
    monkeypatch.setattr(own, "_search_path", lambda _: str(tmp_path))
    assert own.run({**SHOP, "folder": str(copy), "command": ["cargo", "test"]})["trouble"] == "“cargo” isn’t on this computer."


def test_a_tool_that_is_not_on_the_given_path_never_starts(tmp_path, monkeypatch):
    """Windows would go on looking for it in other places."""
    monkeypatch.setattr(allowlist.subprocess, "Popen", lambda *_, **__: pytest.fail("it started"))
    done = allowlist.run_allowlisted(["cargo", "test"], cwd=tmp_path, allowlist=frozenset({"cargo"}), search_path=str(tmp_path))
    assert (done.ok, done.exit_code, done.timed_out) == (False, None, False)


@posix_only
@pytest.mark.parametrize("python, says", [("nowhere", "This computer refused to run it: "), ("true", "Something on this computer stopped it")])
def test_when_its_process_cannot_start_it_says_so(tmp_path, copy, monkeypatch, python, says):
    monkeypatch.setattr(sys, "executable", python)
    with own.turn(tmp_path / "app.db") as run:
        result = run({**SHOP, "folder": str(copy), "command": ["python3", "check.py"]})
    assert result["ok"] is None and result["trouble"].startswith(says)


# ---- what its result means -------------------------------------------------------------- #

@posix_only
def test_it_runs_right_away_and_shows_what_it_said(check, copy):
    add(check, copy)
    problem = check.db.open_now()["me/shop|own"]
    assert problem["facts"]["lines"] == ["2 of 3 passed", "FAILED test_total"] and problem["first_day"] == "2026-12-27"
    page = View(check).project("me/shop")
    assert page["own"] == {"set": True, "folder": str(copy), "command": "python3 check.py", "running": False, "off": None, "text": "It failed on 27 December at 21:00."}
    assert page["problems"][0]["title"] == "“python3 check.py” fails" and page["problems"][0]["facts"] == "It failed today at 21:00."
    assert check.alerts.list_notifications() == [], "whoever added it is looking at it"


@posix_only
def test_an_earlier_day_can_be_opened_while_it_fails(check, copy):
    add(check, copy)
    later(check, days=1)
    item, = View(check).day("2026-12-27")["sections"][0]["items"]
    assert item["title"] == "“python3 check.py” fails" and item["details"][0]["lines"] == []


@posix_only
def test_it_runs_with_the_daily_check_and_only_a_pass_closes_the_problem(check, copy):
    add(check, copy)
    later(check, days=1)
    assert check.db.open_now()["me/shop|own"]["since"] == ago(0) and check.db.own_checks()["me/shop"]["last_ok"] == 0
    (copy / "check.py").rename(copy / "away.py")
    moved = copy.rename(copy.parent / "moved")
    later(check, days=1)
    page = View(check).day()
    assert "me/shop|own" in check.db.open_now() and check.db.day("2026-12-29")["untested"][0]["trouble"] == "Its folder isn’t there any more."
    moved.rename(copy)
    (copy / "away.py").rename(copy / "check.py")
    (copy / "ok").touch()
    later(check, days=1)
    page = View(check).day()
    assert page["headline"] == "1 fixed, nothing new today" and page["sections"][0]["items"][0]["title"] == "“python3 check.py” passes again"
    (copy / "ok").unlink()
    later(check, days=1)
    row, = check.alerts.list_notifications(state="new")
    assert row["title"] == "Your own check “python3 check.py” fails." and View(check).day()["sections"][0]["items"][0]["facts"].endswith("It last passed on 30 December.")


@posix_only
def test_one_that_could_not_run_is_shown_as_not_checked(check, copy):
    (copy / "ok").touch()
    add(check, copy)
    copy.rename(copy.parent / "moved")
    later(check, days=1)
    section, = View(check).day()["sections"]
    assert section["name"] == "Couldn’t check" and section["items"][0]["title"] == "Couldn’t run “python3 check.py”"
    assert View(check).project("me/shop")["own"]["text"] == "Its folder isn’t there any more."


@posix_only
def test_a_retry_that_works_takes_the_note_away(check, copy):
    (copy / "ok").touch()
    add(check, copy)
    moved = copy.rename(copy.parent / "moved")
    later(check, days=1)
    assert [section["name"] for section in View(check).day()["sections"]] == ["Couldn’t check"]
    moved.rename(copy)
    assert check.run_own("me/shop")
    settle(check)
    page, shop = View(check).day(), View(check).project("me/shop")
    assert page["sections"] == [] and page["headline"] == "All 2 projects are fine" and shop["state"]["title"] == "Nothing is wrong" and shop["own"]["text"].startswith("It passed on ")


@posix_only
def test_a_new_name_on_github_does_not_stop_it(tmp_path, copy):
    """The copy on this computer still has the old name in it, and git still finds the project."""
    gh = FakeGitHub()
    gh.repo("shop", builds=False)
    check = daily(tmp_path, gh)
    check.run()
    add(check, copy)
    gh.repos["me/store"] = gh.repos.pop("me/shop")
    (copy / "ok").touch()
    later(check, days=1)
    assert check.db.own_checks()["me/store"]["last_ok"] == 1 and check.db.open_now() == {}


@posix_only
def test_a_new_name_while_it_runs_loses_no_result(tmp_path, copy, before_it_runs):
    gh = FakeGitHub()
    gh.repo("shop", builds=False)
    check = daily(tmp_path, gh)
    check.run()
    add(check, copy)
    (copy / "ok").touch()

    def rename(_):
        gh.repos["me/store"] = gh.repos.pop("me/shop")
        check.find_now()

    before_it_runs(rename)
    assert check.run_own("me/shop")
    settle(check, "me/shop", "me/store")
    assert check.db.own_checks()["me/store"]["last_ok"] == 1 and check.db.open_now() == {}


@posix_only
@pytest.mark.parametrize("fixed", [True, False])
def test_after_a_week_aside_it_is_looked_at_before_it_is_told(check, copy, fixed):
    add(check, copy)
    check.aside(check.db.open_now()["me/shop|own"]["id"], "week", actor="owner")
    if fixed:
        (copy / "ok").touch()
    later(check, days=7)
    told = [row["title"] for row in check.alerts.list_notifications(state="new")]
    assert (told, View(check).day()["strip"][-1]["new"]) == (([], 0) if fixed else (["Your own check “python3 check.py” fails."], 1))


@posix_only
@pytest.mark.parametrize("how", ["remove", "setting", "never", "unwatch"])
def test_every_way_to_stop_it_stops_it(check, copy, how):
    add(check, copy)
    (copy / "check.py").write_text("import pathlib, sys\npathlib.Path('ran').touch()\nsys.exit(1)\n")
    if how == "remove":
        check.remove_own("me/shop", actor="owner")
    elif how == "setting":
        check.change({"checks": {"own": False}}, actor="owner")
    elif how == "never":
        check.aside(check.db.open_now()["me/shop|own"]["id"], "never", actor="owner")
    else:
        check.watch("me/shop", False, actor="owner")
    later(check, days=1)
    assert not (copy / "ran").exists() and View(check).day()["counts"]["open"] == 0 and check.db.closed_on("2026-12-27") == []


@posix_only
def test_adding_it_again_switches_it_on_again(check, copy):
    add(check, copy)
    check.aside(check.db.open_now()["me/shop|own"]["id"], "never", actor="owner")
    assert View(check).project("me/shop")["own"]["off"] == "Switched off for this project."
    check.remove_own("me/shop", actor="owner")
    add(check, copy)
    assert View(check).project("me/shop")["own"]["off"] is None
    (copy / "ok").touch()
    later(check, days=1)
    assert check.db.own_checks()["me/shop"]["last_ok"] == 1
    check.change({"checks": {"own": False}}, actor="owner")
    assert View(check).project("me/shop")["own"]["off"] == "Switched off in the settings."


@posix_only
def test_switching_own_checks_off_and_on_again_keeps_what_is_known(check, copy):
    add(check, copy)
    before = check.db.open_now()
    for on in (False, True):
        check.change({"checks": {"own": on}}, actor="owner")
        assert check.db.open_now() == (before if on else {})
    check.change({"checks": {"own": False}}, actor="owner")
    (copy / "ok").touch()
    check.run_own("me/shop")
    settle(check)
    check.change({"checks": {"own": True}}, actor="owner")
    assert check.db.open_now() == {}, "it has passed since"


@posix_only
@pytest.mark.parametrize("failed_before", [True, False])
def test_what_fails_while_it_is_switched_off_is_known_when_it_is_switched_on(check, copy, failed_before):
    if not failed_before:
        (copy / "ok").touch()
    add(check, copy)
    before = check.db.open_now().get("me/shop|own")
    check.change({"checks": {"own": False}}, actor="owner")
    (copy / "ok").unlink(missing_ok=True)
    check.store._clock.pass_time(days=1)
    check.run_own("me/shop")
    settle(check)
    assert check.db.open_now() == {}
    check.change({"checks": {"own": True}}, actor="owner")
    now = check.db.open_now()["me/shop|own"]
    assert now["facts"]["newest"] == ago(-1) and now["since"] == (before["since"] if before else ago(-1)) and (before is None or now["id"] == before["id"])


@posix_only
def test_one_added_before_the_first_daily_check_keeps_its_result(tmp_path, copy):
    gh = FakeGitHub()
    gh.repo("shop", builds=False)
    one = daily(tmp_path, gh)
    add(one, copy)
    problem = one.db.open_now()["me/shop|own"]
    one.store._clock.pass_time(minutes=5)
    assert one.run() and one.db.last_done()
    now = one.db.open_now()["me/shop|own"]
    assert now["id"] == problem["id"] and now["facts"]["newest"] > problem["facts"]["newest"], "and it ran with the first one too"
    assert one.alerts.list_notifications() == []


@posix_only
def test_a_check_that_is_gone_is_not_called_fixed(check, copy):
    add(check, copy)
    (copy / "ok").touch()
    check.run_own("me/shop")
    settle(check)
    assert [row["key"] for row in check.db.closed_on("2026-12-27")] == ["me/shop|own"]
    check.remove_own("me/shop", actor="owner")
    assert check.db.closed_on("2026-12-27") == []


@posix_only
def test_one_command_at_a_time_on_this_computer(check, copy):
    """The gateway and the app's backend share one database: whoever comes second waits, for another project as well."""
    (copy / "check.py").write_text("import pathlib\nplace = pathlib.Path('runs')\nplace.write_text((place.read_text() if place.exists() else '') + 'x')\n")
    check.db.save_own("me/shop", own.read("me/shop", str(copy), "python3 check.py"), actor="owner")
    with own.turn(check.store.db_path):  # another process runs something
        assert check.run_own("me/shop") is True and check.run_own("me/shop") is False, "it waits, once"
        check.store._clock.pass_time(hours=8)  # the computer sleeps, so what runs is only paused
        time.sleep(0.3)
        assert not (copy / "runs").exists() and View(check).project("me/shop")["own"]["running"] is True
    settle(check)
    assert (copy / "runs").read_text() == "x"
    with own.turn(check.store.db_path):
        check.db.own_starts(check.db.own_checks()["me/shop"]["version"], at=ago(0))
        assert check.run_own("me/shop") is False and check.own_busy("me/shop"), "another process runs this very one"
    assert not check.own_busy("me/shop"), "the mark of a process that died says nothing"


def alive(pid):
    if os.name == "nt":
        return pid in subprocess.run(["tasklist", "/NH", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout.split()
    state = subprocess.run(["ps", "-o", "stat=", "-p", pid], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


@pytest.mark.parametrize("ends", ["os._exit(0)", "os.kill(os.getpid(), 9)"])
def test_a_command_never_outlives_hermes(tmp_path, copy, ends):
    """A gateway leaves with a hard exit that skips every clean-up, and a crash does too."""
    (copy / "slow.py").write_text(
        "import os, subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], start_new_session=True)\n"
        "with open('pids.new', 'w') as note:\n    note.write(f'{os.getpid()} {child.pid}')\n"
        "os.replace('pids.new', 'pids')\n"
        "time.sleep(120)\n")
    hermes = (
        "import os, sys, threading, time\n"
        "from pathlib import Path\n"
        "from hermes_project_stewardship.daily import own\n"
        "def work():\n"
        "    with own.turn(Path(sys.argv[1])) as run:\n"
        "        run({'repo': 'me/shop', 'copy_of': 'me/shop', 'folder': sys.argv[2], 'command': ['python', 'slow.py']})\n"
        "threading.Thread(target=work, daemon=True).start()\n"
        "while not os.path.exists(os.path.join(sys.argv[2], 'pids')):\n    time.sleep(0.01)\n"
        f"{ends}\n")
    database = tmp_path / "app.db"
    subprocess.run([sys.executable, "-c", hermes, str(database), str(copy)], timeout=60)
    with own.turn(database):  # whoever comes next waits until the command and what it started are gone
        assert [pid for pid in (copy / "pids").read_text().split() if alive(pid)] == []


@posix_only
def test_a_result_that_comes_after_its_check_was_removed_opens_nothing(check, copy, monkeypatch):
    kept = check.db.own_ran
    monkeypatch.setattr(check.db, "own_ran", lambda *words, **more: (kept(*words, **more), check.remove_own("me/shop", actor="owner"))[0])
    add(check, copy)
    assert check.db.open_now() == {} and check.db.own_checks() == {}


@posix_only
@pytest.mark.parametrize("stop", [lambda check: check.remove_own("me/shop", actor="owner"), lambda check: check.watch("me/shop", False, actor="owner"),
                                  lambda check: check.change({"checks": {"own": False}}, actor="owner"), lambda check: check.change({"on": False}, actor="owner")])
def test_what_is_stopped_while_another_one_runs_never_starts(check, copy, before_it_runs, stop):
    blog = copy.parent / "blog"
    (blog / ".git").mkdir(parents=True)
    (blog / ".git" / "config").write_text('[remote "origin"]\n\turl = git@github.com:me/blog.git\n')
    (copy / "ok").touch()
    for repo, folder in (("me/blog", blog), ("me/shop", copy)):
        check.db.save_own(repo, own.read(repo, str(folder), "python3 check.py"), actor="owner")
    started = []
    before_it_runs(lambda one: (started.append(one["repo"]), stop(check)))
    later(check, days=1)
    assert started == ["me/blog"]


@posix_only
def test_a_corrected_check_runs_when_the_first_one_is_done(check, copy, before_it_runs):
    import threading

    go, ran = threading.Event(), []
    before_it_runs(lambda one: (ran.append(" ".join(one["command"])), len(ran) > 1 or go.wait(20)))
    (copy / "ok").touch()
    check.add_own("me/shop", str(copy), "python3 wrong.py", actor="owner")
    while not ran:
        time.sleep(0.01)
    check.add_own("me/shop", str(copy), "python3 check.py", actor="owner")
    go.set()
    settle(check)
    assert ran == ["python3 wrong.py", "python3 check.py"] and check.db.own_checks()["me/shop"]["last_ok"] == 1 and check.db.open_now() == {}


@posix_only
def test_another_command_starts_without_the_task_and_the_snooze_of_the_old_one(check, copy):
    add(check, copy)
    first = check.db.open_now()["me/shop|own"]["id"]
    check.make_task(first, actor="owner")
    check.aside(first, "week", actor="owner")
    add(check, copy, "python3 check.py --all")
    now = check.db.open_now()["me/shop|own"]
    assert (now["id"] != first, now["task"], now["aside"]) == (True, None, None)
    check.make_task(now["id"], actor="owner")
    assert "check.py --all" in check.board.tasks["t_2"]["body"]
    page = View(check).day()
    assert page["strip"][-1]["new"] == 1 and len(page["message"]) == 1, "one check fails, not two"


@posix_only
def test_another_command_fails_since_its_own_first_run(check, copy):
    add(check, copy)
    check.store._clock.pass_time(days=3)
    add(check, copy, "python3 check.py --all")
    assert check.db.open_now()["me/shop|own"]["since"] == ago(-3)


@posix_only
def test_one_that_was_replaced_while_it_waited_runs_only_once(check, copy):
    (copy / "check.py").write_text("import pathlib\nplace = pathlib.Path('runs')\nplace.write_text((place.read_text() if place.exists() else '') + 'x')\n")
    with own.turn(check.store.db_path):
        for _ in range(3):
            check.add_own("me/shop", str(copy), "python3 check.py", actor="owner")
    settle(check)
    time.sleep(0.3)
    settle(check)
    assert (copy / "runs").read_text() == "x"


@posix_only
def test_a_task_for_it_says_what_to_run(check, copy):
    add(check, copy)
    check.make_task(check.db.open_now()["me/shop|own"]["id"], actor="owner")
    body = next(iter(check.board.tasks.values()))["body"]
    assert "Run python3 check.py there" in body and "> FAILED test_total" in body and "gh repo clone me/shop" in body


@posix_only
def test_a_task_that_did_not_fix_it_is_told_the_same_day(check, copy):
    add(check, copy)
    problem = check.db.open_now()["me/shop|own"]["id"]
    check.make_task(problem, actor="owner")
    check.give_task(problem, "octacon", actor="owner")
    check.store._clock.pass_time(hours=1)
    check.board.finish("t_1", "Fixed.")
    later(check, hours=10)
    assert [row["title"] for row in check.alerts.list_notifications()] == ["Octacon marked it done on 27 December, but it has failed again since."]


@posix_only
def test_a_command_keeps_the_quotes_it_needs(check, copy):
    add(check, copy, "python3 check.py -k 'fast and not slow'")
    check.make_task(check.db.open_now()["me/shop|own"]["id"], actor="owner")
    assert "Run python3 check.py -k 'fast and not slow' there" in next(iter(check.board.tasks.values()))["body"]
    assert View(check).project("me/shop")["own"]["command"] == "python3 check.py -k 'fast and not slow'"
