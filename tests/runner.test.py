#!/usr/bin/python3
"""Unit tests for cockpit-scheduled-tasks-runner: schedules, run history, alerts, webhooks and moving over from
Settings. Everything happens in temporary folders; no real crontab, systemd unit or service is touched."""
import importlib.machinery
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
m = importlib.machinery.SourceFileLoader("cockpit_scheduled_tasks_test", str(Path(__file__).resolve().parents[1] / "cockpit-scheduled-tasks-runner")).load_module()
_scratch = tempfile.TemporaryDirectory(prefix="cockpit-scheduled-tasks-test-")
root = Path(_scratch.name)
m.STATE, m.LOGS, m.RUN = root / "state", root / "logs", root / "run"
m.TASK_STATE = m.STATE / "tasks.json"
m.HOOK_CALLS = m.STATE / "webhook-calls.json"

# Scheduled tasks: the cron reader and the schedule helpers (no real crontab or systemd).
from datetime import datetime
def stamps(expr, after, count=1):
    return [t.strftime("%a %Y-%m-%d %H:%M") for t in m.cron_next(expr, datetime.strptime(after, "%Y-%m-%d %H:%M"), count)]
assert stamps("*/5 * * * *", "2026-12-15 10:02", 2) == ["Tue 2026-12-15 10:05", "Tue 2026-12-15 10:10"]
assert stamps("0 9 * * mon-fri", "2026-12-18 10:00") == ["Mon 2026-12-21 09:00"], "skips the weekend"
assert stamps("@monthly", "2026-12-15 10:00") == ["Fri 2027-01-01 00:00"]
assert stamps("30 2 1 * sun", "2026-12-15 10:00") == ["Sun 2026-12-20 02:30"], "day or weekday when both are set"
assert stamps("0 0 29 2 *", "2026-12-15 10:00") == ["Tue 2028-02-29 00:00"]
for bad in ("61 * * * *", "* * *", "0 25 * * *", "@sometimes", "*/0 * * * *"):
    try:
        m.cron_parse(bad)
    except (ValueError, RuntimeError):
        pass
    else:
        raise AssertionError(f"{bad} should be refused")
assert m.cron_describe("*/5 * * * *") == "Every 5 minutes"
assert m.cron_describe("30 6 * * *") == "Daily at 06:30"
assert m.calendar_describe("*-*-* 06,18:00:00") == "Daily at 06:00, 18:00"
assert m.calendar_describe("Mon,Fri *-*-* 07:15:00") == "Weekly on Mon, Fri at 07:15"
assert m.calendar_describe("*-*-* 00/6:05:00") == "Every 6 hours at :05"
assert m.calendar_for({"kind": "minutes", "every": 15}) == "*:0/15"
assert m.calendar_for({"kind": "daily", "time": "02:30"}) == "*-*-* 02:30:00"
assert m.calendar_for({"kind": "weekly", "time": "07:15", "days": ["Mon", "Fri"]}) == "Mon,Fri *-*-* 07:15:00"
assert m.calendar_for({"kind": "monthly", "day": 28, "time": "01:00"}) == "*-*-28 01:00:00"
for bad in ({"kind": "minutes", "every": 7}, {"kind": "daily", "time": "25:00"}, {"kind": "weekly", "time": "07:15", "days": []},
            {"kind": "monthly", "day": 31, "time": "01:00"}, {"kind": "custom", "calendar": "x\nOnBootSec=1"}, {"kind": "nope"}):
    try:
        m.calendar_for(bad)
    except (ValueError, RuntimeError):
        pass
    else:
        raise AssertionError(f"{bad} should be refused")
