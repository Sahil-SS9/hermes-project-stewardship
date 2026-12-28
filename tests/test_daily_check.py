"""The daily check: what counts as a problem, when it opens, and what alone may close it."""
from __future__ import annotations

import pytest

from hermes_project_stewardship.daily.github import GitHubError
from hermes_project_stewardship.daily.service import DailyCheckError
from hermes_project_stewardship.daily.timer import due
from hermes_project_stewardship.daily.view import View

from .daily_fakes import Clock, FakeGitHub, ago, daily


@pytest.fixture()
def gh():
    return FakeGitHub()


def keys(check):
    return sorted(check.db.open_now())


def names(page):
    return {section["name"]: [item["project"] for item in section["items"]] for section in page["sections"]}


def later(check, **time):
    """The next check, some time on."""
    check.store._clock.pass_time(**time)
    assert check.run()


# ---- builds ------------------------------------------------------------------ #

def test_a_failing_build_is_a_problem_until_it_passes(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(12))
    gh.run(shop, "CI", ago(10), "failure")
    gh.run(shop, "CI", ago(2), "failure")
    check = daily(tmp_path, gh)
    assert check.run()
    problem = check.db.open_now()["me/shop|build"]
    assert problem["since"] == ago(10) and problem["facts"]["parts"][0]["runs"] == 2 and problem["facts"]["parts"][0]["last_good"] == ago(12)
    item = View(check).day()["sections"][0]["items"][0]
    assert item["title"] == "“CI” has failed since 17 December" and item["facts"] == "It failed 2 times in a row, the last time on 25 December at 21:00. It last passed on 15 December."
    gh.run(shop, "CI", ago(-0.5))
    later(check, days=1)
    page = View(check).day()
    assert keys(check) == [] and names(page) == {"Fixed since yesterday": ["shop"]}
    assert page["headline"] == "1 fixed, nothing new today" and page["sections"][0]["items"][0]["title"] == "“CI” passes again"


def test_several_failing_builds_of_one_project_are_one_problem(tmp_path, gh):
    shop = gh.repo("shop")
    for flow in ("CI", "Docs", "Release"):
        gh.run(shop, flow, ago(3), "failure")
    gh.run(shop, "Lint", ago(3))
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["me/shop|build"]
    assert View(check).day()["sections"][0]["items"][0]["title"] == "3 of 4 builds fail"


@pytest.mark.parametrize("first, busy", [(True, 1010), (False, 310)])
def test_a_build_that_runs_all_day_hides_none_that_runs_once_a_week(tmp_path, gh, first, busy):
    shop = gh.repo("shop")
    gh.run(shop, "Weekly", ago(9))
    check = daily(tmp_path, gh)
    if not first:
        check.run()
    gh.run(shop, "Weekly", ago(2), "failure")
    for number in range(busy):
        gh.run(shop, "Busy", ago(1 - number / 10000))
    later(check, minutes=1)
    assert keys(check) == ["me/shop|build"] and View(check).project(shop)["builds"] == "1 of 2 builds fail"


@pytest.mark.parametrize("reason", ["billing", "shortage"])
def test_a_build_that_never_started_is_neither_a_pass_nor_a_fail(tmp_path, gh, reason):
    shop = gh.repo("shop", private=True)
    gh.run(shop, "CI", ago(20))
    gh.run(shop, "CI", ago(1), "failure", never_started=reason)
    check = daily(tmp_path, gh)
    check.run()
    assert "me/shop|build" not in check.db.open_now()
    assert [(row["repo"], row["why"], row["last_result"]["ok"]) for row in check.db.day("2026-12-27")["untested"]] == [("me/shop", reason, True)]


def test_a_build_that_could_not_start_does_not_close_a_problem(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(1), "failure")
    check = daily(tmp_path, gh)
    check.run()
    gh.run(shop, "CI", ago(-0.5), "failure", never_started="shortage")
    later(check, days=1)
    assert keys(check) == ["me/shop|build"]


def test_a_job_without_a_machine_or_a_note_is_still_no_failure(tmp_path, gh):
    shop = gh.repo("shop", private=True)
    gh.run(shop, "CI", ago(20))
    gh.run(shop, "CI", ago(1), "failure", never_started="billing")
    gh.notes.clear()
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == [] and check.db.day("2026-12-27")["untested"][0]["why"] == "unstarted"


@pytest.mark.parametrize("failures", [1, 15])
def test_a_build_that_never_started_is_not_counted_as_a_failure(tmp_path, gh, failures):
    shop = gh.repo("shop", private=True)
    gh.run(shop, "CI", ago(9))
    gh.run(shop, "CI", ago(8), "failure", never_started="billing")
    for number in range(failures):
        gh.run(shop, "CI", ago(5 - number / 10), "failure")
    check = daily(tmp_path, gh)
    check.run()
    part = check.db.open_now()["me/shop|build"]["facts"]["parts"][0]
    assert (part["runs"], part["since"], part["last_good"]) == (failures, ago(5), ago(9))
    facts = View(check).project("me/shop")["problems"][0]["facts"]
    assert facts.startswith("It failed once so far," if failures == 1 else "None of its last 15 runs passed. The newest failed ")


def test_an_old_failure_counts_although_github_has_dropped_its_steps(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(300))
    for day in range(200, 180, -1):
        gh.run(shop, "CI", ago(day), "failure", steps_dropped=True)
    gh.run(shop, "CI", ago(1), "failure")
    check = daily(tmp_path, gh)
    check.run()
    part = check.db.open_now()["me/shop|build"]["facts"]["parts"][0]
    assert (part["runs"], part["since"], part["last_good"]) == (21, ago(200), ago(300))


def test_a_workflow_file_github_cannot_read_counts_as_failing(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(1), "startup_failure", no_jobs=True)
    check = daily(tmp_path, gh)
    check.run()
    details = View(check).day()["sections"][0]["items"][0]["details"]
    assert "GitHub can’t read its workflow file, so nothing runs." in details[0]["text"]


def test_a_failed_job_behind_hundreds_of_good_ones_is_found(tmp_path, gh):
    run = gh.run(gh.repo("shop"), "CI", ago(1), "failure")
    bad, = gh.jobs[run]
    gh.jobs[run] = [{**bad, "id": number, "conclusion": "success"} for number in range(250)] + [bad]
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["me/shop|build"]


