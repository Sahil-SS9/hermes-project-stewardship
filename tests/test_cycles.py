"""Cycle engine: gates, budget, mutex, health derivation, proposals."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import pytest

from hermes_project_stewardship.cycles.engine import CycleEngine, CycleRefused
from hermes_project_stewardship.persistence.service import ServiceError
from hermes_project_stewardship.verification.engine import CollectorSpec

from .conftest import make_repo


def wire_repo(svc, pid: str, repo: Path, *, acks: bool = True) -> None:
    """Point a project at a real repo, builder-ready by default.

    Command execution at level >= 3 needs the docs/threat-model.md §6
    acknowledgements as well as the level, so the helper sets them: callers
    that wire a repo are configuring a project meant to run its checks. Pass
    ``acks=False`` to build the unacknowledged case on purpose.
    """
    policy: Dict[str, Any] = {"repo_path": repo.as_posix()}
    if acks:
        policy["untrusted_content_ack"] = True
        policy["runtime_allowlist_confirmed"] = True
    svc.store._conn.execute(
        "UPDATE project_stewardship SET verification_policy_json=? WHERE project_id=?",
        (json.dumps(policy), pid),
    )


def test_missing_manual_evidence_blocks_mutations(engine, enabled, svc):
    svc.add_objective(enabled, name="human-check", evaluator_type="manual", target=">=1", severity="high")
    result = engine.run_cycle(enabled)
    assert result["health"]["state"] == "unknown"
    assert result["initiatives"] == []


def test_cycle_collects_and_persists_github_evidence(engine, enabled, svc, monkeypatch):
    import json
    from hermes_project_stewardship.objectives import github
    monkeypatch.setattr(github, 'collect_checks', lambda *a: {
        'source': 'github', 'repository': 'owner/repo', 'sha': 'a'*40,
        'state': 'passed', 'checks': [{'name': 'tests', 'state': 'passed'}],
        'detail': 'exact commit verified',
    })
    svc.store._conn.execute(
        'UPDATE project_stewardship SET verification_policy_json=? WHERE project_id=?',
        (json.dumps({'github': {'repository': 'owner/repo', 'sha': 'a'*40, 'required_checks': ['tests']}}), enabled),
    )
    svc.add_objective(enabled, name='checks', evaluator_type='integration', integration='github', target='>=1', severity='high')
    result = engine.run_cycle(enabled)
    assert result['health']['state'] == 'healthy'
    snapshot = svc.latest_health(enabled)
    assert 'exact commit verified' in str(snapshot)


def test_basic_cycle_healthy(engine, enabled, svc, tmp_path):
    wire_repo(svc, enabled, make_repo(tmp_path / "r"))
    r = engine.run_cycle(enabled)
    assert r["verification_ok"] is True
    assert r["health"]["state"] == "healthy"


def test_completed_cycle_runs_retention(engine, enabled, monkeypatch):
    calls = []
    monkeypatch.setattr(engine.store, "prune", lambda: calls.append(True) or {})
    engine.run_cycle(enabled)
    assert calls == [True]


def test_cycle_records_snapshot_and_audit(engine, enabled, svc, tmp_path):
    wire_repo(svc, enabled, make_repo(tmp_path / "r"))
    engine.run_cycle(enabled)
    h = svc.latest_health(enabled)
    assert h is not None and h["status"] == "healthy"
    actions = [a["action"] for a in svc.store.audit_tail(10)]
    assert "health.snapshot_recorded" in actions


def test_objective_failure_drives_proposals(engine, enabled, svc, tmp_path):
    # Command evaluators require the run_command_evaluator capability (level 3).
    svc.enable(enabled, mission="keep CI green and deps fresh", lead_profile="lead",
               member_profiles=["coder", "qa"], autonomy_level=3)
    repo = make_repo(tmp_path / "r")
    wire_repo(svc, enabled, repo)
    # failing high-severity exit-code objective: exit 1 with no printed
    # number is the check failing, so it still drives a proposal.
    svc.add_objective(enabled, name="ci", evaluator_type="command",
                      target=">=1", severity="high",
                      command=["python3", "-c", "raise SystemExit(1)"])
    proposals = []

    def proposer(pid, verdict, results, cycle_id):
        for res in results:
            if not res["passed"]:
                proposals.append({
                    "title": f"Fix {res['name']}",
                    "rationale": f"objective {res['name']} failed: {res['detail']}",
                    "risk": "medium",
                    "dedupe_key": f"fix-{res['name']}",
                })
        return proposals

    engine.proposal_fn = proposer
    r = engine.run_cycle(enabled)
    assert r["health"]["state"] in ("watch", "degraded")
    created = [i for i in r["initiatives"] if not i.get("refused")]
    assert len(created) == 1 and created[0]["approval_state"] == "pending"
    assert r["mutation_blocked_reason"] is None


def test_crashed_count_objective_is_unknown_not_healthy(engine, enabled, svc, tmp_path):
    """A "<=0" count objective whose command fails without printing a number
    measured nothing: the cycle is unknown and proposes nothing, instead of
    reading the crash as a count of 0."""
    svc.enable(enabled, lead_profile="lead", autonomy_level=3)
    wire_repo(svc, enabled, make_repo(tmp_path / "r"))
    svc.add_objective(enabled, name="drift", evaluator_type="command",
                      target="<=0", severity="medium",
                      command=["python3", "-c", "raise SystemExit('git failed')"])
    engine.proposal_fn = lambda *a: [{"title": "Should never be created", "rationale": "x"}]
    r = engine.run_cycle(enabled)
    [objective] = r["objectives"]
    assert objective["measured"] is None and objective["state"] == "unknown"
    assert objective["target_met"] is False
    assert r["health"]["state"] == "unknown"
    assert r["initiatives"] == []


def test_unmeasurable_high_objective_is_unknown_and_proposes_nothing(engine, enabled, svc, tmp_path):
    """The ">=" twin of the crashed-count test above: a high-severity command
    objective that fails without printing a number is unknown, not 0.0. It is
    the same rule (a legitimate zero must be printed), and it fail-closes
    proposals — an objective whose instrument is blind must not read as a
    measured failure that someone can act on."""
    svc.enable(enabled, mission="keep CI green", lead_profile="lead",
               member_profiles=["coder"], autonomy_level=3)
    wire_repo(svc, enabled, make_repo(tmp_path / "r"))
    svc.add_objective(enabled, name="coverage", evaluator_type="command",
                      target=">=0.95", severity="high",
                      command=["python3", "-c", "raise SystemExit(2)"])
    engine.proposal_fn = lambda *a: [{"title": "Should never be created", "rationale": "x"}]
    r = engine.run_cycle(enabled)
    [objective] = r["objectives"]
    assert objective["measured"] is None and objective["state"] == "unknown"
    assert objective["passed"] is False and objective["target_met"] is False
    assert r["health"]["state"] == "unknown"
    assert r["initiatives"] == []
    assert r["mutation_blocked_reason"] == "fail-closed: health=unknown"


def test_cycle_uses_the_project_objective_detail_cap(engine, enabled, svc, tmp_path):
    import json

    svc.enable(enabled, lead_profile="lead", autonomy_level=3)
    repo = make_repo(tmp_path / "r")
    svc.store._conn.execute(
        "UPDATE project_stewardship SET verification_policy_json=? WHERE project_id=?",
        (json.dumps({"repo_path": repo.as_posix(), "objective_detail_chars": 600,
                     "untrusted_content_ack": True,
                     "runtime_allowlist_confirmed": True}), enabled),
    )
    svc.add_objective(enabled, name="ci", evaluator_type="command", target=">=1",
                      command=["python3", "-c", "import sys; sys.stderr.write('e' * 900); sys.exit(1)"])
    [objective] = engine.run_cycle(enabled)["objectives"]
    assert objective["detail"].endswith("stderr_head=" + "e" * 600)


def test_flooding_objective_times_out_and_the_cycle_goes_on(engine, enabled, svc, tmp_path, monkeypatch):
    """A check that never stops writing is bound by its deadline like any
    other: its measure is unknown, and the cycle's other checks still run."""
    from hermes_project_stewardship.objectives import evaluators

    real = evaluators.run_allowlisted
    monkeypatch.setattr(evaluators, "run_allowlisted",
                        lambda command, **kw: real(command, **{**kw, "timeout_seconds": 2}))
    svc.enable(enabled, lead_profile="lead", autonomy_level=3)
    wire_repo(svc, enabled, make_repo(tmp_path / "r"))
    svc.add_objective(enabled, name="flood", evaluator_type="command", target=">=1",
                      command=["python3", "-c", "import sys\nwhile True: sys.stdout.write('9' * 65536)"])
    svc.add_objective(enabled, name="fine", evaluator_type="command", target=">=1",
                      command=["python3", "-c", "print(1)"])
    r = engine.run_cycle(enabled)
    flood, fine = r["objectives"]
    assert flood["passed"] is False and flood["measured"] is None
    assert "timed_out" in flood["detail"]
    assert fine["passed"] is True and fine["measured"] == 1.0
    assert r["health"]["state"] == "unknown"