crontab = '''MAILTO=""
# Say hello
*/5 * * * * echo hello
#cockpit-paused# 0 1 * * * backup.sh

# m h dom mon dow command
# An example of a longer explanation
17 * * * * cd / && run-parts --report /etc/cron.hourly
'''
jobs = m.cron_lines(crontab, "crontab", "tester")
assert [j["comment"] for j in jobs] == ["Say hello", "", ""], jobs
assert [j["paused"] for j in jobs] == [False, True, False]
assert jobs[0]["env"] == {"MAILTO": ""} and jobs[0]["user"] == "tester"
assert m.cron_name(jobs[2]) == "Hourly scripts in /etc/cron.hourly" and m.cron_name(jobs[1]) == "backup.sh"
assert len({j["id"] for j in jobs}) == 3
system = m.cron_lines("# Nightly photos\n15 3 * * * root /usr/bin/true\n", "/etc/cron.d/cloud-sync", None)
assert system[0]["user"] == "root" and system[0]["comment"] == "Nightly photos"
props = "Id=x.timer\nTimersMonotonic={ OnUnitActiveUSec=1d ; next_elapse=0 }\nTimersMonotonic={ OnBootUSec=15min ; next_elapse=0 }\n"
m.tool = lambda argv, text=None, timeout=60: SimpleNamespace(returncode=0, stdout=props, stderr="")
assert m.calendar_text(m.unit_properties(["x.timer"], ["Id", "TimersMonotonic"])["x.timer"]["TimersMonotonic"])[1] == [("OnUnitActiveUSec", "1d"), ("OnBootUSec", "15min")]
print("Scheduled tasks tests passed.")

# Run history from journal entries; options read back from a task's units; alert settings checked.
E = lambda at, inv, **f: (at, inv, {"MESSAGE": "", **f})
entries = [E(100, "a" * 32, MESSAGE="Starting x...", JOB_TYPE="start"), E(101, "a" * 32, MESSAGE="hello"),
           E(102, "a" * 32, MESSAGE="Finished x.", JOB_TYPE="start", JOB_RESULT="done"),
           E(200, "b" * 32, MESSAGE="Starting x...", JOB_TYPE="start"),
           E(205, "b" * 32, MESSAGE="x: Main process exited, code=exited, status=3/NOTIMPLEMENTED", EXIT_CODE="exited", EXIT_STATUS="3"),
           E(205, "b" * 32, MESSAGE="x: Failed with result 'exit-code'."),
           E(300, "c" * 32, MESSAGE="Starting x..."), E(310, "c" * 32, MESSAGE="x: Main process exited, code=killed, status=15/TERM",
                                                         EXIT_CODE="killed", EXIT_STATUS="15"),
           E(310, "c" * 32, MESSAGE="Stopped x."),
           E(400, "d" * 32, MESSAGE="x: Failed with result 'timeout'."),
           E(500, "e" * 32, MESSAGE="Starting x...")]
runs = m.run_history(entries)
assert [(r["result"], r["exit"]) for r in runs] == [("running", None), ("timeout", None), ("stopped", None), ("failed", "3"), ("success", None)], runs
assert runs[-1]["lines"] == 1 and runs[3]["end"] - runs[3]["start"] == 5
with tempfile.TemporaryDirectory() as units:
    m.TASK_UNITS = Path(units)
    (m.TASK_UNITS / "cockpit-task-x.service").write_text('[Service]\nWorkingDirectory=/srv/x\nEnvironment="A=1 \\"q\\" 50%%"\nRuntimeMaxSec=60min\n')
    (m.TASK_UNITS / "cockpit-task-x.timer").write_text("[Timer]\nRandomizedDelaySec=5min\n")
    assert m.task_options("x") == {"timeLimit": 60, "randomDelay": 5, "workdir": "/srv/x", "env": ['A=1 "q" 50%']}, m.task_options("x")
    assert m.task_options("missing")["timeLimit"] == 0
    m.TASK_ALERTS = Path(units) / "alerts.json"
    m.has_systemd = lambda: False
    m.log_change = lambda *a: None
    for bad in ({"enabled": True, "url": "http://example.com/t"}, {"enabled": True, "url": "https://"}, {"enabled": True, "url": "https://x.test/t", "token": "a b"}):
        try:
            m.save_alerts(bad)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"{bad} should be refused")
    assert m.save_alerts({"enabled": True, "url": "https://ntfy.example/topic", "token": "tk"}) == {"enabled": True, "url": "https://ntfy.example/topic", "hasToken": True}
    assert oct(m.TASK_ALERTS.stat().st_mode & 0o777) == "0o600", "the token file is private"
    assert m.save_alerts({"enabled": True, "url": "https://ntfy.example/topic"})["hasToken"], "a blank token keeps the saved one"
