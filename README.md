# Scheduled Tasks for Cockpit

A [Cockpit](https://cockpit-project.org/) plugin for a server's scheduled jobs: every systemd timer and cron job in one place, your own tasks, their run history and failure alerts. It appears under **System** in Cockpit's menu as **Scheduled Tasks**, with **Overview**, **Tasks**, **Logs** and **Settings** in its sidebar, in the same layout as Settings, Webhooks, Network, Storage Console, Cloud Sync and Media Manager. It took over Settings' Scheduled tasks page in Settings 0.7.0. Webhooks, which can start these tasks from another system, are their own plugin: [cockpit-webhooks](https://github.com/rzv1dk/cockpit-webhooks) (they were part of this plugin in 1.0.0).

It opens only with Cockpit's administrative access: in limited access it shows a lock screen and reads nothing.

## Shared with the other plugins

- **Version and one-click update in the title bar.** Next to the version number, the title bar shows whether it is the newest on GitHub (the latest release, or the main branch when that is newer). When it isn't, **Update to vX.Y.Z** installs it, with the progress in a dialog, then **Reload to finish update**. The check is kept for an hour. One-click updates need [Updates](https://github.com/rzv1dk/cockpit-updates), which installs the collection's installer.
- **Keep logs.** Every change is recorded, with who made it, in `/var/log/cockpit-scheduled-tasks`. On the Logs page, choose how long records are kept (7 days to a year, or forever; 90 days unless changed): older ones are deleted automatically. **Clear logs** deletes them all now and keeps one record saying who cleared them.
- **Export and import settings** (Settings): the tasks made here, to keep or to load on another server. Package timers, cron jobs and the alert token aren't included.

## Pages

### Overview

The first page: tiles for the number of tasks, failed ones (on their last run), those running now, disabled ones and whether failure alerts are on, each opening the matching list; a warning naming any failed tasks; and what runs next and what ran last, with how it went. **Version** (at the bottom) shows the installed version and the newest on GitHub (the latest release, or the main branch if it is newer; checked once an hour, or on **Check again**). When a newer one is there, **Update now** installs it with the Updates plugin's installer and shows its output; then **Reload Cockpit** loads it. Updating needs [Updates](https://github.com/rzv1dk/cockpit-updates) installed.

### Tasks

**Scheduled Tasks → Tasks** lists every systemd timer and cron job on the server in one table: what it runs, its schedule in plain words, its next and last run, and how the last run went. It also lists timers that accounts keep in their own systemd (`systemctl --user`, such as rootless Podman's), for accounts that are logged in or set to linger, and the scripts that `/etc/cron.daily`, weekly and monthly run. Jobs that belong to a plugin (Settings' automatic updates, Cloud Sync's sync jobs, Media Manager's YouTube and TV Shows timers) are labelled with a link to the plugin's own page, where they are changed. Filters show tasks created here, plugins', accounts' and the system's own, failed ones, and disabled ones, and a search box finds a task by name, command or account. Times are shown in the server's time zone, which the schedules use. It needs administrative access.

- **Run** starts a task once, and **Stop** ends a running one. For a cron job, Run runs the command with cron's environment through `systemd-run`, so its output can be shown.
- **Disable** and **Enable** stop and restart a task's schedule without deleting it. A timer is disabled and stopped with systemctl. A cron job in an account's crontab is commented out with `#cockpit-paused#`. Timers that a package ships disabled show as **Disabled** too and can be enabled. Cron jobs in `/etc/crontab` and `/etc/cron.d` are listed and can be run, but are enabled and disabled by their own package or plugin (editing a package's file makes its next upgrade ask about the change).
- **History** lists the last 10 runs with when each started, how long it took, how it went (succeeded, failed, timed out or stopped) and its exit code, and shows the output of any of them from the system journal. Cron keeps no output of its own, so for cron jobs only runs started here have a history.
- **New task** makes a systemd timer: a name, a description, the account it runs as, shell commands, and how often (every few minutes or hours, daily, chosen weekdays, monthly, or any systemd calendar expression), with a preview of the next runs. **Start from** fills the form with an example to adapt: back up a folder with rsync, delete old files, update Docker Compose containers, or restart a service. **Catch up** runs a task missed while the server was off. **More options**: **Stop after** ends a run that takes too long (`RuntimeMaxSec`), **Random delay** spreads start times (`RandomizedDelaySec`), a **working folder**, and **environment variables**. The command is kept in `/etc/cockpit-scheduled-tasks/tasks/NAME.sh`, readable only by root and the account the task runs as, its environment variables in `NAME.env` beside it, readable only by root (systemd reads it when the task starts, so they aren't in the unit, which any account can read), the units as `/etc/systemd/system/cockpit-task-NAME.service` and `.timer`, and output goes to the system journal. These tasks don't need this plugin to run, and keep running if it is removed.
- **Edit** and **Delete** work on tasks created here and on jobs in an account's crontab (`crontab -l -u ACCOUNT`); a crontab job's schedule is checked before it is saved. A package's timer (apt, fstrim and the like) has **Schedule**, which changes when it runs through a systemd override in `/etc/systemd/system/UNIT.timer.d/cockpit-scheduled-tasks-schedule.conf`, so package upgrades keep the change; **Restore the package's schedule** removes it. Plugins' tasks are changed on the plugin's own page, and accounts' own timers by the account.
- When Updates' **Notifications** (Updates > Settings) are on and send task failures, they take over: this plugin's own alerts check turns itself off, and **Settings** links there instead. Otherwise:
- **Failure alerts** (on **Settings**; optional, off until turned on): every 10 minutes a timer (`cockpit-scheduled-tasks-watch.timer`) checks for tasks whose last run failed or timed out since the last check and sends one message for each by HTTPS POST to an address you give, for example an [ntfy](https://ntfy.sh) topic, which the ntfy phone app shows as a notification. An access token, if given, is sent as a Bearer token and kept in `/etc/cockpit-scheduled-tasks/task-alerts.json`, readable only by root. **Save and send a test** checks the address. The **Overview** page shows how many tasks failed, with a link to them.
- Every change made here (created, changed, run, stopped, enabled, disabled, deleted, alerts turned on or off) is recorded with the account that made it, and shown on **Logs** with every task run.

### Logs

**Logs** lists, newest first, task runs from the system journal and every change made here with who made it, including changes made in Settings before the move. Filter by type and time (the last hour to 30 days) and search; **Details** shows a change's full record.

### Settings

**Settings** holds failure alerts, and shows the version and where things are kept.

## Moving over from Settings

Installing Scheduled Tasks moves everything over by itself (`cockpit-scheduled-tasks-runner migrate`, safe to repeat): task scripts from `/etc/cockpit-settings/tasks` to `/etc/cockpit-scheduled-tasks/tasks`, alert settings and run history; task units are pointed at the new folder (their names, `cockpit-task-*`, stay), and the alerts check is renamed `cockpit-scheduled-tasks-watch.timer`, staying on if it was on. Tasks keep running throughout. Webhooks are moved by the Webhooks plugin. Each run of `migrate` also makes private the files of tasks made by versions before 1.6.3: their scripts become readable only by root and the account they run as, and their environment variables move from the unit to the root-only `NAME.env`. Updating Settings with its installer brings Scheduled Tasks (and Webhooks) along when they were set up there.

## How it works

The pages run a root helper, `/usr/local/sbin/cockpit-scheduled-tasks-runner`, through Cockpit's administrative access. It takes requests as JSON, checks every value (names, schedules, accounts, addresses) before using it, and records each change in `/var/log/cockpit-scheduled-tasks`, which Settings also shows in its Logs.

## Install

The easiest way is **Updates → Plugins → Install** if you use [Settings](https://github.com/rzv1dk/cockpit-updates), which also updates and removes it. From the command line, for the account you sign in to Cockpit with:

```sh
curl -fsSL https://github.com/rzv1dk/cockpit-scheduled-tasks/releases/latest/download/install.sh | sh
```

It uses the installer shared by all the plugins, asks for `sudo`, installs the pages into your account's Cockpit folder (`~/.local/share/cockpit/cockpit-scheduled-tasks`) and the helper into `/usr/local/sbin`, and moves Settings' tasks over. Add `-s -- --remove` after `sh` to remove it: tasks keep running; failure alerts, which need the helper, are turned off; settings and logs are kept.

## Tests

`python3 tests/runner.test.py` checks schedules, run history, alerts and moving over from Settings in temporary folders, without touching cron, systemd or services. `python3 tests/ui/ui.test.py` opens Tasks, Logs and Settings in headless Chrome against sample data (needs `pip install playwright` and Google Chrome; `UI_SHOTS=folder` saves screenshots). The release workflow runs both.

## Releases

Merging a change to `main` that raises `VERSION` publishes that version: once the tests pass, the workflow creates the `vX.Y.Z` tag and the release by itself. A push to `main` whose version already has a tag publishes nothing. Pushing a `vX.Y.Z` tag by hand still works.

Pushing a tag such as `v1.0.0` runs `.github/workflows/release.yml`: it checks syntax and that `VERSION`, `app.js`, the helper and the tag agree, runs the tests, and publishes `cockpit-scheduled-tasks-vX.Y.Z.tar.gz`, `install.sh` and `SHA256SUMS`, signed with a GitHub artifact attestation (`gh attestation verify FILE --repo rzv1dk/cockpit-scheduled-tasks`).

## License

Apache License 2.0.
