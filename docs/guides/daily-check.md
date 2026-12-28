# The daily check

Once a day Project Stewardship looks at every GitHub project you watch and tells you only what changed. On a quiet day you hear nothing.

It has a tab of its own in the app, **Daily check**. The projects don't have to be set up in Project Stewardship.

## Switch it on

Open the tab. It lists the projects you worked on in the last 45 days: your own, and those you run for an organisation. Copies of other people's projects (forks) are left out unless you tick them. Untick what you don't want, pick a time, and press the button.

You need the [GitHub command line tool](https://cli.github.com), signed in with `gh auth login`.

The first check also looks back over the last 60 days, so you can see what it would have told you.

## What it checks

| Check | A problem when |
|---|---|
| **Builds** | The newest build on the main branch fails. Several failing builds of one project are one problem. |
| **Replies** | Somebody from outside has waited three days or more for an answer on an issue or pull request. You choose the number of days. |
| **Your own check** | A command you added for a project fails, for example its tests. |

What does **not** count as a problem:

- A build GitHub never started, because it had no machine free. The project is listed under "Couldn't check".
- GitHub refusing to start builds because a payment failed. That is one problem of your account, not one of every project.
- Drafts, bots, and people who work on the project with you.

Only a check that passes closes a problem. If GitHub can't be reached, nothing changes and the page says why. A project GitHub can't find any more stays on your list until you take it off: perhaps only the sign-in changed.

## When there is a problem

- **Make a task.** It holds everything known about the problem and says what a bot may not do: merge, push to the main branch, or post on GitHub. It waits on its own board in Hermes, "Daily check", until you give it to a bot. You can take it back, which stops the bot.
- **Put it aside.** Until it breaks again, for a week, or by not checking that any more in this project.

If a task is done and the problem is still there, you hear that once.

## Your own check

On a project's page, press **Add a check**. Give the folder of your copy on this computer and one command, for example `npm test`. It runs once right away, so you see whether it works, and then with every daily check.

- Only a signed-in person can add or start one. Bots can read the daily check, but not change it.
- The folder must be a copy of that project, and the command must start with a known tool: `python`, `pytest`, `npm`, `npx`, `cargo` or `make`. There is no shell, so `&&` and `|` don't work.
- It runs as you, for ten minutes at most, without the keys Hermes holds, and it is stopped when Hermes is closed. Only add it for projects you trust: a test can do whatever your account can.

## How you hear about it

In the tab and in Notifications, always. As a pop-up and on Discord when something is new; each has a switch in the tab's settings. Discord uses the same cron job as [your other alerts](project-memory-chat-discord.md).

If the check itself stops working, you hear that once: at once when only you can help, for example when GitHub wants you to sign in again, and otherwise after two days. So silence means that all is quiet.

## When it runs

At the time you chose, in the Hermes gateway or in the app, whichever is running. If the computer was off, it runs as soon as one of them is up again. A database lock makes sure that only one of them does the work. No Hermes cron job is needed and no AI is involved.

## In the terminal

```
stewardctl daily-check start
stewardctl daily-check status
stewardctl daily-check run
stewardctl daily-check stop
```

`start --project OWNER/NAME` watches only the projects you name.

## What it reads and keeps

It asks GitHub only questions, through `gh` and its own sign-in; Project Stewardship never sees the token. It keeps the names of your projects, the problems it found, and one row for every day, in its own database on your computer. Days and closed problems are deleted after a year.