print("Run history, task options and alert settings tests passed.")



# Moving over from Settings: scripts, settings files and history move; task units point at the new folders.
old, new, units = root / "old-etc", root / "new-etc", root / "units"
m.OLD_ETC, m.OLD_STATE, m.ETC, m.TASK_UNITS = old, root / "old-state", new, units
m.TASK_SCRIPTS, m.TASK_ALERTS = new / "tasks", new / "task-alerts.json"
m.has_systemd = lambda: False
for folder in (old / "tasks", old / "webhooks", m.OLD_STATE, units / "apt-daily.timer.d"):
    folder.mkdir(parents=True)
(old / "tasks" / "backup.sh").write_text(f"#!/bin/sh\n{m.OLD_MARK} Task backup.\necho hi\n")
(old / "tasks" / "backup.sh").chmod(0o750)
(old / "webhooks" / "deploy.sh").write_text(f"#!/bin/sh\n{m.OLD_MARK} Webhook deploy.\ngit pull\n")
(old / "webhooks.json").write_text('{"hooks": {"deploy": {}}}')
(old / "task-alerts.json").write_text('{"enabled": false}')
(m.OLD_STATE / "tasks.json").write_text('{"runs": {}}')
(m.OLD_STATE / "webhook-calls.json").write_text("{}")
(units / "cockpit-task-backup.service").write_text(f"{m.OLD_MARK}\n[Service]\nExecStart=/bin/sh {old}/tasks/backup.sh\n")
(units / "cockpit-hook-deploy.service").write_text(f"{m.OLD_MARK}\n[Service]\nExecStart=/bin/sh {old}/webhooks/deploy.sh\n")
(units / "apt-daily.timer.d" / m.OLD_OVERRIDE).write_text(f"{m.OLD_MARK} Schedule changed.\n[Timer]\nOnCalendar=\nOnCalendar=*-*-* 03:00:00\n")
(units / "other.service").write_text(f"[Service]\nExecStart=/bin/sh {old}/tasks/backup.sh\n")  # not ours: left alone
m.log_change = lambda *a, **k: None
m.task_owner = lambda user: (os.getuid(), os.getgid())  # root and the account's group on a real server
result = m.migrate()
assert (new / "tasks" / "backup.sh").read_text() == f"#!/bin/sh\n{m.TASK_MARK} Task backup.\necho hi\n"
assert (new / "tasks" / "backup.sh").stat().st_mode & 0o777 == 0o750, "permissions are kept"
assert not (old / "tasks").exists()
assert (old / "webhooks" / "deploy.sh").exists() and (old / "webhooks.json").exists(), "webhooks are left for the Webhooks plugin"
assert m.TASK_STATE.exists() and m.TASK_ALERTS.exists() and not (m.OLD_STATE / "tasks.json").exists()
assert f"ExecStart=/bin/sh {new}/tasks/backup.sh" in (units / "cockpit-task-backup.service").read_text()
assert m.TASK_MARK in (units / "cockpit-task-backup.service").read_text()
assert f"ExecStart=/bin/sh {old}/webhooks/deploy.sh" in (units / "cockpit-hook-deploy.service").read_text(), "and their units"
assert (units / "apt-daily.timer.d" / m.OVERRIDE_NAME).exists() and not (units / "apt-daily.timer.d" / m.OLD_OVERRIDE).exists()
assert str(old) in (units / "other.service").read_text(), "units that aren't ours are left alone"
assert any("updated 2 task units" in d for d in result["done"]), result
assert m.migrate() == {"done": []}, "a second run changes nothing"
print("Moving over from Settings tests passed.")

