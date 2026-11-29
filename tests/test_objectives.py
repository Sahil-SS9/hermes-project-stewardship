"""Objective evaluators: target grammar, allowlisted commands, manual."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from hermes_project_stewardship.domain.models import Objective
from hermes_project_stewardship.objectives.evaluators import (
    DEFAULT_EVALUATOR,
    EvaluationContext,
    parse_target,
)

PY = "python3" if sys.platform != "win32" else "python"


def obj(**kw) -> Objective:
    defaults = dict(
        id=1, project_id="p", name="t", description="", evaluator_type="command",
        target=">=1", severity="medium", command=[PY, "-c", "print(1)"],
    )
    defaults.update(kw)
    return Objective(**defaults)


def test_target_grammar():
    assert parse_target(">=0.99") == (">=", 0.99)
    assert parse_target("<=5") == ("<=", 5.0)
    with pytest.raises(ValueError):
        parse_target("about 5")


def test_command_pass_and_numeric_stdout(tmp_path: Path):
    ctx = EvaluationContext(project_path=tmp_path, allowlist={PY})
    r = DEFAULT_EVALUATOR.evaluate(obj(command=[PY, "-c", "print(0.997)"], target=">=0.99"), ctx)
    assert r.passed and r.measured == 0.997


def test_command_failure_without_a_measure_is_unknown(tmp_path: Path):
    """A command that refused or crashed (exit 2 and up) and printed nothing
    measured nothing, whatever the target. Reading it as 0.0 would fabricate a
    failure that reads like a real one: for a ">=0.95" coverage target a broken
    instrument would record 0.0 coverage instead of "cannot see".
    """
    ctx = EvaluationContext(project_path=tmp_path, allowlist={PY})
    for target in (">=1", ">=0.95", "<=0", "==1", "!=0"):
        r = DEFAULT_EVALUATOR.evaluate(
            obj(command=[PY, "-c", "raise SystemExit(2)"], target=target), ctx
        )
        assert not r.passed, target
        assert r.measured is None, target
        assert r.state == "unknown", target
        assert "no_measure" in r.detail and "exit=2" in r.detail, target


def test_non_allowlisted_objective_blocked_not_crashed(tmp_path: Path):
    ctx = EvaluationContext(project_path=tmp_path, allowlist={"git"})
    r = DEFAULT_EVALUATOR.evaluate(obj(), ctx)
    assert not r.passed and "blocked" in r.detail


def test_missing_project_path_fails_closed(tmp_path: Path):
    ctx = EvaluationContext(project_path=tmp_path / "ghost", allowlist={PY})
    r = DEFAULT_EVALUATOR.evaluate(obj(), ctx)
    assert not r.passed


def test_manual_without_status_is_unknown_fail():
    m = obj(evaluator_type="manual", command=None)
    r = DEFAULT_EVALUATOR.evaluate(m, EvaluationContext())
    assert not r.passed and "no manual status" in r.detail


def test_failed_count_without_a_measure_is_unknown_not_zero(tmp_path: Path):
    """A count objective whose command crashes before printing a number must
    not read as "0 found" and meet a "<=0" target."""
    ctx = EvaluationContext(project_path=tmp_path, allowlist={PY})
    r = DEFAULT_EVALUATOR.evaluate(
        obj(command=[PY, "-c", "raise SystemExit('source unreachable')"], target="<=0"), ctx
    )
    assert r.measured is None
    assert r.state == "unknown"
    assert not r.passed and not r.target_met
    assert "no_measure" in r.detail and "source unreachable" in r.detail


def test_failed_count_with_a_measure_keeps_it(tmp_path: Path):
    ctx = EvaluationContext(project_path=tmp_path, allowlist={PY})
    r = DEFAULT_EVALUATOR.evaluate(
        obj(command=[PY, "-c", "print(3); raise SystemExit(1)"], target="<=0"), ctx
    )
    assert r.measured == 3.0 and r.state == "failed" and "no_measure" not in r.detail


def test_exit_one_without_a_measure_is_a_failed_check(tmp_path: Path):
    """Exit 1 is "the check ran and failed": against an exit-code target it
    measures 0.0 and fails, as documented. Against a count target such as
    "<=0" a 0.0 would read as "nothing found", so it stays unknown."""
    ctx = EvaluationContext(project_path=tmp_path, allowlist={PY})
    r = DEFAULT_EVALUATOR.evaluate(
        obj(command=[PY, "-c", "raise SystemExit(1)"], target=">=1"), ctx
    )
    assert r.measured == 0.0 and r.state == "failed" and not r.passed
    assert "no_measure" not in r.detail
    r = DEFAULT_EVALUATOR.evaluate(
        obj(command=[PY, "-c", "raise SystemExit(1)"], target="<=0"), ctx
    )
    assert r.measured is None and r.state == "unknown"


def test_command_that_never_starts_is_unknown(tmp_path: Path):
    """No exit status at all (the binary is missing) measured nothing."""
    missing = str(tmp_path / "no-such-tool")
    ctx = EvaluationContext(project_path=tmp_path, allowlist={missing})
    r = DEFAULT_EVALUATOR.evaluate(obj(command=[missing], target=">=1"), ctx)
    assert r.measured is None and not r.passed


def test_failed_command_that_prints_zero_is_believed(tmp_path: Path):
    """The other direction: a command that reports 0.0 and then fails has
    measured 0.0 — a real zero is a measurement, not an unknown."""
    ctx = EvaluationContext(project_path=tmp_path, allowlist={PY})
    r = DEFAULT_EVALUATOR.evaluate(
        obj(command=[PY, "-c", "print(0.0); raise SystemExit(1)"], target=">=0.95"), ctx
    )
    assert r.measured == 0.0 and r.state == "failed"
    assert not r.passed and not r.target_met and "no_measure" not in r.detail


def test_stderr_detail_cap_defaults_to_200_and_is_configurable(tmp_path: Path):
    from hermes_project_stewardship.objectives.evaluators import detail_chars_from

    noisy = obj(command=[PY, "-c", "import sys; sys.stderr.write('x' * 5000); raise SystemExit(1)"])
    default = DEFAULT_EVALUATOR.evaluate(noisy, EvaluationContext(project_path=tmp_path, allowlist={PY}))
    assert default.detail.endswith("stderr_head=" + "x" * 200)
    wide = DEFAULT_EVALUATOR.evaluate(
        noisy, EvaluationContext(project_path=tmp_path, allowlist={PY}, detail_chars=1000)
    )
    assert wide.detail.endswith("stderr_head=" + "x" * 1000)

    assert detail_chars_from(None) == 200
    assert detail_chars_from({}) == 200
    assert detail_chars_from({"objective_detail_chars": 1000}) == 1000
    assert detail_chars_from({"objective_detail_chars": 10**6}) == 4000
    assert detail_chars_from({"objective_detail_chars": 0}) == 1
    assert detail_chars_from({"objective_detail_chars": "1000"}) == 200
    assert detail_chars_from({"objective_detail_chars": True}) == 200


@pytest.mark.parametrize("value", [0, 4001, 10**6, "1000", True, None])
def test_detail_cap_outside_1_to_4000_is_refused_when_saved(svc, enabled, value):
    from hermes_project_stewardship.persistence.service import ServiceError

    with pytest.raises(ServiceError, match="objective_detail_chars must be an integer from 1 to 4000"):
        svc.update_settings(enabled, verification_policy={"objective_detail_chars": value})
    with pytest.raises(ServiceError, match="objective_detail_chars"):
        svc.enable("other", verification_policy={"objective_detail_chars": value})
    svc.update_settings(enabled, verification_policy={"objective_detail_chars": 4000})
    assert svc.settings(enabled)["policies"]["verification"]["objective_detail_chars"] == 4000