def test_a_build_that_was_removed_or_switched_off_fails_no_more(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(1), "failure")
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["me/shop|build"]
    gh.repos[shop]["flows"]["CI"]["state"] = "disabled_manually"
    later(check, days=1)
    assert keys(check) == [] and check.db.closed_on("2026-12-28")[0]["closed_why"] == "removed"
    assert View(check).day()["sections"][0]["items"][0]["title"] == "The failing build is gone"


def test_an_old_failure_stays_a_problem_however_long_ago_it_ran(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(1), "failure")
    check = daily(tmp_path, gh)
    check.run()
    later(check, days=200)
    assert keys(check) == ["me/shop|build"]


def test_a_failure_stays_while_nothing_says_otherwise(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(60), "failure")
    check = daily(tmp_path, gh)
    check.run()
    for number in range(310):  # more than is read back
        gh.run(shop, "CI", ago(-0.5 + number / 1000), "cancelled")
    later(check, days=1)
    assert keys(check) == ["me/shop|build"]
    gh.run(shop, "CI", ago(-1.5))
    later(check, days=1)
    assert keys(check) == []


def test_pull_requests_and_other_branches_say_nothing_about_the_main_branch(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(3))
    gh.run(shop, "CI", ago(2), "failure", event="pull_request")
    gh.run(shop, "CI", ago(1), "failure", branch="idea")
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == []


def test_a_run_is_dated_by_when_it_started(tmp_path, gh):
    # GitHub changes "updated_at" of old runs when it clears their logs; the fake sets it to now for all of them.
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(40))
    gh.run(shop, "CI", ago(3), "failure")
    check = daily(tmp_path, gh)
    check.run()
    assert check.db.open_now()["me/shop|build"]["first_day"] == "2026-12-25"


def test_a_fix_that_waits_for_its_merge_is_shown_and_listed_first(tmp_path, gh):
    for name in ("old", "shop"):
        gh.run(gh.repo(name), "CI", ago(30 if name == "old" else 5), "failure")
    gh.run("me/shop", "CI", ago(1), branch="fix/it")
    gh.pull("me/shop", 7, "fix/it")
    check = daily(tmp_path, gh)
    check.run()
    items = View(check).day()["sections"][0]["items"]
    assert [item["project"] for item in items] == ["shop", "old"] and items[0]["short"] == "Build fails, a fix is ready"
    assert items[0]["fix"] == {"ready": True, "title": "A fix has been ready since 26 December.",
                               "text": "The build passes in pull request #7, but nobody has merged it.", "url": "https://github.com/me/shop/pull/7"}


def test_a_merged_fix_is_waiting_for_the_next_build_and_is_no_fix_when_that_fails(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(5), "failure")
    gh.run(shop, "CI", ago(1), branch="fix/it")
    gh.pull(shop, 7, "fix/it", state="closed", merged_at=ago(0.5))
    check = daily(tmp_path, gh)
    check.run()
    item = View(check).day()["sections"][0]["items"][0]
    assert item["short"] == "Build fails" and item["fix"]["title"] == "The fix is in." and item["fix"]["ready"] is False
    gh.run(shop, "CI", ago(-0.5), "failure")
    later(check, days=1)
    assert View(check).day()["sections"][0]["items"][0]["fix"] is None


def test_a_branch_that_broke_again_is_no_fix_and_a_newer_commit_is_not_a_ready_one(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(9), "failure")
    gh.run(shop, "CI", ago(5), branch="fix/it", sha="first")
    gh.pull(shop, 7, "fix/it", sha="second")
    check = daily(tmp_path, gh)
    check.run()
    shown = View(check).project(shop)["problems"][0]
    assert shown["fix"]["title"] == "A fix may be on its way." and "has changed since" in shown["fix"]["text"] and shown["short"] == "Build fails"
    gh.run(shop, "CI", ago(4), "failure", branch="fix/it", sha="second")
    later(check, minutes=1)
    assert View(check).project(shop)["problems"][0]["fix"] is None


# ---- GitHub refusing the whole account --------------------------------------- #

def test_github_refusing_builds_is_one_problem_until_a_private_project_gets_a_machine(tmp_path, gh):
    for name in ("one", "two"):
        gh.run(gh.repo(name, private=True), "CI", ago(9))
        gh.run(f"me/{name}", "CI", ago(1), "failure", never_started="billing")
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["account|refused"]
    page = View(check).day()
    assert names(page) == {"Still open": ["Your GitHub account"]} or names(page) == {"New today": ["Your GitHub account"]}
    assert page["sections"][0]["items"][0]["projects"] == "one and two"
    gh.run(gh.repo("open"), "CI", ago(-0.4))  # a public project costs nothing, so it proves nothing
    later(check, days=1)
    assert keys(check) == ["account|refused"]
    gh.run("me/one", "CI", ago(-1.4))
    later(check, days=1)
    assert keys(check) == []


def test_a_refusal_stays_a_problem_however_long_nothing_runs(tmp_path, gh):
    gh.run(gh.repo("one", private=True), "CI", ago(1), "failure", never_started="billing")
    check = daily(tmp_path, gh)
    check.run()
    later(check, days=30)
    assert keys(check) == ["account|refused"]
    check.watch("me/one", False, actor="owner")
    later(check, days=1)
    assert keys(check) == [] and check.db.closed_on(check.today().isoformat()) == [], "no private project is left, so there is nothing to refuse, and nothing was fixed"


def test_a_workflow_file_github_cannot_read_says_nothing_about_billing(tmp_path, gh):
    """It fails without a machine, so it doesn't prove that GitHub hands out machines again."""
    shop = gh.repo("shop", private=True)
    gh.run(shop, "CI", ago(9))
    gh.run(shop, "CI", ago(3), "failure", never_started="billing")
    gh.run(shop, "CI", ago(1), "startup_failure", no_jobs=True)
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["account|refused", "me/shop|build"]
    gh.run(shop, "CI", ago(-0.5))
    gh.run(shop, "CI", ago(-0.6), "startup_failure", no_jobs=True)
    later(check, days=1)
    assert keys(check) == ["me/shop|build"], "one run in between got a machine"


# ---- people who wait ---------------------------------------------------------- #