# Export and import: the tasks made here, checked as when saved on the page.
import tempfile as _tf
with _tf.TemporaryDirectory() as units:
    m.TASK_UNITS = Path(units)
    (m.TASK_UNITS / f"{m.TASK_PREFIX}backup.timer").write_text("[Timer]\nOnCalendar=*-*-* 02:30:00\nPersistent=true\n")
    m.list_tasks = lambda: {"tasks": [
        {"id": f"timer:{m.TASK_PREFIX}backup.timer", "kind": "timer", "unit": f"{m.TASK_PREFIX}backup.timer", "createdHere": True,
         "description": "Nightly backup", "user": "root", "command": "echo backup", "persistent": True, "enabled": True, "paused": False,
         "options": {"timeLimit": 30, "randomDelay": 0, "workdir": "", "env": ["A=1"]}},
        {"id": "timer:apt-daily.timer", "kind": "timer", "unit": "apt-daily.timer", "createdHere": False, "description": "", "user": "root",
         "command": "x", "enabled": True},
        {"id": "crontab:alice:1", "kind": "cron", "unit": "", "createdHere": False, "description": "", "user": "alice", "command": "y", "enabled": True}]}
    m.alert_settings = lambda: {"enabled": True, "url": "https://ntfy.example/x", "token": "secret-token"}
    exported = m.settings_export()
    assert exported["plugin"] == "scheduled-tasks" and [t["name"] for t in exported["tasks"]] == ["backup"], exported
    task = exported["tasks"][0]
    assert task["schedule"] == {"kind": "custom", "calendar": "*-*-* 02:30:00"} and task["catchUp"] and task["timeLimit"] == 30 and task["env"] == ["A=1"]
    assert "secret-token" not in json.dumps(exported), "the alert token stays out"
    saved = []
    def fake_save(request):
        if request.get("command") == "fail":
            raise RuntimeError("Enter the command to run.")
        saved.append(request)
        return {"saved": request.get("name") or request.get("id")}
    m.task_save = fake_save
    m.log_change = lambda *a, **k: None
    data = {**exported, "tasks": [task, {**task, "name": "weekly-report", "command": "echo report"}, {**task, "name": "broken", "command": "fail"},
                                  {**task, "name": "Bad Name!"}]}
    result = m.settings_import({"data": data})
    assert result["created"] == ["weekly-report"] and result["skipped"] == ["backup"] and [f["name"] for f in result["failed"]] == ["broken", "Bad Name!"], result
    assert saved[-1]["name"] == "weekly-report" and saved[-1]["schedule"]["calendar"] == "*-*-* 02:30:00"
    result = m.settings_import({"data": data, "replace": True})
    assert result["updated"] == ["backup"] and saved[-2]["id"] == f"timer:{m.TASK_PREFIX}backup.timer", (result, saved[-2])
    for bad in ({"data": {"plugin": "webhooks", "tasks": []}}, {"data": []}, {"data": {"plugin": "scheduled-tasks", "tasks": [{}] * 501}}):
        try:
            m.settings_import(bad)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"accepted {bad}")
print("Export and import of tasks tests passed.")

