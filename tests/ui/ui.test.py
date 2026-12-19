#!/usr/bin/python3
"""Browser test: Scheduled Tasks' pages in headless Chrome with the real app.js and tasks-system.js.
The helper is answered with sample data (SERVER below); nothing on this machine is changed.
Needs: pip install playwright, and Google Chrome. With UI_SHOTS set to a folder, it also
saves screenshots at two widths, light and dark, for reviewing layout."""
import functools
import http.server
import os
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

PREFIX = "scheduled-tasks"
repo = Path(__file__).resolve().parents[2]
VERSION = (repo / "VERSION").read_text().strip()
SERVER = r"""
window.ranCommands = [];
const NOW = Math.floor(Date.now() / 1000);
const can = (run, pause, edit, del, output) => ({run, pause, edit, delete: del, output});
const TASKS = {systemd: true, cron: true, accounts: ["root", "tester"], timezone: "Etc/UTC",
    alerts: {enabled: false, url: "", hasToken: false}, tasks: [
    {id: "timer:cockpit-task-nightly-report.timer", kind: "timer", name: "Write a nightly report", unit: "cockpit-task-nightly-report.timer",
     description: "Write a nightly report", command: "echo report\necho done", user: "tester", schedule: "*-*-* 02:30:00", calendar: "*-*-* 02:30:00",
     when: "Daily at 02:30", next: NOW + 3600, last: NOW - 80000, result: "success", enabled: true, paused: false, persistent: true,
     options: {timeLimit: 60, randomDelay: 5, workdir: "/srv/work", env: ["GREETING=hello"]},
     owner: null, link: null, source: "/etc/systemd/system", createdHere: true, can: can(true, true, true, true, true)},
    {id: "timer:cockpit-media-youtube@tester.timer", kind: "timer", name: "YouTube shortcuts for tester", unit: "cockpit-media-youtube@tester.timer",
     description: "", command: "", user: "root", schedule: "hourly", when: "Hourly at :00", next: NOW + 600, last: NOW - 3000, result: "failed",
     enabled: true, paused: false, owner: "Media Manager", link: "/cockpit-media-manager/youtube", source: "", createdHere: false, can: can(true, true, false, false, true)},
    {id: "timer:fstrim.timer", kind: "timer", name: "Discard unused blocks on filesystems from /etc/fstab", unit: "fstrim.timer", description: "",
     command: "/sbin/fstrim --listed-in /etc/fstab", user: "root", schedule: "weekly", when: "Weekly on Mon at 00:00", next: null, last: null,
     result: null, enabled: false, paused: false, owner: null, link: null, source: "/usr/lib/systemd/system", createdHere: false,
     scheduleOnly: true, customized: true, randomDelay: 0, can: can(true, true, true, false, true)},
    {id: "cron:/etc/cron.d/cloud-sync:aaaaaaaaaaaa:1", kind: "cron", name: "Nightly photos", description: "Nightly photos", command: "/usr/local/bin/cloud-sync run photos",
     user: "root", schedule: "15 3 * * *", when: "Daily at 03:15", next: NOW + 7200, last: null, result: null, enabled: true, paused: false,
     owner: "Cloud Sync", link: "/cloud-sync", source: "/etc/cron.d/cloud-sync", createdHere: false, can: can(true, false, false, false, true)},
    {id: "crontab:tester:bbbbbbbbbbbb:1", kind: "cron", name: "Say hello", description: "Say hello", command: "echo hello", user: "tester",
     schedule: "*/5 * * * *", when: "Every 5 minutes", next: null, last: NOW - 300, result: "success", enabled: false, paused: true,
     owner: null, link: null, source: "crontab of tester", createdHere: false, can: can(true, true, true, true, true)},
    {id: "usertimer:tester:sample-update.timer", kind: "usertimer", name: "Container auto-update", unit: "sample-update.timer", description: "",
     command: "/usr/bin/podman auto-update", user: "tester", schedule: "*-*-* 03:00:00", when: "Daily at 03:00", next: NOW + 9000,
     last: NOW - 60, result: "running", enabled: true, paused: false, owner: null, link: null, source: "tester's own systemd",
     createdHere: false, can: {run: true, pause: true, edit: false, delete: false, output: true, stop: true}},
    {id: "cron:/etc/crontab:cccccccccccc:2", kind: "cron", name: "Daily scripts in /etc/cron.daily", description: "",
     command: "test -x /usr/sbin/anacron || { cd / && run-parts --report /etc/cron.daily; }", user: "root", schedule: "25 6 * * *",
     when: "Daily at 06:25", next: NOW + 20000, last: null, result: null, enabled: true, paused: false, owner: null, link: null,
     source: "/etc/crontab", createdHere: false, scripts: ["apt-compat", "dpkg", "logrotate"], anacron: false, can: can(true, false, false, false, true)}]};
const HOOKS = {systemd: true, timezone: "Etc/UTC", accounts: ["root", "tester"],
    tasks: [{id: "timer:cockpit-task-nightly-report.timer", name: "Write a nightly report"}],
    listener: {enabled: true, port: 9091, tls: true, binds: ["iface:tailscale0"], active: "active", problem: "", certificate: true, firewall: "",
        interfaces: [{interface: "lo", addresses: ["127.0.0.1"], up: true}, {interface: "eth0", addresses: ["192.0.2.10"], up: true},
                     {interface: "tailscale0", addresses: ["100.64.0.5", "fd7a:115c:a1e0::5"], up: true},
                     {interface: "docker0", addresses: ["172.17.0.1"], up: false}, {interface: "veth1a2b3c", addresses: [], up: true}]},
    hooks: [{id: "deploy-site", name: "Deploy the site", description: "Deploy the site", kind: "command", command: "cd /srv/site && git pull",
             user: "tester", allowGet: false, enabled: true, timeLimit: 15, urls: ["https://100.64.0.5:9091/hook/" + "s".repeat(43)],
             last: NOW - 600, result: "success", lastCall: {at: NOW - 600, from: "100.64.0.9", code: 202}},
            {id: "report-now", name: "Report now", description: "Report now", kind: "task", task: "timer:cockpit-task-nightly-report.timer",
             taskName: "Write a nightly report", user: "root", allowGet: true, enabled: false, timeLimit: 0,
             urls: ["https://100.64.0.5:9091/hook/" + "t".repeat(43)], last: null, result: null, lastCall: null}]};
const RUNS = [{id: "a".repeat(32), start: NOW - 80000, end: NOW - 79990, result: "success", exit: "0", lines: 3},
              {id: "b".repeat(32), start: NOW - 166400, end: NOW - 162800, result: "timeout", exit: null, lines: 9}];
window.kitTestConfirm = q => { (window.confirmed = window.confirmed || []).push(q.title); return true; };
window.stubSpawn = (argv, input) => {
    window.ranCommands.push(argv);
    if (argv[0] === "curl") return argv[argv.length - 1].includes("api.github.com") ? JSON.stringify({tag_name: "v1.0.0"}) : "9.9.9\n";
    if (argv[0] === "/usr/local/sbin/cockpit-plugins-update") return "== scheduled-tasks\n  installing 9.9.9\n";
    const runner = argv.indexOf("/usr/local/sbin/cockpit-scheduled-tasks-runner");
    if (runner >= 0) {
        const [command, arg] = argv.slice(runner + 1);
        if (command === "tasks") return JSON.stringify(window.alertsShared ? {...TASKS, alerts: {...TASKS.alerts, shared: window.alertsShared}} : TASKS);
        if (command === "logs") {
            window.logArgs = argv.slice(runner + 2);
            return JSON.stringify(argv[runner + 2] === "webhooks" ? {timezone: "Etc/UTC", hours: 24, truncated: false, entries: [
                {at: NOW - 600, type: "call", level: "info", title: "deploy-site called", message: "From 100.64.0.9, answered 202"},
                {at: NOW - 590, type: "run", level: "info", title: "deploy-site finished", message: "Finished cockpit-hook-deploy-site.service."}]}
                : {timezone: "Etc/UTC", hours: 24, truncated: false, entries: [
                {at: NOW - 300, type: "run", level: "error", title: "nightly-report failed", message: "cockpit-task-nightly-report.service: Failed with result 'timeout'."},
                {at: NOW - 900, type: "change", level: "info", title: "created task nightly-report", message: "by tester", ref: "20261215T010000Z-abcdef12"},
                {at: NOW - 1800, type: "run", level: "info", title: "fstrim finished", message: "Finished fstrim.service."}]});
        }
        if (command === "log") return JSON.stringify({text: "created task nightly-report\nCreated by tester\n"});
        if (command === "about") return JSON.stringify({version: "%s", runner: "/usr/local/sbin/cockpit-scheduled-tasks-runner",
            scripts: "/etc/cockpit-scheduled-tasks/tasks", hookScripts: "/etc/cockpit-scheduled-tasks/webhooks", settings: "/etc/cockpit-scheduled-tasks",
            logs: "/var/log/cockpit-scheduled-tasks", timezone: "Etc/UTC", systemd: true});
        if (command === "task-preview") {
            const request = JSON.parse(input || "{}");
            if (request.schedule && request.schedule.kind === "custom" && !request.schedule.calendar) return {fail: "Enter a calendar expression."};
            return JSON.stringify({calendar: "*-*-* 02:30:00", when: "Daily at 02:30", next: ["Wed 2026-12-16 02:30:00 UTC", "Thu 2026-12-17 02:30:00 UTC"]});
        }
        if (command === "task-output") {
            const chosen = argv[runner + 3] || RUNS[0].id;
            return JSON.stringify({unit: "cockpit-task-nightly-report.service", runs: RUNS, run: chosen,
                text: chosen === RUNS[0].id ? "2026-12-15 02:30:00  report done\n" : "2026-12-13 02:30:00  slow run\n2026-12-13 03:30:00  timed out\n"});
        }
        if (command === "hooks") return JSON.stringify(HOOKS);
        if (command === "hook-save") { window.savedHook = JSON.parse(input || "{}"); return JSON.stringify({saved: window.savedHook.name || "deploy-site"}); }
        if (command === "listener-save") { window.savedListener = JSON.parse(input || "{}"); return JSON.stringify(HOOKS.listener); }
        if (command === "hook-output") return JSON.stringify({unit: "cockpit-hook-deploy-site.service", runs: RUNS.slice(0, 1), run: RUNS[0].id,
            text: "2026-12-15 10:00:00  Already up to date.\n", calls: [{at: NOW - 600, from: "100.64.0.9", code: 202}, {at: NOW - 700, from: "100.64.0.9", code: 409}]});
        if (command && command.startsWith("hook-")) return JSON.stringify({ok: true});
        if (command === "task-save") { window.savedTask = JSON.parse(input || "{}"); return JSON.stringify({saved: "nightly-report"}); }
        if (command === "task-alerts-save") { window.savedAlerts = JSON.parse(input || "{}"); return JSON.stringify({enabled: true, url: window.savedAlerts.url, hasToken: false}); }
        if (command === "task-alerts-test") { window.alertTested = true; return JSON.stringify({sent: true}); }
        if (command === "task-save") { window.savedTask = JSON.parse(input || "{}"); return JSON.stringify({saved: "nightly-report"}); }
        if (command && command.startsWith("task-")) return JSON.stringify({ok: true});
        return "{}";
    }
    return "";
};
""" % VERSION
PAGE_TITLES = {"index": ("Overview", "Scheduled Tasks")}


