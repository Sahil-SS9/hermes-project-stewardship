# Repository layout

```
src/hermes_project_stewardship/        the Python backend
  plugin.py, bot_context.py            what Hermes loads: tools, slash commands, a project's memory for its bots
  api/, cli/, gateway/                 the ways in: HTTP, stewardctl, chat commands
  persistence/                         the SQLite store, its migrations, and the only code that writes to it
  domain/, dockyard/                   the shared words, models and rules
  kanban/                              the only door to Hermes's projects, boards and tasks
  cycles/, verification/               the check of a project, and the evidence it rests on
  objectives/, observation/            goals, and what happened after work was done
  daily/, projectmap/                  the Daily Check and the Project Map
  onboarding/, events/                 setting a project up, and notifications
  security/                            untrusted text, and the allowlisted command runner
  runtime.py, own_process.py           which database, and which Hermes home

hermes_dockyard_plugin/desktop/        the Hermes Desktop app. Edit src/, then run build.mjs. Its browser tests are here too
hermes_dockyard_plugin/dashboard/      the Hermes dashboard plugin. Edit src/, then run its build
desktop/, dashboard/                   the built copies Hermes installs. Never edit these by hand

tests/                                 the Python tests
scripts/                               the same checks as GitHub runs, and the run against a real Hermes
examples/example_project.py            the whole loop on a throwaway project
skill/project-stewardship/SKILL.md     how a bot looks after a project
docs/                                  everything written down, listed in docs/README.md
```
