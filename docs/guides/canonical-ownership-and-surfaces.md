# Who owns what, and what each surface supports

Hermes owns projects, tasks and profiles. Project Stewardship keeps its own records beside them and never makes a second copy of theirs.

## 1. Who owns what

| Record / capability | Canonical owner | Stewardship's relationship |
|---|---|---|
| Project identity, repository path, board binding | Hermes Projects | Reads and references; never a second project registry |
| Tasks, epics, status, claims, assignments, dependencies, hierarchy | Hermes Kanban | Reads and writes only through the versioned host contract; no second work store |
| Profile existence and profile creation | Hermes Profiles | Discovers profiles; a bot row or member row never creates authority to claim a profile exists |
| Project membership, project roles, exactly-one-lead | Stewardship | Authoritative |
| Mission, goals, objectives, milestones, workflow definitions/versions/runs, supporting (managed) content, audit history | Stewardship | Authoritative |
| Autonomy policy, approval state, evidence, rankings, saved views | Stewardship | Authoritative |
| Bot registry, groups, workload/A2A display metadata | Stewardship | Display/coordination metadata; **enriches** display only |

Two rules follow:

1. Stewardship must never treat its bot registry or member table as the source
   of Hermes profile existence.
2. Stewardship must never claim cross-database atomicity. Stewardship and
   canonical Hermes Kanban do not share a transaction; membership stays
   `departure_pending` until canonical readback proves every eligible assignment
   outcome (`src/hermes_project_stewardship/persistence/transfer.py`, module
   docstring).

## 2. Storage, process and profile scope

- Stewardship keeps its own SQLite (WAL) database. It does not extend or edit
  core `projects.db`.
- Database selection precedence is documented in `docs/RUNTIME-STATE.md`:
  explicit `db_path`/`--db`, then `STEWARD_DB_PATH`, then legacy
  `DOCKYARD_PLUGIN_DB`, then `<Hermes home>/plugin-data/hermes-dockyard/dockyard.db`,
  where the Hermes home is Hermes' own active home (the session's profile, else
  `HERMES_HOME`, else Hermes' platform default).
- Managed project content lives beside the database at
  `<database parent>/project-content`, created mode 0700
  (`persistence/service.py::_content_root`). It is **not** inside the export
  archive — see `docs/guides/migration-backup-recovery.md`.
- Per-turn work (the project-memory hook, a bot's store lookup) follows the
  profile Hermes binds for that turn, so one multiplexed Desktop/TUI process
  serves each profile from its own home without writing `HERMES_HOME`.
- One plugin process belongs to one `HERMES_HOME`. Another home needs a process of
  its own, which is what `stewardctl ... --hermes-home` starts.
- Hermes profile identity in this release is the exact profile slug within one
  `HERMES_HOME`.

## 3. Authority model

Saying who did something is not the same as being allowed to do it.

- Privileged operations require a **verified principal** supplied by the API
  middleware, not a request field
  (`api/server.py::_membership_authority`).
- Capabilities are composed server-side and are never granted by payload:
  a verified human principal receives the capability set; a shared/agent
  principal carries default denial. Missing principal ⇒ fail closed with an
  explicit error, not a permissive default.
- Capabilities (`domain/constants.py::Capability`): `membership_admin`,
  `lead_transfer`, `bulk_reassignment`, `project_archive`,
  `managed_file_removal`.
- Request-supplied actor strings and `DOCKYARD_ACTOR_ID` are recorded as
  attribution only. They are not authority.
- Approval/rejection of initiatives is deliberately not exposed as a model
  tool (`plugin.py` comment: approval stays on authenticated RPC/dashboard and
  permission-bound gateway adapters).

## 4. What each surface supports

| Surface | What it is | What it supports |
|---|---|---|
| Desktop plugin | `hermes_dockyard_plugin/desktop/plugin.js`, generated from the hand-edited `hermes_dockyard_plugin/desktop/src/` modules by `hermes_dockyard_plugin/desktop/build.mjs`; id `hermes-project-stewardship`, route `/dockyard`, sidebar nav, command-palette entry | The **complete** management surface. The committed file is one ESM bundle that imports only the Hermes SDK and React. |
| Dashboard (Hermes dashboard plugin) | `hermes_dockyard_plugin/dashboard/manifest.json` (name `hermes-project-stewardship`, `api: plugin_api.py`, `entry: dist/index.js`). Hermes reads the top-level `dashboard/`: the dashboard build publishes the manifest and the files it names there as regular files (never a symlink, which Git for Windows checks out as a text file), and `tests/test_published_dashboard.py` fails when that copy drifts from the source | A documented subset of the same backend contracts: portfolio/dashboard/inbox/notifications, project/team/work-item views, objectives/evidence, goals, milestones, workflows, content and report routes exposed by `plugin_api.py`; Desktop remains the complete management surface. The dashboard proxy speaks to the backend with a private credential of its own, once Hermes has checked who is signed in. The signed-in Hermes user holds `project_archive` unless `STEWARD_RPC_CAPABILITIES` says otherwise (since 0.6.0); membership, lead, bulk and file-removal writes require that setting to name them, and an empty setting or a shared-token grant remains denied. |
| RPC API | FastAPI app, prefix `/stewardship/v1` (`api/server.py`); bearer token when `STEWARD_RPC_TOKEN` is set; `/healthz` open; mutating routes rate-limited | Supported; standalone mode fails closed without a token (`docs/api.md`). |
| CLI (`stewardctl`) | `cli/app.py`: project lifecycle/status/archive/restore, team member listing, transfer list/retry with explicit Hermes home, content removal with explicit confirmation, objectives, health, initiatives, cycles, audit, export and restore | Supported for these commands. Transfer retry is bound to the supplied Hermes home and canonical project/board adapter; unavailable or incomplete host contracts fail closed. |
| Hermes CLI namespace | `plugin.py::register` → `register_cli_command(name="stewardship")` | Registration only; it delegates to `stewardctl`. |
| Model tools | toolset `project-stewardship`: `steward_status`, `steward_run_cycle`, `steward_propose_initiative` | Supported. No approval tool by design. |
| Slash commands | `project-status`, `project-initiatives`, `project-pause`, `project-reconcile` (`plugin.py::_slash_routes`) | Supported. Reads, pause and reconciliation; nothing destructive. |
| Skill | `skill/project-stewardship/SKILL.md` (behaviour layer, owns no state) | Supported. |
| Gateway / messaging | `gateway/` handler with per-sender permission binding; commands `status`, `health`, `initiatives` (read), `approve`, `reject` (`can_approve`), `run` (`can_trigger`) | Only these commands. Membership, archive and managed content are **not** gateway operations, and there are no deep links. |
| TUI | — | No project-management controls. |

What each surface can do in detail: [supported surfaces](../surfaces/supported-surfaces.md).