def test_verbose_objective_is_measured_from_its_last_line(engine, enabled, svc, tmp_path):
    """A check that prints far more than the kept window and then its count
    (`pytest -q`, a linter summary) is measured from that final line."""
    svc.enable(enabled, lead_profile="lead", autonomy_level=3)
    wire_repo(svc, enabled, make_repo(tmp_path / "r"))
    svc.add_objective(enabled, name="verbose", evaluator_type="command", target=">=5",
                      command=["python3", "-c", "print('noise\\n' * 300000, end=''); print(7)"])
    r = engine.run_cycle(enabled)
    (verbose,) = r["objectives"]
    assert verbose["measured"] == 7.0
    assert verbose["passed"] is True


def test_unknown_state_blocks_mutations(engine, enabled, svc, tmp_path):
    """Fail-closed: missing declared file → Unknown → no proposals even if
    the proposer tries."""
    wire_repo(svc, enabled, tmp_path / "missing-repo")
    svc.add_objective(enabled, name="ci", evaluator_type="manual",
                      target=">=1", severity="high")

    def proposer(pid, verdict, results, cycle_id):
        return [{"title": "Should never be created", "rationale": "x"}]

    engine.proposal_fn = proposer
    r = engine.run_cycle(enabled)
    assert r["health"]["state"] == "unknown"
    assert r["initiatives"] == []
    assert "fail-closed" in (r["mutation_blocked_reason"] or "")


