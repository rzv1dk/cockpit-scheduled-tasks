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
