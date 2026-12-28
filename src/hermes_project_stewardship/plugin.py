"""Vanilla Hermes plugin registration for Project Stewardship."""
from __future__ import annotations

import argparse
import json
import shlex
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from .bot_context import project_memory_hook
from .cycles.engine import CycleEngine, CycleRefused
from .daily.timer import start_with_host
from .domain.health import health_words
from .persistence.service import ServiceError, StewardshipService
from .persistence.store import Store
from .runtime import bot_db_path, mark_hermes_host, open_store
from .security.untrusted import UNTRUSTED_NOTE, frame_untrusted


class PluginState:
    """Process-wide service wiring owned by the plugin lifecycle."""

    _store: Optional[Store] = None
    _engine: Optional[CycleEngine] = None
    db_path: Optional[Path] = None

    @classmethod
    def services(cls) -> StewardshipService:
        return cls.engine().svc

    @classmethod
    def engine(cls) -> CycleEngine:
        """The one cycle engine of this process, wired like the API's and the
        terminal's: a cycle a bot starts raises the same alerts."""
        if cls._engine is None:
            # A bot in another profile reads Project Stewardship where it runs (normally the
            # root profile) instead of opening an empty copy in its own profile
            # (checks round 1). Otherwise the usual resolution and its checks.
            cls._store = open_store(cls.db_path if cls.db_path is not None else bot_db_path())
            svc = StewardshipService(cls._store)
            # Review bug 2: the plugin tool path proposes initiatives, so it
            # must raise approval notifications like every other interface.
            from .events.notifications import wire_notification_stack

            bus, _ = wire_notification_stack(cls._store, svc)
            cls._engine = CycleEngine(svc)
            cls._engine.attach_events(bus)
        return cls._engine

    @classmethod
    def reset(cls) -> None:
        if cls._store is not None:
            cls._store.close()
        cls._store = None
        cls._engine = None


def tool_steward_status(project_id: str) -> dict:
    """Settings, health and the delivery-ladder summary for one project.

    The ladder block reports derived states only (computed at read time from
    stored links, task statuses and check results). No percentages, no blended
    scores, no forecasts: unknown is reported as unknown.
    """
    svc = PluginState.services()
    out = {"settings": svc.settings(project_id), "health": svc.latest_health(project_id)}
    try:
        from .kanban import open_project_board
        from .persistence.canonical_work_service import CanonicalWorkService
        from .persistence.roadmap_service import RoadmapService

        store = PluginState._store
        if store is None:
            out["ladder"] = {"state": "unavailable"}
            return out
        work = CanonicalWorkService(store, open_project_board(store))
        roadmap = RoadmapService(store, svc, work)
        project = roadmap.roadmap(project_id)["projects"][0]
        out["ladder"] = {
            "work_host": project["work_host"],
            "goals": {s: sum(1 for g in project["goals"] if g["state"] == s)
                      for s in ("not_started", "in_progress", "met", "at_risk", "unknown")},
            "objectives": {s: sum(1 for o in project["objectives"] if o["state"] == s)
                           for s in ("not_started", "in_progress", "met", "at_risk", "unknown")},
            "milestones": {
                "reached": sum(1 for m in project["milestones"] if m["state"] == "reached"),
                "not_reached": sum(1 for m in project["milestones"]
                                   if m["state"] == "not_reached"),
                "overdue": sum(1 for m in project["milestones"] if m["overdue"]),
            },
            "ready_to_confirm": [i["ref"] for i in project["initiatives"]
                                 if i["ready_to_confirm"]],
            "not_placed": {kind: len(rows)
                           for kind, rows in project["not_placed"].items()},
            "needs_placing": len(project["needs_placing"]),
        }
    except Exception:  # noqa: BLE001 - status must never fail on an optional block
        out["ladder"] = {"state": "unavailable"}
    return out


def tool_steward_run_cycle(project_id: str, idempotency_key: Optional[str] = None) -> dict:
    return PluginState.engine().run_cycle(project_id, idempotency_key=idempotency_key)


# How long an assessment is good enough to base a proposal on.
_HEALTH_COUNTS_FOR = timedelta(hours=48)


