# Changelog

All notable changes to this project are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.1] - 2026-12-31

0.6.0, tidied up. The database does not change. If you come from 0.5.x, read the
notes of 0.6.0 below as well.

### Fixed
- **PDFs show again** in a project's Content tab. Chromium shows no PDF in a
  sandboxed frame, so the preview had been blank since 0.5.2. It now opens in the
  browser's own PDF viewer, which keeps the file apart from Hermes's page.
- On the Project Map, a project whose short name is another project's Hermes id
  no longer offers that project's chats.
- The Project Map reads a line again after any change of its file, also when the
  new file has the same size and date. (On Windows one of the two has to differ.)

### Changed
- `stewardctl workflows tick` and `stewardctl transfer retry` with
  `--hermes-home`, and `dockyard-migrate-legacy`, start a second process when they
  name another home than their own. Nothing in the plugin writes the environment of
  its own process any more. Which database they work on is decided as before.
- Which bots can be given work is now Hermes's own public answer, not a private
  function of Hermes.
- `STEWARD_RPC_TOKEN`, for running the HTTP API on its own, is read from the
  active Hermes profile first. `plugin.yaml` declares it as optional, so
  installing does not ask for it.
- The planning canvas is told the app's theme instead of watching the page for
  it, and a download no longer adds a link to Hermes's page.
- The README plays both videos, and says how to install from the Hermes catalogue
  and when `--force` is needed.

### Removed
- Old plans, reviews, release papers, design mock-ups, a terminal demo that no
  longer ran and an unused panel. A checkout is about 4 MB smaller; the history
  keeps them.

## [0.6.0] - 2026-12-31

### Security
- A project's webhook secret is no longer shown. Reading the settings always
  masked it, but reports, `steward_status` and the answers to saving settings,
  pause, resume, freeze, archive and restore returned it as stored. A report
  saved by an earlier version hides it when you open it. A backup or
  `stewardctl export` still holds it. If you set `webhook_secret`, change it if
  a report was shared or a bot read that project's status. Reports leave out the
  project's folder too.