def shots(page, name, ready="h1", reload=True):
    """With UI_SHOTS set to a folder: screenshots at two widths, light and dark, for reviewing layout.
    reload=False keeps what is open (a dialog or panel) instead of reloading the page."""
    folder = os.environ.get("UI_SHOTS")
    if not folder:
        return
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        if reload:
            page.reload()
        page.wait_for_selector(ready, timeout=10000)
        page.wait_for_timeout(800)
        for width in (1280, 1700):
            page.set_viewport_size({"width": width, "height": 900})
            tall = page.evaluate("Math.max(900, ...[...document.querySelectorAll('*')].map(e => e.scrollHeight))")
            page.set_viewport_size({"width": width, "height": min(int(tall) + 40, 6000)})
            page.wait_for_timeout(200)
            page.screenshot(path=f"{folder}/{PREFIX}-{name}-{scheme}-{width}.png", full_page=True)
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1280, "height": 900})


with tempfile.TemporaryDirectory() as folder:
    web = Path(folder)
    (web / "base1").mkdir()
    (web / "base1/cockpit.js").write_text((repo / "tests/ui/cockpit-stub.js").read_text())
    (web / "cockpit-scheduled-tasks").symlink_to(repo)
    (web / "favicon.ico").write_bytes(b"")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def end_headers(self):
            # Cockpit's policy: styles and scripts only from files, never added inline (eval is allowed only for the test's own checks).
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-eval'; connect-src 'self' ws: wss:; form-action 'self'; base-uri 'self'; object-src 'none'; font-src 'self' data:; img-src 'self' data:")
            super().end_headers()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(web)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/cockpit-scheduled-tasks/index.html"
    hooks_base = base.replace("index.html", "webhooks.html")
    errors = []
    with sync_playwright() as p:
        browser = (p.webkit.launch() if os.environ.get("UI_BROWSER") == "webkit" else p.chromium.launch(channel="chrome", args=["--no-sandbox"]))
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.add_init_script(SERVER)
        # Two entries in Cockpit's menu, each with its own sidebar: the list, Logs and Settings.
        for n, (name, (heading, brand)) in enumerate(PAGE_TITLES.items()):
            page.goto(f"{base.replace('index.html', name + '.html')}?n={n}")
            page.wait_for_selector(f"h1:has-text('{heading}')", timeout=10000)
            assert page.locator(".sidebar a").all_inner_texts() == ["Overview", "Tasks", "Logs", "Settings"]
            assert page.locator(f".topbar .brand:has-text('{brand}')").count() == 1
            page.wait_for_selector(".topbar .chip:has-text('Administrator')", timeout=10000)
            assert page.locator(f".topbar .brand:has-text('v{VERSION}')").count() == 1
            shots(page, name)
            for sub, subtitle in (("logs", "Logs"), ("settings", "Settings")):
                page.goto(f"{base.replace('index.html', name + '.html')}?n={n}{sub}#/{sub}")
                page.wait_for_selector(f"h1:text-is('{subtitle}')", timeout=10000)
                shots(page, f"{name}-{sub}")
        # Scheduled tasks: owners, states and results show; actions line up; filters, output and the dialogs work.
        # Overview: the summary tiles, what failed, what runs next and what ran last.
        page.goto(f"{base}?n=29")
        page.wait_for_selector(".ck-tile:has-text('Scheduled tasks') >> text=7", timeout=10000)
        assert page.locator(".ck-tile:has-text('Failed') .ck-tv").inner_text() == "1" and page.locator(".ck-tile:has-text('Running now') .ck-tv").inner_text() == "1"
        assert page.locator(".ck-tile:has-text('Disabled') .ck-tv").inner_text() == "2"
        assert page.locator(".banner >> text=YouTube shortcuts for tester").count() == 1
        assert page.locator(".panel:has-text('Coming up') .ov-row").count() >= 3 and page.locator(".panel:has-text('Recently run') .ov-row").count() >= 3
        shots(page, "overview", ready=".ov-cols")
        page.wait_for_selector(".pu >> text=Update available: v9.9.9 (main branch)", timeout=10000)
        page.evaluate("delete window.kitTestConfirm")  # the real dialog, once
        page.click(".pu button:text-is('Update now')")
        page.click(".ck-dialog button.ck-ok")
        page.wait_for_selector(".pu >> text=Finished: reload Cockpit to load the new version", timeout=10000)
        assert ["/usr/local/sbin/cockpit-plugins-update", "--user", "tester", "--only", "scheduled-tasks"] in page.evaluate("window.ranCommands")
        page.click("button:text-is('See failed tasks')")
        page.wait_for_selector(".seg button.on:has-text('Failed')", timeout=10000)
        assert page.locator(".task-table tbody tr").count() == 1
        page.click(".seg button:has-text('All')")
        page.goto(f"{base}?n=30#/tasks")
        page.wait_for_selector(".task-table tr:has-text('Nightly photos') >> text=Managed by Cloud Sync", timeout=10000)
        assert page.locator(".task-table tr:has-text('Say hello') >> text=Disabled").count() == 1
        assert page.locator(".task-table tr:has-text('Discard unused') >> text=Disabled").count() == 1
        assert page.locator(".task-table tr:has-text('Discard unused') button:text-is('Enable')").count() == 1
        assert page.locator(".task-table tr:has-text('YouTube') >> text=Failed").count() == 1
        assert page.locator(".task-table tr:has-text('Container auto-update') button:text-is('Stop')").count() == 1, "a running task offers Stop"
        assert page.locator(".task-table tr:has-text('cron.daily') >> text=Runs 3 scripts: apt-compat, dpkg, logrotate").count() == 1
        assert page.locator("text=in the server's time zone, Etc/UTC").count() == 1
        assert page.locator(".task-table th:text-is('Runs and last result')").count() == 1
        for column in range(1, 6):  # three over two, or five in a row
            rights = page.locator(f".task-table tbody tr .task-actions > :nth-child({column})").evaluate_all(
                "els => els.map(e => Math.round(e.getBoundingClientRect().right))")
            assert len(rights) == 7 and len(set(rights)) == 1, f"action column {column} ends at {rights}"
        page.click(".seg button:has-text('Disabled')")
        assert page.locator(".task-table tbody tr").count() == 2
        page.click(".seg button:has-text('Accounts')")
        assert page.locator(".task-table tbody tr").count() == 2
        page.click(".seg button:has-text('Failed')")
        assert page.locator(".task-table tbody tr").count() == 1
        page.click(".seg button:has-text('Plugins')")
        assert page.locator(".task-table tbody tr").count() == 2
        page.click(".seg button:has-text('All')")
        page.fill(".task-toolbar input", "hello")
        assert page.locator(".task-table tbody tr").count() == 1
        page.fill(".task-toolbar input", "")
        page.click(".task-table tr:has-text('Write a nightly report') button:text-is('History')")
        page.wait_for_selector("pre.task-output:has-text('report done')", timeout=10000)
        assert page.locator(".run-table tbody tr").count() == 2 and page.locator(".run-table >> text=Timed out").count() == 1
        page.click(".run-table tr:has-text('Timed out') button:text-is('Show output')")
        page.wait_for_selector("pre.task-output:has-text('slow run')", timeout=10000)
        shots(page, "tasks-output", ready="pre.task-output", reload=False)
        # Alerts are under Settings: saved with the address, then a test is sent.
        page.click(".sidebar a:has-text('Settings')")
        page.check(".panel:has(.panel-title:text-is('Alerts')) input[type=checkbox]")
        page.fill("input[aria-label='Send alerts to']", "https://ntfy.sh/example-topic")
        page.click("button:text-is('Save and send a test')")
        page.wait_for_function("window.alertTested", timeout=10000)
        assert page.evaluate("window.savedAlerts") == {"enabled": True, "url": "https://ntfy.sh/example-topic"}
        assert page.locator(".panel:has-text('About') .mono:text-is('/etc/cockpit-scheduled-tasks/tasks')").count() == 1
        # Importing shows each task and the account it would run as before anything is created.
        page.set_input_files("input[aria-label='Settings file']", files=[{"name": "tasks.json", "mimeType": "application/json",
            "buffer": b'{"plugin": "scheduled-tasks", "tasks": [{"name": "fetch", "user": "root"}, {"name": "<b>report</b>", "user": "tester"}]}'}])
        page.wait_for_selector(".ck-dialog >> text=holds 2 tasks: fetch (as root), <b>report</b> (as tester)", timeout=10000)
        assert page.locator(".ck-dialog b").count() == 0, "names are shown as text"
        page.click(".ck-dialog button:text-is('Cancel')")
        assert not any(c[1:2] == ["settings-import"] for c in page.evaluate("window.ranCommands")), "nothing imported on Cancel"
        # Logs: changes (including ones made in Settings before the move) and runs, filtered, with a change's details.
        page.click(".sidebar a:has-text('Logs')")
        page.wait_for_selector(".log-table >> text=created task nightly-report", timeout=10000)
        assert page.evaluate("window.logArgs") == ["tasks", "24"]
        assert page.locator(".log-table tbody tr").count() == 3
        page.click(".seg button:text-is('Runs')")
        assert page.locator(".log-table tbody tr").count() == 2 and page.locator(".log-table .badge:text-is('Failed')").count() == 1
        page.click(".seg button:text-is('All')")
        page.select_option("select[aria-label='Time']", "168")
        page.wait_for_function("window.logArgs && window.logArgs[1] === '168'", timeout=10000)
        page.click(".log-table tr:has-text('created task') button:text-is('Details')")
        page.wait_for_selector(".modal pre:has-text('Created by tester')", timeout=10000)
        page.click(".modal button:text-is('Close')")
        page.click(".sidebar a:has-text('Tasks')")
        page.wait_for_selector(".task-table", timeout=10000)
        page.click("button:text-is('New task')")
        page.wait_for_selector(".task-preview:has-text('Daily at 02:30')", timeout=10000)
        page.select_option("select[aria-label='Start from']", "docker")
        assert page.input_value("input[aria-label='Working folder']") == "/srv/compose" and page.locator(".more-options[open]").count() == 1
        assert "docker compose pull" in page.input_value("textarea[aria-label='Command']")
        page.select_option("select[aria-label='Start from']", "")
        page.fill("input[aria-label='Name']", "nightly-backup")
        page.fill("textarea[aria-label='Command']", "rsync -a /srv/data /mnt/backup/")
        page.select_option("select[aria-label='How often']", "weekly")
        assert page.locator(".days").is_visible() and not page.locator("input[aria-label='Day of the month']").is_visible()
        shots(page, "tasks-new", ready=".task-preview", reload=False)
        page.locator(".modal button:has-text('Create')").click()
        page.wait_for_function("window.savedTask", timeout=10000)
        saved = page.evaluate("window.savedTask")
        assert saved["name"] == "nightly-backup" and saved["schedule"]["kind"] == "weekly" and saved["schedule"]["days"] == ["Mon"], saved
        assert saved["timeLimit"] == 60 and saved["workdir"] == "/srv/compose" and saved["env"] == [], saved
        # Editing a task made here shows its extra options.
        page.wait_for_selector(".modal", state="detached", timeout=10000)
        page.click(".task-table tr:has-text('Write a nightly report') button:text-is('Edit')")
        page.wait_for_selector(".more-options[open]", timeout=10000)
        assert page.input_value("select[aria-label='Stop after']") == "60" and page.input_value("textarea[aria-label='Environment variables']") == "GREETING=hello"
        shots(page, "tasks-edit-timer", ready=".more-options[open]", reload=False)
        page.click(".modal button:text-is('Cancel')")
        page.click(".task-table tr:has-text('Say hello') button:text-is('Edit')")
        page.wait_for_selector("input[aria-label='Cron schedule']", timeout=10000)
        assert page.input_value("input[aria-label='Cron schedule']") == "*/5 * * * *"
        shots(page, "tasks-edit-cron", ready="input[aria-label='Cron schedule']", reload=False)
        # A package timer's schedule can be changed, and restored.
        page.goto(f"{base}?n=50#/tasks")
        page.click(".task-table tr:has-text('Discard unused') button:text-is('Schedule')")
        page.wait_for_selector(".modal >> text=Restore the package's schedule", timeout=10000)
        page.select_option(".modal select[aria-label='How often']", "daily")
        page.fill(".modal input[aria-label='At']", "04:45")
        shots(page, "tasks-schedule", ready=".modal .task-preview", reload=False)
        page.locator(".modal button:text-is('Save')").click()
        page.wait_for_function("window.savedTask && window.savedTask.id === 'timer:fstrim.timer'", timeout=10000)
        assert page.evaluate("window.savedTask") == {"id": "timer:fstrim.timer", "schedule": {"kind": "daily", "time": "04:45"}, "randomDelay": 0}
        # Webhooks have their own plugin: old links to them open it.
        page.goto(f"{hooks_base}?n=59")
        page.wait_for_function("window.jumped === '/cockpit-webhooks'", timeout=10000)
        page.goto(f"{base}?n=58#/webhooks")
        page.wait_for_function("window.jumped === '/cockpit-webhooks'", timeout=10000)
        # With Updates' notifications sending task failures, the alerts panel points there instead.
        page.add_init_script("window.alertsShared = {installed: true, enabled: true, tasks: true};")
        page.goto(f"{base}?n=88#/settings")
        page.wait_for_selector(".panel:has(.panel-title:text-is('Alerts')) button:text-is('Open Notifications')", timeout=10000)
        assert page.locator("input[aria-label='Send alerts to']").count() == 0
        # Deleting a task asks first, with the kit's dialog.
        # Limited access: only the lock screen, and nothing is read.
        locked = browser.new_page(viewport={"width": 1280, "height": 900})
        locked.on("pageerror", lambda e: errors.append(str(e)))
        locked.add_init_script("window.limitedAccess = true;" + SERVER)
        locked.goto(f"{base}?n=90")
        locked.wait_for_selector("h1:text-is('Administrative access needed')", timeout=10000)
        locked.wait_for_timeout(1000)
        assert locked.locator(".sidebar").count() == 0 and locked.evaluate("window.ranCommands") == []
        shots(locked, "locked")
        locked.close()
        browser.close()
    server.shutdown()
    assert not errors, errors
print("Scheduled Tasks pages drew in Chrome without errors; the version check and update, tasks, history, alerts, the task dialogs, Logs, links to Webhooks and the lock screen work.")
