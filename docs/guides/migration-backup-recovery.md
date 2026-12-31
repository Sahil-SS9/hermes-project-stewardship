# Backup, migration and recovery

## Content restore and inode rebinding

The database export now uses manifest version 2 and includes active managed
content under `content/`, with a per-file project/content ID, relative path,
size and SHA-256. Restore validates the database and every content entry before
rebinding the restored file's device/inode identity in the restored database.
Only active records are restored; removed or quarantined records are not
resurrected. The destination database and `project-content/` root must be fresh.
Tampered, missing, substituted, symlinked, traversing or database-inconsistent
entries fail closed before the restored content is activated.

Manifest version 1 archives remain database-only legacy inputs. They restore
metadata but do not claim complete managed-content lifecycle recovery.

## 1. Three different things, never interchangeable

| Mechanism | What it protects | What it cannot do |
|---|---|---|
| **Database rollback** (select the preserved previous database + previous code, or the isolated-runner rollback) | The Stewardship SQLite database and its schema/rows | Cannot undo a truncated managed file, and cannot be done by downgrading a schema in place |
| **File truncation** (`remove_project_content`) | — | **Irreversible.** Truncating the verified inode to zero bytes is not recoverable from a database backup; only a backup of the filesystem content can restore it, and only if taken before removal |
| **Backup restoration** (`stewardctl export` → `stewardctl restore`) | A consistent, versioned copy of the Stewardship database; v2 archives include the active managed content as it was at export time | v1 archives are database-only; content added after the export, and canonical Hermes Projects/Kanban/Profiles state, are never restored by `stewardctl restore` |

## 2. Database export and restore

```bash
stewardctl --db /abs/path/stewardship.db export --output /abs/new-archive-dir
stewardctl restore --archive /abs/archive-dir --target /abs/new-restored.db
```

`persistence/backup.py`:

- Export uses SQLite's online backup API into a temporary directory, runs
  `PRAGMA integrity_check`, records `manifest_version`, `created_at`,
  `schema_version`, database byte size and SHA-256, then moves the directory
  into place atomically. The database file is mode 0600 and the archive
  directory 0700.
- The export refuses an existing destination path, a non-directory parent and a
  symlinked parent.
- Restore refuses: a symlinked/non-directory archive, a missing or symlinked
  manifest, an unsupported manifest version, absolute or `..` database paths,
  any symlink along the archive path, a checksum mismatch, a byte-size
  mismatch, a pre-existing target, a non-directory target parent, and a
  database whose integrity or `schema_version` does not match the manifest.
  Manifest v2 archives additionally require the archived managed-content
  records to match the snapshot's active `project_content` rows exactly.

Honest limits to state alongside it:

- **The archive v2 covers the database plus active managed content.** Since
  the versioned manifest gained v2, `stewardctl export` also archives the
  active `project-content` rows and `stewardctl restore` writes them to
  `<restored database parent>/project-content`, re-deriving the recorded
  device/inode identity. Restore accepts older v1 archives but treats them as
  database-only, and a v2 archive whose active content rows disagree with the
  manifest is refused. Managed content created *after* an export is not in
  that archive (R-B1's fix makes the manifest match its snapshot; later work
  belongs to the next export). Canonical Hermes Projects/Kanban/Profiles
  state remains outside every archive. Do not present `stewardctl export` as
  a canonical-Hermes backup, and note that a v1 archive still leaves managed
  content to be backed up separately.
- Export/restore does not touch canonical Hermes Projects, Kanban, Profiles or
  repository state. Those have their own owners and their own backups.
- Copying a live `.db` file without its WAL sidecars is not a valid backup
  (`docs/RUNTIME-STATE.md` says the same, in the context of legacy-database
  triage).

## 3. Schema migration

- Migrations are forward-only, numbered, and applied on open
  (`persistence/migrations.py`). A newer-than-supported schema fails closed
  rather than being used.
- There is no in-place production downgrade. Rollback means pairing the
  preserved previous database with the previous code
  (`docs/RUNTIME-STATE.md` §Existing installations).
- Pre-upgrade snapshot is mandatory before any upgrade that changes schema; the
  snapshot must be verified (manifest integrity plus a restore into a separate
  temporary path) before cutover.
- **0.3.0 → 0.4.0** (schema 17 → 40; rehearsed with 0.3.0's own code against
  0.4.0, every row kept): export with 0.3.0
  (`stewardctl --db <db> export --output <folder>`), then open the database with
  0.4.0. To go back, restore that export with 0.3.0
  (`stewardctl restore --archive <folder> --target <new.db>`) and point 0.3.0 at
  the restored file. 0.3.0 writes and accepts only manifest v1
  (database-only archives): it refuses a newer-version archive outright, and
  the backup does not carry managed content — copy
  `<old db parent>/project-content` to `<new db parent>/project-content`
  after restoring, or the 0.3.0 instance works against a database whose
  content rows point nowhere. Restore into a fresh location: the target
  database must not exist, and neither should `<target parent>/project-content`
  (v2-era restore recreates it). 0.3.0 itself does not check schema versions:
  it opens an upgraded database without a warning, so never point it at one.

## 4. Legacy-work migration (`dockyard-migrate-legacy`)

- `dry-run` is non-mutating and reports what would be migrated.
- `apply` requires **marker-owned** roots: the source directory must contain
  `.dockyard-isolated-migration-source` and the target home
  `.dockyard-isolated-migration-target`, each containing the literal
  `dockyard-isolated-v1`. Symlinked or missing roots are refused.
- `apply` copies the whole target home to a snapshot path that must not already
  exist; on any failure the mutated target is renamed aside to
  `<snapshot>-failed` and the snapshot is copied back. That is the automatic
  restore.
- `rollback()` requires a verified snapshot directory, renames the current
  target to `<snapshot>-applied` (preserved, not deleted) and copies the
  snapshot back.
- `dry-run` and `apply` start a second process that belongs to the target home,
  so nothing can land on another home's board.
- It is made for **isolated copies**, never for the home you work in.

## 5. Runtime recovery paths (in-release)

| Situation | Path |
|---|---|
| Legacy database ambiguity at startup | Resolver refuses to adopt silently; operator triages and selects with `STEWARD_DB_PATH` (`docs/RUNTIME-STATE.md`) |
| Partial/blocked work transfer | `GET /operations/{op_id}` for journalled progress, `POST /operations/{op_id}/retry` to resume; membership remains `departure_pending` until readback proves outcomes |
| Native observation vs canonical drift | `POST /projects/{id}/reconcile` and the `/project-reconcile` slash route (`ReconcileService`, gated by the `reconciliation` feature flag) |
| Removal interruption | Re-run removal: `pending` and `quarantined` states are retry-safe; a missing quarantine marker is refused, not guessed |
| Feature disabled by mistake | Re-enable restores exactly; disable hides and denies but never deletes records |

## 6. Before you upgrade a database you care about

1. Export it, and restore that export once into a separate folder to see that it
   works.
2. Back up the managed files next to it (`project-content/`) as well.
3. Write down which version goes with which database. Rolling back means both
   together; there is no downgrade in place.
4. Know what no backup brings back: files removed or added after it was made, and
   anything Hermes itself keeps.

## 7. What is not claimed

- Removing a managed file is permanent, but it is not secure erasure.
- `stewardctl export` never covers Hermes's own projects, boards and profiles, nor
  files added after the export. A version 1 archive holds the database only.
- Which Hermes versions are supported is written in
  [supported Hermes versions](../surfaces/supported-host-revisions.md).
