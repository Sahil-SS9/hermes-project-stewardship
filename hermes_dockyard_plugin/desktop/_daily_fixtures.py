"""Made-up GitHub projects for the Daily check's browser tests, on the same stand-ins the Python tests use."""
from datetime import datetime, timezone
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests import daily_fakes as fakes  # noqa: E402 (needs the repository on the path)


def stand_in(check, root):
    """Give ``check`` a GitHub and a board of its own; returns the made-up GitHub. Nothing is watched yet."""
    fakes.NOW = datetime.now(timezone.utc).replace(microsecond=0)
    gh, ago = fakes.FakeGitHub(), fakes.ago
    shop = gh.repo("shop")
    gh.run(shop, "Tests", ago(30))
    broken = [gh.run(shop, "Tests", ago(day), "failure") for day in (20, 11, 1.1)]
    gh.logs[broken[-1] * 10] = "2026-12-27T01:02:04.1Z FAILED tests/test_cart.py::test_total - assert 3 == 4\n2026-12-27T01:02:04.2Z ##[error]Process completed with exit code 1."
    gh.run(shop, "Tests", ago(6), branch="fix/total")
    gh.pull(shop, 7, "fix/total")
    gh.thread(shop, 12, "ana", ago(9), kind="pull request", title="Show prices <b>with</b> tax")
    gh.repo("blog")
    for flow in ("Pages", "Links", "Spelling"):
        gh.run("me/blog", flow, ago(40), "failure")
    gh.run("me/blog", "Lint", ago(3))
    gh.run(gh.repo("robot", private=True), "CI", ago(25))
    gh.run("me/robot", "CI", ago(2), "failure", never_started="shortage")
    gh.run(gh.repo("weather"), "CI", ago(50))
    gh.run("me/weather", "CI", ago(33), "failure")
    gh.run("me/weather", "CI", ago(28))
    for name in ("atlas", "notes", "garden", "maps", "recipes", "budget"):
        gh.run(gh.repo(name, pushed=ago(12)), "CI", ago(12))
    gh.repo("a-project-with-a-very-long-name-that-has-to-fit-somewhere", builds=False, pushed=ago(13))
    gh.repo("somebody-elses-tool", fork=True)
    check.github = fakes.GitHub(gh, lambda address: gh.logs.get(int(address.split("/")[-2]), ""))
    check.board = fakes.FakeBoard(type("Now", (), {"now": property(lambda _: datetime.now(timezone.utc))})())
    copy = root / "copies" / "shop"  # a copy of one project on this computer, with a test that fails until "ok" is there
    (copy / ".git").mkdir(parents=True)
    (copy / ".git" / "config").write_text('[remote "origin"]\n\turl = git@github.com:me/shop.git\n')
    (copy / "check.py").write_text('import pathlib, sys\nprint("2 of 3 tests passed")\nsys.exit(0 if pathlib.Path("ok").exists() else "FAILED test_total")\n')
    check.board.places = [copy]
    return gh
