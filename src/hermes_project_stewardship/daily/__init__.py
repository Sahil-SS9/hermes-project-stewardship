"""The daily check: one look at every GitHub project a day, and a word only when something changed.

- ``github``: what is read, through the installed ``gh`` and its sign-in. Reads only.
- ``rules``: what counts as a problem. Plain functions over what was read; no network, no clock.
- ``words``: every sentence a person sees, one place for the app, the terminal and Discord.
- ``store``: the projects, problems and days, in Project Stewardship's own database.
- ``service``: finds projects, runs the check, looks back on the first day.
- ``timer``: starts the check once a day. No AI and no scheduled job of Hermes is involved.
"""
