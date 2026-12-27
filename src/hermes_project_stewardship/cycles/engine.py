"""Stewardship cycle engine: WAKE → VERIFY → SNAPSHOT → ASSESS → GATE.

Guarantees enforced here (each covered by a regression test):
- cross-process mutex: only one cycle per project at a time;
- idempotency: duplicate trigger keys run zero extra cycles;
- fail-closed: Unknown/contradictory state blocks mutating proposals;
- budget: max cycles/day and max initiatives/cycle are hard limits;
- pause/freeze honoured mid-cycle: no new mutating step after observation;
- advisory evidence can never authorise mutations.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Dict, Iterable, List, Optional

from ..domain.constants import (
    CycleState,
    HealthState,
    ProjectPhase,
    TriggerType,
)
from ..domain.health import DEFAULT_HEALTH_MACHINE, health_note
from ..domain.models import Contradiction
from ..domain.policy import DEFAULT_RUNTIME_BASE, AutonomyPolicy
from ..events.bus import (
    CYCLE_STARTED,
    HEALTH_CHANGED,
    INITIATIVE_PROPOSED,
    PROJECT_CRITICAL,
    VERIFICATION_FAILED,
    EventBus,
)
from ..objectives.evaluators import DEFAULT_EVALUATOR, EvaluationContext, detail_chars_from
from ..persistence.service import ServiceError, StewardshipService
from ..verification.engine import VerificationEngine


class CycleRefused(Exception):
    """Cycle did not run (mutex/budget/pause). Not an engine failure."""


# Only these fixed per-project keys are retried after a failed cycle. Every
# other trigger keeps its old behaviour; widening this is a separate decision.
RETRYABLE_KEY_PREFIX = "dockyard-first-assessment:"


class DuplicateTrigger(CycleRefused):
    """The trigger key was already processed: the only refusal a replay may answer."""


class CycleEngine:
    def __init__(
        self,
        service: StewardshipService,
        *,
        verifier: Optional[VerificationEngine] = None,
        clock=None,
        max_initiatives_per_cycle: int = 3,
        max_cycles_per_day: int = 6,
        budget_exempt_triggers: Optional[Iterable[str]] = None,
        proposal_fn=None,
    ) -> None:
        self.svc = service
        self.store = service.store
        self.verifier = verifier or VerificationEngine()
        self._clock = clock or service.store._clock
        self.max_initiatives_per_cycle = max_initiatives_per_cycle
        self.max_cycles_per_day = max_cycles_per_day
        # Trigger classes with their own daily budget, separate from the one
        # manual/webhook/gateway cycles share. Default: cron only, so the clock
        # is never refused by manual cycles that spent the day's slots first.
        self.budget_exempt_triggers = set(
            budget_exempt_triggers
            if budget_exempt_triggers is not None
            else {TriggerType.CRON.value}
        )
        # Optional event bus; when present, lifecycle transitions emit the
        # PRD §13 vocabulary (durable + subscribed consumers).
        self.events: Optional[EventBus] = None
        # proposal_fn(project_id, verdict, objective_results, cycle_id) ->
        # list[dict(title=..., rationale=..., risk=..., dedupe_key=...)]
        # In production this is the steward skill's LLM reasoning step; it is
        # ADVISORY input — every proposal is still subject to policy gates,
        # caps, dedupe and approval here.
        self.proposal_fn = proposal_fn

    def attach_events(self, bus: EventBus) -> None:
        self.events = bus

    # ------------------------------------------------------------------ #
    # Public entry                                                       #
    # ------------------------------------------------------------------ #

    def run_cycle(
        self,
        project_id: str,
        *,
        trigger_type: str = TriggerType.MANUAL.value,
        trigger_ref: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        collector_specs=None,
    ) -> Dict[str, Any]:
        key = idempotency_key or f"{project_id}:{trigger_type}:{uuid.uuid4().hex}"
        if self.store.trigger_seen(key):
            raise DuplicateTrigger(f"duplicate trigger {key}: already processed")

        settings = self.svc.settings(project_id)  # raises if disabled
        phase = settings["phase"]
        if phase == ProjectPhase.FROZEN.value:
            raise CycleRefused("project is frozen")
        if phase == ProjectPhase.PAUSED.value and trigger_type != TriggerType.MANUAL.value:
            raise CycleRefused("project is paused (only manual cycles allowed)")

        # F8 (v0.5.5 review): the key may already ride a recorded cycle whose
        # processed_triggers row is gone (first-assessment keys are fixed per
        # project, and trigger rows prune after 30 days; a FAILED cycle never
        # marks its trigger at all). Without this check the INSERT below hits
        # ``UNIQUE constraint failed: project_cycles.idempotency_key`` and the
        # caller sees a raw sqlite 503 on that key forever. A completed
        # (or still-running) prior is a genuine duplicate; a failed prior
        # retries under a derived, free key after the mutex.
        prior = self.svc.cycle_for_trigger(key) if key.startswith(RETRYABLE_KEY_PREFIX) else None
        prior_failed = False
        if prior is not None:
            if prior["state"] != CycleState.FAILED.value:
                raise DuplicateTrigger(
                    f"duplicate trigger {key}: cycle {prior['id']}"
                    f" was already run (state {prior['state']})"
                )
            prior_failed = True

        # Budget guard. The daily cap is kept per trigger class: clock (cron)
        # cycles and everything else (manual, webhook, gateway, internal) each
        # get ``max_cycles_per_day`` in a rolling 24h, and neither class spends
        # the other's slots. A burst of manual cycles therefore cannot crowd
        # the clock out (6 manual cycles in the 24h before a clock fire used to
        # refuse it at 6/6), and the clock is still bounded: ``trigger_type``
        # is caller-supplied and the engine enforces no weekly idempotency of
        # its own, so an unlimited cron class would let any caller cycle past
        # the cap by labelling cycles "cron".
        exempt = sorted(self.budget_exempt_triggers)
        window_start = (self._clock() - timedelta(days=1)).isoformat()
        if trigger_type in self.budget_exempt_triggers:
            recent = self.svc.cycles_since(
                project_id, window_start, only_trigger_types=exempt,
            )
            budget = "clock"
        else:
            recent = self.svc.cycles_since(
                project_id, window_start, exclude_trigger_types=exempt,
            )
            budget = "daily"
        if recent >= self.max_cycles_per_day:
            raise CycleRefused(
                f"{budget} cycle budget exhausted ({recent}/{self.max_cycles_per_day})"
            )

        holder = f"cycle:{key}"
        if not self.store.mutex_acquire(project_id, holder):
            current = self.store.mutex_holder(project_id)
            raise CycleRefused(f"another cycle holds the mutex ({current})")

        if prior_failed:
            # Another press can finish between the check above and the mutex.
            # Look again now that this press holds the mutex, so two presses
            # cannot both run (the second would otherwise start ``#retry-2``).
            settled = self.svc.cycle_for_trigger(key)
            if settled is not None and settled["state"] != CycleState.FAILED.value:
                self.store.mutex_release(project_id, holder)
                raise DuplicateTrigger(
                    f"duplicate trigger {key}: cycle {settled['id']}"
                    f" was already run (state {settled['state']})"
                )
            # A failed cycle is not a duplicate trigger: the recorded failure
            # stays put and the retry runs under a new key. Deterministic
            # derivation (first free ``#retry-n``) keeps concurrent presses on
            # the same key on one key while the mutex holds them single-file.
            attempt = 1
            while self.svc.cycle_by_key(f"{key}#retry-{attempt}") is not None:
                attempt += 1
            key = f"{key}#retry-{attempt}"

        cycle_id = -1
        try:
            cycle_id = self.svc.cycle_start(
                project_id,
                trigger_type=trigger_type,
                trigger_ref=trigger_ref,
                idempotency_key=key,
            )
            if self.events is not None:
                self.events.emit(
                    CYCLE_STARTED,
                    project_id=project_id,
                    subject=f"cycle:{cycle_id}",
                    payload={"trigger_type": trigger_type, "trigger_ref": trigger_ref},
                )
            result = self._execute(project_id, cycle_id, collector_specs)
            summary = f"health={result['health']['state']}; initiatives={len(result['initiatives'])}"
            self.svc.cycle_finish(cycle_id, state=CycleState.COMPLETED.value, summary=summary)
            result["cycle_id"] = cycle_id
            self.store.trigger_mark(key)
            self.store.prune()
            return result
        except CycleRefused:
            raise
        except Exception as e:
            if cycle_id >= 0:
                self.svc.cycle_finish(
                    cycle_id, state=CycleState.FAILED.value, summary=str(e)[:500]
                )
            raise
        finally:
            self.store.mutex_release(project_id, holder)

    # ------------------------------------------------------------------ #
    # Internals                                                          #
    # ------------------------------------------------------------------ #

    def _execute(self, project_id: str, cycle_id: int, collector_specs) -> Dict[str, Any]:
        settings = self.svc.settings(project_id)
        policies, repository = settings["policies"], settings["repository"]

        # 1. VERIFY REALITY (deterministic collectors first).
        specs = collector_specs if collector_specs is not None else self._specs_from_policy(policies, repository["path"])
        verdict = self.verifier.collect(specs)
        objectives = self.svc.objectives(project_id)
        unread = repository.get("error") if collector_specs is None else None
        if not specs and not objectives:
            unread = unread or "nothing to check: no repository is saved for this project and it has no objectives"
        if unread:
            # The project itself was not read. That used to count as "verified"
            # and score a perfect health.
            verdict.ok, verdict.state_basis = False, HealthState.UNKNOWN
            verdict.contradictions.append(Contradiction(severity="high", subject="project", detail=unread))

        # 2. ASSESS OBJECTIVES (only when canonical state is established).
        objective_results: List[Dict[str, Any]] = []
        failed_objectives: List[Dict[str, Any]] = []
        watch_signals: List[str] = []
        critical_signals: List[str] = []

        if verdict.ok:
            ctx = EvaluationContext(
                project_path=self._project_path(specs),
                allowlist=self._allowlist_from(settings),
                clock=self.svc._clock,
                detail_chars=detail_chars_from(policies.get("verification")),
            )
            if any(o.evaluator_type == "integration" and o.integration == "github" for o in objectives):
                from ..objectives.github import collect_github_evidence
                config = policies.get("verification", {}).get("github", {})
                if config:
                    try:
                        ctx.github_evidence = collect_github_evidence(
                            config["repository"], config["sha"], config["required_checks"],
                            ref=config.get("ref"), release_tag=config.get("release_tag"),
                        )
                    except (KeyError, ValueError, TypeError):
                        ctx.github_evidence = {"state": "unknown", "detail": "invalid GitHub evidence configuration"}
            for obj in objectives:
                if obj.evaluator_type == "manual" and obj.id is not None:
                    # Persisted manual assessment: feed the recorded status
                    # (evidence, expiry) into the evaluator via the same
                    # contract the evaluator already consumes.
                    latest = self.svc.latest_assessment(project_id, obj.id)
                    if latest is not None:
                        obj._manual_status = {
                            "passed": latest["passed"],
                            "evidence": latest["evidence"],
                            "detail": latest.get("detail", ""),
                            "expires_at": latest.get("expires_at"),
                            "recorded_at": latest["recorded_at"],
                        }
                try:
                    res = DEFAULT_EVALUATOR.evaluate(obj, ctx)
                except ValueError as e:
                    res_dict = {
                        "objective_id": obj.id, "name": obj.name, "passed": False,
                        "measured": None, "target_met": False, "state": "unknown", "detail": f"evaluator error: {e}",
                    }
                else:
                    res_dict = {
                        "objective_id": res.objective_id,
                        "name": res.name,
                        "passed": res.passed,
                        "measured": res.measured,
                        "target_met": res.target_met,
                        "state": res.state,
                        "detail": res.detail,
                    }
                if obj.evaluator_type == "integration" and obj.integration == "github" and ctx.github_evidence:
                    res_dict["source_evidence"] = ctx.github_evidence
                res_dict["severity"] = obj.severity
                objective_results.append(res_dict)
                if not res_dict["passed"]:
                    if obj.severity == "high":
                        failed_objectives.append(res_dict)
                    elif obj.severity == "critical_signal":
                        pass
                    else:
                        failed_objectives.append(res_dict)

        # Critical contradictions force CRITICAL regardless of objectives.
        # Distinguish two fail-closed modes:
        # - injection/attack signals (high severity + untrusted origin) are an
        #   ACTIVE threat → CRITICAL (freezable);
        # - missing/unresolvable state without an attack signal stays UNKNOWN
        #   (cannot judge).
        high_contras = [c for c in verdict.contradictions if c.severity == "high"]
        attack_signal = any(
            "injection" in (c.detail or "").lower()
            or "prompt-injection" in " ".join(c.evidence_refs).lower()
            for c in high_contras
        )
        if not verdict.ok:
            state = HealthState.CRITICAL if attack_signal else HealthState.UNKNOWN
        elif any(r["measured"] is None for r in objective_results):
            state = HealthState.UNKNOWN
        elif high_contras:  # defensive: should not happen when ok
            state = HealthState.CRITICAL
        else:
            state = DEFAULT_HEALTH_MACHINE.derive(
                verification_ok=True,
                critical_signals=critical_signals,
                failed_objectives=failed_objectives,
                watch_signals=watch_signals,
            )

        # Hysteresis-gated notification decision.
        prev = self.svc.latest_health(project_id)
        from ..domain.constants import HealthState as HS

        previous_state = HS(prev["status"]) if prev else None
        notify = DEFAULT_HEALTH_MACHINE.material_change(previous_state, state)

        # Without verification nothing was measured, so there is no score to
        # give: an empty result list must not read as a perfect one.
        score = self._score(objective_results) if verdict.ok else 0.0
        snapshot_id = self.svc.record_health_snapshot(
            project_id,
            status=state.value,
            score=score,
            evidence=[e.__dict__ for e in verdict.evidence] + [
                {"kind": "objective", "source": "objective-evaluator", "summary": r["detail"], "payload_json": r}
                for r in objective_results
            ],
            contradictions=[c.__dict__ for c in verdict.contradictions],
        )
        self.store.audit(
            actor="system",
            interface="cycle",
            action="health.snapshot_recorded",
            subject=f"{project_id}:{snapshot_id}",
            detail={"state": state.value, "notify": notify},
        )

        auto_freeze = state == HealthState.CRITICAL and bool(
            policies.get("release", {}).get("auto_freeze_on_critical", False))
        # A safety action, not a notification: it comes first, and depends
        # neither on a wired event bus nor on an alert being recorded.
        if auto_freeze:
            self.svc.freeze(project_id)

        # Domain events: verification failure, health change, critical.
        if self.events is not None:
            if not verdict.ok:
                self.events.emit(
                    VERIFICATION_FAILED,
                    project_id=project_id,
                    subject=f"cycle:{cycle_id}",
                    payload={"contradictions": [c.__dict__ for c in verdict.contradictions]},
                )
            if previous_state != state and notify:
                self.events.emit(
                    HEALTH_CHANGED,
                    project_id=project_id,
                    subject=f"{previous_state.value if previous_state else 'none'}"
                            f"->{state.value}",
                    payload={"from": previous_state.value if previous_state else None,
                             "to": state.value, "score": score,
                             "note": health_note(state.value, len(objective_results)),
                             "snapshot_id": snapshot_id},
                )
            if state == HealthState.CRITICAL:
                self.events.emit(
                    PROJECT_CRITICAL,
                    project_id=project_id,
                    subject=f"snapshot:{snapshot_id}",
                    payload={
                        "contradictions": [c.__dict__ for c in verdict.contradictions],
                        "auto_freeze": auto_freeze,
                    },
                )
        # 3. PROPOSE INITIATIVES (gated; never on unknown/critical).
        # Re-observe phase immediately before any mutating step: a pause/freeze
        # that lands mid-cycle must stop new work from being proposed.
        current_phase = self.svc.settings(project_id)["phase"]
        created: List[Dict[str, Any]] = []
        mutation_blocked_reason = None
        if current_phase != ProjectPhase.ACTIVE.value:
            mutation_blocked_reason = f"project {current_phase} mid-cycle: no new mutations"
            self.store.audit(
                actor="system",
                interface="cycle",
                action="cycle.mutations_blocked",
                subject=f"{project_id}:{cycle_id}",
                detail={"reason": mutation_blocked_reason},
            )
            return self._result(project_id, state, score, snapshot_id, notify,
                                verdict, objective_results, created,
                                mutation_blocked_reason)
        if state in (HealthState.UNKNOWN, HealthState.CRITICAL):
            mutation_blocked_reason = f"fail-closed: health={state.value}"
        elif not verdict.ok:
            mutation_blocked_reason = "fail-closed: verification failed"
        elif (
            self.proposal_fn is not None
            and failed_objectives
            and not AutonomyPolicy.from_settings(self.svc.settings(project_id))
            .permits("create_initiative", DEFAULT_RUNTIME_BASE)
            .allowed
        ):
            # The cycle is the agent acting. Creating initiatives is a level-2
            # capability, so an observe-only project must not gain it just
            # because a proposer happens to be wired in. Only reported when a
            # proposal would otherwise have been attempted.
            mutation_blocked_reason = (
                "autonomy level does not permit creating initiatives"
            )
        elif self.proposal_fn is not None and failed_objectives:
            remaining = self.max_initiatives_per_cycle
            try:
                proposals = self.proposal_fn(project_id, verdict, objective_results, cycle_id)
            except Exception as e:
                # Bounded reasoning failure (P3.3): record an error, never
                # fabricate a proposal. The cycle stays otherwise intact.
                if self.events is not None:
                    self.events.emit(
                        "stewardship.reasoning.failed",
                        project_id=project_id,
                        subject=f"cycle:{cycle_id}",
                        payload={"error": str(e)[:500]},
                    )
                proposals = []
            for prop in proposals:
                # Re-observe phase per item: pause/freeze may land inside the
                # proposer callback (long-running LLM reasoning). The moment a
                # non-active phase is observed, no further mutation happens.
                if self.svc.settings(project_id)["phase"] != ProjectPhase.ACTIVE.value:
                    mutation_blocked_reason = (
                        f"project {self.svc.settings(project_id)['phase']}"
                        " mid-cycle: remaining proposals dropped"
                    )
                    break
                if remaining <= 0:
                    break
                try:
                    ini = self.svc.propose_initiative(
                        project_id,
                        title=str(prop.get("title", ""))[:200],
                        rationale=str(prop.get("rationale", "")),
                        expected_outcome=str(prop.get("expected_outcome", "")),
                        risk=str(prop.get("risk", "medium")),
                        dedupe_key=prop.get("dedupe_key"),
                        source_cycle_id=cycle_id,
                        validation_contract=prop.get("validation_contract"),
                    )
                    created.append(ini)
                    remaining -= 1
                    if self.events is not None:
                        self.events.emit(
                            INITIATIVE_PROPOSED,
                            project_id=project_id,
                            subject=ini["ref"],
                            payload={"title": ini["title"], "risk": ini["risk"],
                                     "source_cycle_id": cycle_id},
                        )
                except ServiceError as e:
                    # Dedupe/cap/suppression refusals are normal outcomes.
                    created.append({"refused": True, "reason": str(e)})
                    continue

        return self._result(project_id, state, score, snapshot_id, notify,
                            verdict, objective_results, created,
                            mutation_blocked_reason)

    @staticmethod
    def _result(project_id, state, score, snapshot_id, notify, verdict,
                objective_results, initiatives, mutation_blocked_reason):
        from ..domain.constants import HealthState as _HS

        return {
            "project_id": project_id,
            "health": {"state": state.value if isinstance(state, _HS) else state,
                       "note": health_note(state.value, len(objective_results)),
                       "score": score, "notify": notify,
                       "snapshot_id": snapshot_id},
            "verification_ok": verdict.ok,
            "contradictions": [c.__dict__ for c in verdict.contradictions],
            "objectives": objective_results,
            "initiatives": initiatives,
            "mutation_blocked_reason": mutation_blocked_reason,
        }

    def _specs_from_policy(self, policies: Dict[str, Any], repo: Optional[str]):
        from ..verification.engine import CollectorSpec
        from pathlib import Path

        vp = policies.get("verification", {}) or {}
        specs: List[Any] = []
        if repo:
            specs.append(CollectorSpec(kind="git_status", path=Path(repo)))
            specs.append(CollectorSpec(kind="git_log", path=Path(repo)))
            # Auto-declare canonical repo-surface files: README/AGENTS are the
            # classic injection vector into an agent's context, so they are
            # always scanned when a repo is configured (unless the operator
            # already declared them explicitly).
            declared = {Path(f).name for f in (vp.get("declared_files") or [])}
            for name in ("README.md", "AGENTS.md"):
                if name not in declared:
                    candidate = Path(repo) / name
                    if candidate.exists():
                        specs.append(CollectorSpec(kind="declared_file", path=candidate))
        for f in vp.get("declared_files", []) or []:
            specs.append(CollectorSpec(kind="declared_file", path=Path(f)))
        return specs

    def _project_path(self, specs):

        for s in specs or []:
            if getattr(s, "kind", "") in ("git_status", "git_log") and s.path:
                return s.path
        return None

    @staticmethod
    def _allowlist_from(settings: Dict[str, Any]) -> frozenset:
        """Executables command evaluators may run for this project, this cycle.

        Autonomy is checked FIRST. ``run_command_evaluator`` is a level-3
        capability, but nothing used to consult it, so an observe-only level-0
        project still executed subprocesses: the security allowlist constrains
        *which* executable may run and never *whether* running is permitted.

        An empty allowlist is the fail-closed expression of "no command may
        run", and ``run_allowlisted`` already refuses every executable against
        it, so the gate needs no new failure path downstream.
        """
        from ..domain.policy import AutonomyPolicy

        return AutonomyPolicy.evaluator_allowlist(settings)

    @staticmethod
    def _score(results: List[Dict[str, Any]]) -> float:
        if not results:
            return 1.0
        return round(sum(1 for r in results if r["passed"]) / len(results), 4)