# Security: task files are private, environment variables stay out of the unit (which any account can read through
# systemd), schedules and account-named units are never read as options, and the alert token stays with its host.
import shutil
import subprocess
import urllib.request
s = importlib.machinery.SourceFileLoader("cockpit_scheduled_tasks_security", str(Path(__file__).resolve().parents[1] / "cockpit-scheduled-tasks-runner")).load_module()
with tempfile.TemporaryDirectory() as folder:
    base = Path(folder)
    s.STATE, s.LOGS, s.RUN, s.ETC = base / "state", base / "logs", base / "run", base / "etc"
    s.TASK_STATE, s.TASK_UNITS, s.TASK_SCRIPTS = s.STATE / "tasks.json", base / "units", s.ETC / "tasks"
    s.TASK_UNITS.mkdir()
    me = (os.getuid(), os.getgid())
    owners = []
    s.task_owner = lambda user: owners.append(user) or me  # root and the account's group on a real server
    logged = []
    s.log_change = lambda action, details, *a: logged.append(f"{action}\n{details}")
    s.has_systemd = lambda: True
    s.task_accounts = lambda: ["root", "tester"]
    ran = []
    def fake_tool(argv, text=None, timeout=30):
        ran.append(argv)
        if argv[:2] == ["systemd-analyze", "calendar"]:
            expr = argv[-1]
            ok = not expr.startswith("-")
            return SimpleNamespace(returncode=0, stderr="", stdout=f"Normalized form: {expr}\n    Next elapse: Mon 2026-12-21 02:30:00 UTC\n" if ok else "help text\n")
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    s.tool = fake_tool
    values = ['A=plain', 'B=with "quotes" and \\backslash\\', 'C=$HOME `id` 50% ${X}', 'D= spaced  ', "E='single'"]
    assert s.task_save({"name": "secret-job", "description": "Uses a token", "user": "tester", "command": "echo hi",
                        "schedule": {"kind": "daily", "time": "02:30"}, "env": values}) == {"saved": "secret-job"}
    assert ["systemd-analyze", "calendar", "--iterations=3", "--", "*-*-* 02:30:00"] in ran, "a schedule is never an option"
    script, env_file = s.TASK_SCRIPTS / "secret-job.sh", s.TASK_SCRIPTS / "secret-job.env"
    service = (s.TASK_UNITS / "cockpit-task-secret-job.service").read_text()
    assert script.stat().st_mode & 0o777 == 0o750 and "tester" in owners, "the script is readable by root and the task's account only"
    assert env_file.stat().st_mode & 0o777 == 0o600, "the environment file is root's alone"
    assert f"EnvironmentFile={env_file}\n" in service and "Environment=" not in service and "plain" not in service, service
    assert s.task_options("secret-job")["env"] == values, s.task_options("secret-job")
    assert "plain" not in logged[-1] and "A=(value not logged)" in logged[-1], logged[-1]
    # systemd reads an environment file as a shell reads double quotes: check the file with sh itself.
    if shutil.which("sh"):
        shown = subprocess.run(["sh", "-c", '. "$1"; for v in "$A" "$B" "$C" "$D" "$E"; do printf "%s\\n" "$v"; done', "sh", str(env_file)],
                               capture_output=True, text=True, check=True).stdout.split("\n")[:5]
        assert shown == [v.split("=", 1)[1] for v in values], shown
    # Saving again without variables removes the file and the line.
    s.find_task = lambda i: {"id": i, "kind": "timer", "unit": "cockpit-task-secret-job.timer", "createdHere": True, "can": {"edit": True},
                             "user": "tester", "command": "echo hi", "schedule": "", "options": {}}
    s.task_save({"id": "timer:cockpit-task-secret-job.timer", "command": "echo hi", "user": "root", "schedule": {"kind": "daily", "time": "02:30"}})
    assert not env_file.exists() and "EnvironmentFile" not in (s.TASK_UNITS / "cockpit-task-secret-job.service").read_text()
    assert owners[-1] == "root" and script.stat().st_mode & 0o777 == 0o750
    # A schedule systemd-analyze doesn't normalise (such as one read as an option) is refused.
    for bad in ("--help", "-h"):
        try:
            s.calendar_preview(bad)
        except RuntimeError:
            pass
        else:
            raise AssertionError(f"accepted the schedule {bad}")
    # Tasks from earlier versions: a script every account could read, variables in the unit. Made private once.
    old_script = s.TASK_SCRIPTS / "legacy.sh"
    old_script.write_text(f"#!/bin/sh\n{s.TASK_MARK} Task legacy.\necho old\n")
    old_script.chmod(0o755)
    (s.TASK_UNITS / "cockpit-task-legacy.service").write_text(
        f'{s.TASK_MARK}\n[Unit]\nDescription=legacy\n\n[Service]\nType=oneshot\nUser=tester\nWorkingDirectory=~\n'
        f'Environment="TOKEN=abc \\"q\\" 50%%"\nEnvironment="PLAIN=1"\nExecStart=/bin/sh {old_script}\n')
    (s.TASK_UNITS / "cockpit-task-legacy.timer").write_text("[Timer]\nOnCalendar=daily\n")
    before = s.task_options("legacy")["env"]
    assert before == ['TOKEN=abc "q" 50%', "PLAIN=1"], before
    changed = s.secure_task_files()
    legacy_unit = (s.TASK_UNITS / "cockpit-task-legacy.service").read_text()
    assert old_script.stat().st_mode & 0o777 == 0o750 and len(changed) == 2, changed
    assert "Environment=" not in legacy_unit and f"EnvironmentFile={s.TASK_SCRIPTS / 'legacy.env'}\nExecStart=" in legacy_unit, legacy_unit
    assert (s.TASK_SCRIPTS / "legacy.env").stat().st_mode & 0o777 == 0o600 and s.task_options("legacy")["env"] == before
    assert ["systemctl", "daemon-reload"] in ran and s.secure_task_files() == [], "a second run changes nothing"
    # Deleting a task removes its environment file too.
    s.TASK_SCRIPTS.joinpath("secret-job.env").write_text('A="1"\n')
    s.find_task = lambda i: {"id": i, "kind": "timer", "unit": "cockpit-task-secret-job.timer", "name": "x", "user": "root", "command": "",
                             "can": {"delete": True}}
    s.task_delete("timer:cockpit-task-secret-job.timer")
    assert not any(s.TASK_SCRIPTS.glob("secret-job.*")), list(s.TASK_SCRIPTS.iterdir())
    # The alerts file is never readable by others, even while it is written.
    s.TASK_ALERTS = s.ETC / "task-alerts.json"
    s.shared_notifications = lambda: None
    s.has_systemd = lambda: False
    s.save_alerts({"enabled": True, "url": "https://ntfy.example/topic", "token": "tk"})
    assert s.TASK_ALERTS.stat().st_mode & 0o777 == 0o600 and not list(s.ETC.glob(".tmp-*"))