def test_somebody_waits_from_the_third_day_until_the_answer(tmp_path, gh):
    shop = gh.repo("shop", builds=False)
    thread = gh.thread(shop, 4, "ana", ago(2), kind="pull request", title="Add <b>colour</b>")
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == []
    later(check, days=1)
    page = View(check).day()
    item = page["sections"][0]["items"][0]
    assert page["headline"] == "1 new problem today" and item["title"] == "ana has waited 3 days for your reply"
    assert item["about"] == [{"number": 4, "title": "Add <b>colour</b>", "url": "https://github.com/x/y/issues/4", "by": "ana", "text": "Hello\nPlease look at this", "files": 2}]
    gh.say(thread, "me", ago(-1.2), "OWNER")
    later(check, days=1)
    assert keys(check) == [] and View(check).day()["sections"][0]["items"][0]["title"] == "ana got an answer"


def test_one_person_who_waits_on_several_things_is_one_problem(tmp_path, gh):
    shop = gh.repo("shop", builds=False)
    for number in (4, 5):
        gh.thread(shop, number, "ana", ago(10 - number))
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["me/shop|reply|ana"]
    assert View(check).day()["sections"][0]["items"][0]["facts"] == "On issue #4 and issue #5."


@pytest.mark.parametrize("how", [{"bot": True}, {"association": "MEMBER"}, {"association": "COLLABORATOR"}, {"draft": True, "kind": "pull request"}, {"closed": ago(1)}])
def test_nobody_waits_when_it_is_a_bot_a_colleague_a_draft_or_closed(tmp_path, gh, how):
    gh.thread(gh.repo("shop", builds=False), 4, "ana", ago(10), **how)
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == []


def test_a_word_from_a_stranger_is_not_an_answer(tmp_path, gh):
    thread = gh.thread(gh.repo("shop", builds=False), 4, "ana", ago(10))
    gh.say(thread, "bob", ago(9))
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["me/shop|reply|ana"]


def test_nobody_is_overlooked_behind_many_newer_questions(tmp_path, gh):
    shop = gh.repo("shop", builds=False)
    old = gh.thread(shop, 1, "ana", ago(40))
    for number in range(2, 130):
        gh.thread(shop, number, "me", ago(1), association="OWNER")
    check = daily(tmp_path, gh)
    check.run()
    assert keys(check) == ["me/shop|reply|ana"]
    gh.say(old, "me", ago(-0.2), "OWNER")
    later(check, days=1)
    assert keys(check) == [], "an answer on it is seen as well"


def test_an_answer_long_ago_in_a_long_conversation_still_counts(tmp_path, gh):
    thread = gh.thread(gh.repo("shop", builds=False), 1, "ana", ago(30))
    gh.say(thread, "me", ago(29), "OWNER")
    for number in range(150):
        gh.say(thread, "bob" if number else "ana", ago(20 - number / 10))
    check = daily(tmp_path, gh)
    check.run()
    part = check.db.open_now()["me/shop|reply|ana"]["facts"]["parts"][0]
    assert part["answered_before"] and part["since"] == ago(20), "since the first word after ours, not since the beginning"


# ---- what cannot be read changes nothing -------------------------------------- #

@pytest.mark.parametrize("code, says", [("signed_out", "gh auth login"), ("offline", "can't be reached"), ("missing", "isn't installed")])
def test_a_day_without_github_changes_nothing_and_says_why(tmp_path, gh, code, says):
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    before = check.db.open_now()
    gh.down = code
    later(check, days=1)
    page = View(check).day()
    assert check.db.open_now() == before and page["error"]["code"] == code and says in page["error"]["message"]
    assert page["checked_day"] == "2026-12-27" and "Checked today" not in page["summary"]