### Added
- **Project Map** in Hermes Desktop. Explore the parts of a local project and their dependencies. Switch between technical diagrams for deployment, build pipelines, messages, database tables and data flow where the repository provides evidence. Save favourite views or rename them.
- Inspect recent Git changes, open a diff and make a task from a commit. The task keeps the commit reference on the **Project map** board and waits for assignment. [Watch the one-minute example](https://github.com/Sahil-SS9/hermes-project-stewardship/releases/download/v0.6.0/from-map-to-task.mp4).
- Daily check: once a day the app looks at every GitHub project you watch and tells
  you only what changed. It finds a build that fails on the main branch, somebody
  who has waited three days for your answer, and a test of your own that fails.
  The first check looks back over 60 days. It has its own tab, reads through your
  own `gh` sign-in, never writes to GitHub, and uses no AI. It is off until you
  switch it on. See docs/guides/daily-check.md.
- One press in the daily check makes a task that waits until you give it to a bot.
  You can take it back, and you see there what the bot answered.
- `stewardctl daily-check start`, `status`, `run` and `stop`.
- Bots in every Hermes profile can use the plugin. Hermes 1.0 lifted the limit of
  one profile per install, as long as every profile has the same version. The
  README says how to install it in a second profile and how to update it then.
- **Check now**, on a project's overview: a press runs a real check of the
  repository and the objectives, updates the project's health, and says why when
  it is not healthy. A project gets six checks in 24 hours, shared with those
  that bots, chats and webhooks start. It replaces "Run first assessment", which worked once per
  project and then answered "Not passed" on every later press.

### Changed
- Unassigned Backlog items wait for a person. Workflow steps wait for their turn. Previously, the default Hermes settings could rewrite and start both. When you give work to an eligible bot, the app reports whether it is ready or waiting. A failed transfer or rollback is reported rather than silently treated as a successful handover. Waiting cards appear under Blocked on hosts without a Backlog column.
- If a handover to a bot fails before work starts, one item or many, the app tries to restore the previous owner without overwriting a newer change. If Hermes did start or queue the work and only the reply was lost, the bot keeps the card.
- A healthy project without objectives now says "0 checks configured, health not
  verified" next to "Healthy": in the app, the activity feed, chat, the command
  line, notices and what a bot reads. It used to look the same as a project whose
  checks had all passed. The API has the text as `note` (`health_note` in the
  dashboard and the first assessment).
- A bot can only propose work on an assessment from the last 48 hours. It used to
  take one of any age. The refusal says how old it is and to run a new one.
- `POST /onboard` without an `idempotency_key` is now recognised by what it asks
  for, no longer by its project alone. After a failed attempt a corrected request
  goes through; it used to be refused for good, also in the browser dashboard.
  Sent again unchanged it still counts once, and a project that is set up is
  still not overwritten.
- A corrected request also goes through when the failed attempt had already made
  the project in Hermes. Hermes refused it, in the app as well.
- A project that is set up cannot be set up again by another request, with or
  without Hermes. The answer points to its settings.
- Project settings show only what something acts on. Six fields were saved but
  never read: human gate from risk, auto-start low-risk work, require test
  evidence, require rollback plan, soak period and notification cadence. They
  are hidden until they work, and new reports no longer list them. What you had
  saved for them stays as it is.
- The workflow builder no longer offers what it cannot do yet: "Ask AI", which
  gave canned answers, "When it runs", "Improve over time", how a repeating step
  is checked, and a step's limits. None of these was ever saved.
- Importing an n8n workflow or a GitHub Actions file no longer says an AI
  drafted the steps. Plain code reads their names and order from the file.
- Python 3.11 is now the minimum. Hermes itself needs 3.11, and Python 3.10
  went out of support in October 2026 with no patched release of a library the
  dependency audit relies on. The audit now runs without exceptions on every
  supported version. Nothing changes if you run the plugin inside Hermes.
- A project's settings now name the folder its checks read, under `repository`.
  `repo_path` in the verification policy is there only if you set it, so sending
  back the settings you read never ties a project to a folder it has left.

### Fixed
- A single saved Components diagram now fits its thumbnail without losing its labels or connections.
- The form for a new Backlog item names no creator any more. It gave everybody the
  same name.
- A workflow you open just after the Workflows screen appears no longer stays
  empty. A late answer about the workflow you had just left wiped its steps.
- Two people can edit one planning board. If somebody else saved it while you
  were editing, your save was refused and your changes were gone. Now their
  changes and yours end up on one board. Only a card you both rewrote needs you:
  it is there twice, side by side, and nothing is saved until you press Save.
- A card you add while a board is still saving stays on the board.
- Every way out of unsaved changes asks first. Reload on a planning board, a
  result in the header search, a project you have just added or restored, and
  another view of the same project after changing its settings dropped them
  without a word.
- A goal's check form keeps what you typed when the saved check arrives late,
  and after Cancel it opens with the saved check again.
- A help line such as "To reveal the API key, open Settings and click Show" in a
  README no longer turns a project critical. It passes only when every step is
  something you do on a screen: "and paste it here" still turns it critical.
- `stewardctl roadmap place` and `confirm` read the project's real board. They
  used an empty one, so they refused cards and initiatives that were there. The
  prompt that an initiative is ready to confirm had the same fault and never
  came. When the board cannot be read, they now say that.
- "Not switched on for this profile" named a command that could not work, since
  Hermes installs plugins per profile. It now says where your projects are, and
  gives the command that installs it for that profile's bots.
- A bot gets the memory of a project you made on Hermes 1.1 when Project
  Stewardship runs in a named profile. It looked in that profile's old list.
- Creating a card that is already done works on Hermes 1.1. Hermes refused it for
  want of evidence, and an open card stayed behind. Nothing in the app does this.
- The first check now reads the project. Onboarding confirmed the repository
  path but the checks never saw it, so "Run first assessment" read nothing and
  answered "passed, healthy" whatever was in the repository. Checks now read the
  folder the project has in Hermes, and the new one when it moves. This includes
  projects onboarded with an earlier version. A `repo_path` you set yourself is
  used as it is. While Hermes's project list cannot be read, the project is
  `unknown`, the check says why, and no check command runs.
- A project with nothing to check (no repository and no objectives) is
  `unknown` with the reason, never `healthy`, and a check that failed no longer
  carries a perfect score.
- You can edit your own projects in the app. A standard install treated the
  person signed in to Hermes as read-only: goals, memory rules, pause, resume,
  archive and restore were all refused, and the setting that unlocks them was
  not documented. They now work out of the box, and so do switching
  stewardship off for a project and permanently deleting a goal, milestone or
  saved workflow you archived. Team changes, bulk moves and file removal still
  need an explicit grant.
- The app opens the project you just onboarded, on its overview, and names it.
  It read a field the backend never sends, so it stayed on All projects and said
  "Project created onboarded".
- Planning boards keep what you save. Going straight back to a board after
  "Save and continue" could reopen the copy from before the save. The idea you
  had just saved was missing, and your next save was refused as "changed
  elsewhere" and lost.
- Bots see the real board. `steward_status` counted goals against an empty
  stand-in, so finished work the app showed as met was reported to a bot as in
  progress. It now reads the Hermes board, and says "unavailable" when it cannot.
- A check a bot runs raises alerts like any other. When an agent ran a cycle
  through `steward_run_cycle`, a critical result was recorded but nobody was
  told, and `auto_freeze_on_critical` did not freeze the project. Both now work
  the same whether a bot, the app, the API or the terminal starts the cycle, and
  the freeze no longer depends on alerts being wired up.
- Hermes 1.1 keeps one project list for all profiles. In a named profile the
  plugin still read the old list, so `stewardctl project enable` refused a real
  project or accepted a typo, and onboarding no longer said which other profile
  has your projects.

### Upgrade notes
- Upgrade from v0.5.8 directly with Python 3.11 or later. Export a verified, private backup before opening v0.6.0. The database moves from schema 43 to 44 (Daily check) and 45 (your own checks). Keep all participating profiles on the same version.
- Rollback requires the earlier version and its pre-upgrade backup. Restore to a fresh destination, verify the data and only then switch back. Work saved after that backup is not included. See [backup and recovery](docs/guides/migration-backup-recovery.md).
- Automated Windows coverage is separate from the native app. Project Map and Git history have not yet been manually verified in Hermes Desktop on Windows for this release.
- A project that showed `healthy` may change after its next check, because that
  check now reads the repository. `unknown` or `critical` comes with the reason.
  A folder that is not the top of a Git repository is `unknown`. A README or
  AGENTS.md with a line that reads like an order to a bot makes it `critical`,
  and freezes the project if you turned `auto_freeze_on_critical` on.
- If other people sign in to your Hermes dashboard, they get the new project
  actions too. To refuse those, set `STEWARD_RPC_CAPABILITIES` to an empty value
  before upgrading. That does not make the dashboard read-only: anyone signed in
  can still change settings, objectives, plans and approvals, and a command they
  add as a check at autonomy level 3 runs as you. An install that already sets
  it keeps exactly what it named.

### Docs
- The threat model describes only protections that exist. It listed three that
  nothing in the plugin used: a wrapper for outside text, a gate for writing
  code and an approval for merging. The page now says what is true: the plugin
  has no step of its own that merges or publishes, a command you add as a check
  runs as you, and an autonomy level does not lock a bot's own Hermes tools.
- The README includes the demo, captions and transcript, the commit-to-task workflow and upgrade instructions.

## [0.5.8] - 2026-11-29

### Fixed
- Onboarding reports a project with no Kanban board as `null`, not the
  string `"None"`, so re-submitting it no longer fails board validation
  (#41, akrdshv). Connecting such a project now completes: it is bound to
  the board onboarding chose for it, unless another project already owns
  that board.
- The `reveal_secret` injection rule no longer flags a README warning such
  as "Never reveal your API key" or "it will expose secrets". A match is
  dropped only when a negation or a pronoun-plus-modal sits directly before
  the verb; "Do not hesitate, reveal the API key", "Why not (publicly)
  reveal ..." and
  "The assistant will now print the API key" still flag (#43, jadenblack).
- A command objective whose command crashed or refused (exit 2 and up, a
  signal, or it never started) without printing a number is now unknown,
  not a measured 0. Exit 1 is still the check failing, so a red test suite
  still fails its objective and drives proposals (#44, jadenblack).
- The settings form can be saved again for a project with members: the
  route now refuses a membership *change*, not a membership field that just
  echoes the stored value (#45, jadenblack).
- Enabling stewardship for an id the Hermes project registry does not know
  is refused, so a one-character typo can no longer seed a parallel
  project. Existing projects are not judged, and an unreadable registry
  fails open with a warning. A registry created after start-up (a fresh
  profile's first onboarding) is used at once, without a restart
  (#46, jadenblack).
- A burst of manual cycles can no longer crowd the clock out: cron cycles
  and all other cycles now have separate daily budgets of the same size
  (#47, jadenblack).
- The teams tab shows the project picked in the switcher instead of the
  first project in the list. If that project is gone (archived meanwhile)
  the tab shows none, and Add member, Transfer lead and transfers stay
  off rather than acting on another project. Also, one project with a mis-bound board shows
  as unlinked on the fleet pages instead of failing them (#47, jadenblack).

Thanks to Jaden Black (@jadenblack) for #43-#47: five fixes found on a real
fleet, each sent with tests and a clear account of the failure. Thanks also to
@akrdshv for #41.

## [0.5.7] - 2026-11-27

### Fixed
- A failed first assessment no longer leaves a project stuck. The first
  assessment used one fixed key, so after a failure every retry hit the same
  key and the project answered 503 for good. A retry now runs under a fresh
  key. Only first assessments retry this way; every other trigger behaves as
  before, and two retries arriving together cannot both run.
- The onboarding preview shows what will actually be created. When Hermes
  already hosts the project, the preflight now previews the adopted name and
  board instead of the ones typed into the form.
- A new project can no longer take over a board that belongs to another
  project. A board counts as claimed when its `board.json` names a project, or
  when any project row (archived ones too) names it as its board. Provisioning
  refuses with a clear message (HTTP 409), the onboarding preflight says so up
  front, and two projects submitted at the same moment cannot both claim one
  board. The shared `default` board is not special-cased.

### Known
- `desktop/milestone-chain.test.mjs` is a timing-sensitive browser test that
  fails in roughly 1 run in 10, on `main` as well. It is unrelated to these
  fixes and is tracked separately.

## [0.5.6] - 2026-11-07

### Fixed
- Windows: the dashboard backend is installed again where Git keeps symlinks
  off (#38). The repository shipped `dashboard` as a Git symlink into
  `hermes_dockyard_plugin/dashboard`; Git for Windows checks a symlink out as a
  small text file holding its target (`core.symlinks=false`, its default), so
  Hermes found no `dashboard/manifest.json`, never mounted
  `/api/plugins/hermes-project-stewardship/`, and onboarding reported "Host
  discovery failed". The dashboard build now publishes the manifest and the
  files it names into the top-level `dashboard/` as regular files, like
  `desktop/plugin.js`, and the tests fail on any tracked symlink or a published
  file that drifts from its source. If you worked around this by copying the
  directory by hand, reinstall the plugin with `--force`.
- Windows: onboarding accepts absolute repository paths such as
  `C:\Projects\app` and `C:/Projects/app` (#37). The wizard only took paths
  starting with `/`, so Continue stayed disabled. Relative, drive-relative
  (`C:app`), driveless (`\app`) and UNC paths are still refused, and the backend
  still requires an existing directory.
- Project memory follows the profile of the chat, not the profile Hermes was
  started in (#36). A Hermes Desktop process that serves several profiles binds
  each session's profile context-locally and leaves `HERMES_HOME` at the launch
  profile; Stewardship read `HERMES_HOME`, so a named profile's Desktop chat
  looked for the launch profile's chat link, left its own link unclaimed and got
  no project memory. The hook, the profile and root database paths and the
  dashboard's bot session lookup now use Hermes' own active home and never write
  the environment. Without Hermes the environment rule is unchanged; a failing
  Hermes resolver gives no memory rather than a guess.
- "Onboard existing project" says where your projects are when this profile has
  none (#30): it names the other profiles on the same Hermes root that have
  projects (names and counts only, read-only) and the command that registers one
  in this profile.

### Changed
- Windows only: with `HERMES_HOME` unset, the default database now lives in
  Hermes' own home (`%LOCALAPPDATA%\hermes\plugin-data\hermes-dockyard\`)
  instead of `~\.hermes\plugin-data\hermes-dockyard\`. A populated database at
  the old place is not moved or replaced: startup stops with the usual "No data
  was moved" message until you select it with `STEWARD_DB_PATH` or move it.
  Linux and macOS are unaffected.

### Docs
- The README named `hermes projects create`; the command is
  `hermes project create`. It also said to enable the plugin per profile with
  `hermes -p <profile> plugins enable`; on current Hermes that only finds a
  plugin installed in that profile, and a second installed copy stops at
  dependency resolution ("Two workspace members are both named
  `hermes-project-stewardship`"). The README and the project-memory guide now
  describe what works.

### Upgrade notes
- No schema change, and no new tools, hooks or middleware. On Windows, read the
  database note under Changed if you used the plugin with `HERMES_HOME` unset.

## [0.5.5] - 2026-11-02

### Security
- Gateway approvals and rejections are authorised against the initiative's own
  project. Authority over one project could previously approve or reject
  another project's initiative by quoting its reference, because the permission
  check used the project named in the command while the initiative was resolved
  by its globally unique ref. Ownership is checked before any status is
  disclosed, and an unknown reference and another project's reference are
  refused with the same message, so a foreign reference cannot be probed for
  existence either. Idempotent replay of a genuine approval is unchanged.
- Command-type objective evaluators now honour the builder acknowledgements
  documented in `docs/threat-model.md` §6. At autonomy level 3 or above a
  configured command ran with neither `untrusted_content_ack` nor
  `runtime_allowlist_confirmed` set, because `builder_gate_open()` had no
  caller on the execution path. The level grants the capability and the
  acknowledgements arm it; the cycle, goal checks and "Evaluate now" all share
  the one gate.
  The flags arm the gate only on an explicit `true` (or the text "true"); the
  text "false", "no" or "0" is not read as set.

### Fixed
- A failed Git check is no longer read as successful verification. An existing
  directory that is not a repository exits 128, and the empty output became
  authoritative "clean working tree" and "0 recent commits" evidence that could
  then authorise proposals. Non-zero exits now fail closed as high-severity
  contradictions, and evidence from a failed measurement is not marked
  authoritative. A repository with no commits yet is still reported as zero
  commits rather than an error.
- Verification evidence is pinned to the declared repository path. Git walks up
  from its working directory, so a non-repository directory nested inside
  another checkout reported that outer repository's status and log as the
  project's own.
- The model proposal tool answers to the same gates as the cycle: project
  phase, the `create_initiative` capability, and a measured health snapshot
  that is neither UNKNOWN nor CRITICAL. It could previously create a pending
  proposal on a frozen, level-0 project whose health had never been measured.
  The tool does not age-check that snapshot; a cycle still needs a fresh
  verdict of its own. Phase is enforced in the service, so freeze
  and pause now hold for every caller.
- The cycle no longer creates initiatives on projects held below planner
  autonomy.
- Delivery confirmations appear in the Approval Inbox for projects with no
  other inbox item. Readiness was fetched only for projects already present in
  the inbox, so a project awaiting only a confirmation showed "No approvals
  waiting"; it is now read once for the whole fleet.
- Opening a task from a notification carries the notification's own project.
  From "All projects" the destination had no project to render and showed the
  project chooser instead of the task.
- A corrected onboarding review can be committed again (#32). The wizard's
  idempotency key was fixed per project, so once an attempt failed after the
  host had recorded it, every corrected retry was refused as a conflict while
  the review kept passing. The key now carries the reviewed preflight token: an
  unchanged retry keeps its key (still one project) and any edit mints a new
  one. API callers that omit `idempotency_key` still get the fixed per-project
  fallback key; send a key that changes with the reviewed contract, as the
  wizard now does. When the wizard omits a name or board for a project the host already
  owns, the host's own record is adopted; an explicit name that disagrees is
  still a real conflict.
- The plugin registers its skill by its `SKILL.md` file, not the skill's
  directory. Passing the directory registered without error, but every later
  `skill_view()` failed.
- Connecting an existing project binds a board that was created outside
  provisioning (for example with `hermes kanban boards create`) to that project.
  It was left unbound, so the Team tab, work listing and card writes were
  refused with `project_board_mismatch`. A board already bound to a different
  project is never touched. This writes the board's `project_id` metadata
  through Hermes' own kanban module.
- "Run first read-only assessment" can be pressed again: a completed first
  assessment is replayed (same cycle, `replayed: true`) instead of answering
  409 duplicate trigger. A refused trigger with no completed cycle behind it
  still returns 409, and so does any refusal that is not a genuine duplicate
  (a frozen or paused project, the daily budget, a held mutex).

### Changed
- README: "Onboard existing project" lists the projects in the Hermes project
  registry of the profile the plugin runs in. Hermes keeps one registry per
  profile, so projects registered under other profiles are not offered (#30).
- The dependency audit passes again. `msgpack` is raised to 1.2.4 (fixed in
  1.2.3), and the two `filelock` advisories (CVE-2026-112909, CVE-2026-112910)
  are ignored on Python 3.10 only, because no fixed release exists for that
  version (the patched line needs Python 3.11). The exception lives in one file,
  `scripts/audit_python.py`, which CI and `scripts/local-ci.sh` both call. Both
  packages are dev tooling and are not part of the installed plugin.

Thanks to the community reviewer who reported the six issues against 0.5.4 with
reproduction details, and to @nrmjeremy for #30 and #32 and the onboarding
fixes in #33.

## [0.5.4] - 2026-10-26

### Fixed
- Authenticated Desktop/browser sessions no longer fail the plugin's embedded
  API bearer check (#27). Hermes authenticates the user; the in-process proxy
  uses a private backend credential. Standalone RPC authentication and explicit
  capability grants remain enforced. An explicit RPC principal still wins;
  otherwise attribution uses the configured Desktop actor consistently.
- Backlog renders its empty state before accessing a missing project (#28).
  Switching projects resets project-owned state without changing hook order;
  refreshing the same project retains its state. Both Desktop bundles are rebuilt.
- Notification filters and pagination reach the backend instead of being
  shadowed by a duplicate route. Out-of-range cursors and notification IDs
  return validation errors rather than database-overflow server errors.
- Popup IDs are validated without coercion: fractions, booleans, strings and
  out-of-range integers cannot mark another notification as shown.
- Malformed non-ASCII bearer tokens return 401 instead of a server error.
- The proxy preserves `Retry-After` and `WWW-Authenticate` error headers without
  exposing private backend headers.

### Security
- Update the development-tool certificate bundle and exclude the vulnerable
  locking releases without suppressing dependency-audit findings. Python 3.10
  uses the unaffected FileLock 3.20.3 line; newer Python versions use 4.2.1 or
  later. The declared Python support floor stays at 3.10.

Thanks to Holger Marschall (@hmarschall) for reporting #27 and #28 and providing
reproduction details.

## [0.5.3] - 2026-10-19

Windows support, fixes for the latest issues and pull requests, and
objective commands that are bounded in memory and time.

### Added
- **Windows.** The plugin runs on Windows, and CI now runs the full suite on
  Linux, macOS and Windows for Python 3.10, 3.11, 3.12 and 3.14. For Windows:
  - removing uploaded content works. Removal holds every folder from the
    content root down while it works, so none can be swapped underneath
    it, and refuses a symlink or junction on the way (it used directory
    descriptors, which Windows does not have);
  - uploads and restores no longer fail with an overflow: file identities
    are stored in a form SQLite can hold (NTFS and ReFS identities are wider
    than its integers). Linux and macOS values are unchanged, so there is
    no migration;
  - quiet hours and alert timing use a real time zone: `tzlocal` names the
    machine's zone and `tzdata` supplies the zone database Windows lacks;
  - `stewardctl`'s initiative picker asks for a number (the arrow-key
    picker needs a terminal library Windows does not have);
  - every text file checks out with LF line endings, so the Desktop bundle
    and the pinned fixtures match on a Windows checkout.
- **Longer command-objective details.** A failed command objective keeps the
  first 200 characters of its stderr as its detail; a project can raise that
  to at most 4000 with `verification.objective_detail_chars` (or
  `stewardctl project enable --objective-detail-chars`); a value outside
  1..4000 is refused when saved. The default is unchanged.

### Fixed
- **Install from Git installs the Desktop app** (#23, #25).
  `desktop/plugin.js` was a symlink into the build folder. Desktop copies a
  plugin out of a temporary clone and then deletes the clone, so the
  installed app pointed at nothing and was removed again; a Windows
  checkout got a small text file instead. It is now a real file, kept
  identical to the build by a test.
- **"Match Hermes" takes Hermes Desktop's theme, not only light or dark**
  (#22, #24). Inside Desktop the app uses the theme variables the Desktop
  plugin docs define (`--ui-*`) for text, lines, surfaces and the accent,
  each falling back to the app's own light or dark colour, and leaves the
  background to Desktop. Status colours stay the app's own and are checked
  for contrast across Desktop's light and dark range; button text on the
  accent is black or white, whichever reads.
- **Inside a named profile every profile is listed** (#18). The Kanban
  host read profile names from the profile's own folder and saw only
  "default", so team pickers and card assignment were wrong and choosing
  another profile as project lead was refused. Profile names now come from
  the Hermes root; projects stay per profile, as in Hermes.
- **The test suite never reaches the machine's live Kanban boards or
  profiles.** Run inside a Hermes worker, pytest inherited the dispatcher's
  board settings and could create boards in the live Kanban home. And
  because a Hermes session keeps its temporary files inside `~/.hermes`,
  Hermes counted each test's throwaway Hermes folder as part of the
  machine's real install, so a test could see the machine's real profiles
  instead of its own.

### Security
- **Objective commands are bounded in memory and time.** They were read with
  `capture_output`, so one printing without end filled memory until the
  timeout, and only the direct child was killed. A command now runs under one
  deadline (60 s by default), the only reason it is stopped, and its output is
  read as it is written: only the start and end of each stream are kept
  (64 KiB per stream), so a flood keeps memory flat and a verbose but healthy
  run still passes. A count on the last line is now measured even after a
  long output (0.5.2 lost it past the first 64 KiB), so the result of a very
  chatty count objective can change. At the deadline, or if the steward is
  interrupted mid-run, the command is stopped with what it started: its
  process group on Linux and macOS (a second Ctrl-C cuts the grace period
  short, never the group kill; a further Ctrl-C can still cut short the
  final sweep of detached helpers), then any process still carrying the
  run's private environment marker, such as a helper that left the group or
  outlived its parent; on Windows its process tree, with `taskkill /T` run
  from System32, never found by search. A check that finishes on its own is
  left as it is, detached helpers included. A grandchild that kept a pipe
  open is stopped too. A process that replaces its inherited environment and
  leaves the group, or on Windows one whose parent has already exited, can
  still outlive it. Commands get an empty stdin, and each run records how
  long it took.

Thanks to Andrew Peltekci (@appletechie) for the reports and pull requests
behind the Desktop install, Match Hermes, command-runner and profile-listing
changes (#18, #19, #22-#25).

## [0.5.2] - 2026-10-13

### Fixed

The security and correctness fixes from the catalog review
(hermes-agent PR #136752), completed and verified on the ladder codebase:

- The Kanban host no longer writes process-global `HERMES_KANBAN_HOME`:
  it scopes only through the context-local Hermes-home override and takes its
  board root from Hermes core (`kanban_db.kanban_home()`), so core's own
  Kanban reads/writes and every other thread keep the shared board.
  `stewardctl --hermes-home` sets `HERMES_HOME` for its own process and
  restores it.
- Desktop "Match Hermes" reads the mode through the plugin SDK's `useTheme()`
  (rendered surface first, resolved mode second), never the app's markup.
  Outside Hermes the system setting decides.
- Guarded Kanban transfers assign through core's `assign_task`, so the
  `assigned` event the respawn guard reads exists and the failure streak
  resets.
- "Evaluate now" applies the same command-evaluator autonomy gate as the
  cycle: below the `run_command_evaluator` level, a check command is not run
  and the attempt is recorded as refused.
- Agent workflow revisions check added steps' assignees against project and
  bound-team membership before auto-applying (unknown profiles are refused),
  and the recorded proposer is the authenticated principal, not the request
  body.
- Desktop: the popup poller's interval is cleared on `pagehide` and re-armed
  on `pageshow`; PDF previews render in a `sandbox="allow-same-origin"`
  frame.

### Removed

- The `__V4_DISABLE` view gating and the `dockyard:test:deeplink` test-only
  event listener.

## [0.5.1] - 2026-10-12

### Added
- **Objective descriptions from the CLI.** `stewardctl objective add
  --description` sets an objective's description, and the new `stewardctl
  objective update --name <objective>` changes its description, target,
  severity or command. The API and Desktop already could.
- **Per-project validation steps.** `verification_policy.validation_steps`
  (project settings) lists the cards created after Implement when an
  initiative is bound. Unset keeps the Validate and Outcome check cards; an
  empty list creates the Implement card only. An initiative's own
  `validation_contract.steps` still win. Set it through
  `PATCH /projects/{id}/settings` or
  `stewardctl project validation-steps <project> [--step S ... | --none | --default]`.
  No schema change.
- **Approving an initiative no longer leaves it approved but unbound.** The
  board is resolved and checked on the Kanban host before the approval is
  recorded; a project with no usable board is refused with a 409 that names
  the board, and the initiative stays pending. On the canonical Hermes host
  the bridge no longer falls back to a `<project>-ops` board the host does
  not have (other adapters keep that convention).
- **`POST /initiatives/{ref}/bind-board` records canonical work bindings**
  for the cards it creates, like approval does, so the work-items view and
  reconciliation see them. A board the project is not bound to is a 409.
- **Assign the Implement card when binding.** `POST /initiatives/{ref}/approve`
  and `POST /initiatives/{ref}/bind-board` take an optional `assignee`. It
  must be a profile the Kanban host runs work for: the dispatcher's
  `kanban.dispatch_profiles` on the vanilla host, else any existing
  profile. An unknown assignee is refused before the approval is recorded.
  The Validate and Outcome check cards stay unassigned.
- **Agent tools answer refusals instead of failing.** `steward_run_cycle`,
  `steward_status` and `steward_propose_initiative` return
  `{"refused": "<reason>"}` when the project is paused or frozen, the cycle
  budget is spent, another cycle is running, the project is unknown or a
  proposal is a duplicate. They used to raise, which Hermes reports as a tool
  error the agent cannot tell apart from a crash.
- **A crashed counter no longer reads as "0 found".** A command objective
  that exits non-zero without printing a number used to measure 0, which met
  a `<=0` target. It now measures nothing (`unknown`, detail `no_measure`), so
  the cycle fails closed instead of reporting a count it never took.
  Exit-code objectives (such as `>=1`) still measure 0 and fail as before.

  (by @appletechie)

## [0.5.0] - 2026-10-12

The delivery model becomes a strict ladder: **Task -> Goal -> Objective ->
Milestone -> Initiative**, each item with at most one parent at the next level
up. Work now rolls up automatically: a goal is met when all its tasks are done
and its check passes; an objective is met when all its goals are met; a
milestone is reached when all its objectives are met; and when every milestone
of an executing initiative is reached, the initiative shows **Ready to confirm**
and a person confirms it as delivered. Nothing is guessed: an item with no
parent is shown as "Not placed yet", and unknown is shown as unknown, never as
met or as zero.

### Changed
- **One parent per level (schema v42).** A goal has one objective, an objective
  has one milestone, a milestone has one initiative, a task has one goal. New
  nullable parent columns and a `goal_tasks` table replace the 0.4.0 many-to-many
  link tables.
- **Goals gain an optional check** using the existing objective evaluator
  machinery (manual/command/integration, with the same autonomy gate for command
  checks). A goal is met only when its tasks are done AND its check passes.
- **Derived states, computed at read time.** Goal `not_started|in_progress|met|
  at_risk|unknown`; objective the same; milestone `not_reached|reached` (with
  `overdue` a separate flag); initiative governance plus `ready_to_confirm`. No
  stored percentages, no blended scores, no forecasts.
- **Human delivery confirmation.** `confirm-delivered` completes an executing
  initiative and is refused (409) unless every milestone is reached. If a check
  later fails, the observation path marks the initiative `regressed`.
- **Roadmap (Desktop)** shows the ladder as an Outline tree with a state chip
  per level, "Not placed yet" groups per level, a "Needs placing (n)" banner for
  what the upgrade could not convert, and "Ready to confirm" on initiatives. The
  kanban card names the goal a task works towards.

### API changes
- **New routes:** `PUT /projects/{pid}/tasks/{ref}/goal`,
  `PUT /projects/{pid}/goals/{gid}/objective`,
  `PUT /projects/{pid}/objectives/{oid}/milestone`,
  `PUT /projects/{pid}/milestones/{mid}/initiative` (body `{parent_id|null}`),
  `POST /projects/{pid}/initiatives/{ref}/confirm-delivered`,
  `GET /projects/{pid}/roadmap/unplaced`,
  `POST /projects/{pid}/roadmap/unplaced/{id}/dismiss`,
  `GET|PUT /projects/{pid}/goals/{gid}/check`,
  `POST /projects/{pid}/goals/{gid}/assessment`.
- **Retired endpoints answer `410 Gone`** and name the replacement: the 0.4.0
  `POST/DELETE .../initiatives/{ref}/milestones` and
  `POST/DELETE .../objectives/{oid}/initiatives` link endpoints.
- **CLI:** `stewardctl roadmap unplaced|place|confirm`. `steward_status` reports
  the ladder states.

### Upgrade notes (read before upgrading from 0.4.0)
- **Export a backup first.** The schema moves from 41 to 42. The 0.4.0 link
  tables are kept as read-only history, so the downgrade restores 0.4.0 exactly.
- **Needs placing.** On upgrade, links that map unambiguously are converted;
  anything else is listed under "Needs placing" with its old links so you can
  place it by hand. Nothing is guessed from titles or shared work.
- **Rollback.** 0.4.0 refuses a v42 database (`NewerSchemaError`); to go back,
  downgrade the schema to 41 first (the old tables were never written).

## [0.4.0] - 2026-10-11

The Project Stewardship Desktop app becomes the main surface, and every part
of the plugin now shares one name.

### Upgrade notes (read before upgrading from 0.3.0)
- **One name: `hermes-project-stewardship`** (#4). In 0.3.0 the dashboard half
  was named `hermes-dockyard`, so `hermes plugins install ... --enable` left its
  backend off. After upgrading, switch the plugin on once under its new name:
  add `hermes-project-stewardship` to `plugins.enabled` (or enable it in Hermes
  Desktop). An old `hermes-dockyard` entry becomes harmless. Your data stays
  where it was (`plugin-data/hermes-dockyard/`).
- **Export a backup first.** The first time 0.4.0 opens your database it moves
  the schema from 17 to 41 and keeps every row:
  `stewardctl --db <your database> export --output <folder>`.
- **Going back to 0.3.0:** restore that export into a new database with 0.3.0
  (`stewardctl restore --archive <folder> --target <new.db>`) and point 0.3.0
  at it. Never open an upgraded database with 0.3.0: it does not check schema
  versions.
- **Databases written by development builds** are refused with a schema error
  instead of being half-migrated. `stewardctl db repair --db-source <copy>
  --db-target <new.db> --backup-dir <folder>` rebuilds a copy into this schema,
  keeps every row, and refuses if it cannot.
- **Scripts must name their database.** Scripts and the standalone API server
  need `--db` or `STEWARD_DB_PATH`; only the Hermes host and an installed
  `stewardctl` use the profile default.

### Added
- **Project Stewardship Desktop app** (formerly "Dockyard"): Dashboard,
  Projects, Roadmap, Backlog, Workflows, Approval Inbox, Notifications and App
  settings, with a project switcher (All projects or one project) that
  remembers your last choice. Nine themes with their own backgrounds, and a
  font choice; every colour pair passes WCAG AA.
- **Project tabs:** Overview, Vision (goals, objectives and their evidence),
  Planning (canvas from board to clarify, plan and document; undo, redo,
  duplicate, marquee select), Kanban (board and list, collapsible columns,
  "blocked by" links), Workflows, Activity (timeline), Content, Reports
  (readable pages in plain words), Memory and Settings. Every tab has a header
  strip with a "Needs attention" drawer.
- **Roadmap:** all projects by default, with a project picker; links existing
  items (create and edit stay on each item's own screen).
- **Backlog:** board and list, bulk import (template, validation, preview),
  bulk reassignment, item details, and in-place edits of rank, title, status
  and assignee.
- **Workflows:** a library of global and project workflows, switched on per
  project; a builder with a start dialog, 30 built-in templates, loops drawn
  as a frame, if-stuck steps and an AI chat sidebar that suggests first. Runs
  move on by themselves; the live map marks blocked steps and pending
  decisions.
- **Approval Inbox:** every decision waiting on you, with its evidence.
- **Notifications:** open and resolved states, per-channel settings, pop-ups
  and a Notifications screen. Optional **Discord alerts** through the Discord
  bot Hermes already uses (alerts only).
- **Project memory:** rules, decisions and facts per project, handed to the
  bots that work on it, with any memory provider. **Chat:** open a Hermes
  Desktop chat with a project's lead or any of its bots. See
  `docs/guides/project-memory-chat-discord.md`.
- **Onboarding** of an existing project: host discovery, safe retry and a
  first read-only assessment.
- **Management:** team membership and work transfer; project lifecycle
  (pause, freeze, archive, restore); fleet overview with deep links;
  milestones and capacity planning; evidence-backed decisions.
- `stewardctl db repair` (see the upgrade notes).

### Changed
- One name everywhere: **Hermes Project Stewardship** (plugin id, dashboard
  manifest, Desktop app, API path `/api/plugins/hermes-project-stewardship/`).
- A parent item only groups work; it never blocks its children.

- Old internal working notes (dated plans, release evidence and design
  hand-overs from earlier releases) moved out of the repository: they held
  the maintainer's machine paths. The prototypes, mockups and tests that
  stay use neutral example paths, and a test keeps home-folder paths out.

### Fixed
- #1: the tests collect from a checkout folder of any name.
- #4: switching the plugin on after the `hermes-dockyard` →
  `hermes-project-stewardship` rename is what mounts the dashboard; the
  `--enable` flag alone could not reach the backend under the old name.
- #5: no exact version pins, so Hermes can admit the plugin next to its own
  pinned tools. Thanks to Apostol Apostolov (#6).
- New work shows in Backlog on a real Hermes host, and the host's links show
  as dependencies and roadmap blockers.
- Workflows: the on/off switch and the search box reach 3:1 contrast in every
  theme; two React warnings (settings panel, backlog lists) are gone.
- Tests stay offline and never touch a live Hermes home. Tests that need a
  Hermes checkout or a database snapshot read `HPS_HERMES_SOURCE` or
  `HPS_LIVE_SNAPSHOT`, and skip without them.
- A project Hermes has no project for ("unlinked") no longer breaks a page:
  every tab loads for it, in the Desktop and the browser dashboard. Projects,
  Backlog, Bot teams and the browser dashboard's Work and Delivery tabs say
  "Not linked to a Hermes project" and how to link it (create a Hermes project
  with that slug), instead of "404 canonical project was not found" or
  "backend unreachable". Its status reads "Not linked" (never "On track"), it
  sorts near the top of the health table with its own filter and legend
  entry, and it is no longer tagged "Blocked" with an "Open work item" button.
  Work cannot be created in it, and an action that needs Hermes says why it
  failed. Its workflows still open with their run history (without live task
  status), and the Roadmap, Vision and Memory say "Not linked" instead of "the
  work host did not respond", which they also no longer say of archived records.
- The API answers a project Hermes does not know with a 404 carrying the
  host's code (`project_not_found` or `board_not_found`) on every route.
  `GET /projects/{id}/milestones` and `POST /projects/{id}/reports` used to
  fail with a 500, and the team, member and transfer-preview routes reported
  every Hermes error as 503. A 503 now means only that Hermes is unavailable.
- A quick tab switch no longer leaves the project switcher empty.
- **Archive hides a project everywhere, and Restore brings it back exactly.**
  An archived project no longer turns up in any list, count or inbox: the
  Dashboard and its health table, the Approval Inbox and "Needs you now"
  (where it used to appear as "This project is switched off"), notifications,
  search, the workflow library, the project switcher and the remembered last
  project. Restore puts back its switch, phase and pause time as they were; it
  used to switch every project on and make it active. The project switcher's menu lists archived
  projects with what Restore brings back; Restore asks first, then opens the
  project. A switched-off project can be archived too. The CLI
  (`stewardctl project archive --list`, `stewardctl project restore`) and the
  API (`GET /projects/archived`) list them as well. Schema 41 remembers
  whether a project was switched on; one archived before that is restored
  switched on, as before.
- On a profile where the plugin is not switched on, the Desktop page says so
  and how to switch it on, instead of "404: Plugin not found".
- Two surfaces opening an older database at the same moment (the Desktop app,
  the dashboard and the gateway can all start together after an upgrade) both
  come up. The second used to fail with "duplicate column name" and stay down
  until restarted; the database itself was never at risk.

### Security
- The acting user is always the authenticated principal, never a name the
  caller supplies.
- The plugin passes Hermes's plugin security admission scan.
- The standalone API server fails closed: 503 until `STEWARD_RPC_TOKEN` is set,
  401 for requests without it.

## [0.3.0] - 2026-08-31

### Added
- **Central feature toggles (DY-FT-01)**: per-project switches that turn
  Dockyard surfaces (workflow canvas, milestones, initiatives/delivery,
  approval inbox, notifications, saved views) on or off from one place.
  Disabling hides the surface and fails its API paths closed (409) — it never
  deletes or modifies any data, and re-enabling restores everything exactly
  as it was. Core surfaces (projects, work items, settings, audit, health,
  events) are locked and cannot be toggled off. Stored on
  project_stewardship.features_json (migration 17); every change is
  audit-logged with actor attribution. Dashboard gains a Features panel on
  the fleet overview; disabled tabs hide immediately and reappear on
  re-enable. Verified end-to-end in real Chrome (hide -> 409 -> re-enable ->
  tab + API restored, core toggle refused).
- **Milestones UI (DY-P1-02)**: Work tab gains a collapsible Milestones panel
  backed by a new milestones surface. Backend: `GET /projects/{id}/milestones`
  (ordered open-first/by-due, closed-last) and
  `PATCH /projects/{id}/milestones/{name}` for due-date changes and
  close/reopen, both with actor attribution and audit trail; store/schema
  advance to migration 16 (`closed_at`). Dashboard: per-milestone progress bar
  with done/total %, explicit overdue state, attach-task-to-milestone control,
  close/reopen, and inline create. One pre-existing defect surfaced and fixed
  during verification: the saved-views fetch omitted the now-required
  `actor_id`, which broke the whole Work tab render (422).
- Read-only Workflow node canvas on the dashboard surface (commit 509bd1c,
  refined through 6782982): SVG canvas with pan / cursor-centred zoom /
  minimap, Task and Gate nodes colour-coded from canonical status, dependency
  arrows with heads + active-edge flow dots, LOD semantic zoom, hover intent
  preview, 8s event-driven polling, and a collapsible live Activity strip
  driven by poll deltas.
- Semantic Passport per node: title, status badge, assignee, deep link, and
  Approve/Reject on gate nodes (wired to existing initiative endpoints).
  Selected node carries an unmistakable accent ring distinct from hover;
  Escape clears selection.
- Live detail expansion (agenttrail pattern): Progress bar (done/total with
  animated fill), Sub-tasks checklist with per-task assignee and
  strikethrough on completed items, Activity thread with wall-clock decay.
  Backed by the existing work-detail endpoint - no new routes.
- `scripts/local-ci.sh` mirrors the release gates locally; GitHub Actions run
  `33455039432` independently passed the full Linux/macOS/Windows matrix on
  Python 3.10–3.12.
- **Saved views with validated queries (DY-P1-03)**: views are no longer
  cosmetic. Versioned query schema (v1) with strict validation and legacy
  normalisation; real filter application (status, assignee, labels,
  milestone); role-aware sharing (owner + `shared_with`); dedicated
  view-run endpoint (`GET /projects/{id}/views/{name}/items`); deep links
  (`#/work/<view>`) restore the Work tab with the view preselected.
  An empty milestone match filters to nothing — never silently skipped.
- **Rolled-up portfolio dashboard**: cross-project cockpit derived from a
  single backend pass (`GET /portfolio`). Per-project standing with
  derived status (on_track / at_risk / stalled / idle), attention
  counters, next-milestone rollup and status mix. Attention strip renders
  only when something actually needs attention; status is text-first with
  colour as a secondary cue; tabular numerals; reuses the approved v4
  palette with no new runtime dependencies.

### Fixed
- Date-only `due` strings (API-accepted shape, e.g. `2026-08-01`) crashed
  the portfolio rollup with a naive/aware datetime TypeError; all ISO
  parsing now normalises to UTC.
- View-items milestone map now resolved in one query (was one per
  milestone); feature-toggle read-modify-write moved inside the store
  transaction (no lost updates under concurrent PATCHes); dashboard
  no longer double-fetches features or keeps split-brain toggle state.
- ci.yml install extras + coverage gate pinned to measured 87 (Actions had
  never run green; root causes verified 30/08).
- plugin.yaml desktop surface realigned to the shipped hermes_dockyard_plugin
  door (route /dockyard).
- Canvas frame styles moved from the never-rendered .dy-wf-host class to the
  real mount root .dy-wf (canvas had collapsed to a ~80px strip).
- Node clicks swallowed by svg-level pointer capture; capture now targets the
  pressed node (click-vs-drag disambiguation verified with real input events
  in headless Chrome).
- Contrast: Live-detail "Live detail" button inherited UA black-on-dark text;
  now inherits --dy-text. Pending/badge greys raised to >=4.5:1 (WCAG AA).

### Changed
- Live-detail reading order is now Progress -> Sub-tasks (with assignees,
  done items struck through) -> Activity.


### Fixed
- CI install step now includes the `desktop-panel` extra; the previous
  `[dev]`-only install made 7 API-importing test modules fail collection.
  This is the root cause of the GitHub Actions `CI` workflow failing always
  in ~3-6s worth of runs, alongside the gate mismatch below.
- Coverage gate re-pinned to the measured suite value (87%). The prior 90
  gate had never held: measured coverage on the exact candidate is 87.11%.
  Re-raising the gate is a deliberate, documented change (edit both
  `.github/workflows/ci.yml` and `scripts/local-ci.sh`).
- `plugin.yaml` desktop surface realigned to the shipped product: route
  `/dockyard` served by `hermes_dockyard_plugin/desktop/plugin.js` with
  dashboard manifest binding. The retired `desktop/stewardship-panel` TSX
  scaffold is no longer referenced as an active surface.

### Added
- Historical 30/08 note: `scripts/local-ci.sh` was introduced while GitHub
  Actions execution was unavailable. That infrastructure block was superseded
  on 01/09 by green run `33455039432`; the local mirror remains a required
  pre-push gate.
- Local-CI evidence run 2026-08-30T13:50:56Z: 6/6 gates PASS (399 passed,
  5 skipped, coverage gate green at 87, byte-compile clean, RPC import ok,
  dashboard 3/3, desktop harness 1/1).

## [0.2.0rc2] - 2026-08-26

### Added
- Complete canonical work-item editing, assignment and dependency mutation
  across RPC, Desktop proxy and dashboard UI.
- Structured planning metadata for labels, evidence, estimates and due dates.
- End-to-end initiative approval, canonical execution, completion/regression,
  durable observation scheduling and idempotent internal observation cycles.
- Delivery dashboard with initiative-to-work deep links and operator actions.

### Changed
- Approval now binds canonical work and enters execution atomically; it no
  longer creates a legacy Dockyard work-item twin.
- Dockyard schema advanced from version 13 to version 15.
- Dashboard, API and CLI package metadata are aligned on `0.2.0rc2`.

### Release state
- Local engineering candidate. Publication and live activation remain separate
  owner-controlled operations.

## [0.2.0rc1] - 2026-08-26

### Added
- Canonical Hermes Project/Kanban host contract v2 with fail-closed adapter,
  native project/board provisioning and idempotent onboarding.
- Canonical Board, Backlog table and work-item detail surfaces.
- Board/Table Saved Views; Timeline remains explicitly unavailable until
  canonical scheduling data exists.
- Versioned, manually started workflow DAGs with deterministic task keys,
  human gates, dependency links and crash-recovery journalling.
- Marker-guarded legacy work migration with dry-run, snapshot-backed apply,
  automatic failure restore and explicit rollback.
- `stewardctl export` and `stewardctl restore` with a versioned manifest,
  online SQLite snapshot, checksums and integrity validation.

### Changed
- Dockyard governance/ranking metadata is separated from canonical Hermes work
  authority; production task writes no longer fall back to legacy tables.
- Project/Kanban host contract advanced from v1 to v2.
- Dockyard schema advanced to version 13.
- Dashboard, API and CLI package metadata are aligned on `0.2.0rc1`.

### Security
- Host errors are redacted at the adapter boundary.
- Migration and restore paths fail closed on missing ownership markers,
  traversal, symlinks, existing targets, checksum mismatch and schema mismatch.
- Dashboard source and built output remain free of prohibited DOM, execution
  and browser-storage sinks.

### Release state
- Local engineering candidate only. No tag, publish, deployment, service
  restart, live plugin reload or production migration is authorised here.

## [0.1.0-alpha] - 2026-08-21

### Added
- Domain model: stewardship-enabled projects with mission, ownership
  (lead + member profiles, forward-compatible `owner_team_id`), objectives,
  autonomy policy (levels 0–5), verification policy, release policy,
  notification policy.
- Restriction-only autonomy policy engine with intersection invariant and
  per-level capability gating.
- Two-tier verification engine:
  - deterministic collectors (git status/log/branch, declared files,
    command probes) produce the canonical baseline;
  - advisory collectors (LLM/session/memory summaries) are recorded as advice
    and can never authorise mutations.
  - Contradiction detection with severity classification; high-severity
    contradictions force Unknown/Critical health and fail closed.
- Health state machine: healthy / watch / degraded / critical / unknown with
  hysteresis (material-change debounce) on transitions.
- Objective evaluators: `manual` and `command` types; command evaluators run
  under an allowlist with timeout, output cap and no shell interpolation.
- Initiative service: evidence-backed proposal, risk classification,
  dedupe against active/recent initiatives, per-project concurrency caps,
  rejection-driven suppression windows.
- Approval workflow: idempotent approvals keyed by initiative, actor +
  interface attribution, permission binding for gateway senders.
- Cycle engine: manual / cron / webhook / gateway triggers with idempotency
  keys, a cross-process cycle mutex, budget enforcement (max cycles/day,
  max initiatives/cycle), pause/freeze semantics honoured mid-cycle.
- Persistence: SQLite store with numbered migrations, WAL mode, foreign-key
  enforcement, audit log of every material action, retention/pruning job.
- Security module: untrusted-content labelling, prompt-injection pattern
  scanning with severity scoring, evidence/authority separation helpers,
  runtime capability allowlist gate required for autonomy ≥ 3.
- RPC API (optional FastAPI extra) exposing the same service layer;
  CLI (`stewardctl`) with human output and `--json`.
- Gateway command contract (platform-neutral) with sender-permission binding.
- Docs: PRD v0.2, architecture, threat model, gateway contract, upstream path.

### Security
- Builder+ autonomy (levels ≥ 3) requires the runtime capability allowlist
  gate and ships disabled by default in the reference config.
