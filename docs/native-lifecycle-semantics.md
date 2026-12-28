# Native task lifecycle semantics

Project Stewardship delegates status changes to the native Hermes lifecycle functions; it does not represent manual status changes as verified worker execution.

- An unclaimed task has no run identity to protect. Where the native host permits it, an explicit review request (including `force_review=True`) and subsequent completion may therefore occur without `expected_run_id`. This is a manual lifecycle action, not evidence that a worker ran.
- `create_task(initial_status="review" | "done")` records a task directly in the requested lifecycle state through native review/completion operations. No worker run is implied. Native events and completion timestamps remain authoritative; outcome verification is a separate requirement.
- For a task with a current run, transitions require its matching `expected_run_id`, except the explicit force-review path. Completion does not inherit that exception.
- A Backlog item, an epic and a workflow step wait from the moment they are made. Hermes keeps such a card in its `backlog` state where it has one, and otherwise in `blocked`, the state it keeps for a person; Project Stewardship reads both as Backlog. It never leaves one in `triage`: with Hermes's default settings an AI rewrites and starts whatever is there. A card that somebody blocked, that gave up, or that was made outside Project Stewardship is still Blocked.
- Hermes's own board shows a card that waits in `blocked` under Blocked, and after a day it adds that nobody has looked at it.
- Giving an item to a bot starts it: by assigning it, by making it for a bot, or by approving an initiative for one. It is given whole or not at all. An item says so itself (`starts_when_given`). An epic and a sign-off are no work for a bot, a workflow hands over its own steps when their turn comes, and an assignee whom Hermes doesn't run tasks for starts nothing.
- Epics are grouping records, not running tasks. Native dependency and completion restrictions still apply.

These semantics describe the existing adapter, not additional automation authority. Approval, execution and verified outcome remain separate concepts.
