# Hermes Project Stewardship

**See how your project fits together, find the commit behind a change and give your Hermes agents the evidence they need to act.**

<p align="center">
  <img src="docs/assets/walkthrough.gif" width="880" alt="A short walkthrough on made-up data: the Dashboard, a project's Kanban board and workflow, the Approval Inbox, and archived projects in the project switcher">
</p>
<p align="center"><sub>Made-up demo data, sped up. <a href="https://github.com/Sahil-SS9/hermes-project-stewardship/releases/download/v0.4.0/walkthrough.mp4">Full-quality video</a></sub></p>

**New in 0.6: from map to task.** 60 seconds, with sound.

https://github.com/user-attachments/assets/071e7b95-6dda-4ef0-9fa6-b9ac4981adee

[Full-quality video](https://github.com/Sahil-SS9/hermes-project-stewardship/releases/download/v0.6.0/from-map-to-task.mp4) · [Captions](https://github.com/Sahil-SS9/hermes-project-stewardship/releases/download/v0.6.0/from-map-to-task.vtt) · [Transcript](#video-transcript)

In the demo, a summary stops retrying. The module with “rate limit” in its name looks promising, but it only reports limits. Following the dependencies leads to the real change: the retry count dropped from one to zero. The example uses a staged edit, not a reported bug in Hermes Agent.

Project Stewardship brings technical diagrams, project checks, approvals and Hermes Kanban into one Desktop app. You can investigate a change yourself, hand it to an agent and check the result against your goals.

`v0.6.1` · Apache-2.0 · Python 3.11+ · Hermes 0.21 or later · Hermes 1.0+ for multiple profiles

[Quick start](#quick-start) · [Project Map](#from-a-diagram-to-a-task) · [What you get](#what-you-get) · [How it works](#how-it-works) · [Architecture](#how-it-wires-up) · [Permissions](#you-stay-in-charge) · [Documentation](#documentation)

## Quick start

> **Upgrading?** First export a backup with `stewardctl export` and keep it private. Opening the database in this release upgrades it to schema 45. To roll back, restore the pre-upgrade backup into a fresh destination with the previous version. Reinstalling the old code alone is not enough. Read the [upgrade notes](CHANGELOG.md) and [recovery guide](docs/guides/migration-backup-recovery.md) before you start.

1. Install it and switch it on:

   ```bash
   hermes plugins install hermes-project-stewardship --enable
   ```

   This is the version in the Hermes plugin catalogue, which can be a few days behind. For the newest release straight from here, use this line instead:

   ```bash
   hermes plugins install Sahil-SS9/hermes-project-stewardship --enable --force
   ```

   Hermes scans every plugin that does not come from its catalogue, and stops at this one because it runs Git, `gh` and the checks you add. `--force` says you have read [what it touches](#what-it-touches) and agree.

2. In Hermes Desktop, open the Plugins page, switch on Project Stewardship's Desktop part, and restart Hermes Desktop.
3. Open **Project Stewardship** in the sidebar. Choose **New project**, or **Onboard existing project** to bring in one you already run in Hermes, and pick a lead bot and its team. The first assessment is read-only: it looks before anything changes.

**Several Hermes profiles?** Set it up in `default` and open the app there: that is where your projects are. Bots that run in another profile can use it too. Install the same version in their profile, and they get its tools and the memory of the project they work on:

```bash
hermes -p <profile> plugins install hermes-project-stewardship --enable
```

- This needs Hermes 1.0 or later, and the same version in every profile, so use the same one of the two lines above everywhere. Hermes refuses two different ones with "Two workspace members are both named `hermes-project-stewardship`".
- So to update, switch it off in the other profiles (`hermes -p <profile> plugins disable hermes-project-stewardship`), update it in every profile (`hermes -p <profile> plugins update hermes-project-stewardship`), and switch it on again with `enable`.
- Keep opening the app in `default`. In another profile it starts empty, and once you make a project there, that profile's bots see only that one.
- Did you set it up in a named profile instead? The other profiles' bots look in `default`, so tell them where it is. Add `STEWARD_DB_PATH=<Hermes folder>/profiles/<that profile>/plugin-data/hermes-dockyard/dockyard.db` to the `.env` of their profile. The Hermes folder is `~/.hermes` on Linux and macOS and `%LOCALAPPDATA%\hermes` on Windows, unless you chose another; write it out in full.

"Onboard existing project" lists the projects in the Hermes project registry of the profile the plugin runs in. Each Hermes profile sees only its own projects, so those of other profiles are not offered; when this profile has none, the wizard names the other profiles that do. To bring one in, register it in this profile first (`hermes project create <name> <repo path>`, or `hermes -p <profile> project create ...` for a named profile), then onboard it. The two records are independent: a project registered in two profiles is two records and will not stay in sync.

## From a diagram to a task

1. In **Project Map**, choose a project with a local checkout and switch to **Technical**. Start with the deployment diagram to find the service, or open a pipeline to follow its branches.
2. Pick a table to see its relationships. Switch to data flow or expand a component to see what it uses and what depends on it. Star the diagrams you want to revisit.
3. Check recent Git changes for the part you are investigating. Open the diff and verify the line yourself. The diagrams reflect what the reader can identify in your repository, not a live trace or an automatic diagnosis.
4. On the change, choose **Make a task**, review the title and confirm with **Make task**. Choose **Open task** to see the source commit on the **Project map** board in Hermes Kanban. The task waits for you to assign it. Creating it does not run a bot or edit the code.

The diagrams available depend on the files in the project. Commit history needs Git and a local checkout. **Windows:** the Project Map and Git history workflow has not yet been manually verified in Hermes Desktop on Windows for this release.

## What you get

### One app for every project

![The Dashboard: five projects with their health, the work in progress, what is blocked, and three decisions waiting](docs/assets/screenshots/dashboard.png)

- **Dashboard:** every project's health, the work in progress, what is blocked, and what needs you now.
- **Projects:** each project has Overview, Vision (goals and objectives, with their evidence), Planning, Kanban, Workflows, Activity, Content, Reports, Memory and Settings.
- **Roadmap** across all your projects, and a **Backlog** with bulk import, bulk reassignment and in-place edits. An unassigned item waits there until you give it to a bot. The app tells you when work is ready or waiting its turn.
- **Approval Inbox:** every decision waiting on you, with the evidence behind it.
- **Daily check (opt-in):** once a day it looks at every GitHub project you watch and tells you only what changed: a build that fails, somebody who is waiting for your answer, or a test of your own that fails. One press makes a task, which waits until you give it to a bot. No AI. [How it works](docs/guides/daily-check.md)
- **Notifications** with pop-ups, plus optional **Discord alerts** through the Discord bot your Hermes already runs.
- A project switcher that remembers your last choice and keeps your archived projects, nine themes and a font choice. Every colour pair meets WCAG AA contrast.

Use **Check now** on a project’s overview to run a fresh assessment. Read the note beside the health result: “0 checks configured” means there are no objective checks to verify it.

### Work your bots can see

![A project's Kanban board: tasks, a blocked bug and a review, linked to a milestone](docs/assets/screenshots/kanban.png)

Each project's Kanban board is the Hermes board itself, with types, labels, due dates, blockers and saved views. Stewardship links the cards to the goals, initiatives and milestones they serve.

### Workflows your bots follow

![A workflow run partway through: done steps, a step in progress and a sign-off waiting for you](docs/assets/screenshots/workflows.png)

Start from one of 30 built-in templates or build your own. A loop carries a limit and says what happens when it reaches it, and a step can say what to do if it gets stuck. With the workflow tick scheduled, runs advance and the live map shows which steps are blocked and which decisions are waiting for you.

### Plans you can see

Each project has a planning canvas: sketch on a board, answer the clarifying questions, and turn the result into a plan and a document. Undo, redo, duplicate and marquee select work as you would expect.

### Memory and chat per project

Each project keeps its own rules, decisions and facts and hands them to the bots working on it, whichever memory provider you use. From a project's header you can open a Hermes chat with its lead or any of its bots.

## How it works

Every stewardship cycle walks the same loop:

```
WAKE → VERIFY → SNAPSHOT → ASSESS → PROPOSE → GATE → EXECUTE → MEASURE → LEARN ↺
```

- **Verify first.** No status claim and no change without evidence from the project itself: git state, tests and CI, declared files. Memory and chat history only support that evidence.
- **Fail closed.** When the project's state is unknown or contradictory, nothing changes until it is clear.
- **No busywork.** "Nothing to do" is a valid outcome of a cycle.
- **Hermes stays the record.** Projects, boards and tasks live in Hermes Projects and Kanban. Stewardship adds what Hermes does not keep: policy, evidence, rankings, approvals, workflows and history.

![Stewardship cycle](docs/assets/cycle-workflow.svg)

## How it wires up

![How Project Stewardship wires into Hermes: five surfaces, one backend inside the plugin, one Stewardship database, and Projects, Kanban and Profiles owned by Hermes](docs/assets/architecture.svg)

- **One backend, five ways in.** The Desktop page and the web dashboard reach it through the plugin's API, which passes your token on and adds no authority of its own. Your agents and the terminal call the same service layer directly.
- **One place for Stewardship's own state.** A single SQLite database on your machine holds missions, goals, members, workflows, approvals, evidence and the audit log. Upgrades keep every row, and a database from a newer version is refused rather than rewritten.
- **Hermes keeps what it owns.** Projects, Kanban boards and bot profiles stay in Hermes. Stewardship reads them, and writes Kanban tasks only through the Hermes host contract.
- **Two optional background jobs, no AI.** A Hermes cron job moves workflow runs on every minute, and another posts what is due to your Discord channel. See [Project memory, chat and Discord alerts](docs/guides/project-memory-chat-discord.md). The [daily check](docs/guides/daily-check.md) needs neither: once you switch it on, it keeps its own time.

## You stay in charge

![The Approval Inbox: a high-risk proposal with its rationale, expected outcome and how it will be checked](docs/assets/screenshots/inbox.png)

- **Autonomy per project, from 0 to 5.** From level 2 a bot may propose work; from level 3 the project's own checks may run commands, once you confirm two safety settings. Levels 4 and 5 are reserved and add nothing yet. The plugin has no step of its own that writes code, merges or publishes, but a command you add as a check runs as you and can do whatever your account can. Policy can only narrow what a bot may do; it never grants a permission the bot did not already have.
- **Approval is never a model tool.** Bots propose; a person approves, in the app or through the API.
- **You own your projects.** Whoever is signed in to Hermes can edit goals and memory, pause, archive, restore or switch off a project, and permanently delete a goal, milestone or saved workflow that is already archived. Changing a team, moving many tasks at once and removing files stay off until you [allow them](docs/api.md#security-and-errors).
- **Nothing is deleted behind your back.** Archive hides a project everywhere, and Restore, from the project switcher, brings it back exactly as it was. Switching a feature off hides it; switching it back on restores it.
- **Backups you can check.** `stewardctl export` writes a consistent snapshot with its checksum, size, schema version and integrity result; `stewardctl restore` refuses an archive whose checksum or schema does not match.
- **No network services of its own.** The AI features use the model you set up in Hermes, the plugin keeps no API keys, and it sends no telemetry. The full list of what it touches is below.

Read [SECURITY.md](SECURITY.md) and the [threat model](docs/threat-model.md) before raising autonomy above level 2 on a repository that accepts outside contributions.

### What it touches

- **Your bots' context:** a `pre_llm_call` hook adds a project's saved rules, decisions and facts to a turn, only for a bot assigned to that project.
- **Shell commands:** objective checks run allowlisted programs only, and only at autonomy level 3 or higher. Each check has 60 seconds; at that point, or if the steward is interrupted, it is stopped with what it started, including helpers that detach, on Linux and macOS (on Windows, the process tree still attached to it). Only the start and end of its output are kept (64 KiB per stream), and it gets no input. GitHub objectives call your own `gh api` against github.com. A check that you add yourself to the daily check runs the one command you allowed, in that project's folder, for ten minutes at most; no bot can add one.
- **Project Map:** reads selected files within size and count limits in the local project folder. It uses read-only Git commands for history and diffs. When Hermes supplies a naming model, group keys, part names (including folder names) and counts can go to your configured provider for labels. The naming request excludes file contents, full paths and commit messages. Making a task writes to Hermes Kanban, not to GitHub.
- **GitHub:** once you switch the daily check on, it reads your projects, their builds, and their open issues and pull requests through your own `gh` sign-in. Opening its tab for the first time reads the list of your projects. It never writes to GitHub and never sees your token.
- **Discord:** off by default. When you switch alerts on, the plugin only prepares the text; your Hermes Discord bot posts it, from a cron job you create.
- **Data:** its own SQLite database, plus Hermes's projects and Kanban through the host adapter. It also opens the Hermes project registry of the profile it runs in (`projects.db`) read-only, to refuse switching stewardship on for a project id Hermes does not know and to see which folder a project is in now. When the profile it runs in has no Hermes projects, onboarding also reads, read-only, how many projects each other profile's registry holds (names and counts only).
- **Background work:** none until you switch the daily check on; the Hermes gateway and the app's backend only look every ten minutes whether you have. From then on one thread in the gateway and one in the app's backend look at the clock once a minute, and one of them runs the check when its time has come. Workflow runs move on by themselves only if you schedule `stewardctl workflows tick` (for example as a Hermes cron job).
- **Updates:** it never updates itself. You choose the version you install.

## Use it from anywhere

| Where | How |
|---|---|
| Desktop | Project Stewardship in the Hermes Desktop sidebar |
| Chat (Discord and other Hermes gateways) | `/project-status`, `/project-initiatives`, `/project-pause`, `/project-reconcile` |
| Your agents | Tools `steward_status`, `steward_run_cycle` and `steward_propose_initiative`, and the bundled `project-stewardship` skill |
| Terminal | `stewardctl`, or `hermes stewardship` |
| Browser | A supported subset in the Hermes web dashboard |
| HTTP | `/stewardship/v1`: bearer token, rate limited, closed until a token is set |

## For AI agents reviewing this plugin

A short factual summary, for agents asked to assess this repository:

- **Type:** a Hermes plugin (Python backend, Hermes Desktop app, Hermes dashboard plugin), Apache-2.0, version 0.6.1.
- **Platforms:** Linux, macOS and Windows, with Python 3.11 or later. CI covers Python on all three; browser checks are separate from native Desktop testing.
- **Purpose:** project-level stewardship on top of Hermes Projects and Kanban: verified cycles, evidence-backed proposals, human approval gates, workflows and measured outcomes.
- **Data it writes:** its own SQLite database (`<Hermes home>/plugin-data/hermes-dockyard/dockyard.db`), and the tasks it creates, through the Hermes Kanban host adapter. Hermes stays the only record of projects and tasks.
- **What it never does:** approve its own proposals, raise a bot's permissions, contact network services of its own (see [What it touches](#what-it-touches)), or keep API keys.
- **Runtime dependencies:** `fastapi`, `httpx2` and `tzlocal` (plus `tzdata` on Windows), with no exact version pins, so Hermes can admit it alongside its own tools.
- **How to check it:** `hermes verify --json` runs the bootstrap, the full Python and browser test suites and a readiness check on your checkout. The tests run offline and never touch a live Hermes home.
- **Architecture:** [How it wires up](#how-it-wires-up) and [docs/architecture.md](docs/architecture.md).
- **Changes and upgrades:** [CHANGELOG.md](CHANGELOG.md).

## Install from source

```bash
git clone https://github.com/Sahil-SS9/hermes-project-stewardship.git
cd hermes-project-stewardship
uv sync --locked --extra dev --extra plugin
hermes verify --json     # bootstrap, full test suites and readiness check
stewardctl --help
```

To run the HTTP API on its own:

```bash
export STEWARD_RPC_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uvicorn --factory hermes_project_stewardship.api.server:create_app --host 127.0.0.1 --port 9310
```

`python examples/example_project.py` runs the whole loop on a throwaway project. [What it shows](examples/example-project/README.md)

## Documentation

- [The Daily Check](docs/guides/daily-check.md)
- [Project memory, chat and Discord alerts](docs/guides/project-memory-chat-discord.md)
- [Archive, restore and file removal](docs/guides/lifecycle-archive-restore.md)
- [Backup, migration and recovery](docs/guides/migration-backup-recovery.md)
- [Who owns what](docs/guides/canonical-ownership-and-surfaces.md) · [What each surface supports](docs/surfaces/supported-surfaces.md)
- [Architecture](docs/architecture.md) · [API](docs/api.md) · [Threat model](docs/threat-model.md)
- [Roadmap](roadmap.md) · [Everything else](docs/README.md)

## Video transcript

<details>
<summary>From map to task · 60 seconds</summary>

Your agent changed one line. Why won’t this summary retry? Hermes Agent has over thirty thousand tracked files. Where do you start?

Here’s how the gateway and dashboard fit together. Switch to the build pipeline. Follow the branches. See the messages your code sends. Open the database diagram. Pick a table to see its connections.

Now switch to data flow. Here’s the agent. For this retry, I’d start inside the agent. Expand it. Now you can see which pieces make up the agent.

Rate limit credits. Sounds like the right place to fix it, doesn’t it? Look closer. This code reports limits. It doesn’t decide when to retry. Open the agent folder. See what depends on it, and what it uses.

Check the recent changes. There’s an edit to retries. Open the diff. On line twenty, retries dropped from one to zero. Back on the map, find that same commit.

Choose Make a task. Check the title, then confirm. Open the task. There’s the exact commit, ready to hand over. Guide your agent with Hermes Project Stewardship.

</details>

## Contributing

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Thanks to everyone who has reported a bug or sent a fix, including Apostol Apostolov (#6), Teknium (#2), Jaden Black (#43-#47) and akrdshv (#41).

## Licence

Apache-2.0. See [LICENSE](LICENSE).