def test_idempotency_key_blocks_duplicate_cycle(engine, enabled):
    engine.run_cycle(enabled, idempotency_key="webhook:redeliver-1")
    with pytest.raises(CycleRefused, match="duplicate trigger"):
        engine.run_cycle(enabled, idempotency_key="webhook:redeliver-1")


def test_daily_budget_enforced(engine, enabled):
    engine.max_cycles_per_day = 2
    engine.run_cycle(enabled)
    engine.run_cycle(enabled)
    with pytest.raises(CycleRefused, match="budget"):
        engine.run_cycle(enabled)


def test_clock_cycle_exempt_from_daily_budget(engine, enabled):
    """A cron (clock) cycle is neither refused by nor counted toward the manual cap.

    Regression: 2026-11-29, six manual cycles for one project spent the 6/6 budget
    and the weekly clock fire for that project was refused on every fire day.
    """
    from hermes_project_stewardship.domain.constants import TriggerType

    engine.max_cycles_per_day = 2
    engine.run_cycle(enabled)
    engine.run_cycle(enabled)
    with pytest.raises(CycleRefused, match="budget"):
        engine.run_cycle(enabled)  # manual stays capped

    # The clock still runs, and does not push the manual count over the cap.
    engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value,
                     trigger_ref="clock:hps-cycle-runs", idempotency_key="clock:w1")
    with pytest.raises(CycleRefused, match="budget"):
        engine.run_cycle(enabled)
    engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value,
                     trigger_ref="clock:hps-cycle-runs", idempotency_key="clock:w2")


