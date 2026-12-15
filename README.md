# Scheduled Tasks for Cockpit

A [Cockpit](https://cockpit-project.org/) plugin for a server's scheduled jobs: every systemd timer and cron job in one place, your own tasks, failure alerts, and webhooks that let another system start a command or a task. It adds two entries under **System** in Cockpit's menu, **Scheduled Tasks** and **Webhooks**, each with its own **Logs** and **Settings**, in the same layout as Settings, Network, Storage Console, Cloud Sync and Media Manager. It took over Settings' Scheduled tasks and Webhooks pages in Settings 0.7.0.

Both pages open only with Cockpit's administrative access: in limited access they show a lock screen and read nothing.

## Pages

### Tasks

**Scheduled Tasks → Tasks** lists every systemd timer and cron job on the server in one table: what it runs, its schedule in plain words, its next and last run, and how the last run went. It also lists timers that accounts keep in their own systemd (`systemctl --user`, such as rootless Podman's), for accounts that are logged in or set to linger, and the scripts that `/etc/cron.daily`, weekly and monthly run. Jobs that belong to a plugin (Settings' automatic updates, Cloud Sync's sync jobs, Media Manager's YouTube and TV Shows timers) are labelled with a link to the plugin's own page, where they are changed. Filters show tasks created here, plugins', accounts' and the system's own, failed ones, and disabled ones, and a search box finds a task by name, command or account. Times are shown in the server's time zone, which the schedules use. It needs administrative access.

- **Run now** starts a task once, and **Stop** ends a running one. For a cron job, Run now runs the command with cron's environment through `systemd-run`, so its output can be shown.
- **Disable** and **Enable** stop and restart a task's schedule without deleting it. A timer is disabled and stopped with systemctl. A cron job in an account's crontab is commented out with `#cockpit-paused#`. Timers that a package ships disabled show as **Disabled** too and can be enabled. Cron jobs in `/etc/crontab` and `/etc/cron.d` are listed and can be run, but are enabled and disabled by their own package or plugin (editing a package's file makes its next upgrade ask about the change).
- **History** lists the last 10 runs with when each started, how long it took, how it went (succeeded, failed, timed out or stopped) and its exit code, and shows the output of any of them from the system journal. Cron keeps no output of its own, so for cron jobs only runs started here have a history.
- **New task** makes a systemd timer: a name, a description, the account it runs as, shell commands, and how often (every few minutes or hours, daily, chosen weekdays, monthly, or any systemd calendar expression), with a preview of the next runs. **Start from** fills the form with an example to adapt: back up a folder with rsync, delete old files, update Docker Compose containers, or restart a service. **Catch up** runs a task missed while the server was off. **More options**: **Stop after** ends a run that takes too long (`RuntimeMaxSec`), **Random delay** spreads start times (`RandomizedDelaySec`), a **working folder**, and **environment variables**. The command is kept in `/etc/cockpit-scheduled-tasks/tasks/NAME.sh`, the units as `/etc/systemd/system/cockpit-task-NAME.service` and `.timer`, and output goes to the system journal. These tasks don't need this plugin to run, and keep running if it is removed.
- **Edit** and **Delete** work on tasks created here and on jobs in an account's crontab (`crontab -l -u ACCOUNT`); a crontab job's schedule is checked before it is saved. A package's timer (apt, fstrim and the like) has **Schedule**, which changes when it runs through a systemd override in `/etc/systemd/system/UNIT.timer.d/cockpit-scheduled-tasks-schedule.conf`, so package upgrades keep the change; **Restore the package's schedule** removes it. Plugins' tasks are changed on the plugin's own page, and accounts' own timers by the account.
- **Failure alerts** (on **Settings**; optional, off until turned on): every 10 minutes a timer (`cockpit-scheduled-tasks-watch.timer`) checks for tasks whose last run failed or timed out since the last check and sends one message for each by HTTPS POST to an address you give, for example an [ntfy](https://ntfy.sh) topic, which the ntfy phone app shows as a notification. An access token, if given, is sent as a Bearer token and kept in `/etc/cockpit-scheduled-tasks/task-alerts.json`, readable only by root. **Save and send a test** checks the address. The **Overview** page shows how many tasks failed, with a link to them.
- Every change made here (created, changed, run, stopped, enabled, disabled, deleted, alerts turned on or off) is recorded with the account that made it, and shown on **Logs** with every task run.

### Webhooks

**Webhooks → Webhooks** gives another system (Home Assistant, a CI pipeline, a NAS, a phone shortcut) a secret link that runs something on this server. Each webhook either runs its own commands as a chosen account, or starts one of the scheduled tasks (a systemd timer), and can have a time limit. It can be created, edited, enabled, disabled, run by hand, stopped and deleted, and **History** shows its recent calls (when, from which address, and the answer) and its runs with their output. **Copy link** copies the link with its secret; the list shows only the address and port. **Edit → Make a new secret link** replaces the secret, and the old link stops working.

- Call it with `curl -X POST LINK` (or GET, if the webhook allows it). It answers at once: `202 {"status": "started"}`, `409` if it is still running, `429` if called again within 2 seconds, `403` while disabled, and `404` for an unknown link (after a one-second pause, to slow guessing). The request body is ignored.
- The **Listener** (on **Settings**) is off until turned on. Choose the port (default 9091), HTTPS with Cockpit's own certificate or plain HTTP (for a private network such as Tailscale, or behind a reverse proxy), and where it accepts calls: all addresses, whole interfaces (such as `tailscale0`, which follows its addresses if they change) or single addresses. It warns when the firewall blocks the port.
- The listener is a small service (`cockpit-scheduled-tasks-webhooks.service`) that only checks the secret and starts the webhook's own service (`cockpit-hook-NAME.service`). The work runs in that service, with its account, time limit and journal. Webhook settings and secrets are in `/etc/cockpit-scheduled-tasks/webhooks.json`, readable only by root. Every change is recorded in **Logs**, and removing Scheduled Tasks turns the listener off.
- Anyone who has a link can start that webhook, so keep links private, prefer a private network, and use HTTPS when calls cross a network you don't control.

### Logs

Each page's **Logs** lists, newest first, its runs from the system journal (for Webhooks also the calls the listener answered, with the address and the answer) and every change made there with who made it, including changes made in Settings before the move. Filter by type and time (the last hour to 30 days) and search; **Details** shows a change's full record.

### Settings

**Scheduled Tasks → Settings** holds failure alerts; **Webhooks → Settings** holds the listener. Both show the version and where things are kept.

## Moving over from Settings

Installing Scheduled Tasks moves everything over by itself (`cockpit-scheduled-tasks-runner migrate`, safe to repeat): task and webhook scripts from `/etc/cockpit-settings` to `/etc/cockpit-scheduled-tasks`, webhook settings and secrets, alert settings, run and call history; task units are pointed at the new folder (their names, `cockpit-task-*` and `cockpit-hook-*`, stay), and the alerts check and webhook listener are renamed (`cockpit-scheduled-tasks-watch.timer`, `cockpit-scheduled-tasks-webhooks.service`), staying on if they were on. Tasks keep running throughout, and webhook links keep working. Updating Settings with its installer brings Scheduled Tasks along when tasks or webhooks were set up there.

## How it works

The pages run a root helper, `/usr/local/sbin/cockpit-scheduled-tasks-runner`, through Cockpit's administrative access. It takes requests as JSON, checks every value (names, schedules, accounts, addresses) before using it, and records each change in `/var/log/cockpit-scheduled-tasks`, which Settings also shows in its Logs.

## Install

The easiest way is **Settings → Plugins → Install** if you use [Settings](https://github.com/rzv1dk/cockpit-settings), which also updates and removes it. From the command line, for the account you sign in to Cockpit with:

```sh
curl -fsSL https://github.com/rzv1dk/cockpit-scheduled-tasks/releases/latest/download/install.sh | sh
```

It uses the installer shared by all the plugins, asks for `sudo`, installs the pages into your account's Cockpit folder (`~/.local/share/cockpit/cockpit-scheduled-tasks`) and the helper into `/usr/local/sbin`, and moves Settings' tasks and webhooks over. Add `-s -- --remove` after `sh` to remove it: tasks keep running; failure alerts and the webhook listener, which need the helper, are turned off; settings and logs are kept.

## Tests

`python3 tests/runner.test.py` checks schedules, run history, alerts, webhooks and moving over from Settings in temporary folders, without touching cron, systemd or services. `python3 tests/ui/ui.test.py` opens both pages, their Logs and Settings, in headless Chrome against sample data (needs `pip install playwright` and Google Chrome; `UI_SHOTS=folder` saves screenshots). The release workflow runs both.

## Releases

Pushing a tag such as `v1.0.0` runs `.github/workflows/release.yml`: it checks syntax and that `VERSION`, `app.js`, the helper and the tag agree, runs the tests, and publishes `cockpit-scheduled-tasks-vX.Y.Z.tar.gz`, `install.sh` and `SHA256SUMS`, signed with a GitHub artifact attestation (`gh attestation verify FILE --repo rzv1dk/cockpit-scheduled-tasks`).

## License

Apache License 2.0.