# Timers and services named by an account are never read as options of systemctl.
assert s.USER_TIMER_RE.fullmatch("podman-auto-update.timer") and not s.USER_TIMER_RE.fullmatch("-Mroot@.host.timer")
s.unit_properties = lambda units, props, scope=(): {units[0]: {"Id": units[0], "Unit": "--global.service"}}
try:
    s.task_service({"kind": "usertimer", "user": "tester", "unit": "x.timer"})
except RuntimeError:
    pass
else:
    raise AssertionError("an account's service named like an option was used")
s.unit_properties = lambda units, props, scope=(): {units[0]: {"Id": units[0], "Unit": "x.service"}}
assert s.task_service({"kind": "usertimer", "user": "tester", "unit": "x.timer"})[0] == "x.service"
# A redirect to another host doesn't carry the alert token; one on the same host does.
def redirected(to):
    request = urllib.request.Request("https://alerts.example/topic", data=b"x", headers={"Authorization": "Bearer tk"}, method="POST")
    return s.HTTPSRedirect().redirect_request(request, None, 302, "Found", {}, to)
assert redirected("https://alerts.example/other").get_header("Authorization") == "Bearer tk"
assert redirected("https://elsewhere.example/").get_header("Authorization") is None
try:
    redirected("http://alerts.example/plain")
except RuntimeError:
    pass
else:
    raise AssertionError("followed a redirect away from HTTPS")
print("Security tests passed: private task files and environment, no options from schedules or account names, the alert token stays with its host.")