def tool_steward_propose_initiative(
    project_id: str,
    title: str,
    rationale: str,
    expected_outcome: str = "",
    risk: str = "medium",
    dedupe_key: Optional[str] = None,
) -> dict:
    """Propose an initiative under the same gates the cycle obeys.

    This is an agent entry point into the same table the cycle writes, so it
    answers to the same contract: the project's autonomy level must grant
    ``create_initiative``, and the project must have a measured health
    snapshot that is neither UNKNOWN nor CRITICAL, and not older than 48 hours:
    what was true of a project weeks ago is no ground for work today. Phase is
    enforced in the service for every caller. Without these checks a model
    could propose work on a project whose health was never measured, or on one
    deliberately held at observe-only autonomy.
    """
    from .domain.constants import HealthState
    from .domain.policy import DEFAULT_RUNTIME_BASE, AutonomyPolicy

    svc = PluginState.services()
    settings = svc.settings(project_id)
    decision = AutonomyPolicy.from_settings(settings).permits(
        "create_initiative", DEFAULT_RUNTIME_BASE
    )
    if not decision.allowed:
        raise ServiceError(f"cannot create initiatives: {decision.reason}")
    health = svc.latest_health(project_id)
    if not health:
        raise ServiceError(
            "no health snapshot for this project: run a cycle so the proposal "
            "rests on measured evidence"
        )
    if health.get("status") in (HealthState.UNKNOWN.value, HealthState.CRITICAL.value):
        raise ServiceError(
            f"fail-closed: health={health.get('status')}: "
            "cannot propose work on unverified or critical state"
        )
    age = svc._clock() - datetime.fromisoformat(health["created_at"])
    if age > _HEALTH_COUNTS_FOR:
        raise ServiceError(
            f"the last assessment of this project is {age.days} days old, and a proposal needs one"
            " from the last 48 hours: run an assessment (steward_run_cycle), then propose again"
        )
    return svc.propose_initiative(
        project_id,
        title=title,
        rationale=rationale,
        expected_outcome=expected_outcome,
        risk=risk,
        dedupe_key=dedupe_key,
    )


# Approval/rejection are intentionally not model tools. They remain on authenticated
# RPC/dashboard and permission-bound gateway surfaces.
TOOLS = {
    "steward_status": tool_steward_status,
    "steward_run_cycle": tool_steward_run_cycle,
    "steward_propose_initiative": tool_steward_propose_initiative,
}

_TOOL_PROPERTIES = {
    "steward_status": {
        "project_id": {"type": "string", "description": "Stewardship project id"},
    },
    "steward_run_cycle": {
        "project_id": {"type": "string", "description": "Stewardship project id"},
        "idempotency_key": {"type": "string"},
    },
    "steward_propose_initiative": {
        "project_id": {"type": "string"},
        "title": {"type": "string"},
        "rationale": {"type": "string"},
        "expected_outcome": {"type": "string"},
        "risk": {"type": "string", "enum": ["low", "medium", "high"]},
        "dedupe_key": {"type": "string"},
    },
}
_TOOL_REQUIRED = {
    "steward_status": ["project_id"],
    "steward_run_cycle": ["project_id"],
    "steward_propose_initiative": ["project_id", "title", "rationale"],
}


def _tool_handler(fn):
    def handle(args=None, **_kwargs):
        # A refusal (paused, frozen, budget, duplicate, unknown project) is an
        # answer the agent must read, not a tool crash. Answers and refusals
        # alike carry text the code did not write, so both are framed as data.
        try:
            result = fn(**dict(args or {}))
        except (CycleRefused, ServiceError) as refusal:
            result = {"refused": str(refusal)}
        return json.dumps(frame_untrusted(result), sort_keys=True, default=str)

    return handle


def _schema(name: str) -> dict:
    return {
        "name": name,
        "description": f"{name.replace('_', ' ')}. {UNTRUSTED_NOTE}",
        "parameters": {
            "type": "object",
            "properties": _TOOL_PROPERTIES[name],
            "required": _TOOL_REQUIRED[name],
            "additionalProperties": False,
        },
    }


