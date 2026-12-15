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

# Webhooks: where the listener may accept calls, the services it starts, and the links it shows.
m.network_choices = lambda: [{"interface": "lo", "addresses": ["127.0.0.1"], "up": True},
                             {"interface": "tailscale0", "addresses": ["100.64.0.5", "fd7a::5"], "up": True}]
assert m.valid_binds(["iface:tailscale0", "addr:127.0.0.1", "iface:tailscale0"]) == ["addr:127.0.0.1", "iface:tailscale0"]
assert m.valid_binds(["all", "iface:lo"]) == ["all"]
for bad in ([], ["iface:eth9"], ["addr:198.51.100.1"], ["tailscale0"], "all"):
    try:
        m.valid_binds(bad)
    except RuntimeError:
        pass
    else:
        raise AssertionError(f"{bad} should be refused")
assert m.bind_addresses(["iface:tailscale0"]) == ["100.64.0.5", "fd7a::5"] and m.bind_addresses(["all"]) is None
urls = m.hook_urls({"tls": True, "port": 9091, "binds": ["iface:tailscale0"]}, "T" * 43)
assert urls == ["https://100.64.0.5:9091/hook/" + "T" * 43, "https://[fd7a::5]:9091/hook/" + "T" * 43], urls
text = m.hook_unit_text("x", {"kind": "command", "description": "Deploy", "user": "tester", "timeLimit": 15}, Path("/etc/cockpit-scheduled-tasks/webhooks/x.sh"))
assert "User=tester" in text and "RuntimeMaxSec=15min" in text and "ExecStart=/bin/sh /etc/cockpit-scheduled-tasks/webhooks/x.sh" in text
text = m.hook_unit_text("y", {"kind": "task", "description": "Trim", "task": "usertimer:tester:podman-auto-update.timer"}, None)
assert "ExecStart=/usr/bin/systemctl --user -M tester@ start podman-auto-update.service" in text and "User=" not in text
text = m.hook_unit_text("z", {"kind": "task", "description": "Trim", "task": "timer:fstrim.timer"}, None)
assert "ExecStart=/usr/bin/systemctl start fstrim.service" in text
print("Webhook binding, link and unit tests passed.")

# Moving over from Settings: scripts, settings files and history move; task units point at the new folders.
old, new, units = root / "old-etc", root / "new-etc", root / "units"
m.OLD_ETC, m.OLD_STATE, m.ETC, m.TASK_UNITS = old, root / "old-state", new, units
m.TASK_SCRIPTS, m.HOOK_SCRIPTS = new / "tasks", new / "webhooks"
m.HOOKS_FILE, m.TASK_ALERTS = new / "webhooks.json", new / "task-alerts.json"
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
assert not (old / "tasks").exists() and (new / "webhooks" / "deploy.sh").exists()
assert json.loads(m.HOOKS_FILE.read_text()) == {"hooks": {"deploy": {}}} and m.HOOKS_FILE.stat().st_mode & 0o777 == 0o600
assert m.TASK_STATE.exists() and m.HOOK_CALLS.exists() and m.TASK_ALERTS.exists() and not (m.OLD_STATE / "tasks.json").exists()
assert f"ExecStart=/bin/sh {new}/tasks/backup.sh" in (units / "cockpit-task-backup.service").read_text()
assert m.TASK_MARK in (units / "cockpit-task-backup.service").read_text()
assert f"ExecStart=/bin/sh {new}/webhooks/deploy.sh" in (units / "cockpit-hook-deploy.service").read_text()
assert (units / "apt-daily.timer.d" / m.OVERRIDE_NAME).exists() and not (units / "apt-daily.timer.d" / m.OLD_OVERRIDE).exists()
assert str(old) in (units / "other.service").read_text(), "units that aren't ours are left alone"
assert any("updated 3 task units" in d for d in result["done"]), result
assert m.migrate() == {"done": []}, "a second run changes nothing"
print("Moving over from Settings tests passed.")