def test_one_project_that_does_not_answer_leaves_the_others_checked(tmp_path, gh):
    for name in ("one", "two"):
        gh.run(gh.repo(name), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    gh.unread.add("me/one")
    gh.run("me/two", "CI", ago(-0.5))
    later(check, days=1)
    assert keys(check) == ["me/one|build"]
    assert check.db.day("2026-12-28")["state"] == "done"


def test_a_project_github_does_not_know_stays_until_somebody_takes_it_off(tmp_path, gh):
    """It may be deleted. It may also be that the computer is signed in to GitHub as somebody else today."""
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    gh.repo("other")
    check = daily(tmp_path, gh)
    check.run()
    hidden = gh.repos.pop("me/shop")
    later(check, days=1)
    page = View(check).day()
    assert keys(check) == ["me/shop|build"] and len(check.db.projects(watched=True)) == 2
    assert View(check).project("me/shop")["state"]["title"] == "GitHub can’t find this project"
    gh.repos["me/shop"] = hidden
    gh.run("me/shop", "CI", ago(-1.5))
    later(check, days=1)
    assert keys(check) == [] and page["error"] is None


def test_a_question_that_was_deleted_does_not_take_its_project_along(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(5), "failure")
    gh.thread(shop, 4, "ana", ago(6))
    check = daily(tmp_path, gh)
    check.run()
    gh.repos[shop]["threads"].clear()
    later(check, days=1)
    assert keys(check) == ["me/shop|build"] and check.db.projects(watched=True)


def test_a_mistake_in_our_own_code_ends_the_day_as_failed_and_frees_the_check(tmp_path, gh, monkeypatch):
    gh.repo("shop")
    check = daily(tmp_path, gh)
    monkeypatch.setattr(check, "_look_back", lambda *_: 1 / 0)
    assert check.run()
    assert check.db.day("2026-12-27")["state"] == "failed"
    monkeypatch.undo()
    assert check.run() and check.db.day("2026-12-27")["state"] == "done"


def test_checking_again_on_the_first_day_forgets_nothing(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    gh.run(gh.repo("blog"), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    shop, blog = (check.db.open_now()[f"me/{name}|build"]["id"] for name in ("shop", "blog"))
    check.make_task(shop, actor="owner")
    check.aside(blog, "quiet", actor="owner")
    before, strip = check.db.open_now(), View(check).day()["strip"]
    for down in ("offline", None):
        gh.down = down
        later(check, minutes=10)
        page = View(check).day()
        assert page["looked"] and check.db.open_now() == before and [day["new"] for day in page["strip"]] == [day["new"] for day in strip]
        assert (page["error"] is None) == (down is None) and page["summary"].endswith("Checked today at 21:00." if down else "Checked today at 21:20.")


def test_one_slow_answer_does_not_cost_the_whole_day(tmp_path, gh, monkeypatch):
    for name in ("one", "two"):
        gh.run(gh.repo(name), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    gh.run("me/two", "CI", ago(-0.5))
    ask = gh._rest
    slow = {"me/one"}

    def answer(full, *rest):
        if full in slow:
            raise GitHubError("offline")
        return ask(full, *rest)

    monkeypatch.setattr(gh, "_rest", answer)
    later(check, days=1)
    page = View(check).day()
    assert check.db.day("2026-12-28")["state"] == "done" and keys(check) == ["me/one|build"] and page["counts"]["total"] == 2
    slow.add("me/two")
    later(check, days=1)
    assert check.db.day("2026-12-29")["error"]["code"] == "offline", "when nothing answers, the day was not checked"


def test_a_check_that_waits_long_keeps_its_place(tmp_path, gh, monkeypatch):
    """However long one answer takes. Otherwise another process would take it for dead and start a second one."""
    import threading

    from hermes_project_stewardship.daily import service

    gh.repo("shop")
    check = daily(tmp_path, gh)
    monkeypatch.setattr(service, "TICK_SECONDS", 0.01)
    renewed, enough, renew = [], threading.Event(), check.db.renew
    monkeypatch.setattr(check.db, "renew", lambda *words, **more: (renewed.append(1), len(renewed) > 5 and enough.set(), renew(*words, **more))[-1])
    projects = check.github.projects
    monkeypatch.setattr(check.github, "projects", lambda since: (enough.wait(10), projects(since))[1])
    assert check.run() and enough.is_set() and check.db.day("2026-12-27")["state"] == "done"


def test_a_check_that_lost_its_place_writes_nothing_more(tmp_path, gh, monkeypatch):
    """The computer slept, and another process of Hermes took over."""
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    gh.run("me/shop", "CI", ago(-0.5), "failure")
    check.store._clock.pass_time(days=1)
    flows = check.github.active_flows

    def sleep_and_lose(repo):
        check.store._clock.pass_time(hours=1)
        assert check.store.mutex_acquire("daily-check", "another process", ttl_seconds=300)
        return flows(repo)

    monkeypatch.setattr(check.github, "active_flows", sleep_and_lose)
    assert check.run()
    assert keys(check) == [] and check.db.day("2026-12-28")["state"] == "running", "the day belongs to the other one now"
    assert check.store.mutex_holder("daily-check") == "another process"


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("meanwhile", [lambda check: check.watch("me/one", False, actor="owner"), lambda check: check.change({"checks": {"builds": False}}, actor="owner"),
                                       lambda check: check.db.skip("me/one", "builds", True)])
def test_what_somebody_switches_off_while_it_is_checked_stays_off(tmp_path, gh, monkeypatch, meanwhile, first):
    for name in ("one", "two"):
        gh.run(gh.repo(name), "CI", ago(5))
    check = daily(tmp_path, gh)
    if not first:
        check.run()
    gh.run("me/one", "CI", ago(1), "failure")
    fix = check.github.fix
    monkeypatch.setattr(check.github, "fix", lambda *words: (meanwhile(check), fix(*words))[1])
    later(check, hours=1)
    assert keys(check) == [] and check.db.problems("1=1") == []


def test_only_one_check_runs_at_a_time(tmp_path, gh):
    gh.repo("shop")
    check = daily(tmp_path, gh)
    assert check.store.mutex_acquire("daily-check", "somebody else", ttl_seconds=300)
    assert check.run() is False and check.begin() is False
    check.store._clock.pass_time(minutes=6)  # it died: nobody renewed the lease
    assert check.run()


# ---- which projects ------------------------------------------------------------ #

def test_it_finds_own_projects_and_those_run_for_a_group(tmp_path, gh):
    gh.repo("shop")
    gh.repo("copy", fork=True)
    gh.repo("asleep", pushed=ago(80))
    gh.repo("shelved", archived=True)
    gh.repo("club/site", permission="ADMIN")
    gh.repo("strangers/tool", permission="READ")
    check = daily(tmp_path, gh)
    assert [row["repo"] for row in check.db.projects()] == ["club/site", "me/copy", "me/shop"]
    assert [row["repo"] for row in check.db.projects(watched=True)] == ["club/site", "me/shop"]


def test_a_new_project_joins_by_itself_and_an_unticked_one_stays_out(tmp_path, gh):
    gh.repo("shop")
    gh.repo("quiet")
    check = daily(tmp_path, gh, on=["me/shop"])
    check.run()
    gh.repo("fresh")
    gh.repo("new-copy", fork=True)
    later(check, days=1)
    assert [row["repo"] for row in check.db.projects(watched=True)] == ["me/fresh", "me/shop"]


def test_a_renamed_project_stays_one_project(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    before = check.db.open_now()["me/shop|build"]
    gh.repos["me/store"] = gh.repos.pop("me/shop")
    later(check, days=1)
    assert [row["repo"] for row in check.db.projects()] == ["me/store"] and keys(check) == ["me/store|build"]
    assert check.db.open_now()["me/store|build"]["id"] == before["id"] and check.db.open_now()["me/store|build"]["first_day"] == before["first_day"]


def test_a_new_project_with_the_old_name_of_a_renamed_one_is_its_own(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    gh.repos["me/store"] = gh.repos.pop("me/shop")
    gh.repo("shop", pushed=ago(-0.5))
    later(check, days=1)
    assert keys(check) == ["me/store|build"] and [row["repo"] for row in check.db.projects(watched=True)] == ["me/shop", "me/store"]


def test_a_project_deleted_and_made_again_starts_afresh(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    gh.repo("other")
    check = daily(tmp_path, gh)
    check.run()
    check.aside(the(check, "me/shop|build"), "never", actor="owner")
    del gh.repos["me/shop"]
    gh.run(gh.repo("shop"), "CI", ago(-0.5))
    later(check, days=1)
    page = View(check).project("me/shop")
    assert (page["builds"], page["off"], "1" in page["strip"]) == ("Its build passes", {}, False)
    assert keys(check) == [] and [row["repo"] for row in check.db.projects()] == ["me/other", "me/shop"]
    assert names(View(check).day("2026-12-27")) == {"Still open": ["shop#1"]}, "what was wrong then stays with the old one"


@pytest.mark.parametrize("moves", [{"alpha": "beta"}, {"alpha": "beta", "beta": "alpha"}, {"alpha": "beta", "beta": "gamma"}])
def test_names_can_change_hands(tmp_path, gh, moves):
    """Each project keeps what is known about it, whoever has its old name by now. One that is not in ``moves`` was deleted."""
    for name in ("alpha", "beta"):
        gh.run(gh.repo(name), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    check.db.skip("me/beta", "replies", True)
    before = {name: (the(check, f"me/{name}|build"), check.db.project(f"me/{name}")["skip"]) for name in ("alpha", "beta")}
    old = {name: gh.repos.pop(f"me/{name}") for name in before}
    gh.repos |= {f"me/{new}": old[name] for name, new in moves.items()}
    later(check, days=1)
    assert [row["repo"] for row in check.db.projects(watched=True)] == sorted(f"me/{new}" for new in moves.values())
    assert keys(check) == sorted(f"me/{new}|build" for new in moves.values())
    assert {name: (the(check, f"me/{new}|build"), check.db.project(f"me/{new}")["skip"]) for name, new in moves.items()} == {name: before[name] for name in moves}


def test_a_project_that_lost_its_name_is_watched_again_once_it_is_seen(tmp_path, gh):
    """GitHub lists only what somebody worked on lately, so its new name can come later than the project that took the old one."""
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    old = gh.repos.pop("me/shop")
    gh.run(gh.repo("shop", pushed=ago(-0.5)), "CI", ago(-0.5))
    later(check, days=1)
    assert keys(check) == [] and [row["repo"] for row in check.db.projects(watched=True)] == ["me/shop"]
    gh.repos["me/store"] = {**old, "pushed": ago(-1.5)}
    later(check, days=1)
    assert keys(check) == ["me/store|build"] and [row["repo"] for row in check.db.projects(watched=True)] == ["me/shop", "me/store"]


def test_a_new_name_does_not_turn_not_checked_into_fine(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(1), "failure", never_started="shortage")
    check = daily(tmp_path, gh)
    check.run()
    gh.repos["me/store"] = gh.repos.pop("me/shop")
    check.find_now()  # somebody opens the list of projects before the next check
    page = View(check).day()
    assert page["headline"] == "No problems found, but 1 project couldn’t be checked" and page["counts"]["fine"] == 0


def test_nobody_gets_a_new_name_while_a_check_reads_the_projects(tmp_path, gh, monkeypatch):
    """What it found would be saved for the project that has the old name by then."""
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    gh.run("me/shop", "CI", ago(-0.5), "failure")
    each = check._each

    def then_somebody_opens_the_list(*words):
        got = each(*words)
        gh.repos["me/store"] = gh.repos.pop("me/shop")
        gh.run(gh.repo("shop", pushed=ago(-0.9)), "CI", ago(-0.9))
        check.find_now()
        return got

    monkeypatch.setattr(check, "_each", then_somebody_opens_the_list)
    later(check, days=1)
    problem = the(check, "me/shop|build")
    assert keys(check) == ["me/shop|build"] and check.db.project("me/store") is None
    monkeypatch.undo()
    later(check, days=1)
    assert keys(check) == ["me/store|build"] and the(check, "me/store|build") == problem


def test_more_than_fifty_projects_are_all_found(tmp_path, gh):
    for number in range(120):
        gh.repo(f"p{number:03}", builds=False)
    assert len(daily(tmp_path, gh).db.projects()) == 120


# ---- putting aside and settings ------------------------------------------------ #

@pytest.fixture()
def broken(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    gh.thread("me/shop", 4, "ana", ago(6))
    check = daily(tmp_path, gh)
    check.run()
    return check


def the(check, key):
    return check.db.open_now()[key]["id"]


def test_aside_until_it_breaks_again(broken, gh):
    broken.aside(the(broken, "me/shop|build"), "quiet", actor="owner")
    later(broken, days=30)
    page = View(broken).day()
    assert names(page)["Put aside"] == ["shop"] and page["counts"]["open"] == 1
    gh.run("me/shop", "CI", ago(-30.5))
    later(broken, days=1)
    gh.run("me/shop", "CI", ago(-31.5), "failure")
    later(broken, days=1)
    assert names(View(broken).day())["New today"] == ["shop"]


@pytest.mark.parametrize("aside", [None, "quiet"])
def test_fixed_and_broken_again_on_one_day_is_one_problem_unless_it_was_put_aside(broken, gh, aside):
    """Putting it aside came with a promise: to speak up when it gets fixed and then breaks."""
    first = the(broken, "me/shop|build")
    if aside:
        broken.aside(first, aside, actor="owner")
    gh.run("me/shop", "CI", ago(-0.4))
    later(broken, hours=10)
    assert "me/shop|build" not in broken.db.open_now()
    gh.run("me/shop", "CI", ago(-0.45), "failure")
    later(broken, hours=1)
    assert (the(broken, "me/shop|build") != first) is bool(aside) is ("New today" in names(View(broken).day()))


def test_aside_for_a_week_comes_back_as_news(broken):
    broken.aside(the(broken, "me/shop|build"), "week", actor="owner")
    later(broken, days=6)
    assert "Put aside" in names(View(broken).day())
    later(broken, days=1)
    page = View(broken).day()
    assert names(page)["New today"] == ["shop"] and page["headline"] == "1 new problem today"


def test_never_stops_that_check_for_that_project_until_it_is_brought_back(broken, gh):
    build = the(broken, "me/shop|build")
    broken.aside(build, "never", actor="owner")
    gh.run("me/shop", "Other", ago(-0.5), "failure")
    later(broken, days=1)
    assert [part["workflow"] for part in broken.db.problem(build)["facts"]["parts"]] == ["CI"]
    broken.bring_back(build, actor="owner")
    later(broken, days=1)
    assert [part["workflow"] for part in broken.db.problem(build)["facts"]["parts"]] == ["CI", "Other"]


def test_no_more_replies_does_not_mean_that_everybody_got_an_answer(broken, gh):
    gh.thread("me/shop", 5, "bob", ago(6))
    later(broken, hours=1)
    ana = the(broken, "me/shop|reply|ana")
    broken.aside(ana, "never", actor="owner")
    later(broken, hours=1)
    assert keys(broken) == ["me/shop|build", "me/shop|reply|ana"] and broken.db.closed_on("2026-12-27") == []
    broken.bring_back(ana, actor="owner")
    later(broken, minutes=1)
    assert keys(broken) == ["me/shop|build", "me/shop|reply|ana", "me/shop|reply|bob"]


def test_a_week_instead_of_never_switches_the_check_on_again(broken, gh):
    build = the(broken, "me/shop|build")
    for how in ("never", "week"):
        broken.aside(build, how, actor="owner")
    assert View(broken).project("me/shop")["off"] == {}
    gh.run("me/shop", "CI", ago(-1))
    later(broken, days=2)
    assert keys(broken) == ["me/shop|reply|ana"], "somebody looks, so it can be fixed"


def test_the_account_problem_cannot_be_switched_off(tmp_path, gh):
    gh.run(gh.repo("shop", private=True), "CI", ago(1), "failure", never_started="billing")
    check = daily(tmp_path, gh)
    check.run()
    with pytest.raises(DailyCheckError):
        check.aside(the(check, "account|refused"), "never", actor="owner")


@pytest.mark.parametrize("patch, left", [({"checks": {"builds": False}}, ["me/shop|reply|ana"]), ({"checks": {"replies": False}}, ["me/shop|build"]),
                                         ({"wait_days": 10}, ["me/shop|build"]), ({"wait_days": 2}, ["me/shop|build", "me/shop|reply|ana"])])
def test_what_a_setting_makes_pointless_leaves_and_is_not_called_fixed(broken, patch, left):
    broken.change(patch, actor="owner")
    assert keys(broken) == left and broken.db.closed_on("2026-12-27") == []
    later(broken, hours=1)
    assert keys(broken) == left


@pytest.mark.parametrize("off, on", [({"checks": {"builds": False}}, {"checks": {"builds": True}}), ({"checks": {"replies": False}}, {"checks": {"replies": True}}), ({"wait_days": 10}, {"wait_days": 3}), (False, True)])
def test_switching_something_off_and_on_again_changes_nothing(broken, off, on):
    """A slip of the finger must not make the page say that everything is fine."""
    broken.aside(the(broken, "me/shop|build"), "quiet", actor="owner")
    before, page = broken.db.open_now(), View(broken).day()
    for how in (off, on):
        broken.watch("me/shop", how, actor="owner") if isinstance(how, bool) else broken.change(how, actor="owner")
        assert (broken.db.open_now() == before) is (how is on)
    assert View(broken).day() == page


def test_what_was_off_during_a_look_is_not_known_afterwards(broken, gh):
    def switch(on):
        broken.change({"checks": {"builds": on}}, actor="owner")
        return View(broken).project("me/shop")["builds"]

    assert switch(False) == "Not checked"
    later(broken, hours=1)
    assert switch(True) == "Not checked yet" and keys(broken) == ["me/shop|reply|ana"]
    gh.run("me/shop", "CI", ago(-0.1))
    later(broken, hours=5)
    assert (switch(False), switch(True)) == ("Not checked", "Its build passes") and keys(broken) == ["me/shop|reply|ana"], "what a look has overtaken stays away"


def test_a_setting_changed_while_a_look_is_saved_does_not_spoil_the_day(broken, monkeypatch):
    """Ana has waited long enough again by then, so the look finds her anew."""
    broken.change({"wait_days": 10}, actor="owner")
    cover = broken._cover
    monkeypatch.setattr(broken, "_cover", lambda *words: (broken.change({"time": "08:00"}, actor="owner"), cover(*words))[1])
    later(broken, days=5)
    assert broken.db.day("2027-01-01")["state"] == "done" and keys(broken) == ["me/shop|build", "me/shop|reply|ana"]


def test_one_check_off_and_on_again_for_one_project_changes_nothing(broken):
    before = broken.db.open_now()
    broken.switch("me/shop", "builds", False, actor="owner")
    assert keys(broken) == ["me/shop|reply|ana"]
    broken.switch("me/shop", "builds", True, actor="owner")
    assert broken.db.open_now() == before
    broken.aside(the(broken, "me/shop|build"), "never", actor="owner")
    broken.switch("me/shop", "builds", True, actor="owner")
    assert broken.db.open_now() == before, "and it is not put aside any more"


@pytest.mark.parametrize("patch", [{"time": "7:00"}, {"time": "24:00"}, {"time": 7}, {"wait_days": 0}, {"wait_days": True}, {"wait_days": 61}, {"on": "yes"}, {"checks": {"x": True}}, {"other": 1}])
def test_a_setting_that_makes_no_sense_is_refused(broken, patch):
    before = broken.settings()
    with pytest.raises(DailyCheckError):
        broken.change(patch, actor="owner")
    assert broken.settings() == before


def test_two_settings_changed_at_once_both_last(tmp_path, gh):
    import threading

    gh.repo("shop")
    check = daily(tmp_path, gh)
    ready = threading.Barrier(8)

    def change(number):
        ready.wait()
        check.change([{"checks": {"replies": False}}, {"checks": {"builds": False}}, {"wait_days": 9}, {"time": "06:30"}][number % 4], actor="owner")
        check.store.close_thread()

    everybody = [threading.Thread(target=change, args=(number,)) for number in range(8)]
    for one in everybody:
        one.start()
    for one in everybody:
        one.join()
    settings = check.settings()
    assert (settings["checks"]["replies"], settings["checks"]["builds"], settings["wait_days"], settings["time"], settings["on"]) == (False, False, 9, "06:30", True)


def test_a_project_that_is_no_longer_watched_takes_its_problems_along(broken):
    broken.watch("me/shop", False, actor="owner")
    assert keys(broken) == [] and broken.db.closed_on("2026-12-27") == []


def test_a_project_taken_off_and_put_back_keeps_its_problem(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    gh.run("me/shop", "CI", ago(-0.5), "failure")
    later(check, days=1)
    problem = the(check, "me/shop|build")
    check.aside(problem, "quiet", actor="owner")
    check.watch("me/shop", False, actor="owner")
    assert View(check).day()["strip"][-1]["new"] == 0, "it is not in the list, so it is not counted"
    check.watch("me/shop", True, actor="owner")
    later(check, minutes=5)
    assert check.db.open_now()["me/shop|build"]["aside"] == "quiet" and the(check, "me/shop|build") == problem and View(check).day()["strip"][-1]["new"] == 1


# ---- the first look back ------------------------------------------------------- #

def test_the_first_check_shows_what_it_would_have_said(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "CI", ago(100))
    gh.run(shop, "CI", ago(30.5), "failure")
    gh.run(shop, "CI", ago(20.5))
    old = gh.repo("old")
    gh.run(old, "CI", ago(80), "failure")
    check = daily(tmp_path, gh)
    check.run()
    page = View(check).day()
    assert len(page["strip"]) == 60 and page["strip"][-1]["name"] == "Today"
    assert [(row["day"], row["new"]) for row in page["strip"] if row["new"]] == [("2026-11-28", 1)], "what was wrong before those 60 days is old, not new"
    assert names(page) == {"Still open": ["old"]} and page["headline"] == "Nothing new today"
    then = View(check).day("2026-11-28")
    assert then["headline"] == "1 new problem on Saturday 28 November" and names(then) == {"New on 28 November": ["shop"], "Still open": ["old"]}
    assert names(View(check).day("2026-12-08"))["Fixed since yesterday"] == ["shop"]
    assert View(check).day(first=True)["headline"] == "1 problem in 2 projects"


def test_who_comes_for_a_problem_that_is_over_learns_what_became_of_it(tmp_path, gh):
    for name in ("shop", "blog", "site"):
        gh.run(gh.repo(name), "CI", ago(5), "failure")
    check = daily(tmp_path, gh)
    check.run()
    shop, blog, site = (check.db.open_now()[f"me/{name}|build"]["id"] for name in ("shop", "blog", "site"))
    gh.run("me/shop", "CI", ago(-0.5))
    later(check, days=1)
    check.watch("me/site", False, actor="owner")
    later(check, days=3)
    view = View(check)
    assert view.day(problem=blog)["asked"] is None, "it is in the list"
    over = view.day(problem=shop)["asked"]
    assert over["title"] == "“CI” passes again" and over["facts"].endswith("because the check passed. That was on 28 December.") and over["fixed"]
    assert view.day(problem=site)["asked"]["title"] == "This isn’t checked any more"
    assert view.day(problem=999)["asked"]["title"] == "This problem isn’t in the list any more"


def test_the_message_of_a_day_keeps_what_was_fixed_before_the_evening(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    gh.run("me/shop", "CI", ago(-0.5), "failure")
    later(check, days=1)
    gh.run("me/shop", "CI", ago(-1.05))
    later(check, hours=2)
    page = View(check).day("2026-12-28")
    assert names(page) == {"Fixed since yesterday": ["shop"]} and page["strip"][-1]["new"] == 1
    assert page["message"] == [{"project": "shop", "text": "The build “CI” fails. It stops at “Run tests”."}]
    gh.run("me/shop", "Docs", ago(-1.5), "failure")
    later(check, days=1)
    gh.run("me/shop", "Lint", ago(-2.5), "failure")
    later(check, days=1)
    assert [row["text"] for row in View(check).day("2026-12-29")["message"]] == ["The build “Docs” fails. It stops at “Run tests”."], "as it was then, not as it is now"


def test_an_earlier_day_shows_what_was_true_then(tmp_path, gh):
    shop = gh.repo("shop")
    gh.run(shop, "Old", ago(30.5), "failure")
    gh.run(shop, "Old", ago(10.5))
    gh.run(shop, "New", ago(20.5), "failure")
    check = daily(tmp_path, gh)
    check.run()

    def then(day):
        item, = View(check).day(day)["sections"][-1]["items"]
        return item["title"], item["since"]

    assert then("2026-12-01") == ("“Old” has never passed here", "since 27 Nov")
    assert then("2026-12-10") == ("2 of 2 builds fail", "since 27 Nov")
    assert then("2026-12-20") == ("“New” has never passed here", "since 7 Dec")
    gh.run(shop, "Third", ago(-0.5), "failure")
    later(check, days=1)
    assert then("2026-12-28")[0] == "2 of 3 builds fail" and then("2026-12-27")[0] == "“New” has never passed here"


def test_a_failed_first_check_starts_over(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(70), "failure")
    check = daily(tmp_path, gh)
    gh.down = "offline"
    check.run()
    assert View(check).day()["looked"] is False
    gh.down = None
    check.run()
    assert View(check).day()["looked"] and keys(check) == ["me/shop|build"]


def test_every_project_is_counted_once(tmp_path, gh):
    gh.run(gh.repo("a"), "CI", ago(5), "failure")
    gh.thread("me/a", 1, "ana", ago(9))
    gh.run(gh.repo("b"), "CI", ago(5), "failure", never_started="shortage")
    for name in ("c", "d"):
        gh.run(gh.repo(name), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    page = View(check).day()
    assert page["counts"] == {"total": 4, "news": 0, "older": 1, "unsure": 1, "aside": 0, "off": 0, "fine": 2, "open": 2}
    assert page["summary"] == "1 project still has an older problem, 1 couldn’t be checked and 2 are fine. Checked today at 21:00."


def test_what_was_not_checked_is_not_called_fine(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(1), "failure", never_started="shortage")
    check = daily(tmp_path, gh)
    check.run()
    for first in (True, False):
        assert View(check).day(first=first)["headline"] == "No problems found, but 1 project couldn’t be checked"
    gh.run("me/shop", "CI", ago(-0.5))
    later(check, days=1)
    page = View(check).day()
    assert page["headline"] == "Your project is fine" and page["summary"] == "Checked today at 21:00."


def test_what_is_new_on_the_list_is_not_called_fine(tmp_path, gh):
    for name in ("shop", "blog"):
        gh.run(gh.repo(name), "CI", ago(5))
    check = daily(tmp_path, gh, on=["me/shop"])
    check.run()
    assert View(check).day()["headline"] == "Your project is fine"
    check.watch("me/blog", True, actor="owner")
    page = View(check).day()
    assert page["headline"] == "No problems found, but 1 project couldn’t be checked" and page["counts"]["fine"] == 1
    assert page["sections"][0]["items"][0]["title"] == "Not checked yet" and View(check).project("me/blog")["builds"] == "Not checked yet"
    check.watch("me/blog", True, actor="owner")
    later(check, minutes=5)
    assert View(check).day()["headline"] == "All 2 projects are fine"


@pytest.mark.parametrize("where", ["Switched off in the settings.", "Switched off for this project."])
def test_what_is_off_is_not_called_fine(tmp_path, gh, where):
    for name in ("shop", "blog"):
        gh.run(gh.repo(name), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    everywhere = "settings" in where
    if everywhere:
        check.change({"checks": {"builds": False, "replies": False}}, actor="owner")
    else:
        for one in ("builds", "replies"):
            check.db.skip("me/shop", one, True)
    shop, page = View(check).project("me/shop"), View(check).day()
    assert (shop["builds"], shop["waiting"], shop["off"]) == ("Not checked", "Not checked", {"builds": where, "replies": where})
    assert page["headline"] == ("Nothing is checked" if everywhere else "No problems found")
    assert page["summary"].startswith("2 have no check switched on. " if everywhere else "1 has no check switched on and 1 is fine. ")
    for _ in range(2):
        later(check, days=1)
    assert View(check).day("2026-12-28")["counts"]["fine"] == (0 if everywhere else 1), "nor on an earlier day"


def test_what_is_switched_on_again_is_not_called_fine_before_somebody_looked(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.change({"checks": {"builds": False}}, actor="owner")
    check.run()
    check.change({"checks": {"builds": True}}, actor="owner")
    assert View(check).day()["headline"] == "No problems found, but 1 project couldn’t be checked"
    later(check, minutes=5)
    assert View(check).day()["headline"] == "Your project is fine"


def test_the_first_look_back_counts_only_what_it_can_know(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(80))
    for name in ("hidden", "busy"):
        gh.repo(name)
    for number in range(1010):  # GitHub gives the newest thousand, and that is as far back as it can look
        gh.run("me/busy", "CI", ago(3 + number / 10000))
    check = daily(tmp_path, gh)
    gh.unread.add("me/hidden")
    check.run()

    def fine(day):
        counts = View(check).day(day)["counts"]
        return counts["total"], counts["fine"]

    assert (fine("2026-12-20"), fine("2026-12-26"), fine(None)) == ((1, 1), (2, 2), (3, 2))


def test_the_first_look_back_calls_nothing_fine_that_was_switched_off(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.change({"checks": {"builds": False, "replies": False}}, actor="owner")
    check.run()
    assert View(check).day("2026-12-20")["counts"]["fine"] == 0


def test_a_build_that_failed_long_before_the_look_back_says_since_when(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(240))
    for day in range(230, 3, -1):
        gh.run("me/shop", "CI", ago(day), "failure")
    gh.run("me/shop", "CI", ago(0.2))
    check = daily(tmp_path, gh)
    check.run()
    then, = View(check).day("2026-12-20")["sections"][0]["items"]
    assert then["title"] == "“CI” has failed since 11 May" and then["facts"].endswith("It last passed on 1 May.")
    now, = View(check).day()["sections"][0]["items"]
    assert now["title"] == "“CI” passes again" and now["facts"].startswith("It took 230 days.")


def test_a_busy_build_keeps_its_early_failures_in_the_look_back(tmp_path, gh):
    shop = gh.repo("shop")
    for number in range(60):
        gh.run(shop, "CI", ago(70 - number / 2), "failure")
    for number in range(850):
        gh.run(shop, "CI", ago(20 - number / 100))
    check = daily(tmp_path, gh)
    check.run()
    assert names(View(check).day("2026-11-10")) == {"Still open": ["shop"]}


def test_a_day_nobody_looked_at_is_not_called_quiet(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    check.store._clock.pass_time(days=1)
    page = View(check).day()
    assert (page["headline"], page["summary"]) == ("Nothing new since the last check", "Last checked on 27 December at 21:00.")
    gh.down = "offline"
    check.run()
    gh.down = None
    later(check, days=1)
    page = View(check).day()
    assert View(check).day("2026-12-28")["headline"] == "Not checked on Monday 28 December" and page["headline"] == "Your project is fine"
    assert [(day["day"], day["looked"]) for day in page["strip"][-3:]] == [("2026-12-27", True), ("2026-12-28", False), ("2026-12-29", True)]


def test_what_was_put_aside_is_not_called_fine(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5), "failure")
    gh.run(gh.repo("blog"), "CI", ago(5))
    check = daily(tmp_path, gh)
    check.run()
    check.aside(the(check, "me/shop|build"), "week", actor="owner")
    page = View(check).day()
    assert (page["headline"], page["summary"]) == ("Nothing else is wrong", "1 has a problem you put aside and 1 is fine. Checked today at 21:00.")


def test_a_project_page_says_no_more_than_was_checked(tmp_path, gh):
    gh.run(gh.repo("shop"), "CI", ago(5))
    check = daily(tmp_path, gh)

    def state():
        return tuple(View(check).project("me/shop")["state"].values())

    assert state()[0] == "Not checked yet"
    check.run()
    assert state() == ("Nothing is wrong", "Checked today at 21:00.")
    check.store._clock.pass_time(days=1)
    assert state() == ("Nothing is wrong", "Last checked on 27 December at 21:00.")
    check.change({"checks": {"builds": False}}, actor="owner")
    assert state()[0] == "No problems found"
    check.change({"checks": {"replies": False}}, actor="owner")
    assert state() == ("Not checked", "Every check is switched off here.")
    check.watch("me/shop", False, actor="owner")
    assert state() == ("Not checked", "You took it off the list.")


# ---- when ---------------------------------------------------------------------- #

def test_it_is_due_once_a_day_after_its_time_and_again_after_a_failure(tmp_path, gh):
    gh.repo("shop")
    check = daily(tmp_path, gh)
    clock: Clock = check.store._clock
    assert due(check), "its time has passed today and nothing ran"
    check.run()
    assert not due(check)
    clock.pass_time(hours=9.5)  # 06:30 the next day
    assert not due(check)
    clock.pass_time(hours=1)
    assert due(check)
    gh.down = "offline"
    check.run()
    assert not due(check)
    clock.pass_time(minutes=31)
    assert due(check), "a day that could not be checked is tried again"
    gh.down = None
    check.run()
    assert not due(check)
    check.change({"on": False}, actor="owner")
    clock.pass_time(days=1)
    assert not due(check)


def test_a_check_made_by_hand_before_its_time_does_not_replace_the_daily_one(tmp_path, gh):
    gh.repo("shop")
    check = daily(tmp_path, gh)
    check.run()
    check.store._clock.pass_time(hours=9)  # 06:00 the next day
    check.run()
    assert not due(check)
    check.store._clock.pass_time(hours=2)
    assert due(check)


def test_the_time_follows_the_clock_on_the_wall(tmp_path, gh):
    from datetime import datetime, timezone

    gh.repo("shop")
    check = daily(tmp_path, gh, Clock(datetime(2026, 7, 1, 5, 59, tzinfo=timezone.utc)))
    assert not due(check)  # 06:59 in London in summer
    check.store._clock.pass_time(minutes=1)
    assert due(check)


def test_errors_of_github_name_nothing_private():
    assert "token" not in str(GitHubError("signed_out")).lower()