def _slash_routes() -> dict[str, Any]:
    svc = PluginState.services

    def _observation_host():
        """Resolve the observation read surface from the native host.

        Uses the same factory as the API/bridge; when the host is
        unavailable the slash command reports the honest refusal (recovery
        without a host cannot verify anything).
        """
        from .kanban.host_adapter import create_project_kanban_adapter

        try:
            return create_project_kanban_adapter().host
        except Exception:
            return None

    def status(raw_args: str):
        project_id = raw_args.strip()
        if not project_id:
            return "usage: /project-status <project-id>"
        settings = svc().settings(project_id)
        health = svc().latest_health(project_id)
        state = health_words(health["status"], health["note"]) if health else "never-verified"
        return f"{project_id}: {state} | phase={settings['phase']} | L{settings['autonomy_level']}"

    def initiatives(raw_args: str):
        project_id = raw_args.strip()
        if not project_id:
            return "usage: /project-initiatives <project-id>"
        rows = svc().initiatives(project_id)
        return "\n".join(f"{r['ref']} [{r['status']}] {r['title']}" for r in rows) or "(none)"

    def pause(raw_args: str):
        parts = shlex.split(raw_args)
        if len(parts) != 1:
            return "usage: /project-pause <project-id>"
        result = svc().pause(parts[0])
        return f"{parts[0]} phase={result['phase']}"

    def reconcile(raw_args: str):
        from .observation.recovery import ReconcileService

        parts = shlex.split(raw_args)
        if len(parts) != 1:
            return "usage: /project-reconcile <project-id>"
        project_id = parts[0]
        s = svc()
        try:
            s.require_feature(project_id, "reconciliation")
        except Exception as e:
            return f"refused: {e}"
        recovery = ReconcileService(
            s.store, _observation_host(), engine=None, service=s,
        )
        try:
            report = recovery.reconcile(
                project_id, actor="cli", interface="slash", trigger_type="manual"
            )
        except Exception as e:
            return f"refused: {e}"
        return (
            f"{project_id}: recovered={len(report['recovered'])}"
            f" observations_run={report['observations_run']}"
        )

    return {
        "project-status": status,
        "project-initiatives": initiatives,
        "project-pause": pause,
        "project-reconcile": reconcile,
    }


def _setup_cli(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("args", nargs=argparse.REMAINDER)


def _run_cli(namespace: argparse.Namespace) -> int:
    from .cli.app import main

    return main(list(namespace.args))


def register(runtime: Any) -> dict:
    """Register only APIs shipped by vanilla Hermes PluginContext."""
    # Only the Hermes host calls register(): this is the host's explicit signal
    # that the profile default database may be used (P addendum fix 2, Quan D1).
    mark_hermes_host()
    registered = {"tools": [], "commands": [], "hooks": []}
    for name, fn in TOOLS.items():
        try:
            runtime.register_tool(
                name=name,
                toolset="project-stewardship",
                schema=_schema(name),
                handler=_tool_handler(fn),
            )
        except AttributeError:
            break
        registered["tools"].append(name)

    for name, handler in _slash_routes().items():
        try:
            runtime.register_command(
                name=name,
                handler=handler,
                description=name.replace("-", " "),
                args_hint="<project-id>",
            )
        except AttributeError:
            break
        registered["commands"].append(name)

    skill_path = Path(__file__).resolve().parents[2] / "skill" / "project-stewardship"
    if skill_path.is_dir():
        # Hermes core's register_skill() takes the SKILL.md file, not the skill directory;
        # passing the directory registers fine but every later skill_view() dies on EISDIR.
        skill_path = skill_path / "SKILL.md"
    if skill_path.is_file():
        try:
            runtime.register_skill("project-stewardship", skill_path)
        except AttributeError:
            pass

    try:
        runtime.register_cli_command(
            name="stewardship",
            help="Project Stewardship control plane",
            setup_fn=_setup_cli,
            handler_fn=_run_cli,
        )
    except AttributeError:
        pass

    # Project memory for bots working on a project (checks round 1, pick 1b).
    try:
        runtime.register_hook("pre_llm_call", project_memory_hook)
    except AttributeError:
        pass
    else:
        registered["hooks"].append("pre_llm_call")

    # The daily check keeps time in the processes of Hermes that keep running.
    start_with_host(runtime)
    return registered