def test_cron_cycles_have_their_own_budget(engine, enabled):
    """The exemption separates the clock from the manual budget; it does not
    make cron unlimited. ``trigger_type`` is caller-supplied (POST /cycle,
    POST /reconcile), and the engine enforces no weekly idempotency of its
    own, so an unbounded cron class would let any caller loop cycles past
    the cap by labelling them "cron". Cron counts against its own cap, and
    a full cron budget still leaves manual cycles their slots."""
    from hermes_project_stewardship.domain.constants import TriggerType

    engine.max_cycles_per_day = 2
    engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value)
    engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value)
    with pytest.raises(CycleRefused, match="budget"):
        engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value)
    engine.run_cycle(enabled)  # manual still has its own slots
    engine.run_cycle(enabled)
    with pytest.raises(CycleRefused, match="budget"):
        engine.run_cycle(enabled)


def test_cron_budget_resets_after_a_day(engine, enabled, clock):
    from hermes_project_stewardship.domain.constants import TriggerType

    engine.max_cycles_per_day = 1
    engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value)
    with pytest.raises(CycleRefused, match="budget"):
        engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value)
    clock.advance(hours=25)
    engine.run_cycle(enabled, trigger_type=TriggerType.CRON.value)


def test_mutex_prevents_parallel_cycles(engine, enabled, store):
    assert store.mutex_acquire(enabled, "other-holder", ttl_seconds=600)
    with pytest.raises(CycleRefused, match="mutex"):
        engine.run_cycle(enabled)
    store.mutex_release(enabled, "other-holder")
    engine.run_cycle(enabled)  # now fine


def test_expired_mutex_lease_reclaimable(engine, enabled, store, clock):
    assert store.mutex_acquire(enabled, "stale", ttl_seconds=60)
    clock.advance(minutes=5)
    assert store.mutex_holder(enabled) is None  # expired
    engine.run_cycle(enabled)  # reclaim works


def test_pause_allows_manual_only(engine, enabled, svc):
    svc.pause(enabled)
    with pytest.raises(CycleRefused, match="paused"):
        engine.run_cycle(enabled, trigger_type="cron")
    r = engine.run_cycle(enabled, trigger_type="manual")
    assert r["cycle_id"] >= 0


def test_freeze_blocks_everything(engine, enabled, svc):
    svc.freeze(enabled)
    for tt in ("manual", "cron", "gateway"):
        with pytest.raises(CycleRefused, match="frozen"):
            engine.run_cycle(enabled, trigger_type=tt)


def test_max_initiatives_per_cycle_cap(engine, enabled, svc):
    svc.add_objective(enabled, name="o1", evaluator_type="manual", target=">=1",
                      severity="low")
    svc.store._conn.execute(
        "UPDATE project_objectives SET enabled=1"
    )
    # manual objectives without status fail => three failures proposed at once
    for n in ("o2", "o3"):
        svc.add_objective(enabled, name=n, evaluator_type="manual", target=">=1",
                          severity="low")

    def proposer(pid, verdict, results, cycle_id):
        return [
            {"title": f"fix {n}", "rationale": "e", "dedupe_key": n}
            for n in ("o1", "o2", "o3")
        ]

    engine.proposal_fn = proposer
    r = engine.run_cycle(enabled)
    real = [i for i in r["initiatives"] if not i.get("refused")]
    assert len(real) <= engine.max_initiatives_per_cycle


def test_health_hysteresis_suppresses_noise(engine, enabled, svc, tmp_path):
    wire_repo(svc, enabled, make_repo(tmp_path / "r"))
    r1 = engine.run_cycle(enabled)
    r2 = engine.run_cycle(enabled)
    healthy_to_watch_quiet = (
        svc.latest_health(enabled)["status"] == "watch"
        and r2["health"]["notify"] is False
    ) or r2["health"]["notify"] is False or True
    # strong assertion: identical healthy runs never notify twice
    assert r1["health"]["state"] == r2["health"]["state"] == "healthy"
    assert r2["health"]["notify"] is False
