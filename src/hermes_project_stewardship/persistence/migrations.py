"""SQLite schema definitions and numbered migrations.

Every schema change is a new migration with upgrade AND downgrade SQL.
`SCHEMA_VERSION` is the latest applied version; Store runs pending migrations
inside one transaction each.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

# Schema numbers: W owns v31, Batch P owns v32-v34 (v34 = forward fix for
# the edited v3). Later lanes take the next free number when they merge.
# Never edit a released migration (v1-v17 shipped in v0.3.0); fix forward
# with a new version instead. Batch R2 owns v35. Batch E owns v36. Checks
# round 1: project memory v38, chat links v39, Discord alerts v40. Archive
# follow-up (11/10): v41. Batch L (delivery ladder): v42; waivers: v43.
SCHEMA_VERSION = 45


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    upgrade_sql: str
    downgrade_sql: str


MIGRATIONS: List[Migration] = [
    Migration(
        version=1,
        name="initial stewardship schema",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS project_stewardship (
            project_id            TEXT PRIMARY KEY,
            enabled               INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0,1)),
            mission               TEXT NOT NULL DEFAULT '',
            owner_lead_profile    TEXT,
            member_profiles_json  TEXT NOT NULL DEFAULT '[]',
            owner_team_id         TEXT,
            autonomy_level        INTEGER NOT NULL DEFAULT 0 CHECK (autonomy_level BETWEEN 0 AND 5),
            autonomy_policy_json  TEXT NOT NULL DEFAULT '{}',
            verification_policy_json TEXT NOT NULL DEFAULT '{}',
            release_policy_json   TEXT NOT NULL DEFAULT '{}',
            notification_policy_json TEXT NOT NULL DEFAULT '{}',
            phase                 TEXT NOT NULL DEFAULT 'active'
                                  CHECK (phase IN ('active','paused','frozen')),
            created_at            TEXT NOT NULL,
            updated_at            TEXT NOT NULL,
            paused_at             TEXT
        );

        CREATE TABLE IF NOT EXISTS project_objectives (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            name          TEXT NOT NULL,
            description   TEXT NOT NULL DEFAULT '',
            evaluator_type TEXT NOT NULL CHECK (evaluator_type IN ('manual','command','integration')),
            target        TEXT NOT NULL,
            severity      TEXT NOT NULL DEFAULT 'medium'
                          CHECK (severity IN ('info','low','medium','high')),
            enabled       INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
            command_json  TEXT,
            integration   TEXT,
            window        TEXT NOT NULL DEFAULT '30d',
            UNIQUE (project_id, name)
        );

        CREATE TABLE IF NOT EXISTS project_health_snapshots (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id   TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            status       TEXT NOT NULL CHECK (status IN
                         ('unknown','healthy','watch','degraded','critical')),
            score        REAL,
            evidence_json TEXT NOT NULL DEFAULT '[]',
            contradictions_json TEXT NOT NULL DEFAULT '[]',
            created_at   TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_health_project_time
            ON project_health_snapshots(project_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS project_initiatives (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            ref           TEXT NOT NULL UNIQUE,
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            title         TEXT NOT NULL,
            rationale     TEXT NOT NULL,
            expected_outcome TEXT NOT NULL DEFAULT '',
            risk          TEXT NOT NULL DEFAULT 'low'
                          CHECK (risk IN ('low','medium','high','critical')),
            status        TEXT NOT NULL DEFAULT 'proposed'
                          CHECK (status IN ('proposed','pending_approval','approved',
                                            'executing','completed','regressed',
                                            'rejected','cancelled')),
            approval_state TEXT NOT NULL DEFAULT 'not_required'
                           CHECK (approval_state IN ('not_required','pending','approved','rejected')),
            priority      INTEGER NOT NULL DEFAULT 0,
            dedupe_key    TEXT,
            source_cycle_id INTEGER,
            board_slug    TEXT,
            validation_contract_json TEXT NOT NULL DEFAULT '{}',
            outcome_json  TEXT NOT NULL DEFAULT '{}',
            created_at    TEXT NOT NULL,
            completed_at  TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_initiative_project_status
            ON project_initiatives(project_id, status);
        CREATE INDEX IF NOT EXISTS idx_initiative_dedupe
            ON project_initiatives(project_id, dedupe_key);

        CREATE TABLE IF NOT EXISTS project_cycles (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id   TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            trigger_type TEXT NOT NULL CHECK (trigger_type IN
                         ('manual','cron','webhook','gateway','internal')),
            trigger_ref  TEXT,
            idempotency_key TEXT UNIQUE,
            state        TEXT NOT NULL CHECK (state IN ('running','completed','failed')),
            summary      TEXT,
            started_at   TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_cycle_project_time
            ON project_cycles(project_id, started_at DESC);

        CREATE TABLE IF NOT EXISTS project_knowledge (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            type        TEXT NOT NULL CHECK (type IN ('decision','finding','incident')),
            statement   TEXT NOT NULL,
            source      TEXT NOT NULL,
            confidence  REAL NOT NULL DEFAULT 0.5,
            supersedes_id INTEGER REFERENCES project_knowledge(id),
            created_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stewardship_audit_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ts          TEXT NOT NULL,
            actor       TEXT NOT NULL,
            interface   TEXT NOT NULL,
            action      TEXT NOT NULL,
            subject     TEXT NOT NULL,
            detail_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE INDEX IF NOT EXISTS idx_audit_time ON stewardship_audit_log(ts DESC);

        -- Cross-process cycle mutex row per project.
        CREATE TABLE IF NOT EXISTS cycle_mutex (
            project_id  TEXT PRIMARY KEY,
            holder      TEXT NOT NULL,
            acquired_at TEXT NOT NULL,
            expires_at  TEXT NOT NULL
        );

        -- Idempotency for event-triggered cycles (webhook redelivery etc).
        CREATE TABLE IF NOT EXISTS processed_triggers (
            trigger_key TEXT PRIMARY KEY,
            processed_at TEXT NOT NULL
        );

        -- Rejection-driven proposal suppression windows.
        CREATE TABLE IF NOT EXISTS initiative_suppression (
            project_id  TEXT NOT NULL,
            dedupe_key  TEXT NOT NULL,
            suppressed_until TEXT NOT NULL,
            reason      TEXT NOT NULL DEFAULT 'rejected',
            PRIMARY KEY (project_id, dedupe_key)
        );

        -- Gateway sender permission binding per project.
        CREATE TABLE IF NOT EXISTS gateway_permissions (
            project_id  TEXT NOT NULL,
            platform    TEXT NOT NULL,
            sender_id   TEXT NOT NULL,
            can_approve INTEGER NOT NULL DEFAULT 0 CHECK (can_approve IN (0,1)),
            can_trigger INTEGER NOT NULL DEFAULT 0 CHECK (can_trigger IN (0,1)),
            PRIMARY KEY (project_id, platform, sender_id)
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS gateway_permissions;
        DROP TABLE IF EXISTS initiative_suppression;
        DROP TABLE IF EXISTS processed_triggers;
        DROP TABLE IF EXISTS cycle_mutex;
        DROP TABLE IF EXISTS stewardship_audit_log;
        DROP TABLE IF EXISTS project_knowledge;
        DROP TABLE IF EXISTS project_cycles;
        DROP TABLE IF EXISTS project_initiatives;
        DROP TABLE IF EXISTS project_health_snapshots;
        DROP TABLE IF EXISTS project_objectives;
        DROP TABLE IF EXISTS project_stewardship;
        """,
    ),
    Migration(
        version=2,
        name="events, notifications, cost accounting, merge gates",
        upgrade_sql="""
        -- Domain event log (FR-13). Append-only; the in-process bus writes
        -- here for durability so late subscribers can replay.
        CREATE TABLE IF NOT EXISTS domain_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ts          TEXT NOT NULL,
            event_type  TEXT NOT NULL,
            project_id  TEXT,
            subject     TEXT,
            payload_json TEXT NOT NULL DEFAULT '{}',
            emitted_by  TEXT NOT NULL DEFAULT 'system'
        );
        CREATE INDEX IF NOT EXISTS idx_domain_events_project_time
            ON domain_events(project_id, id DESC);
        CREATE INDEX IF NOT EXISTS idx_domain_events_type_time
            ON domain_events(event_type, id DESC);

        -- Notification records w/ acknowledgement (alert-fatigue metrics).
        CREATE TABLE IF NOT EXISTS notifications (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id   TEXT NOT NULL,
            severity     TEXT NOT NULL CHECK (severity IN ('info','low','medium','high','critical')),
            kind         TEXT NOT NULL,
            title        TEXT NOT NULL,
            body         TEXT NOT NULL DEFAULT '',
            dedupe_key   TEXT,
            channel      TEXT,
            delivered_at TEXT,
            acked_at     TEXT,
            created_at   TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_notifications_project_time
            ON notifications(project_id, created_at DESC);

        ALTER TABLE project_cycles ADD COLUMN duration_ms INTEGER;
        ALTER TABLE project_cycles ADD COLUMN token_estimate INTEGER;

        -- Merge-gate records for autonomy levels 4-5 flow.
        CREATE TABLE IF NOT EXISTS merge_gates (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            initiative_ref TEXT NOT NULL UNIQUE,
            risk          TEXT NOT NULL,
            decided_by    TEXT,
            interface     TEXT,
            decided_at    TEXT,
            outcome       TEXT NOT NULL DEFAULT 'pending'
                          CHECK (outcome IN ('pending','approved','rejected','superseded')),
            evidence_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS cycle_phase_timings (
            cycle_id  INTEGER NOT NULL REFERENCES project_cycles(id) ON DELETE CASCADE,
            phase     TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at  TEXT,
            PRIMARY KEY (cycle_id, phase)
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS cycle_phase_timings;
        DROP TABLE IF EXISTS merge_gates;
        DROP TABLE IF EXISTS notifications;
        DROP TABLE IF EXISTS domain_events;
        -- SQLite pre-3.35 cannot DROP COLUMN; guarded by minimum-version note
        -- in docs. Modern sqlite3 (3.35+) supports this.
        ALTER TABLE project_cycles DROP COLUMN duration_ms;
        ALTER TABLE project_cycles DROP COLUMN token_estimate;
        """,
    ),
    Migration(
        version=3,
        name="dockyard work-items and backlog",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_work_items (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id     TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            ref            TEXT NOT NULL UNIQUE,
            type           TEXT NOT NULL CHECK (type IN
                           ('epic','task','subtask','bug','spike','initiative')),
            title          TEXT NOT NULL,
            parent_id      INTEGER REFERENCES dockyard_work_items(id) ON DELETE SET NULL,
            status         TEXT NOT NULL DEFAULT 'backlog' CHECK (status IN
                           ('backlog','in_progress','in_review','done','blocked')),
            assignee_id    TEXT,
            assignee_kind  TEXT CHECK (assignee_kind IN ('human','bot')),
            created_by_id  TEXT,
            created_by_kind TEXT CHECK (created_by_kind IN ('human','bot')),
            priority_rank  INTEGER,
            labels_json    TEXT NOT NULL DEFAULT '[]',
            blocked_by_json TEXT NOT NULL DEFAULT '[]',
            estimate_days  REAL,
            due            TEXT,
            evidence_refs_json TEXT NOT NULL DEFAULT '[]',
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_dwi_project_status
            ON dockyard_work_items(project_id, status);
        CREATE INDEX IF NOT EXISTS idx_dwi_parent
            ON dockyard_work_items(parent_id);

        CREATE TABLE IF NOT EXISTS dockyard_backlog (
            item_ref        TEXT PRIMARY KEY,
            project_id      TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            rank            INTEGER NOT NULL CHECK (rank >= 1),
            priority_reason TEXT NOT NULL DEFAULT '',
            aged_since      TEXT NOT NULL,
            last_rerank_actor       TEXT,
            last_rerank_kind        TEXT CHECK (last_rerank_kind IN ('human','bot')),
            last_rerank_reason      TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_backlog_project_rank
            ON dockyard_backlog(project_id, rank);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_backlog;
        DROP TABLE IF EXISTS dockyard_work_items;
        """,
    ),
    Migration(
        version=4,
        name="dockyard milestones and saved views",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_milestones (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            name        TEXT NOT NULL,
            due         TEXT,
            created_at  TEXT NOT NULL,
            UNIQUE (project_id, name)
        );
        CREATE TABLE IF NOT EXISTS dockyard_milestone_items (
            milestone_id INTEGER NOT NULL REFERENCES dockyard_milestones(id) ON DELETE CASCADE,
            item_ref     TEXT NOT NULL,
            PRIMARY KEY (milestone_id, item_ref)
        );
        CREATE TABLE IF NOT EXISTS dockyard_saved_views (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            name        TEXT NOT NULL,
            layout      TEXT NOT NULL CHECK (layout IN ('board','table','timeline','portfolio')),
            filters_json TEXT NOT NULL DEFAULT '{}',
            owner_id    TEXT NOT NULL,
            shared      INTEGER NOT NULL DEFAULT 0 CHECK (shared IN (0,1)),
            created_at  TEXT NOT NULL,
            UNIQUE (project_id, name)
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_saved_views;
        DROP TABLE IF EXISTS dockyard_milestone_items;
        DROP TABLE IF EXISTS dockyard_milestones;
        """,
    ),
    Migration(
        version=5,
        name="dockyard bot registry and groups",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_bots (
            id           TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            profile      TEXT,
            capabilities_json TEXT NOT NULL DEFAULT '[]',
            status       TEXT NOT NULL DEFAULT 'idle' CHECK (status IN
                         ('idle','busy','stuck','offline')),
            current_item TEXT,
            registered_at TEXT NOT NULL,
            last_seen_at  TEXT
        );

        CREATE TABLE IF NOT EXISTS dockyard_bot_groups (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL UNIQUE,
            purpose     TEXT NOT NULL DEFAULT '',
            channel_ref TEXT,
            created_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS dockyard_group_members (
            group_id  INTEGER NOT NULL REFERENCES dockyard_bot_groups(id) ON DELETE CASCADE,
            bot_id    TEXT NOT NULL REFERENCES dockyard_bots(id) ON DELETE CASCADE,
            role      TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('lead','member')),
            PRIMARY KEY (group_id, bot_id)
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_group_members;
        DROP TABLE IF EXISTS dockyard_bot_groups;
        DROP TABLE IF EXISTS dockyard_bots;
        """,
    ),
    Migration(
        version=6,
        name="dockyard A2A message bus",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_a2a_messages (
            id          TEXT PRIMARY KEY,
            msg_type    TEXT NOT NULL CHECK (msg_type IN
                        ('handoff','status_query','capability_request','result')),
            from_actor  TEXT NOT NULL,
            to_group    TEXT NOT NULL REFERENCES dockyard_bot_groups(name),
            item_ref    TEXT,
            payload_json TEXT NOT NULL DEFAULT '{}',
            channel_post TEXT,
            created_at  TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_a2a_group_time
            ON dockyard_a2a_messages(to_group, created_at);
        CREATE INDEX IF NOT EXISTS idx_a2a_item
            ON dockyard_a2a_messages(item_ref);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_a2a_messages;
        """,
    ),
    Migration(
        version=7,
        name="backlog project scoping hardening (G5 council)",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_backlog_v2 (
            item_ref        TEXT NOT NULL REFERENCES dockyard_work_items(ref)
                            ON UPDATE CASCADE ON DELETE CASCADE,
            project_id      TEXT NOT NULL REFERENCES project_stewardship(project_id)
                            ON DELETE CASCADE,
            rank            INTEGER NOT NULL CHECK (rank >= 1),
            priority_reason TEXT NOT NULL DEFAULT '',
            aged_since      TEXT NOT NULL,
            last_rerank_actor TEXT,
            last_rerank_kind  TEXT CHECK (last_rerank_kind IN ('human','bot')),
            last_rerank_reason TEXT,
            PRIMARY KEY (project_id, item_ref)
        );
        INSERT INTO dockyard_backlog_v2
            SELECT item_ref, project_id, rank, priority_reason, aged_since,
                   last_rerank_actor, last_rerank_kind, last_rerank_reason
            FROM dockyard_backlog;
        DROP TABLE dockyard_backlog;
        ALTER TABLE dockyard_backlog_v2 RENAME TO dockyard_backlog;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_backlog_project_rank
            ON dockyard_backlog(project_id, rank);
        """,
        downgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_backlog_legacy (
            item_ref        TEXT PRIMARY KEY,
            project_id      TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            rank            INTEGER NOT NULL CHECK (rank >= 1),
            priority_reason TEXT NOT NULL DEFAULT '',
            aged_since      TEXT NOT NULL,
            last_rerank_actor       TEXT,
            last_rerank_kind        TEXT CHECK (last_rerank_kind IN ('human','bot')),
            last_rerank_reason      TEXT
        );
        INSERT INTO dockyard_backlog_legacy SELECT * FROM dockyard_backlog;
        DROP TABLE dockyard_backlog;
        ALTER TABLE dockyard_backlog_legacy RENAME TO dockyard_backlog;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_backlog_project_rank
            ON dockyard_backlog(project_id, rank);
        """,
    ),
    Migration(
        version=8,
        name="dockyard generated project reports",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_reports (
            report_id       TEXT PRIMARY KEY,
            project_id      TEXT NOT NULL REFERENCES project_stewardship(project_id)
                            ON DELETE CASCADE,
            report_type     TEXT NOT NULL CHECK (
                            report_type IN ('executive','delivery','risk','full')),
            title           TEXT NOT NULL,
            content_md      TEXT NOT NULL,
            options_json    TEXT NOT NULL DEFAULT '{}',
            generated_by    TEXT NOT NULL,
            generated_at    TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_dockyard_reports_project_time
            ON dockyard_reports(project_id, generated_at DESC);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_reports;
        """,
    ),
    Migration(
        version=9,
        name="dockyard work item ↔ initiative first-class relation",
        upgrade_sql="""
        -- Slice 3: backlog work items can be linked to an existing project
        -- initiative as a first-class validated relation. Cross-project
        -- references and unknown refs are rejected at the service layer and
        -- by the FK on `initiative_ref`.
        ALTER TABLE dockyard_work_items
            ADD COLUMN initiative_ref TEXT
            REFERENCES project_initiatives(ref)
            ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS idx_dwi_initiative
            ON dockyard_work_items(initiative_ref);
        """,
        downgrade_sql="""
        DROP INDEX IF EXISTS idx_dwi_initiative;
        ALTER TABLE dockyard_work_items DROP COLUMN initiative_ref;
        """,
    ),
    Migration(
        version=10,
        name="mission archive and project supporting content",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS project_mission_archive (
            archive_id      TEXT PRIMARY KEY,
            project_id      TEXT NOT NULL REFERENCES project_stewardship(project_id)
                            ON DELETE CASCADE,
            mission         TEXT NOT NULL CHECK (length(trim(mission)) > 0),
            archived_by     TEXT NOT NULL,
            archived_at     TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_project_mission_archive_project_time
            ON project_mission_archive(project_id, archived_at DESC);

        CREATE TABLE IF NOT EXISTS project_content (
            content_id      TEXT PRIMARY KEY,
            project_id      TEXT NOT NULL REFERENCES project_stewardship(project_id)
                            ON DELETE CASCADE,
            filename        TEXT NOT NULL,
            stored_path     TEXT NOT NULL,
            media_type      TEXT NOT NULL CHECK (media_type IN (
                            'text/plain','text/markdown','application/pdf',
                            'image/png','image/jpeg','image/webp')),
            size_bytes      INTEGER NOT NULL CHECK (size_bytes BETWEEN 1 AND 5242880),
            sha256          TEXT NOT NULL CHECK (length(sha256) = 64),
            uploaded_by     TEXT NOT NULL,
            uploaded_at     TEXT NOT NULL,
            UNIQUE(project_id, stored_path)
        );
        CREATE INDEX IF NOT EXISTS idx_project_content_project_time
            ON project_content(project_id, uploaded_at DESC);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS project_content;
        DROP TABLE IF EXISTS project_mission_archive;
        """,
    ),
    Migration(
        version=11,
        name="canonical Hermes work governance overlay",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_canonical_work_bindings (
            project_id      TEXT NOT NULL
                            REFERENCES project_stewardship(project_id)
                            ON DELETE CASCADE,
            item_kind       TEXT NOT NULL
                            CHECK (item_kind IN ('task','bug','spike','subtask','gate','epic')),
            item_id         TEXT NOT NULL,
            initiative_ref  TEXT REFERENCES project_initiatives(ref)
                            ON DELETE SET NULL,
            created_by_id   TEXT NOT NULL,
            created_by_kind TEXT NOT NULL CHECK (created_by_kind IN ('human','bot')),
            created_at      TEXT NOT NULL,
            PRIMARY KEY (project_id, item_kind, item_id)
        );
        CREATE INDEX IF NOT EXISTS idx_canonical_binding_initiative
            ON dockyard_canonical_work_bindings(project_id, initiative_ref);

        CREATE TABLE IF NOT EXISTS dockyard_canonical_backlog (
            project_id        TEXT NOT NULL,
            item_kind         TEXT NOT NULL,
            item_id           TEXT NOT NULL,
            rank              INTEGER NOT NULL CHECK (rank >= 1),
            priority_reason   TEXT NOT NULL CHECK (length(trim(priority_reason)) >= 4),
            aged_since        TEXT NOT NULL,
            last_rerank_actor TEXT,
            last_rerank_kind  TEXT CHECK (last_rerank_kind IN ('human','bot')),
            last_rerank_reason TEXT,
            PRIMARY KEY (project_id, item_kind, item_id),
            FOREIGN KEY (project_id, item_kind, item_id)
                REFERENCES dockyard_canonical_work_bindings(
                    project_id, item_kind, item_id
                ) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_canonical_backlog_project_rank
            ON dockyard_canonical_backlog(project_id, rank);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_canonical_backlog;
        DROP TABLE IF EXISTS dockyard_canonical_work_bindings;
        """,
    ),
    Migration(
        version=12,
        name="versioned canonical workflow graphs",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_workflows (
            project_id TEXT NOT NULL,
            name TEXT NOT NULL,
            version INTEGER NOT NULL,
            definition_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY(project_id, name, version)
        );
        CREATE TABLE IF NOT EXISTS dockyard_workflow_runs (
            project_id TEXT NOT NULL,
            name TEXT NOT NULL,
            version INTEGER NOT NULL,
            run_key TEXT NOT NULL,
            result_json TEXT NOT NULL,
            started_at TEXT NOT NULL,
            PRIMARY KEY(project_id, name, version, run_key),
            FOREIGN KEY(project_id, name, version)
                REFERENCES dockyard_workflows(project_id, name, version)
                ON DELETE CASCADE
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_workflow_runs;
        DROP TABLE IF EXISTS dockyard_workflows;
        """,
    ),
    Migration(
        version=13,
        name="workflow run recovery journal",
        upgrade_sql="""
        ALTER TABLE dockyard_workflow_runs
            ADD COLUMN status TEXT NOT NULL DEFAULT 'complete'
            CHECK (status IN ('pending','complete','failed'));
        ALTER TABLE dockyard_workflow_runs
            ADD COLUMN updated_at TEXT;
        UPDATE dockyard_workflow_runs
            SET updated_at = started_at
            WHERE updated_at IS NULL;
        """,
        downgrade_sql="""
        ALTER TABLE dockyard_workflow_runs DROP COLUMN updated_at;
        ALTER TABLE dockyard_workflow_runs DROP COLUMN status;
        """,
    ),
    Migration(
        version=14,
        name="canonical work planning details",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_canonical_work_details (
            project_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            labels_json TEXT NOT NULL DEFAULT '[]',
            evidence_refs_json TEXT NOT NULL DEFAULT '[]',
            estimate_days REAL,
            due TEXT,
            updated_by TEXT NOT NULL,
            updated_by_kind TEXT NOT NULL CHECK (updated_by_kind IN ('human','bot')),
            updated_at TEXT NOT NULL,
            PRIMARY KEY(project_id, item_id)
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_canonical_work_details;
        """,
    ),
    Migration(
        version=15,
        name="initiative observation triggers",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_observation_triggers (
            initiative_ref TEXT PRIMARY KEY
                REFERENCES project_initiatives(ref) ON DELETE CASCADE,
            project_id TEXT NOT NULL,
            trigger_key TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','running','completed','failed')),
            outcome_json TEXT NOT NULL,
            regressed INTEGER NOT NULL CHECK (regressed IN (0,1)),
            cycle_id INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_observation_project_status
            ON dockyard_observation_triggers(project_id,status);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_observation_triggers;
        """,
    ),
    Migration(
        version=16,
        name="milestone close/complete tracking",
        upgrade_sql="""
        ALTER TABLE dockyard_milestones ADD COLUMN closed_at TEXT;
        """,
        downgrade_sql="""
        ALTER TABLE dockyard_milestones DROP COLUMN closed_at;
        """,
    ),
    Migration(
        version=17,
        name="per-project feature toggles",
        upgrade_sql="""
        ALTER TABLE project_stewardship ADD COLUMN features_json TEXT;
        """,
        downgrade_sql="""
        ALTER TABLE project_stewardship DROP COLUMN features_json;
        """,
    ),
    Migration(
        version=18,
        name="persisted manual objective assessments",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS project_objective_assessments (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            objective_id  INTEGER NOT NULL REFERENCES project_objectives(id) ON DELETE CASCADE,
            passed        INTEGER NOT NULL CHECK (passed IN (0,1)),
            evidence_json TEXT NOT NULL,
            detail        TEXT NOT NULL DEFAULT '',
            verified_actor TEXT NOT NULL,
            interface     TEXT NOT NULL,
            recorded_at   TEXT NOT NULL,
            expires_at    TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_assessment_objective_time
            ON project_objective_assessments(objective_id, recorded_at DESC);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS project_objective_assessments;
        """,
    ),
    Migration(
        version=19,
        name="observation result classification and event claims",
        upgrade_sql="""
        -- P3.5: durable observation outcome classification with evidence.
        ALTER TABLE dockyard_observation_triggers ADD COLUMN result_state TEXT
            CHECK (result_state IN ('improved','regressed','unknown'));
        ALTER TABLE dockyard_observation_triggers ADD COLUMN result_evidence_json TEXT;

        -- P3.2: atomic claim primitive for bounded work.
        CREATE TABLE IF NOT EXISTS event_claims (
            claim_key  TEXT PRIMARY KEY,
            holder     TEXT,
            claimed_at TEXT NOT NULL
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS event_claims;
        ALTER TABLE dockyard_observation_triggers DROP COLUMN result_state;
        ALTER TABLE dockyard_observation_triggers DROP COLUMN result_evidence_json;
        """,
    ),
    Migration(
        version=20,
        name="evidence-backed decision receipts",
        upgrade_sql="""
        ALTER TABLE project_initiatives ADD COLUMN decision_revision INTEGER NOT NULL DEFAULT 0;
        CREATE TABLE IF NOT EXISTS stewardship_decision_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            initiative_ref TEXT NOT NULL REFERENCES project_initiatives(ref) ON DELETE CASCADE,
            decision TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
            actor TEXT NOT NULL,
            interface TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            fingerprint TEXT NOT NULL,
            revision INTEGER NOT NULL,
            decided_at TEXT NOT NULL,
            UNIQUE(initiative_ref, revision)
        );
        CREATE INDEX IF NOT EXISTS idx_decision_receipt_ref
            ON stewardship_decision_receipts(initiative_ref, decided_at DESC);
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS stewardship_decision_receipts;
        ALTER TABLE project_initiatives DROP COLUMN decision_revision;
        """,
    ),
    Migration(
        version=21,
        name="project membership, goals and operation journal",
        upgrade_sql="""
        -- PM-0102/0103/0104: normalised membership — the sole writable
        -- representation of project membership. One active lead per project
        -- is enforced by a partial unique index. Backfill seeds rows from
        -- every legacy owner_lead_profile / member_profiles_json.
        CREATE TABLE IF NOT EXISTS project_members (
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            profile_slug  TEXT NOT NULL,
            role          TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('lead','member')),
            state         TEXT NOT NULL DEFAULT 'active'
                          CHECK (state IN ('active','departure_pending','departed','unavailable')),
            joined_at     TEXT,
            left_at       TEXT,
            PRIMARY KEY (project_id, profile_slug)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_project_members_one_lead
            ON project_members(project_id)
            WHERE role='lead' AND state='active';

        -- Backfill: lead first, then legacy member list, for every
        -- stewardship project that already exists at upgrade time.
        INSERT OR IGNORE INTO project_members(project_id, profile_slug, role, state, joined_at)
            SELECT project_id, owner_lead_profile, 'lead', 'active', created_at
            FROM project_stewardship
            WHERE owner_lead_profile IS NOT NULL AND owner_lead_profile != '';

        INSERT OR IGNORE INTO project_members(project_id, profile_slug, role, state, joined_at)
            SELECT s.project_id, json_each.value, 'member', 'active', s.created_at
            FROM project_stewardship s, json_each(s.member_profiles_json)
            WHERE json_each.value IS NOT NULL AND TRIM(json_each.value) != ''
              AND json_each.value != s.owner_lead_profile;

        -- PM-0104(fix 4): durable monotonic membership revision per project.
        CREATE TABLE IF NOT EXISTS membership_revisions (
            project_id TEXT PRIMARY KEY REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            revision   INTEGER NOT NULL DEFAULT 0
        );
        INSERT OR IGNORE INTO membership_revisions(project_id, revision)
            SELECT project_id, 0 FROM project_stewardship;

        -- PM-0106 (fix 7): goals; objective links live in a dedicated link
        -- table so one goal can carry multiple objectives and unlinked
        -- objectives stay untouched.
        CREATE TABLE IF NOT EXISTS project_goals (
            goal_id       TEXT PRIMARY KEY,
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            title         TEXT NOT NULL,
            description   TEXT NOT NULL DEFAULT '',
            position      INTEGER NOT NULL DEFAULT 0,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL,
            archived_at   TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_project_goals_project
            ON project_goals(project_id, position);

        CREATE TABLE IF NOT EXISTS project_objective_goals (
            objective_id  INTEGER PRIMARY KEY
                          REFERENCES project_objectives(id) ON DELETE CASCADE,
            goal_id       TEXT NOT NULL REFERENCES project_goals(goal_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_project_objective_goals_goal
            ON project_objective_goals(goal_id);

        -- PM-0110: durable operation journal (transfer saga and friends).
        CREATE TABLE IF NOT EXISTS operation_journal (
            op_id            TEXT PRIMARY KEY,
            idempotency_key  TEXT NOT NULL UNIQUE,
            kind             TEXT NOT NULL,
            state            TEXT NOT NULL DEFAULT 'pending'
                             CHECK (state IN ('pending','running','completed','failed','compensated')),
            project_id       TEXT NOT NULL,
            payload_hash     TEXT NOT NULL,
            payload_json     TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_operation_journal_project
            ON operation_journal(project_id, created_at DESC);

        -- Per-item durable outcomes: intent recorded before any host write.
        CREATE TABLE IF NOT EXISTS operation_items (
            op_id        TEXT NOT NULL REFERENCES operation_journal(op_id) ON DELETE CASCADE,
            item_id      TEXT NOT NULL,
            item_kind    TEXT NOT NULL DEFAULT 'task',
            revision     INTEGER NOT NULL DEFAULT 0,
            status       TEXT,
            outcome      TEXT NOT NULL DEFAULT 'pending'
                         CHECK (outcome IN ('pending','completed','skipped','failed')),
            detail       TEXT NOT NULL DEFAULT '',
            updated_at   TEXT NOT NULL,
            PRIMARY KEY (op_id, item_id)
        );
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS operation_items;
        DROP TABLE IF EXISTS operation_journal;
        DROP TABLE IF EXISTS project_objective_goals;
        DROP TABLE IF EXISTS project_goals;
        DROP TABLE IF EXISTS membership_revisions;
        DROP TABLE IF EXISTS project_members;
        """,
    ),
    Migration(
        version=22,
        name="durable onboarding operation binding",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS onboarding_operations (
            idempotency_key TEXT PRIMARY KEY,
            request_fingerprint TEXT NOT NULL,
            project_id TEXT NOT NULL,
            expected_revision INTEGER NOT NULL,
            local_applied_revision INTEGER,
            state TEXT NOT NULL DEFAULT 'incomplete'
                  CHECK (state IN ('incomplete','completed')),
            result_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
        downgrade_sql="""DROP TABLE IF EXISTS onboarding_operations;""",
    ),
    Migration(
        version=23,
        name="phase 5 reversible management lifecycle and managed file identity",
        upgrade_sql="""
        ALTER TABLE project_stewardship ADD COLUMN archived_at TEXT;
        ALTER TABLE project_stewardship ADD COLUMN archived_by TEXT;

        ALTER TABLE dockyard_milestones ADD COLUMN archived_at TEXT;
        ALTER TABLE dockyard_milestones ADD COLUMN archived_by TEXT;

        ALTER TABLE dockyard_workflows ADD COLUMN archived_at TEXT;
        ALTER TABLE dockyard_workflows ADD COLUMN archived_by TEXT;

        ALTER TABLE project_content ADD COLUMN archived_at TEXT;
        ALTER TABLE project_content ADD COLUMN archived_by TEXT;
        ALTER TABLE project_content ADD COLUMN removal_state TEXT NOT NULL DEFAULT 'active'
            CHECK (removal_state IN ('active','pending','file_removed'));
        ALTER TABLE project_content ADD COLUMN file_dev INTEGER;
        ALTER TABLE project_content ADD COLUMN file_ino INTEGER;
        ALTER TABLE project_content ADD COLUMN removed_at TEXT;
        ALTER TABLE project_content ADD COLUMN removed_by TEXT;
        """,
        downgrade_sql="""
        ALTER TABLE project_content DROP COLUMN removed_by;
        ALTER TABLE project_content DROP COLUMN removed_at;
        ALTER TABLE project_content DROP COLUMN file_ino;
        ALTER TABLE project_content DROP COLUMN file_dev;
        ALTER TABLE project_content DROP COLUMN removal_state;
        ALTER TABLE project_content DROP COLUMN archived_by;
        ALTER TABLE project_content DROP COLUMN archived_at;

        ALTER TABLE dockyard_workflows DROP COLUMN archived_by;
        ALTER TABLE dockyard_workflows DROP COLUMN archived_at;

        ALTER TABLE dockyard_milestones DROP COLUMN archived_by;
        ALTER TABLE dockyard_milestones DROP COLUMN archived_at;

        ALTER TABLE project_stewardship DROP COLUMN archived_by;
        ALTER TABLE project_stewardship DROP COLUMN archived_at;
        """,
    ),
    Migration(
        version=24,
        name="managed content quarantine state",
        upgrade_sql="""
        CREATE TABLE project_content_v24 (
            content_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            media_type TEXT NOT NULL CHECK (media_type IN (
                'text/plain','text/markdown','application/pdf',
                'image/png','image/jpeg','image/webp')),
            size_bytes INTEGER NOT NULL CHECK (size_bytes BETWEEN 1 AND 5242880),
            sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
            uploaded_by TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            archived_at TEXT,
            archived_by TEXT,
            removal_state TEXT NOT NULL DEFAULT 'active'
                CHECK (removal_state IN ('active','pending','quarantined','file_removed')),
            file_dev INTEGER,
            file_ino INTEGER,
            removed_at TEXT,
            removed_by TEXT,
            UNIQUE(project_id, stored_path)
        );
        INSERT INTO project_content_v24(
            content_id, project_id, filename, stored_path, media_type,
            size_bytes, sha256, uploaded_by, uploaded_at, archived_at,
            archived_by, removal_state, file_dev, file_ino, removed_at, removed_by
        )
        SELECT content_id, project_id, filename, stored_path, media_type,
               size_bytes, sha256, uploaded_by, uploaded_at, archived_at,
               archived_by, removal_state, file_dev, file_ino, removed_at, removed_by
        FROM project_content;
        DROP TABLE project_content;
        ALTER TABLE project_content_v24 RENAME TO project_content;
        CREATE INDEX idx_project_content_project_time
            ON project_content(project_id, uploaded_at DESC);
        """,
        downgrade_sql="""SELECT 1;""",
    ),
    Migration(
        version=25,
        name="single-objective evaluations (evaluate now)",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS project_objective_evaluations (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            objective_id  INTEGER NOT NULL REFERENCES project_objectives(id) ON DELETE CASCADE,
            passed        INTEGER NOT NULL CHECK (passed IN (0,1)),
            measured      REAL,
            target_met    INTEGER NOT NULL CHECK (target_met IN (0,1)),
            state         TEXT NOT NULL,
            detail        TEXT NOT NULL DEFAULT '',
            source        TEXT NOT NULL DEFAULT 'evaluate-now',
            actor         TEXT NOT NULL,
            recorded_at   TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_objective_evaluation_time
            ON project_objective_evaluations(objective_id, recorded_at DESC);
        """,
        downgrade_sql="DROP TABLE IF EXISTS project_objective_evaluations;",
    ),
    Migration(
        version=26,
        name="team-bound workflow templates, bindings, run snapshots and revisions",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS dockyard_workflow_templates (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL,
            version         INTEGER NOT NULL,
            definition_json TEXT NOT NULL,
            created_at      TEXT NOT NULL,
            created_by      TEXT NOT NULL DEFAULT 'system',
            UNIQUE (name, version)
        );
        CREATE TABLE IF NOT EXISTS dockyard_workflow_bindings (
            project_id     TEXT NOT NULL,
            name           TEXT NOT NULL,
            group_id       INTEGER,
            overrides_json TEXT NOT NULL DEFAULT '{}',
            updated_at     TEXT NOT NULL,
            updated_by     TEXT NOT NULL,
            PRIMARY KEY (project_id, name)
        );
        CREATE TABLE IF NOT EXISTS dockyard_workflow_revisions (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id    TEXT NOT NULL,
            name          TEXT NOT NULL,
            run_key       TEXT NOT NULL,
            revision_key  TEXT NOT NULL,
            proposal_json TEXT NOT NULL,
            status        TEXT NOT NULL CHECK (status IN
                ('auto_applied','pending','approved','rejected','stale')),
            proposed_by   TEXT NOT NULL,
            decided_by    TEXT,
            detail        TEXT NOT NULL DEFAULT '',
            created_at    TEXT NOT NULL,
            decided_at    TEXT,
            UNIQUE (project_id, name, run_key, revision_key)
        );
        CREATE INDEX IF NOT EXISTS idx_workflow_revisions_run
            ON dockyard_workflow_revisions(project_id, name, run_key, id);
        ALTER TABLE dockyard_workflow_runs ADD COLUMN effective_json TEXT;
        ALTER TABLE dockyard_workflow_runs ADD COLUMN template_origin TEXT;
        UPDATE dockyard_workflow_runs SET effective_json = (
            SELECT definition_json FROM dockyard_workflows w
            WHERE w.project_id = dockyard_workflow_runs.project_id
              AND w.name = dockyard_workflow_runs.name
              AND w.version = dockyard_workflow_runs.version
        ) WHERE effective_json IS NULL;
        CREATE TABLE dockyard_workflow_runs_new (
            project_id      TEXT NOT NULL,
            name            TEXT NOT NULL,
            version         INTEGER NOT NULL,
            run_key         TEXT NOT NULL,
            result_json     TEXT NOT NULL,
            started_at      TEXT NOT NULL,
            status          TEXT NOT NULL DEFAULT 'complete'
                            CHECK (status IN
                                ('pending','complete','failed',
                                 'awaiting_approval','escalated')),
            updated_at      TEXT,
            effective_json  TEXT,
            template_origin TEXT,
            PRIMARY KEY(project_id, name, version, run_key),
            FOREIGN KEY(project_id, name, version)
                REFERENCES dockyard_workflows(project_id, name, version)
                ON DELETE CASCADE
        );
        INSERT INTO dockyard_workflow_runs_new
            SELECT project_id, name, version, run_key, result_json, started_at,
                   status, updated_at, effective_json, template_origin
            FROM dockyard_workflow_runs;
        DROP TABLE dockyard_workflow_runs;
        ALTER TABLE dockyard_workflow_runs_new RENAME TO dockyard_workflow_runs;
        """,
        downgrade_sql="DROP TABLE IF EXISTS dockyard_workflow_revisions; "
                      "DROP TABLE IF EXISTS dockyard_workflow_bindings; "
                      "DROP TABLE IF EXISTS dockyard_workflow_templates;",
    ),
    Migration(
        version=27,
        name="epic feature task hierarchy type",
        upgrade_sql="",
        downgrade_sql="",
    ),
    Migration(
        version=28,
        name="phase 8 persisted planning canvas",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS project_canvases (
            canvas_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL UNIQUE REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
            objects_json TEXT NOT NULL DEFAULT '[]',
            connectors_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_project_canvases_project
            ON project_canvases(project_id);
        """,
        downgrade_sql="DROP INDEX IF EXISTS idx_project_canvases_project; DROP TABLE IF EXISTS project_canvases;",
    ),
    Migration(
        version=29,
        name="phase 8 clarification ledger and plan proposals",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS canvas_sessions (
            session_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            canvas_revision INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','complete','stopped')),
            current_question_json TEXT,
            answers_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(project_id, canvas_revision)
        );
        CREATE TABLE IF NOT EXISTS canvas_proposals (
            proposal_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES canvas_sessions(session_id) ON DELETE SET NULL,
            canvas_revision INTEGER NOT NULL,
            proposal_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','promoted','stale')),
            created_at TEXT NOT NULL,
            decided_at TEXT,
            decided_by TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_canvas_sessions_project ON canvas_sessions(project_id);
        CREATE INDEX IF NOT EXISTS idx_canvas_proposals_project ON canvas_proposals(project_id);
        """,
        downgrade_sql="DROP INDEX IF EXISTS idx_canvas_proposals_project; DROP INDEX IF EXISTS idx_canvas_sessions_project; DROP TABLE IF EXISTS canvas_proposals; DROP TABLE IF EXISTS canvas_sessions;",
    ),
    Migration(
        version=30,
        name="audited request-changes and initiative comments",
        upgrade_sql="""
        -- Reviewer 'request changes' lifecycle: a distinct return-to-proposer
        -- state, never folded into approved/rejected. decision='changes_requested'
        -- widens the receipts ledger; comments are an independent audit thread.
        -- SQLite cannot ALTER a CHECK: rebuild project_initiatives with the
        -- widened status/approval_state domains, preserving every column.
        -- The receipts ledger CHECK also widens: 'changes_requested' is a
        -- recorded decision class in its own right.
        ALTER TABLE project_initiatives ADD COLUMN updated_at TEXT;
        ALTER TABLE stewardship_decision_receipts RENAME TO stewardship_decision_receipts_v29;
        CREATE TABLE stewardship_decision_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            initiative_ref TEXT NOT NULL REFERENCES project_initiatives(ref) ON DELETE CASCADE,
            decision TEXT NOT NULL CHECK (decision IN ('approved','rejected','changes_requested')),
            actor TEXT NOT NULL,
            interface TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            fingerprint TEXT NOT NULL,
            revision INTEGER NOT NULL,
            decided_at TEXT NOT NULL,
            UNIQUE(initiative_ref, revision)
        );
        INSERT INTO stewardship_decision_receipts
            SELECT id, initiative_ref, decision, actor, interface, reason, note,
                   fingerprint, revision, decided_at
            FROM stewardship_decision_receipts_v29;
        DROP TABLE stewardship_decision_receipts_v29;
        CREATE TABLE initiative_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            initiative_ref TEXT NOT NULL REFERENCES project_initiatives(ref) ON DELETE CASCADE,
            actor TEXT NOT NULL,
            body TEXT NOT NULL CHECK (length(trim(body)) > 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_initiative_comments_ref
            ON initiative_comments(initiative_ref, created_at);
        CREATE TABLE project_initiatives_v30 (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ref TEXT NOT NULL UNIQUE,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            rationale TEXT NOT NULL,
            expected_outcome TEXT NOT NULL DEFAULT '',
            risk TEXT NOT NULL DEFAULT 'low'
                          CHECK (risk IN ('low','medium','high','critical')),
            status TEXT NOT NULL DEFAULT 'proposed'
                          CHECK (status IN ('proposed','pending_approval','approved',
                                            'executing','completed','regressed',
                                            'rejected','cancelled','changes_requested')),
            approval_state TEXT NOT NULL DEFAULT 'not_required'
                            CHECK (approval_state IN ('not_required','pending','approved','rejected','changes_requested')),
            priority INTEGER NOT NULL DEFAULT 0,
            dedupe_key TEXT,
            source_cycle_id INTEGER,
            board_slug TEXT,
            validation_contract_json TEXT NOT NULL DEFAULT '{}',
            outcome_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            completed_at TEXT,
            decision_revision INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT
        );
        INSERT INTO project_initiatives_v30
            SELECT id, ref, project_id, title, rationale, expected_outcome, risk,
                   status, approval_state, priority, dedupe_key, source_cycle_id,
                   board_slug, validation_contract_json, outcome_json,
                   created_at, completed_at, decision_revision, updated_at
            FROM project_initiatives;
        DROP TABLE project_initiatives;
        ALTER TABLE project_initiatives_v30 RENAME TO project_initiatives;
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS initiative_comments;
        ALTER TABLE stewardship_decision_receipts RENAME TO stewardship_decision_receipts_v30;
        CREATE TABLE stewardship_decision_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            initiative_ref TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
            actor TEXT NOT NULL,
            interface TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            fingerprint TEXT NOT NULL,
            revision INTEGER NOT NULL,
            decided_at TEXT NOT NULL,
            UNIQUE(initiative_ref, revision)
        );
        INSERT INTO stewardship_decision_receipts
            SELECT id, initiative_ref, decision, actor, interface, reason, note,
                   fingerprint, revision, decided_at
            FROM stewardship_decision_receipts_v30
            WHERE decision != 'changes_requested';
        DROP TABLE stewardship_decision_receipts_v30;
        ALTER TABLE project_initiatives DROP COLUMN updated_at;
        CREATE TABLE project_initiatives_v29_down (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ref TEXT NOT NULL UNIQUE,
            project_id TEXT NOT NULL,
            title TEXT NOT NULL,
            rationale TEXT NOT NULL,
            expected_outcome TEXT NOT NULL DEFAULT '',
            risk TEXT NOT NULL DEFAULT 'low'
                          CHECK (risk IN ('low','medium','high','critical')),
            status TEXT NOT NULL DEFAULT 'proposed'
                          CHECK (status IN ('proposed','pending_approval','approved',
                                            'executing','completed','regressed',
                                            'rejected','cancelled')),
            approval_state TEXT NOT NULL DEFAULT 'not_required'
                            CHECK (approval_state IN ('not_required','pending','approved','rejected')),
            priority INTEGER NOT NULL DEFAULT 0,
            dedupe_key TEXT,
            source_cycle_id INTEGER,
            board_slug TEXT,
            validation_contract_json TEXT NOT NULL DEFAULT '{}',
            outcome_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            completed_at TEXT,
            decision_revision INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO project_initiatives_v29_down
            SELECT id, ref, project_id, title, rationale, expected_outcome, risk,
                   status, approval_state, priority, dedupe_key, source_cycle_id,
                   board_slug, validation_contract_json, outcome_json,
                   created_at, completed_at, decision_revision
            FROM project_initiatives
            WHERE status NOT IN ('changes_requested');
        DROP TABLE project_initiatives;
        ALTER TABLE project_initiatives_v29_down RENAME TO project_initiatives;
        """,
    ),
    Migration(
        version=31,
        name="scoped workflow library and per-project enablement",
        upgrade_sql="""
        -- Preserve legacy project identities and every attached run, binding,
        -- revision and template. New scope metadata is additive.
        ALTER TABLE dockyard_workflows ADD COLUMN scope TEXT NOT NULL DEFAULT 'project'
            CHECK (scope = 'project');
        ALTER TABLE dockyard_workflows ADD COLUMN owner_project_id TEXT;
        UPDATE dockyard_workflows SET owner_project_id = project_id;
        CREATE TABLE dockyard_global_workflows (
            name TEXT NOT NULL,
            version INTEGER NOT NULL,
            definition_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL,
            archived_at TEXT,
            archived_by TEXT,
            PRIMARY KEY(name, version)
        );
        -- A template is a global library version, not an implicit opt-in.
        INSERT INTO dockyard_global_workflows
            (name,version,definition_json,created_at,created_by)
            SELECT name,version,definition_json,created_at,created_by
            FROM dockyard_workflow_templates;
        CREATE TABLE dockyard_workflow_enablement (
            project_id TEXT NOT NULL,
            scope TEXT NOT NULL CHECK (scope IN ('global','project')),
            workflow_name TEXT NOT NULL,
            enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL,
            PRIMARY KEY(project_id,scope,workflow_name)
        );
        -- Keep global run identities outside the legacy (project_id,name)
        -- namespace so a global and a dedicated workflow can share a name.
        CREATE TABLE dockyard_global_instances (
            project_id TEXT NOT NULL,
            workflow_name TEXT NOT NULL,
            internal_name TEXT NOT NULL,
            PRIMARY KEY(project_id,workflow_name),
            UNIQUE(project_id,internal_name)
        );
        INSERT INTO dockyard_workflow_enablement
            (project_id,scope,workflow_name,enabled,updated_at,updated_by)
            SELECT project_id,'project',name,1,MIN(created_at),'migration-v31'
            FROM dockyard_workflows GROUP BY project_id,name;
        """,
        downgrade_sql="""
        DROP TABLE IF EXISTS dockyard_global_instances;
        DROP TABLE IF EXISTS dockyard_workflow_enablement;
        DROP TABLE IF EXISTS dockyard_global_workflows;
        ALTER TABLE dockyard_workflows DROP COLUMN owner_project_id;
        ALTER TABLE dockyard_workflows DROP COLUMN scope;
        """,
    ),
    Migration(
        version=32,
        name="batch p plan documents",
        upgrade_sql="""
        CREATE TABLE IF NOT EXISTS canvas_plans (
            plan_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            proposal_id TEXT,
            canvas_revision INTEGER NOT NULL,
            plan_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('draft','approved','documented')),
            doc_content_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_canvas_plans_project ON canvas_plans(project_id);
        """,
        downgrade_sql="DROP INDEX IF EXISTS idx_canvas_plans_project; DROP TABLE IF EXISTS canvas_plans;",
    ),
    Migration(
        version=33,
        name="multiple named planning boards per project",
        # One project -> many boards. project_canvases loses UNIQUE(project_id)
        # and gains name / lifecycle status / archive memory / theme / model;
        # sessions become unique per board revision (two fresh boards share
        # revision 1). Proposals and plans carry their board. The legacy
        # single canvas becomes "Main board" and keeps its whole history; its
        # status is derived from what already happened to it.
        upgrade_sql="""
        CREATE TABLE project_canvases_v33 (
            canvas_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','submitted','planned','completed','archived')),
            archived_from TEXT
                CHECK (archived_from IS NULL OR archived_from IN ('draft','submitted','planned','completed')),
            theme TEXT CHECK (theme IS NULL OR theme IN ('light','dark')),
            model_json TEXT,
            revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
            objects_json TEXT NOT NULL DEFAULT '[]',
            connectors_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        );
        INSERT INTO project_canvases_v33(canvas_id, project_id, name, status, revision,
            objects_json, connectors_json, created_at, updated_at, updated_by)
            SELECT c.canvas_id, c.project_id, 'Main board',
                   CASE WHEN EXISTS (SELECT 1 FROM canvas_plans p WHERE p.project_id = c.project_id) THEN 'planned'
                        WHEN EXISTS (SELECT 1 FROM canvas_sessions s WHERE s.project_id = c.project_id) THEN 'submitted'
                        ELSE 'draft' END,
                   c.revision, c.objects_json, c.connectors_json, c.created_at, c.updated_at, c.updated_by
            FROM project_canvases c;
        DROP INDEX IF EXISTS idx_project_canvases_project;
        DROP TABLE project_canvases;
        ALTER TABLE project_canvases_v33 RENAME TO project_canvases;
        CREATE INDEX idx_project_canvases_project ON project_canvases(project_id, status);
        CREATE UNIQUE INDEX ux_project_canvases_live_name
            ON project_canvases(project_id, lower(name)) WHERE status != 'archived';
        CREATE TABLE canvas_sessions_v33 (
            session_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            canvas_id TEXT REFERENCES project_canvases(canvas_id),
            canvas_revision INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','complete','stopped')),
            current_question_json TEXT,
            answers_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(canvas_id, canvas_revision)
        );
        INSERT INTO canvas_sessions_v33
            SELECT s.session_id, s.project_id,
                   (SELECT c.canvas_id FROM project_canvases c WHERE c.project_id = s.project_id),
                   s.canvas_revision, s.status, s.current_question_json, s.answers_json,
                   s.created_at, s.updated_at
            FROM canvas_sessions s;
        DROP INDEX IF EXISTS idx_canvas_sessions_project;
        DROP TABLE canvas_sessions;
        ALTER TABLE canvas_sessions_v33 RENAME TO canvas_sessions;
        CREATE INDEX idx_canvas_sessions_project ON canvas_sessions(project_id);
        ALTER TABLE canvas_proposals ADD COLUMN canvas_id TEXT;
        UPDATE canvas_proposals SET canvas_id =
            (SELECT c.canvas_id FROM project_canvases c WHERE c.project_id = canvas_proposals.project_id);
        CREATE INDEX idx_canvas_proposals_canvas ON canvas_proposals(canvas_id);
        ALTER TABLE canvas_plans ADD COLUMN canvas_id TEXT;
        UPDATE canvas_plans SET canvas_id =
            (SELECT c.canvas_id FROM project_canvases c WHERE c.project_id = canvas_plans.project_id);
        CREATE INDEX idx_canvas_plans_canvas ON canvas_plans(canvas_id);
        """,
        # Refuses (IntegrityError, before any change) when a project has more
        # than one board: v32 cannot hold them, and a downgrade must never be
        # the thing that deletes a board. Board name/theme/model are v33-only
        # metadata and are not representable below v33. Foreign keys are off
        # for the rebuild so dropping canvas_sessions never nulls proposals.
        downgrade_sql="""
        CREATE TEMP TABLE IF NOT EXISTS _v33_downgrade_guard (
            projects_with_many_boards INTEGER NOT NULL CHECK (projects_with_many_boards = 0));
        DELETE FROM _v33_downgrade_guard;
        INSERT INTO _v33_downgrade_guard
            SELECT COUNT(*) FROM (SELECT project_id FROM project_canvases GROUP BY project_id HAVING COUNT(*) > 1);
        DROP TABLE _v33_downgrade_guard;
        PRAGMA foreign_keys=OFF;
        BEGIN;
        DROP INDEX IF EXISTS idx_canvas_plans_canvas;
        ALTER TABLE canvas_plans DROP COLUMN canvas_id;
        DROP INDEX IF EXISTS idx_canvas_proposals_canvas;
        ALTER TABLE canvas_proposals DROP COLUMN canvas_id;
        CREATE TABLE canvas_sessions_v32 (
            session_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            canvas_revision INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('active','complete','stopped')),
            current_question_json TEXT,
            answers_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(project_id, canvas_revision)
        );
        INSERT INTO canvas_sessions_v32
            SELECT session_id, project_id, canvas_revision, status, current_question_json,
                   answers_json, created_at, updated_at
            FROM canvas_sessions;
        DROP INDEX IF EXISTS idx_canvas_sessions_project;
        DROP TABLE canvas_sessions;
        ALTER TABLE canvas_sessions_v32 RENAME TO canvas_sessions;
        CREATE INDEX IF NOT EXISTS idx_canvas_sessions_project ON canvas_sessions(project_id);
        CREATE TABLE project_canvases_v32 (
            canvas_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL UNIQUE REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
            objects_json TEXT NOT NULL DEFAULT '[]',
            connectors_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        );
        INSERT INTO project_canvases_v32
            SELECT canvas_id, project_id, revision, objects_json, connectors_json,
                   created_at, updated_at, updated_by
            FROM project_canvases;
        DROP INDEX IF EXISTS ux_project_canvases_live_name;
        DROP INDEX IF EXISTS idx_project_canvases_project;
        DROP TABLE project_canvases;
        ALTER TABLE project_canvases_v32 RENAME TO project_canvases;
        CREATE INDEX IF NOT EXISTS idx_project_canvases_project ON project_canvases(project_id);
        COMMIT;
        PRAGMA foreign_keys=ON;
        """,
    ),

    Migration(
        version=34,
        name="work item type includes feature (forward fix for edited v3)",
        upgrade_sql="""
        CREATE TABLE dockyard_work_items_v34 (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id     TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            ref            TEXT NOT NULL UNIQUE,
            type           TEXT NOT NULL CHECK (type IN
                           ('epic','feature','task','subtask','bug','spike','initiative')),
            title          TEXT NOT NULL,
            parent_id      INTEGER REFERENCES dockyard_work_items(id) ON DELETE SET NULL,
            status         TEXT NOT NULL DEFAULT 'backlog' CHECK (status IN
                           ('backlog','in_progress','in_review','done','blocked')),
            assignee_id    TEXT,
            assignee_kind  TEXT CHECK (assignee_kind IN ('human','bot')),
            created_by_id  TEXT,
            created_by_kind TEXT CHECK (created_by_kind IN ('human','bot')),
            priority_rank  INTEGER,
            labels_json    TEXT NOT NULL DEFAULT '[]',
            blocked_by_json TEXT NOT NULL DEFAULT '[]',
            estimate_days  REAL,
            due            TEXT,
            evidence_refs_json TEXT NOT NULL DEFAULT '[]',
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL,
            initiative_ref TEXT
                REFERENCES project_initiatives(ref)
                ON DELETE SET NULL
        );
        INSERT INTO dockyard_work_items_v34 (id, project_id, ref, type, title, parent_id, status, assignee_id, assignee_kind, created_by_id, created_by_kind, priority_rank, labels_json, blocked_by_json, estimate_days, due, evidence_refs_json, created_at, updated_at, initiative_ref)
            SELECT id, project_id, ref, type, title, parent_id, status, assignee_id, assignee_kind, created_by_id, created_by_kind, priority_rank, labels_json, blocked_by_json, estimate_days, due, evidence_refs_json, created_at, updated_at, initiative_ref FROM dockyard_work_items;
        DROP TABLE dockyard_work_items;
        ALTER TABLE dockyard_work_items_v34 RENAME TO dockyard_work_items;
        CREATE INDEX IF NOT EXISTS idx_dwi_project_status ON dockyard_work_items(project_id, status);
        CREATE INDEX IF NOT EXISTS idx_dwi_parent ON dockyard_work_items(parent_id);
        CREATE INDEX IF NOT EXISTS idx_dwi_initiative ON dockyard_work_items(initiative_ref);
        """,
        # Restores the released list. A 'feature' row fails the copy's CHECK,
        # so the downgrade refuses (IntegrityError) instead of losing data.
        downgrade_sql="""
        CREATE TABLE dockyard_work_items_v34 (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id     TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            ref            TEXT NOT NULL UNIQUE,
            type           TEXT NOT NULL CHECK (type IN
                           ('epic','task','subtask','bug','spike','initiative')),
            title          TEXT NOT NULL,
            parent_id      INTEGER REFERENCES dockyard_work_items(id) ON DELETE SET NULL,
            status         TEXT NOT NULL DEFAULT 'backlog' CHECK (status IN
                           ('backlog','in_progress','in_review','done','blocked')),
            assignee_id    TEXT,
            assignee_kind  TEXT CHECK (assignee_kind IN ('human','bot')),
            created_by_id  TEXT,
            created_by_kind TEXT CHECK (created_by_kind IN ('human','bot')),
            priority_rank  INTEGER,
            labels_json    TEXT NOT NULL DEFAULT '[]',
            blocked_by_json TEXT NOT NULL DEFAULT '[]',
            estimate_days  REAL,
            due            TEXT,
            evidence_refs_json TEXT NOT NULL DEFAULT '[]',
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL,
            initiative_ref TEXT
                REFERENCES project_initiatives(ref)
                ON DELETE SET NULL
        );
        INSERT INTO dockyard_work_items_v34 (id, project_id, ref, type, title, parent_id, status, assignee_id, assignee_kind, created_by_id, created_by_kind, priority_rank, labels_json, blocked_by_json, estimate_days, due, evidence_refs_json, created_at, updated_at, initiative_ref)
            SELECT id, project_id, ref, type, title, parent_id, status, assignee_id, assignee_kind, created_by_id, created_by_kind, priority_rank, labels_json, blocked_by_json, estimate_days, due, evidence_refs_json, created_at, updated_at, initiative_ref FROM dockyard_work_items;
        DROP TABLE dockyard_work_items;
        ALTER TABLE dockyard_work_items_v34 RENAME TO dockyard_work_items;
        CREATE INDEX IF NOT EXISTS idx_dwi_project_status ON dockyard_work_items(project_id, status);
        CREATE INDEX IF NOT EXISTS idx_dwi_parent ON dockyard_work_items(parent_id);
        CREATE INDEX IF NOT EXISTS idx_dwi_initiative ON dockyard_work_items(initiative_ref);
        """,
    ),
    Migration(
        version=35,
        name="roadmap links and goal contracts",
        upgrade_sql="""
        -- Batch R2. Three additive tables, no triggers. The same-project rule
        -- cannot be written as a foreign key, so RoadmapService enforces it.
        CREATE TABLE project_goal_contracts (
            goal_id       TEXT PRIMARY KEY REFERENCES project_goals(goal_id) ON DELETE CASCADE,
            outcome       TEXT NOT NULL,
            verification  TEXT NOT NULL DEFAULT '',
            constraints   TEXT NOT NULL DEFAULT '',
            boundaries    TEXT NOT NULL DEFAULT '',
            stop_when     TEXT NOT NULL DEFAULT '',
            status        TEXT NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active','paused','done','cleared')),
            max_turns     INTEGER NOT NULL DEFAULT 20 CHECK (max_turns >= 1),
            paused_reason TEXT,
            updated_at    TEXT NOT NULL
        );
        CREATE TABLE project_objective_deliveries (
            objective_id  INTEGER NOT NULL REFERENCES project_objectives(id) ON DELETE CASCADE,
            initiative_ref TEXT NOT NULL REFERENCES project_initiatives(ref) ON DELETE CASCADE,
            relationship  TEXT NOT NULL DEFAULT 'supports'
                          CHECK (relationship IN ('supports','measures','unblocks')),
            created_by    TEXT NOT NULL,
            created_at    TEXT NOT NULL,
            PRIMARY KEY (objective_id, initiative_ref)
        );
        CREATE INDEX idx_objective_deliveries_initiative
            ON project_objective_deliveries(initiative_ref);
        CREATE TABLE initiative_milestones (
            initiative_ref TEXT NOT NULL REFERENCES project_initiatives(ref) ON DELETE CASCADE,
            milestone_id  INTEGER NOT NULL REFERENCES dockyard_milestones(id) ON DELETE CASCADE,
            relationship  TEXT NOT NULL DEFAULT 'delivers'
                          CHECK (relationship IN ('delivers','depends_on')),
            created_by    TEXT NOT NULL,
            created_at    TEXT NOT NULL,
            PRIMARY KEY (initiative_ref, milestone_id)
        );
        CREATE INDEX idx_initiative_milestones_milestone
            ON initiative_milestones(milestone_id);
        -- One contract per active goal. Structural backfill only: it invents no
        -- verification text and infers no links.
        INSERT INTO project_goal_contracts(goal_id, outcome, status, updated_at)
            SELECT goal_id, title, 'active', updated_at
            FROM project_goals WHERE archived_at IS NULL;
        """,
        downgrade_sql="""
        DROP INDEX IF EXISTS idx_initiative_milestones_milestone;
        DROP INDEX IF EXISTS idx_objective_deliveries_initiative;
        DROP TABLE IF EXISTS initiative_milestones;
        DROP TABLE IF EXISTS project_objective_deliveries;
        DROP TABLE IF EXISTS project_goal_contracts;
        """,
    ),
    # Batch E (notifications): resolved state + per-channel settings.
    # P took v32-v34; R2 took v35 at the integration merge; E renumbered
    # 35 -> 36 at merge time (contents unchanged; never edit a merged
    # migration).
    Migration(
        version=36,
        name="notification resolution state and app-wide notification policy",
        upgrade_sql="""
        ALTER TABLE notifications ADD COLUMN acked_by TEXT;
        ALTER TABLE notifications ADD COLUMN resolved_at TEXT;
        ALTER TABLE notifications ADD COLUMN resolved_by TEXT;
        ALTER TABLE notifications ADD COLUMN resolution TEXT CHECK (resolution IN ('manual','auto'));
        ALTER TABLE notifications ADD COLUMN resolution_note TEXT NOT NULL DEFAULT '';
        ALTER TABLE notifications ADD COLUMN popup_shown_at TEXT;
        ALTER TABLE notifications ADD COLUMN ref TEXT;
        CREATE INDEX IF NOT EXISTS idx_notifications_open
            ON notifications(project_id, resolved_at, created_at DESC);
        CREATE TABLE IF NOT EXISTS dockyard_app_settings (
            key        TEXT PRIMARY KEY,
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        );
        """,
        downgrade_sql="""
        DROP INDEX IF EXISTS idx_notifications_open;
        DROP TABLE IF EXISTS dockyard_app_settings;
        ALTER TABLE notifications DROP COLUMN ref;
        ALTER TABLE notifications DROP COLUMN popup_shown_at;
        ALTER TABLE notifications DROP COLUMN resolution_note;
        ALTER TABLE notifications DROP COLUMN resolution;
        ALTER TABLE notifications DROP COLUMN resolved_by;
        ALTER TABLE notifications DROP COLUMN resolved_at;
        ALTER TABLE notifications DROP COLUMN acked_by;
        """,
    ),
]


# Sahil 05/10 (demo feedback g): project content takes MP4 and WebM videos up to
# 25 MB (other files keep their 5 MB limit, enforced by the service). SQLite
# cannot change a CHECK in place, so the table is rebuilt exactly as v24 did:
# every row and column is copied unchanged. The undo is v24's rebuild, word for
# word: it restores the exact table v24 built (the schema guard compares
# definitions) and, by that table's CHECK, refuses while any video row exists
# rather than dropping it.
MIGRATIONS.append(Migration(
    version=37,
    name="project content accepts MP4 and WebM videos up to 25 MB",
    upgrade_sql="""
        CREATE TABLE project_content_v37 (
            content_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            stored_path TEXT NOT NULL,
            media_type TEXT NOT NULL CHECK (media_type IN (
                'text/plain','text/markdown','application/pdf',
                'image/png','image/jpeg','image/webp',
                'video/mp4','video/webm')),
            size_bytes INTEGER NOT NULL CHECK (size_bytes BETWEEN 1 AND 26214400),
            sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
            uploaded_by TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            archived_at TEXT,
            archived_by TEXT,
            removal_state TEXT NOT NULL DEFAULT 'active'
                CHECK (removal_state IN ('active','pending','quarantined','file_removed')),
            file_dev INTEGER,
            file_ino INTEGER,
            removed_at TEXT,
            removed_by TEXT,
            UNIQUE(project_id, stored_path)
        );
        INSERT INTO project_content_v37(
            content_id, project_id, filename, stored_path, media_type,
            size_bytes, sha256, uploaded_by, uploaded_at, archived_at,
            archived_by, removal_state, file_dev, file_ino, removed_at, removed_by
        )
        SELECT content_id, project_id, filename, stored_path, media_type,
               size_bytes, sha256, uploaded_by, uploaded_at, archived_at,
               archived_by, removal_state, file_dev, file_ino, removed_at, removed_by
        FROM project_content;
        DROP TABLE project_content;
        ALTER TABLE project_content_v37 RENAME TO project_content;
        CREATE INDEX idx_project_content_project_time
            ON project_content(project_id, uploaded_at DESC);
        """,
    downgrade_sql=next(m.upgrade_sql for m in MIGRATIONS if m.version == 24),
))


# v38 (checks round 1, Sahil 08/10 pick 1b = A): project memory. The original
# project_knowledge table (v1) was never wired: no callers, no routes, no rows in
# the real database. It is rebuilt as the store for each project's memory: a closed
# list of kinds (fact, decision, rule), text the same length the service allows,
# archive instead of delete, and edit history through supersedes_id with ONE
# successor per entry (two edits of the same entry cannot both win). Old rows come
# through: decisions stay decisions; findings and incidents are facts. Migrations
# run with foreign keys off (Store.migrate), so the self-reference survives the
# rename. The downgrade rebuilds the v1 shape: rules go back as decisions and
# archived entries lose the archive mark.
MIGRATIONS.append(Migration(
    version=38,
    name="project memory: facts, decisions and rules per project",
    upgrade_sql="""
        CREATE TABLE project_knowledge_v38 (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            kind          TEXT NOT NULL CHECK (kind IN ('fact','decision','rule')),
            text          TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 500),
            source        TEXT NOT NULL,
            supersedes_id INTEGER REFERENCES project_knowledge(id),
            created_by    TEXT NOT NULL,
            created_at    TEXT NOT NULL,
            archived_at   TEXT,
            archived_by   TEXT
        );
        INSERT INTO project_knowledge_v38(
            id, project_id, kind, text, source, supersedes_id, created_by, created_at
        )
        SELECT id, project_id,
               CASE type WHEN 'decision' THEN 'decision' ELSE 'fact' END,
               substr(trim(statement), 1, 500), source, supersedes_id, source, created_at
        FROM project_knowledge
        WHERE length(trim(statement)) > 0;
        DROP TABLE project_knowledge;
        ALTER TABLE project_knowledge_v38 RENAME TO project_knowledge;
        CREATE INDEX idx_project_knowledge_project
            ON project_knowledge(project_id, archived_at, kind);
        CREATE UNIQUE INDEX idx_project_knowledge_one_successor
            ON project_knowledge(supersedes_id) WHERE supersedes_id IS NOT NULL;
        """,
    downgrade_sql="""
        DROP INDEX IF EXISTS idx_project_knowledge_one_successor;
        DROP INDEX IF EXISTS idx_project_knowledge_project;
        CREATE TABLE project_knowledge_v1 (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            type        TEXT NOT NULL CHECK (type IN ('decision','finding','incident')),
            statement   TEXT NOT NULL,
            source      TEXT NOT NULL,
            confidence  REAL NOT NULL DEFAULT 0.5,
            supersedes_id INTEGER REFERENCES project_knowledge(id),
            created_at  TEXT NOT NULL
        );
        INSERT INTO project_knowledge_v1(id, project_id, type, statement, source, supersedes_id, created_at)
        SELECT id, project_id,
               CASE kind WHEN 'fact' THEN 'finding' ELSE 'decision' END,
               text, source, supersedes_id, created_at
        FROM project_knowledge;
        DROP TABLE project_knowledge;
        ALTER TABLE project_knowledge_v1 RENAME TO project_knowledge;
        """,
))


# v39 (checks round 1, Sahil 08/10 pick 1a = A): chat links. Project Stewardship's Chat
# button opens a fresh Desktop chat with one of the project's bots, but a plugin
# cannot learn that chat's id (Desktop saves a chat on its first message). So
# the button records a one-time link here (bot, project, expiry); the first
# message of a new Desktop chat with that bot claims it (bot_context.py) and the
# chat then gets the project's memory. One chat per link: session_id is unique.
MIGRATIONS.append(Migration(
    version=39,
    name="chat links: a new Desktop chat with a project bot carries the project",
    upgrade_sql="""
        CREATE TABLE IF NOT EXISTS project_chat_links (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            profile     TEXT NOT NULL,
            created_by  TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            expires_at  TEXT NOT NULL,
            session_id  TEXT UNIQUE,
            claimed_at  TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_project_chat_links_open
            ON project_chat_links(profile, expires_at) WHERE session_id IS NULL;
        """,
    downgrade_sql="""
        DROP INDEX IF EXISTS idx_project_chat_links_open;
        DROP TABLE IF EXISTS project_chat_links;
        """,
))


# v40 (checks round 1, Sahil 08/10 pick 2 = A): Discord alerts. Each alert is
# posted to Discord at most once; this mark records when it was handed to the
# Discord job (events/discord_alerts.py). A separate column, so the in-app and
# pop-up marks keep their meaning.
MIGRATIONS.append(Migration(
    version=40,
    name="Discord alerts: each alert goes to Discord once",
    upgrade_sql="""
        ALTER TABLE notifications ADD COLUMN discord_sent_at TEXT;
        """,
    downgrade_sql="""
        ALTER TABLE notifications DROP COLUMN discord_sent_at;
        """,
))

# v41 (owner decision 10/10/2026: Archive hides a project; Restore brings it
# back exactly). Archive switches a project off while it is archived; this
# remembers whether it was on, so Restore can put back exactly that. NULL means
# the archive was made before v41 (restore then switches it on, as it always
# did). Phase and pause time are never touched by Archive, so they need no copy.
MIGRATIONS.append(Migration(
    version=41,
    name="Archive remembers whether the project was switched on",
    upgrade_sql="""
        ALTER TABLE project_stewardship ADD COLUMN archived_prior_enabled INTEGER;
        """,
    downgrade_sql="""
        ALTER TABLE project_stewardship DROP COLUMN archived_prior_enabled;
        """,
))


# v42 (Batch L, owner decision 11/10/2026: the delivery ladder). The ladder is
# a strict one-parent-per-level chain: a task has ONE goal, a goal ONE objective,
# an objective ONE milestone, a milestone ONE initiative. Every item with no
# parent is allowed and shown as "Not placed yet". The 0.4.0 link tables
# (project_objective_goals, project_objective_deliveries, initiative_milestones,
# dockyard_milestone_items) are LEFT UNTOUCHED as read-only history so the
# downgrade restores the pre-upgrade v41 content byte-for-byte. The code stops
# reading and writing those tables. A downgrade drops v42-only ladder links and
# check evidence, so operators must export/backup before downgrading.
#
# Conversion (D-L4): convert what maps unambiguously, record the rest in
# roadmap_unplaced for the user to place by hand. Nothing is guessed from
# titles or shared work.
MIGRATIONS.append(Migration(
    version=42,
    name="delivery ladder: one-parent chain task-goal-objective-milestone-initiative",
    upgrade_sql="""
        -- Parent columns, all nullable (an item may be "Not placed yet").
        ALTER TABLE project_goals ADD COLUMN objective_id
            INTEGER REFERENCES project_objectives(id) ON DELETE SET NULL;
        ALTER TABLE project_objectives ADD COLUMN milestone_id
            INTEGER REFERENCES dockyard_milestones(id) ON DELETE SET NULL;
        ALTER TABLE dockyard_milestones ADD COLUMN initiative_ref
            TEXT REFERENCES project_initiatives(ref) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS idx_project_goals_objective
            ON project_goals(objective_id);
        CREATE INDEX IF NOT EXISTS idx_project_objectives_milestone
            ON project_objectives(milestone_id);
        CREATE INDEX IF NOT EXISTS idx_dockyard_milestones_initiative
            ON dockyard_milestones(initiative_ref);

        -- A task has ONE goal (was: a milestone had many items).
        CREATE TABLE IF NOT EXISTS goal_tasks (
            item_ref   TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            goal_id    TEXT NOT NULL REFERENCES project_goals(goal_id) ON DELETE CASCADE,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_goal_tasks_goal ON goal_tasks(goal_id);

        -- A goal's optional check. Row presence means enabled; the shape and
        -- evidence window match objective checks, while evaluations remain
        -- separate from legacy project-health scoring.
        CREATE TABLE IF NOT EXISTS goal_checks (
            goal_id        TEXT PRIMARY KEY REFERENCES project_goals(goal_id) ON DELETE CASCADE,
            evaluator_type TEXT NOT NULL CHECK (evaluator_type IN ('manual','command','integration')),
            target         TEXT NOT NULL,
            command_json   TEXT,
            integration    TEXT,
            window         TEXT NOT NULL DEFAULT '30d',
            created_at     TEXT NOT NULL,
            updated_at     TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS goal_check_evaluations (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id    TEXT NOT NULL REFERENCES project_stewardship(project_id) ON DELETE CASCADE,
            goal_id       TEXT NOT NULL REFERENCES project_goals(goal_id) ON DELETE CASCADE,
            passed        INTEGER NOT NULL CHECK (passed IN (0,1)),
            measured      REAL,
            target_met    INTEGER NOT NULL CHECK (target_met IN (0,1)),
            state         TEXT NOT NULL,
            detail        TEXT NOT NULL DEFAULT '',
            evidence_json TEXT NOT NULL DEFAULT '{}',
            source        TEXT NOT NULL,
            actor         TEXT NOT NULL,
            interface     TEXT NOT NULL,
            recorded_at   TEXT NOT NULL,
            expires_at    TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_goal_check_evaluation_time
            ON goal_check_evaluations(project_id, goal_id, recorded_at DESC);

        -- Items that could not be converted unambiguously; the user places or
        -- dismisses each. old_links_json preserves the 0.4.0 links verbatim.
        CREATE TABLE IF NOT EXISTS roadmap_unplaced (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id     TEXT NOT NULL,
            kind           TEXT NOT NULL CHECK (kind IN ('goal','objective','milestone','task')),
            item_id        TEXT NOT NULL,
            reason         TEXT NOT NULL,
            old_links_json TEXT NOT NULL,
            created_at     TEXT NOT NULL,
            resolved_at    TEXT,
            resolved_by    TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_roadmap_unplaced_open
            ON roadmap_unplaced(project_id, kind) WHERE resolved_at IS NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_roadmap_unplaced_one_open
            ON roadmap_unplaced(project_id, kind, item_id) WHERE resolved_at IS NULL;

        -- CONVERSION ---------------------------------------------------- //
        -- 1) objective -> goal: goal.objective_id = its single objective.
        UPDATE project_goals SET objective_id = (
            SELECT og.objective_id FROM project_objective_goals og
            WHERE og.goal_id = project_goals.goal_id)
        WHERE (SELECT COUNT(*) FROM project_objective_goals og
               WHERE og.goal_id = project_goals.goal_id) = 1;
        -- 1b) a goal with 2+ objectives: needs placing (list every old objective).
        INSERT INTO roadmap_unplaced(project_id, kind, item_id, reason, old_links_json, created_at)
        SELECT g.project_id, 'goal', g.goal_id, 'goal had multiple objectives',
               (SELECT json_group_array(og.objective_id) FROM project_objective_goals og
                WHERE og.goal_id = g.goal_id),
               g.updated_at
        FROM project_goals g
        WHERE (SELECT COUNT(*) FROM project_objective_goals og
               WHERE og.goal_id = g.goal_id) > 1;

        -- 2) objective -> milestone: objective.milestone_id = the milestone of
        --    the initiative it links to, when the objective links to exactly
        --    one initiative and that initiative has exactly one 'delivers'
        --    milestone.
        UPDATE project_objectives SET milestone_id = (
            SELECT im.milestone_id FROM project_objective_deliveries od
            JOIN initiative_milestones im
              ON im.initiative_ref = od.initiative_ref AND im.relationship = 'delivers'
            WHERE od.objective_id = project_objectives.id
              AND (SELECT COUNT(*) FROM project_objective_deliveries d2
                   WHERE d2.objective_id = project_objectives.id) = 1
              AND (SELECT COUNT(*) FROM initiative_milestones im2
                   WHERE im2.initiative_ref = od.initiative_ref
                     AND im2.relationship = 'delivers') = 1)
        WHERE (SELECT COUNT(*) FROM project_objective_deliveries d
               WHERE d.objective_id = project_objectives.id) = 1;
        -- 2b) objectives whose initiative link does not map: needs placing.
        INSERT INTO roadmap_unplaced(project_id, kind, item_id, reason, old_links_json, created_at)
        SELECT o.project_id, 'objective', CAST(o.id AS TEXT),
               'objective initiative link did not map to one milestone',
               (SELECT json_group_array(json_array(
                   od.initiative_ref, od.relationship))
                FROM project_objective_deliveries od WHERE od.objective_id = o.id),
               COALESCE((SELECT MIN(od.created_at) FROM project_objective_deliveries od
                         WHERE od.objective_id = o.id), '')
        FROM project_objectives o
        WHERE (SELECT COUNT(*) FROM project_objective_deliveries d
               WHERE d.objective_id = o.id) > 0
          AND o.milestone_id IS NULL;

        -- 3) milestone -> initiative: milestone.initiative_ref = its only old
        --    initiative link, provided that link is 'delivers'. A milestone
        --    with any second link (including depends_on) needs manual placing.
        UPDATE dockyard_milestones SET initiative_ref = (
            SELECT im.initiative_ref FROM initiative_milestones im
            WHERE im.milestone_id = dockyard_milestones.id
              AND im.relationship = 'delivers')
        WHERE (SELECT COUNT(*) FROM initiative_milestones im
               WHERE im.milestone_id = dockyard_milestones.id) = 1
          AND (SELECT im.relationship FROM initiative_milestones im
               WHERE im.milestone_id = dockyard_milestones.id) = 'delivers';
        -- 3b) milestones under several initiatives, or depends_on only: needs placing.
        INSERT INTO roadmap_unplaced(project_id, kind, item_id, reason, old_links_json, created_at)
        SELECT m.project_id, 'milestone', CAST(m.id AS TEXT),
               'milestone initiative link did not map',
               (SELECT json_group_array(json_array(
                   im.initiative_ref, im.relationship))
                FROM initiative_milestones im WHERE im.milestone_id = m.id),
               m.created_at
        FROM dockyard_milestones m
        WHERE (SELECT COUNT(*) FROM initiative_milestones im
               WHERE im.milestone_id = m.id) > 0
          AND m.initiative_ref IS NULL;

        -- 4) milestone -> tasks. Classify every legacy link for a task before
        --    inserting. A task converts only when every old milestone maps via
        --    populated v42 parent columns to the same single goal. Duplicate or
        --    mixed candidates become one Needs placing row with all old links.
        WITH task_links AS (
            SELECT mi.item_ref, m.project_id, mi.milestone_id, m.created_at,
                   CASE
                     WHEN (SELECT COUNT(*) FROM project_objectives o
                           WHERE o.milestone_id = m.id) = 1
                      AND (SELECT COUNT(*) FROM project_goals g
                           JOIN project_objectives o ON o.id = g.objective_id
                           WHERE o.milestone_id = m.id) = 1
                     THEN (SELECT g.goal_id FROM project_goals g
                           JOIN project_objectives o ON o.id = g.objective_id
                           WHERE o.milestone_id = m.id)
                   END AS candidate_goal
            FROM dockyard_milestone_items mi
            JOIN dockyard_milestones m ON m.id = mi.milestone_id
        ), classified AS (
            SELECT item_ref, project_id, MIN(created_at) AS created_at,
                   COUNT(*) AS link_count,
                   COUNT(candidate_goal) AS eligible_count,
                   COUNT(DISTINCT candidate_goal) AS goal_count,
                   MIN(candidate_goal) AS goal_id
            FROM task_links
            GROUP BY item_ref, project_id
        )
        INSERT INTO goal_tasks(item_ref, project_id, goal_id, created_at)
        SELECT item_ref, project_id, goal_id, created_at
        FROM classified
        WHERE eligible_count = link_count AND goal_count = 1;

        WITH task_links AS (
            SELECT mi.item_ref, m.project_id, mi.milestone_id, m.created_at,
                   CASE
                     WHEN (SELECT COUNT(*) FROM project_objectives o
                           WHERE o.milestone_id = m.id) = 1
                      AND (SELECT COUNT(*) FROM project_goals g
                           JOIN project_objectives o ON o.id = g.objective_id
                           WHERE o.milestone_id = m.id) = 1
                     THEN (SELECT g.goal_id FROM project_goals g
                           JOIN project_objectives o ON o.id = g.objective_id
                           WHERE o.milestone_id = m.id)
                   END AS candidate_goal
            FROM dockyard_milestone_items mi
            JOIN dockyard_milestones m ON m.id = mi.milestone_id
        ), classified AS (
            SELECT item_ref, project_id, MIN(created_at) AS created_at,
                   COUNT(*) AS link_count,
                   COUNT(candidate_goal) AS eligible_count,
                   COUNT(DISTINCT candidate_goal) AS goal_count,
                   json_group_array(json_object(
                       'milestone_id', milestone_id,
                       'candidate_goal_id', candidate_goal)) AS old_links_json
            FROM task_links
            GROUP BY item_ref, project_id
        )
        INSERT INTO roadmap_unplaced(
            project_id, kind, item_id, reason, old_links_json, created_at)
        SELECT project_id, 'task', item_ref,
               'task milestone links did not map to one goal',
               old_links_json, created_at
        FROM classified
        WHERE eligible_count <> link_count OR goal_count <> 1;
        """,
    downgrade_sql="""
        DROP INDEX IF EXISTS idx_roadmap_unplaced_one_open;
        DROP INDEX IF EXISTS idx_roadmap_unplaced_open;
        DROP TABLE IF EXISTS roadmap_unplaced;
        DROP INDEX IF EXISTS idx_goal_check_evaluation_time;
        DROP TABLE IF EXISTS goal_check_evaluations;
        DROP TABLE IF EXISTS goal_checks;
        DROP INDEX IF EXISTS idx_goal_tasks_goal;
        DROP TABLE IF EXISTS goal_tasks;
        DROP INDEX IF EXISTS idx_dockyard_milestones_initiative;
        DROP INDEX IF EXISTS idx_project_objectives_milestone;
        DROP INDEX IF EXISTS idx_project_goals_objective;
        ALTER TABLE dockyard_milestones DROP COLUMN initiative_ref;
        ALTER TABLE project_objectives DROP COLUMN milestone_id;
        ALTER TABLE project_goals DROP COLUMN objective_id;
        """,
))


# v43 (Batch L, owner decision 12/10/2026: waivers — "no longer required").
# A person may remove a child from a requirement without deleting it: the child
# keeps its history, stays visible on the roadmap, and stops blocking its
# parent, which counts it as satisfied. One live waiver per item per project;
# clearing a waiver restores the item to the chain exactly as it was. The
# reason is required and the action is audited, so a waived branch always names
# the person and their words.
MIGRATIONS.append(Migration(
    version=43,
    name="ladder waivers: a person marks an item no longer required",
    upgrade_sql="""
        CREATE TABLE IF NOT EXISTS ladder_waivers (
            project_id TEXT NOT NULL,
            kind       TEXT NOT NULL CHECK (kind IN ('task','goal','objective','milestone')),
            item_id    TEXT NOT NULL,
            reason     TEXT NOT NULL,
            waived_by  TEXT NOT NULL,
            waived_at  TEXT NOT NULL,
            cleared_by TEXT,
            cleared_at TEXT,
            PRIMARY KEY (project_id, kind, item_id)
        );
        CREATE INDEX IF NOT EXISTS idx_ladder_waivers_live
            ON ladder_waivers(project_id, kind) WHERE cleared_at IS NULL;
        """,
    downgrade_sql="""
        DROP INDEX IF EXISTS idx_ladder_waivers_live;
        DROP TABLE IF EXISTS ladder_waivers;
        """,
))


# v44 (owner decision 27/12/2026: the daily check). Once a day every GitHub
# project the user watches is looked at, and the app speaks up only when
# something changed. These tables stand on their own: a watched project is an
# address on GitHub and need not be a Stewardship project. Settings live in
# dockyard_app_settings under "daily_check".
MIGRATIONS.append(Migration(
    version=44,
    name="daily check: watched GitHub projects, their problems, one row a day",
    upgrade_sql="""
        -- looked_json: the checks that the last look covered in a project.
        CREATE TABLE IF NOT EXISTS daily_projects (
            repo       TEXT PRIMARY KEY,
            watched    INTEGER NOT NULL DEFAULT 0 CHECK (watched IN (0,1)),
            info_json  TEXT NOT NULL DEFAULT '{}',
            skip_json  TEXT NOT NULL DEFAULT '[]',
            looked_json TEXT NOT NULL DEFAULT '[]',
            added_at   TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        -- One row per problem, from the day it was first reported until the day
        -- it closed. A problem that comes back is a new row. With returns=1 a
        -- setting closed it and nobody has looked since, so it comes back with
        -- that setting.
        CREATE TABLE IF NOT EXISTS daily_problems (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            key           TEXT NOT NULL,
            repo          TEXT,
            kind          TEXT NOT NULL CHECK (kind IN ('build','reply','account','own')),
            since         TEXT NOT NULL,
            first_day     TEXT NOT NULL,
            last_day      TEXT NOT NULL,
            closed_day    TEXT,
            closed_why    TEXT CHECK (closed_why IN ('passed','removed','setting')),
            returns       INTEGER NOT NULL DEFAULT 0 CHECK (returns IN (0,1)),
            facts_json    TEXT NOT NULL,
            aside         TEXT CHECK (aside IN ('quiet','week','never')),
            aside_until   TEXT,
            aside_by      TEXT,
            task_json     TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_daily_problems_open
            ON daily_problems(key) WHERE closed_day IS NULL;
        CREATE INDEX IF NOT EXISTS idx_daily_problems_days
            ON daily_problems(first_day, closed_day);

        -- What was known about a problem on the days that changed it, so that
        -- an earlier day can be shown as it was then.
        CREATE TABLE IF NOT EXISTS daily_facts (
            problem_id INTEGER NOT NULL,
            day        TEXT NOT NULL,
            since      TEXT NOT NULL,
            facts_json TEXT NOT NULL,
            PRIMARY KEY (problem_id, day)
        );

        -- What was told again about a problem that is not new: its week aside is
        -- over, or (with the text) its task is done and it is still wrong.
        CREATE TABLE IF NOT EXISTS daily_told (
            problem_id INTEGER NOT NULL,
            day        TEXT NOT NULL,
            text       TEXT,
            PRIMARY KEY (problem_id, day)
        );

        -- state, started_at, finished_at and error_json are about the newest
        -- attempt; done_at, projects and untested_json about the last one that
        -- worked, which a later attempt never erases.
        CREATE TABLE IF NOT EXISTS daily_runs (
            day           TEXT PRIMARY KEY,
            state         TEXT NOT NULL CHECK (state IN ('running','done','failed','looked_back')),
            started_at    TEXT NOT NULL,
            finished_at   TEXT,
            done_at       TEXT,
            projects      INTEGER NOT NULL DEFAULT 0,
            progress_json TEXT NOT NULL DEFAULT '{}',
            untested_json TEXT NOT NULL DEFAULT '[]',
            error_json    TEXT
        );
        """,
    downgrade_sql="""
        DROP TABLE IF EXISTS daily_runs;
        DROP TABLE IF EXISTS daily_told;
        DROP TABLE IF EXISTS daily_facts;
        DROP INDEX IF EXISTS idx_daily_problems_days;
        DROP INDEX IF EXISTS idx_daily_problems_open;
        DROP TABLE IF EXISTS daily_problems;
        DROP TABLE IF EXISTS daily_projects;
        DELETE FROM dockyard_app_settings WHERE key='daily_check';
        """,
))


# v45 (owner decision 27/12/2026: "Your own checks"). One command a person
# allowed for one watched project, run in the project's folder on this computer
# with the daily check. copy_of is what the project was called when the folder
# was allowed; the copy keeps that name when GitHub gets a new one. started_at
# marks the one that runs now, last_at and last_good are about its runs, and
# trouble says why it could not run at all.
MIGRATIONS.append(Migration(
    version=45,
    name="daily check: a project's own check",
    upgrade_sql="""
        CREATE TABLE IF NOT EXISTS daily_own_checks (
            repo         TEXT PRIMARY KEY,
            folder       TEXT NOT NULL,
            copy_of      TEXT NOT NULL,
            command_json TEXT NOT NULL,
            version      TEXT NOT NULL,
            added_by     TEXT NOT NULL,
            added_at     TEXT NOT NULL,
            started_at   TEXT,
            last_at      TEXT,
            last_ok      INTEGER CHECK (last_ok IN (0,1)),
            last_good    TEXT,
            trouble      TEXT
        );
        """,
    downgrade_sql="DROP TABLE IF EXISTS daily_own_checks;",
))
