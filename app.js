"use strict";

const VERSION = "1.0.0";
const VERSION_LABEL = VERSION;
function h(tag, attrs, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") el.className = v;
        else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
        else if (k === "value") el.value = v;
        else if (k === "checked" || k === "disabled") el[k] = !!v;
        else el.setAttribute(k, v === true ? "" : v);
    }
    for (const child of children.flat(Infinity)) {
        if (child === null || child === undefined || child === false) continue;
        el.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return el;
}
const ICONS = {
    tasks: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4M8 14l2 2 4-4"/>',
    webhooks: '<path d="M9 7a3 3 0 1 1 4.5 2.6L16 14"/><path d="M6.5 11.5A3 3 0 1 0 9 16h6"/><path d="M16 14a3 3 0 1 1-1 4"/>',
    logs: '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9 7 7M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
    lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
};
function icon(name) {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("class", "ic");
    s.setAttribute("aria-hidden", "true");
    s.innerHTML = ICONS[name]; // constant strings only
    return s;
}
const iconBtn = (name, label, action) =>
    h("button", { class: "btn iconbtn", type: "button", title: label, "aria-label": label, onclick: action }, icon(name));
/* An invisible stand-in the size of a button, keeping a column of buttons lined up. */
const slot = label => h("span", { class: "btn slot", "aria-hidden": "true" }, label);
const button = (label, action, opts = {}) => h("button", {
    class: `btn ${opts.kind || ""}`, type: "button", onclick: action, disabled: opts.disabled,
}, label);
const badge = (label, kind = "") => h("span", { class: `badge ${kind}` }, label);
const panel = (title, ...content) => h("div", { class: "panel" }, h("div", { class: "panel-title" }, title), h("div", { class: "panel-body" }, ...content));
const banner = (kind, ...content) => h("div", { class: `banner ${kind}` }, h("div", { class: "txt" }, ...content));
const state = {
    page: "tasks", admin: null,
    hooks: null, hooksError: "", hooksBusy: false, hookOutput: null, hookWorking: "",
    tasks: null, tasksError: "", tasksBusy: false, taskFilter: "all", taskSearch: "", taskOutput: null, taskWorking: "",
    logs: null, logsError: "", logsBusy: false, logType: "all", logHours: 24, logSearch: "", about: null,
};
function toast(message, bad = false) {
    let box = document.querySelector(".toasts");
    if (!box) { box = h("div", { class: "toasts" }); document.body.append(box) }
    const t = h("div", { class: `toast ${bad ? "bad" : ""}`, role: "status" }, message);
    box.append(t); setTimeout(() => t.remove(), bad ? 10000 : 4000);
}
function modal(title, content, label, action) {
    const err = h("div", { class: "err", role: "alert" });
    const submit = action ? button(label, save, { kind: "primary" }) : null;
    const overlay = h("div", { class: "overlay" },
        h("div", { class: "modal", role: "dialog", "aria-label": title },
            h("div", { class: "modal-head" }, title),
            h("div", { class: "modal-body" }, content),
            h("div", { class: "modal-foot" }, err, button(action ? "Cancel" : "Close", () => overlay.remove()), submit)));
    async function save() {
        err.textContent = ""; submit.disabled = true;
        try { await action(); overlay.remove() }
        catch (e) { err.textContent = e.message }
        finally { submit.disabled = false }
    }
    document.body.append(overlay);
}
function title(name, description) {
    return h("div", { class: "page-head" }, h("div", {}, h("h1", {}, name), h("p", {}, description)));
}

/* ---------- Scheduled tasks ---------- */
const TASK_FILTERS = { all: "All", here: "Created here", plugins: "Plugins", accounts: "Accounts", system: "System", failed: "Failed", paused: "Disabled" };
const accountTask = t => t.kind === "usertimer" || String(t.source || "").startsWith("crontab of ");
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
async function loadTasks() {
    if (state.tasksBusy) return;
    state.tasksBusy = true; render();
    try { state.tasks = await SYS.tasks(); state.tasksError = "" }
    catch (e) { state.tasksError = e.message }
    finally { state.tasksBusy = false; render() }
}
/* Times are shown in the server's time zone, the one its schedules use. */
function serverZone() {
    const zone = state.tasks?.timezone || state.hooks?.timezone;
    try { if (zone) { new Intl.DateTimeFormat([], { timeZone: zone }); return zone } } catch (_) { /* unknown to this browser */ }
    return undefined;
}
function zoneDay(date, timeZone) {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" })
        .formatToParts(date).map(x => [x.type, x.value]));
    return Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day));
}
const whenText = seconds => {
    if (!seconds) return "—";
    const timeZone = serverZone(), date = new Date(seconds * 1000), today = new Date();
    const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", timeZone });
    const days = Math.round((zoneDay(date, timeZone) - zoneDay(today, timeZone)) / 864e5);
    const sameYear = zoneDay(date, timeZone) && new Date(zoneDay(date, timeZone)).getUTCFullYear() === new Date(zoneDay(today, timeZone)).getUTCFullYear();
    const day = days === 0 ? "Today" : days === 1 ? "Tomorrow" : days === -1 ? "Yesterday"
        : date.toLocaleDateString([], { day: "numeric", month: "short", timeZone, ...(sameYear ? {} : { year: "numeric" }) });
    return h("span", { title: date.toLocaleString([], { timeZone, dateStyle: "full", timeStyle: "long" }) }, `${day} ${time}`);
};
const duration = s => s < 1 ? "under 1 s" : s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 3600)} h ${Math.floor(s % 3600 / 60)} min`;
const RESULTS = { success: ["Succeeded", "ok"], failed: ["Failed", "bad"], timeout: ["Timed out", "bad"], running: ["Running", "info"],
                  stopped: ["Stopped", "warn"], unknown: ["Unknown", ""] };
const resultBadge = r => RESULTS[r] ? badge(...RESULTS[r]) : null;
function taskMatches(t, f = state.taskFilter, query = state.taskSearch) {
    if (f === "here" && !t.createdHere) return false;
    if (f === "plugins" && !(t.owner && !t.createdHere)) return false;
    if (f === "system" && (t.owner || t.createdHere || accountTask(t))) return false;
    if (f === "accounts" && !accountTask(t)) return false;
    if (f === "failed" && !["failed", "timeout"].includes(t.result)) return false;
    if (f === "paused" && t.enabled) return false;  // disabled here or shipped disabled
    const q = query.trim().toLowerCase();
    return !q || [t.name, t.command, t.user, t.when, t.source, t.owner].some(v => String(v || "").toLowerCase().includes(q));
}
async function taskDo(t, action, run = null) {
    if (action === "delete" && !window.confirm(`Delete "${t.name}"? ${t.kind === "cron" ? "The line is removed from the account's crontab." : "Its timer, service and script are removed."}`)) return;
    if (action === "stop" && !window.confirm(`Stop "${t.name}" now? The run is ended and counted as stopped.`)) return;
    state.taskWorking = `${t.id}:${action}`; render();
    try {
        const result = await SYS.taskAction(action, t.id, run);
        if (action === "output") {
            state.taskOutput = { task: t, ...result };
            requestAnimationFrame(() => document.querySelector(".task-history")?.scrollIntoView({ behavior: "smooth", block: "start" }));
            return;
        }
        toast({ run: `Started ${t.name}. See History for its output.`, pause: `Disabled ${t.name}.`, resume: `Enabled ${t.name}.`,
                delete: `Deleted ${t.name}.`, stop: `Stopped ${t.name}.` }[action]);
        await loadTasks();
    } catch (e) { toast(e.message, true) }
    finally { state.taskWorking = ""; render() }
}
function taskRow(t) {
    const busy = Boolean(state.taskWorking);
    const working = action => state.taskWorking === `${t.id}:${action}`;
    const act = (action, label, opts = {}) => button(working(action) ? "Working…" : label, () => void taskDo(t, action), { disabled: busy, ...opts });
    const result = resultBadge(t.result);
    const running = t.result === "running";
    const kindText = { timer: "systemd timer", usertimer: "own systemd timer" }[t.kind];
    return h("tr", { class: t.enabled ? "" : "paused" },
        h("td", {}, h("div", { class: "name" }, t.name),
            h("div", { class: "sub mono", title: t.command }, t.command ? t.command.split("\n")[0].slice(0, 120) : ""),
            t.scripts?.length ? h("div", { class: "sub", title: t.scripts.join("\n") },
                `${t.anacron ? "Run by anacron: " : "Runs "}${t.scripts.length} script${t.scripts.length === 1 ? "" : "s"}: ${t.scripts.join(", ")}`) : null,
            h("div", { class: "sub" }, t.owner ? (t.link ? h("a", { href: t.link, onclick: e => { e.preventDefault(); t.link.startsWith("#")
                ? cockpit.location.go([t.link.slice(2)]) : cockpit.jump(t.link) } }, `Managed by ${t.owner}`) : `Managed by ${t.owner}`) : t.source)),
        h("td", {}, t.when, h("div", { class: "sub" }, kindText || h("span", {}, "cron ", h("span", { class: "mono" }, t.schedule)), ` · as ${t.user}`)),
        h("td", {}, h("div", {}, h("span", { class: "sub" }, "Next "), t.enabled ? whenText(t.next) : badge("Disabled", t.paused ? "warn" : "")),
            h("div", {}, h("span", { class: "sub" }, "Last "), whenText(t.last))),
        h("td", {}, result || h("span", { class: "sub" }, "—")),
        h("td", { class: "act" }, h("div", { class: "row-actions task-actions" },
            running && t.can.stop ? act("stop", "Stop", { kind: "danger" }) : t.can.run ? act("run", "Run now", { disabled: busy || running }) : slot("Run now"),
            t.can.pause ? act(t.enabled ? "pause" : "resume", t.enabled ? "Disable" : "Enable") : slot("Disable"),
            t.can.output ? act("output", "History") : slot("History"),
            t.can.edit ? button(t.scheduleOnly ? "Schedule" : "Edit", () => taskEditor(t), { disabled: busy, title: t.scheduleOnly ? "Change when this package's timer runs" : "" }) : slot("Schedule"),
            t.can.delete ? act("delete", "Delete", { kind: "danger" }) : slot("Delete"))));
}
function tasksPage() {
    const data = state.tasks;
    const list = (data?.tasks || []).filter(t => taskMatches(t))
        .sort((a, b) => (b.createdHere - a.createdHere) || ((a.next || 9e12) - (b.next || 9e12)) || a.name.localeCompare(b.name));
    const counts = Object.fromEntries(Object.keys(TASK_FILTERS).map(f => [f, (data?.tasks || []).filter(t => taskMatches(t, f, "")).length]));
    const out = state.taskOutput;
    return [
        title("Scheduled tasks", "Every systemd timer and cron job on this server, the plugins' schedules among them. Run, pause, see output, and create your own."),
        data?.timezone ? h("p", { class: "help zone-note" }, `Schedules and times are in the server's time zone, ${data.timezone}.`) : null,
        state.tasksError ? banner("bad", state.tasksError) : null,
        data && !data.systemd ? banner("warn", "systemd isn't running here, so only cron jobs are listed and new tasks can't be created.") : null,
        panel("Tasks",
            h("div", { class: "toolbar task-toolbar" },
                h("div", { class: "seg", role: "group", "aria-label": "Show" }, Object.entries(TASK_FILTERS).map(([key, label]) =>
                    h("button", { type: "button", class: `btn ${state.taskFilter === key ? "on" : ""}`, "aria-pressed": String(state.taskFilter === key),
                        onclick: () => { state.taskFilter = key; render() } }, `${label} (${counts[key] ?? 0})`))),
                h("input", { type: "search", placeholder: "Search tasks", value: state.taskSearch, "aria-label": "Search tasks",
                    oninput: e => { state.taskSearch = e.target.value; const at = e.target.selectionStart; render();
                        const box = document.querySelector(".task-toolbar input"); box?.focus(); box?.setSelectionRange(at, at) } }),
                h("span", { class: "spacer" }),
                button(state.tasksBusy ? "Loading…" : "Refresh", () => void loadTasks(), { disabled: state.tasksBusy }),
                button("New task", () => taskEditor(null), { kind: "primary", disabled: !data?.systemd })),
            !data ? h("p", {}, state.tasksBusy ? "Loading scheduled tasks…" : "")
                : list.length ? h("table", { class: "grid task-table" },
                    h("colgroup", {}, h("col"), h("col", { class: "c-when" }), h("col", { class: "c-runs" }), h("col", { class: "c-status" }), h("col", { class: "c-act" })),
                    h("thead", {}, h("tr", {}, h("th", {}, "Task"), h("th", {}, "Schedule"), h("th", {}, "Runs"), h("th", {}, "Last status"), h("th", {}, ""))),
                    h("tbody", {}, list.map(taskRow)))
                : h("p", { class: "empty" }, "No scheduled tasks match.")),
        out ? taskHistory(out) : null,
        h("p", { class: "help" }, "Tasks from packages, plugins and accounts' own systemd can be run, stopped, enabled and disabled here; plugins' tasks are changed on their own pages. New tasks are systemd timers: their command is kept in /etc/cockpit-scheduled-tasks/tasks and their output in the system journal. Disabled cron jobs in an account's crontab are kept as comments starting with #cockpit-paused#."),
    ];
}

/* A task's last runs, and the output of one of them. */
function taskHistory(out) {
    const t = out.task;
    const pick = run => void taskDo(t, "output", run.id);
    return h("div", { class: "task-history" }, panel(`History: ${t.name}`,
        out.runs?.length ? h("table", { class: "grid run-table" },
            h("thead", {}, h("tr", {}, h("th", {}, "Started"), h("th", {}, "Took"), h("th", {}, "Result"), h("th", {}, "Exit code"), h("th", {}, ""))),
            h("tbody", {}, out.runs.map(r => h("tr", { class: r.id === out.run ? "chosen" : "" },
                h("td", {}, whenText(r.start)), h("td", {}, r.result === "running" ? "—" : duration(r.end - r.start)),
                h("td", {}, resultBadge(r.result)), h("td", { class: "mono" }, r.exit ?? "—"),
                h("td", { class: "act" }, r.id === out.run ? h("span", { class: "sub" }, "Shown below") : button("Show output", () => pick(r))))))) : null,
        h("p", { class: "help" }, out.unit ? `Output from the system journal for ${out.unit}${out.runs?.length ? " (this run)" : ""}, newest last, up to 300 lines. The last ${out.runs?.length || 0} runs are listed.` : ""),
        h("pre", { class: "install-log task-output" }, out.text),
        h("div", { class: "toolbar" }, button("Refresh", () => void taskDo(t, "output")),
            button("Close", () => { state.taskOutput = null; render() }))));
}

/* Optional alerts: a message to a push service (such as ntfy) when a task fails. */
function alertsPanel() {
    const a = state.tasks?.alerts;
    if (!a || !state.tasks.systemd) return null;
    const enabled = h("input", { type: "checkbox", checked: a.enabled });
    const url = h("input", { type: "text", value: a.url, placeholder: "https://ntfy.sh/your-private-topic", "aria-label": "Send alerts to" });
    const token = h("input", { type: "password", placeholder: a.hasToken ? "Saved (leave blank to keep)" : "Optional", "aria-label": "Access token", autocomplete: "off" });
    const save = async (test) => {
        state.alertsBusy = true; render();
        try {
            await SYS.alertsSave({ enabled: enabled.checked, url: url.value.trim(), ...(token.value ? { token: token.value } : {}) });
            if (test) { await SYS.alertsTest(); toast("Test alert sent. Check your phone or alert service.") }
            else toast(enabled.checked ? "Failure alerts are on." : "Failure alerts are off.");
            await loadTasks();
        } catch (e) { toast(e.message, true) }
        finally { state.alertsBusy = false; render() }
    };
    return panel("Failure alerts",
        h("p", { class: "help" }, "Every 10 minutes, Scheduled Tasks checks for tasks whose last run failed or timed out since the last check, and sends one message for each to the address below, for example an ntfy topic (the ntfy app shows it on your phone). Choose a hard-to-guess topic name: anyone who knows it can read the messages."),
        h("div", { class: "form" },
            h("div", { class: "frow" }, h("label", { class: "lbl" }, ""), h("div", { class: "ctl" }, h("label", { class: "check" }, enabled, " Send an alert when a task fails"))),
            h("div", { class: "frow" }, h("label", { class: "lbl" }, "Send alerts to"), h("div", { class: "ctl" }, url)),
            h("div", { class: "frow" }, h("label", { class: "lbl" }, "Access token"), h("div", { class: "ctl" }, token,
                h("span", { class: "help" }, "Only if the service needs one; sent as a Bearer token.")))),
        h("div", { class: "toolbar" }, button(state.alertsBusy ? "Saving…" : "Save", () => void save(false), { kind: "primary", disabled: state.alertsBusy }),
            button("Save and send a test", () => void save(true), { disabled: state.alertsBusy })));
}

const TASK_TEMPLATES = {
    backup: { label: "Back up a folder", name: "backup-folder", description: "Copy a folder to a backup location",
        command: "# Copies new and changed files; --delete removes files deleted from the source.\nrsync -a --delete /srv/data/ /mnt/backup/data/",
        schedule: { kind: "daily", time: "02:00" }, timeLimit: 360 },
    cleanup: { label: "Delete old files", name: "delete-old-files", description: "Delete files older than 30 days",
        command: "# Change the folder and the number of days first.\nfind /srv/downloads -type f -mtime +30 -delete",
        schedule: { kind: "weekly", time: "03:00", days: ["Sun"] }, timeLimit: 60 },
    docker: { label: "Update Docker Compose containers", name: "update-containers", description: "Pull new images and restart containers",
        command: "docker compose pull\ndocker compose up -d\ndocker image prune -f", workdir: "/srv/compose",
        schedule: { kind: "weekly", time: "04:00", days: ["Mon"] }, timeLimit: 60 },
    restart: { label: "Restart a service", name: "restart-service", description: "Restart a service",
        command: "systemctl restart SERVICE-NAME", schedule: { kind: "daily", time: "05:00" }, timeLimit: 15 },
};

/* A package timer: only its schedule changes, through a systemd override that package upgrades keep. */
function scheduleEditor(t) {
    const picker = schedulePicker(t.schedule);
    const randomDelay = h("select", { "aria-label": "Random delay" }, [[0, "None"], [1, "Up to 1 minute"], [5, "Up to 5 minutes"], [15, "Up to 15 minutes"], [30, "Up to 30 minutes"], [60, "Up to 1 hour"]]
        .map(([v, l]) => h("option", { value: v, selected: v === (t.randomDelay || 0) }, l)));
    const row = (label, ...control) => h("div", { class: "frow" }, h("label", { class: "lbl" }, label), h("div", { class: "ctl" }, ...control));
    const form = h("div", { class: "form" },
        row("Task", h("span", {}, t.name), h("span", { class: "help mono" }, t.unit)),
        row("Now", h("span", {}, t.when), t.customized ? h("span", { class: "help" }, "Changed here; the package's own schedule is kept underneath.") : null),
        row("How often", picker.kind), ...picker.rows, row("", picker.preview),
        row("Random delay", randomDelay),
        t.customized ? row("", h("div", { class: "toolbar" }, button("Restore the package's schedule", async () => {
            try { await SYS.taskAction("restore", t.id); toast(`Restored the package's schedule of ${t.name}.`); document.querySelector(".overlay")?.remove(); await loadTasks() }
            catch (e) { toast(e.message, true) }
        }))) : null,
        h("p", { class: "full help" }, "The new schedule is saved as a systemd override (", h("span", { class: "mono" }, `/etc/systemd/system/${t.unit}.d/`), "), so package upgrades keep it."));
    picker.show();
    modal(`Change the schedule of ${t.name}`, form, "Save", async () => {
        await SYS.taskSave({ id: t.id, schedule: picker.schedule(), randomDelay: Number(randomDelay.value) });
        toast(`Changed the schedule of ${t.name}.`);
        await loadTasks();
    });
}

/* The schedule part of the task dialogs: how often, with the rows that go with it and a live preview. */
function schedulePicker(current) {
    const kind = h("select", { "aria-label": "How often" },
        [["minutes", "Every few minutes"], ["hours", "Every few hours"], ["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["custom", "Custom (systemd calendar)"]]
            .map(([v, l]) => h("option", { value: v }, l)));
    const every = h("select", { "aria-label": "Every" });
    const minute = h("input", { type: "number", class: "short", min: 0, max: 59, value: 0, "aria-label": "At minute" });
    const at = h("input", { type: "time", class: "short", value: "02:30", "aria-label": "At" });
    const day = h("input", { type: "number", class: "short", min: 1, max: 28, value: 1, "aria-label": "Day of the month" });
    const days = h("div", { class: "days" }, WEEKDAYS.map(d => h("label", { class: "check" }, h("input", { type: "checkbox", value: d, checked: d === "Mon" }), d)));
    const custom = h("input", { type: "text", placeholder: "Mon..Fri 08:00", "aria-label": "Calendar expression" });
    const preview = h("div", { class: "help task-preview", role: "status" });
    const row = (label, ...control) => h("div", { class: "frow" }, h("label", { class: "lbl" }, label), h("div", { class: "ctl" }, ...control));
    const rows = { every: row("Every", every), minute: row("At minute", minute), at: row("At", at), days: row("On", days),
        day: row("Day of the month", day, h("span", { class: "help" }, "1 to 28, so it runs every month.")),
        custom: row("Calendar", custom, h("span", { class: "help" }, "A systemd OnCalendar expression, such as Mon..Fri 08:00 or *-*-* 04:00.")) };
    function schedule() {
        const k = kind.value;
        if (k === "minutes") return { kind: k, every: Number(every.value) };
        if (k === "hours") return { kind: k, every: Number(every.value), minute: Number(minute.value) };
        if (k === "daily") return { kind: k, time: at.value };
        if (k === "weekly") return { kind: k, time: at.value, days: [...days.querySelectorAll("input:checked")].map(i => i.value) };
        if (k === "monthly") return { kind: k, time: at.value, day: Number(day.value) };
        return { kind: k, calendar: custom.value };
    }
    let timer = null;
    function refresh() {
        clearTimeout(timer);
        timer = setTimeout(async () => {
            try {
                const p = await SYS.taskPreview({ schedule: schedule() });
                preview.classList.remove("bad");
                preview.replaceChildren(h("strong", {}, p.when), h("br"), `Next: ${p.next.join(", ") || "never"}`);
            } catch (e) { preview.classList.add("bad"); preview.textContent = e.message }
        }, 300);
    }
    function show() {
        const k = kind.value;
        const options = k === "minutes" ? [5, 10, 15, 20, 30] : [1, 2, 3, 4, 6, 8, 12];
        if (k === "minutes" || k === "hours") {
            const keep = every.value;
            every.replaceChildren(...options.map(n => h("option", { value: n }, k === "minutes" ? `${n} minutes` : n === 1 ? "hour" : `${n} hours`)));
            if (options.map(String).includes(keep)) every.value = keep;
        }
        rows.every.hidden = !["minutes", "hours"].includes(k);
        rows.minute.hidden = k !== "hours";
        rows.at.hidden = !["daily", "weekly", "monthly"].includes(k);
        rows.days.hidden = k !== "weekly";
        rows.day.hidden = k !== "monthly";
        rows.custom.hidden = k !== "custom";
        refresh();
    }
    const c = current || "";
    let m;
    if ((m = c.match(/^\*-\*-\* \*:00\/(\d+):00$/))) { kind.value = "minutes"; show(); every.value = String(Number(m[1])) }
    else if ((m = c.match(/^\*-\*-\* 00\/(\d+):(\d\d):00$/))) { kind.value = "hours"; show(); every.value = String(Number(m[1])); minute.value = Number(m[2]) }
    else if ((m = c.match(/^\*-\*-\* (\d\d:\d\d):00$/))) { kind.value = "daily"; at.value = m[1] }
    else if ((m = c.match(/^([A-Z][a-z]{2}(?:,[A-Z][a-z]{2})*) \*-\*-\* (\d\d:\d\d):00$/))) {
        kind.value = "weekly"; at.value = m[2]; days.querySelectorAll("input").forEach(i => { i.checked = m[1].split(",").includes(i.value) }) }
    else if ((m = c.match(/^\*-\*-(\d\d) (\d\d:\d\d):00$/))) { kind.value = "monthly"; day.value = Number(m[1]); at.value = m[2] }
    else if (c && !/[=;]/.test(c)) { kind.value = "custom"; custom.value = c }
    else kind.value = "daily";
    for (const control of [every, minute, at, day, custom]) control.addEventListener("input", refresh);
    kind.addEventListener("change", show);
    days.addEventListener("change", refresh);
    return { kind, rows: Object.values(rows), preview, schedule, show };
}

/* The New task / Edit dialog. */
function taskEditor(t) {
    if (t?.scheduleOnly) return scheduleEditor(t);
    const cron = t?.kind === "cron";
    const accounts = state.tasks?.accounts || ["root"];
    const input = (attrs) => h("input", { type: "text", ...attrs });
    const name = input({ value: t ? (t.unit || "").replace(/^cockpit-task-|\.timer$/g, "") : "", placeholder: "nightly-backup", maxlength: 40,
        disabled: Boolean(t), "aria-label": "Name", pattern: "[a-z0-9][a-z0-9\\-]*" });
    const description = input({ value: t?.description || "", maxlength: 200, placeholder: "What it does", "aria-label": "Description" });
    const user = h("select", { "aria-label": "Run as" }, accounts.map(a => h("option", { value: a, selected: (t?.user || "root") === a }, a)));
    const command = h("textarea", { rows: cron ? 2 : 6, class: "mono", placeholder: cron ? "" : "#!/bin/sh lines, for example:\nrsync -a /srv/data /mnt/backup/", "aria-label": "Command" }, t?.command || "");
    const preview = h("div", { class: "help task-preview", role: "status" });
    const kind = h("select", { "aria-label": "How often" },
        [["minutes", "Every few minutes"], ["hours", "Every few hours"], ["daily", "Daily"], ["weekly", "Weekly"], ["monthly", "Monthly"], ["custom", "Custom (systemd calendar)"]]
            .map(([v, l]) => h("option", { value: v }, l)));
    const every = h("select", { "aria-label": "Every" });
    const minute = input({ type: "number", class: "short", min: 0, max: 59, value: 0, "aria-label": "At minute" });
    const at = input({ type: "time", class: "short", value: "02:30", "aria-label": "At" });
    const day = input({ type: "number", class: "short", min: 1, max: 28, value: 1, "aria-label": "Day of the month" });
    const days = h("div", { class: "days" }, WEEKDAYS.map(d => h("label", { class: "check" }, h("input", { type: "checkbox", value: d, checked: d === "Mon" }), d)));
    const custom = input({ placeholder: "Mon..Fri 08:00", "aria-label": "Calendar expression" });
    const cronExpr = input({ class: "mono", value: t?.schedule || "", placeholder: "30 2 * * *", "aria-label": "Cron schedule" });
    const catchUp = h("input", { type: "checkbox", checked: t ? t.persistent : true });
    const enabled = h("input", { type: "checkbox", checked: t ? t.enabled : true });
    const opts = t?.options || {};
    const choose = (values, current, label) => h("select", { "aria-label": label }, values.map(([v, l]) => h("option", { value: v, selected: v === current }, l)));
    const timeLimit = choose([[0, "No limit"], [15, "15 minutes"], [30, "30 minutes"], [60, "1 hour"], [120, "2 hours"], [360, "6 hours"], [720, "12 hours"], [1440, "24 hours"]], opts.timeLimit || 0, "Stop after");
    const randomDelay = choose([[0, "None"], [1, "Up to 1 minute"], [5, "Up to 5 minutes"], [15, "Up to 15 minutes"], [30, "Up to 30 minutes"], [60, "Up to 1 hour"]], opts.randomDelay || 0, "Random delay");
    const workdir = input({ value: opts.workdir || "", placeholder: "The account's home folder", "aria-label": "Working folder" });
    const env = h("textarea", { rows: 3, class: "mono", placeholder: "NAME=value, one per line", "aria-label": "Environment variables" }, (opts.env || []).join("\n"));
    const template = h("select", { "aria-label": "Start from" }, [["", "Blank task"], ...Object.entries(TASK_TEMPLATES).map(([k, v]) => [k, v.label])]
        .map(([v, l]) => h("option", { value: v }, l)));
    const row = (label, ...control) => h("div", { class: "frow" }, h("label", { class: "lbl" }, label), h("div", { class: "ctl" }, ...control));
    const rows = {
        every: row("Every", every), minute: row("At minute", minute), at: row("At", at),
        days: row("On", days), day: row("Day of the month", day, h("span", { class: "help" }, "1 to 28, so it runs every month.")),
        custom: row("Calendar", custom, h("span", { class: "help" }, "A systemd OnCalendar expression, such as Mon..Fri 08:00 or *-*-* 04:00.")),
    };
    function schedule() {
        const k = kind.value;
        if (k === "minutes") return { kind: k, every: Number(every.value) };
        if (k === "hours") return { kind: k, every: Number(every.value), minute: Number(minute.value) };
        if (k === "daily") return { kind: k, time: at.value };
        if (k === "weekly") return { kind: k, time: at.value, days: [...days.querySelectorAll("input:checked")].map(i => i.value) };
        if (k === "monthly") return { kind: k, time: at.value, day: Number(day.value) };
        return { kind: k, calendar: custom.value };
    }
    function show() {
        const k = kind.value;
        const options = k === "minutes" ? [5, 10, 15, 20, 30] : [1, 2, 3, 4, 6, 8, 12];
        if (k === "minutes" || k === "hours") {
            const keep = every.value;
            every.replaceChildren(...options.map(n => h("option", { value: n }, k === "minutes" ? `${n} minutes` : n === 1 ? "hour" : `${n} hours`)));
            if (options.map(String).includes(keep)) every.value = keep;
        }
        rows.every.hidden = !["minutes", "hours"].includes(k);
        rows.minute.hidden = k !== "hours";
        rows.at.hidden = !["daily", "weekly", "monthly"].includes(k);
        rows.days.hidden = k !== "weekly";
        rows.day.hidden = k !== "monthly";
        rows.custom.hidden = k !== "custom";
        void refreshPreview();
    }
    let previewTimer = null;
    function refreshPreview() {
        clearTimeout(previewTimer);
        previewTimer = setTimeout(async () => {
            try {
                const p = await SYS.taskPreview(cron ? { cron: cronExpr.value } : { schedule: schedule() });
                preview.classList.remove("bad");
                preview.replaceChildren(h("strong", {}, p.when), h("br"), `Next: ${p.next.join(", ") || "never"}`);
            } catch (e) { preview.classList.add("bad"); preview.textContent = e.message }
        }, 300);
    }
    // Start from the task's own schedule when it is one the picker makes.
    if (t && !cron) {
        const c = t.schedule;
        let m;
        if ((m = c.match(/^\*-\*-\* \*:00\/(\d+):00$/))) { kind.value = "minutes"; show(); every.value = String(Number(m[1])) }
        else if ((m = c.match(/^\*-\*-\* 00\/(\d+):(\d\d):00$/))) { kind.value = "hours"; show(); every.value = String(Number(m[1])); minute.value = Number(m[2]) }
        else if ((m = c.match(/^\*-\*-\* (\d\d:\d\d):00$/))) { kind.value = "daily"; at.value = m[1] }
        else if ((m = c.match(/^([A-Z][a-z]{2}(?:,[A-Z][a-z]{2})*) \*-\*-\* (\d\d:\d\d):00$/))) {
            kind.value = "weekly"; at.value = m[2]; days.querySelectorAll("input").forEach(i => { i.checked = m[1].split(",").includes(i.value) }) }
        else if ((m = c.match(/^\*-\*-(\d\d) (\d\d:\d\d):00$/))) { kind.value = "monthly"; day.value = Number(m[1]); at.value = m[2] }
        else { kind.value = "custom"; custom.value = c }
    } else if (!t) kind.value = "daily";
    for (const control of [kind, every, minute, at, day, custom, cronExpr]) control.addEventListener("input", () => kind === control ? show() : void refreshPreview());
    kind.addEventListener("change", show);
    template.addEventListener("change", () => {
        const x = TASK_TEMPLATES[template.value];
        if (!x) return;
        name.value = x.name; description.value = x.description; command.value = x.command;
        kind.value = x.schedule.kind; at.value = x.schedule.time || at.value;
        days.querySelectorAll("input").forEach(i => { i.checked = (x.schedule.days || ["Mon"]).includes(i.value) });
        timeLimit.value = String(x.timeLimit || 0); workdir.value = x.workdir || "";
        if (x.workdir) form.querySelector(".more-options").open = true;
        show();
    });
    days.addEventListener("change", () => void refreshPreview());
    const form = cron
        ? h("div", { class: "form" },
            row("Account", h("span", {}, t.user)),
            row("Schedule", cronExpr, h("span", { class: "help" }, "Five fields: minute hour day month weekday, or @daily, @hourly…")),
            row("Command", command),
            row("", preview))
        : h("div", { class: "form" },
            t ? null : row("Start from", template, h("span", { class: "help" }, "Fills in the form with an example to adapt.")),
            row("Name", name, h("span", { class: "help" }, t ? "A task's name can't be changed." : "Lowercase letters, numbers and dashes.")),
            row("Description", description),
            row("Run as", user),
            row("Command", command, h("span", { class: "help" }, "Runs with /bin/sh; several lines are fine.")),
            row("How often", kind), rows.every, rows.minute, rows.at, rows.days, rows.day, rows.custom,
            row("", preview),
            row("", h("label", { class: "check" }, catchUp, " Catch up a run missed while the server was off")),
            row("", h("label", { class: "check" }, enabled, " Enabled")),
            h("details", { class: "full more-options", ...((opts.timeLimit || opts.randomDelay || opts.workdir || opts.env?.length) ? { open: true } : {}) },
                h("summary", {}, "More options"),
                h("div", { class: "form" },
                    row("Stop after", timeLimit, h("span", { class: "help" }, "Ends a run that takes longer, so a stuck task can't run forever.")),
                    row("Random delay", randomDelay, h("span", { class: "help" }, "Starts each run a random time later, so tasks don't all start at once.")),
                    row("Working folder", workdir, h("span", { class: "help" }, "Where the commands run. Must already exist.")),
                    row("Environment", env, h("span", { class: "help" }, "Variables the commands can use, as NAME=value.")))));
    if (!cron) show(); else void refreshPreview();
    modal(t ? `Edit ${t.name}` : "New task", form, t ? "Save" : "Create", async () => {
        const request = cron ? { id: t.id, cron: cronExpr.value, command: command.value }
            : { id: t?.id, name: name.value.trim(), description: description.value.trim(), user: user.value,
                command: command.value, schedule: schedule(), catchUp: catchUp.checked, enabled: enabled.checked,
                timeLimit: Number(timeLimit.value), randomDelay: Number(randomDelay.value), workdir: workdir.value.trim(),
                env: env.value.split("\n").map(l => l.trim()).filter(Boolean) };
        const saved = await SYS.taskSave(request);
        toast(t ? `Saved ${t.name}.` : `Created ${saved.saved}.`);
        await loadTasks();
    });
}

/* ---------- Webhooks: a secret link that starts a command or a scheduled task ---------- */
async function loadHooks() {
    if (state.hooksBusy) return;
    state.hooksBusy = true; render();
    try { state.hooks = await SYS.hooks(); state.hooksError = "" }
    catch (e) { state.hooksError = e.message }
    finally { state.hooksBusy = false; render() }
}
async function hookDo(x, action, run = null) {
    if (action === "delete" && !window.confirm(`Delete the webhook "${x.name}"? Its link stops working.`)) return;
    if (action === "stop" && !window.confirm(`Stop "${x.name}" now?`)) return;
    state.hookWorking = `${x.id}:${action}`; render();
    try {
        const result = await SYS.hookAction(action, x.id, run);
        if (action === "output") {
            state.hookOutput = { hook: x, ...result };
            requestAnimationFrame(() => document.querySelector(".task-history")?.scrollIntoView({ behavior: "smooth", block: "start" }));
            return;
        }
        toast({ run: `Started ${x.name}. See History for its output.`, stop: `Stopped ${x.name}.`, delete: `Deleted ${x.name}.`,
                enable: `Enabled ${x.name}.`, disable: `Disabled ${x.name}. Calls to it are refused.` }[action]);
        await loadHooks();
    } catch (e) { toast(e.message, true) }
    finally { state.hookWorking = ""; render() }
}
async function copyText(text, what) {
    try { await navigator.clipboard.writeText(text); toast(`Copied ${what}.`) }
    catch (_) { window.prompt(`Copy ${what}:`, text) }
}
const CALL_CODES = { 202: "Started", 409: "Already running", 429: "Too soon", 403: "Refused: disabled", 405: "Refused: GET", 500: "Couldn't start" };
function hookRow(x) {
    const busy = Boolean(state.hookWorking);
    const working = action => state.hookWorking === `${x.id}:${action}`;
    const act = (action, label, opts = {}) => button(working(action) ? "Working…" : label, () => void hookDo(x, action), { disabled: busy, ...opts });
    const running = x.result === "running";
    const url = x.urls[0] || "";
    return h("tr", { class: x.enabled ? "" : "paused" },
        h("td", {}, h("div", { class: "name" }, x.name),
            h("div", { class: "sub mono", title: x.command || x.taskName }, x.kind === "task" ? `Starts the task: ${x.taskName}` : (x.command || "").split("\n")[0].slice(0, 120)),
            h("div", { class: "sub" }, x.kind === "task" ? "as the task's own account" : `as ${x.user}`, x.allowGet ? " · POST or GET" : " · POST")),
        h("td", {}, h("div", { class: "hook-url" }, h("span", { class: "mono", title: url.replace(/\/hook\/.*/, "/hook/•••") }, url.replace(/^\w+:\/\/|\/hook\/.*/g, "")),
            button("Copy link", () => void copyText(url, "the webhook link"), { title: "Copies the full link with its secret" })),
            x.urls.length > 1 ? h("div", { class: "sub" }, `or ${x.urls.length - 1} other address${x.urls.length > 2 ? "es" : ""} (in Edit)`) : null),
        h("td", {}, h("div", {}, h("span", { class: "sub" }, "Called "), x.lastCall ? whenText(x.lastCall.at) : "—"),
            h("div", {}, h("span", { class: "sub" }, "From "), x.lastCall ? h("span", { class: "mono" }, x.lastCall.from) : "—")),
        h("td", {}, x.enabled ? resultBadge(x.result) || h("span", { class: "sub" }, "—") : badge("Disabled")),
        h("td", { class: "act" }, h("div", { class: "row-actions task-actions" },
            running ? act("stop", "Stop", { kind: "danger" }) : act("run", "Run now"),
            act(x.enabled ? "disable" : "enable", x.enabled ? "Disable" : "Enable"),
            act("output", "History"),
            button("Edit", () => hookEditor(x), { disabled: busy }),
            act("delete", "Delete", { kind: "danger" }))));
}
function hookHistory(out) {
    const x = out.hook;
    return h("div", { class: "task-history" }, panel(`History: ${x.name}`,
        out.calls?.length ? [h("h3", { class: "minor" }, "Recent calls"),
            h("table", { class: "grid run-table" }, h("thead", {}, h("tr", {}, h("th", {}, "When"), h("th", {}, "From"), h("th", {}, "Answer"))),
                h("tbody", {}, out.calls.map(c => h("tr", {}, h("td", {}, whenText(c.at)), h("td", { class: "mono" }, c.from),
                    h("td", {}, `${c.code} ${CALL_CODES[c.code] || ""}`)))))] : h("p", { class: "help" }, "No calls yet."),
        out.runs?.length ? [h("h3", { class: "minor" }, "Runs"), h("table", { class: "grid run-table" },
            h("thead", {}, h("tr", {}, h("th", {}, "Started"), h("th", {}, "Took"), h("th", {}, "Result"), h("th", {}, "Exit code"), h("th", {}, ""))),
            h("tbody", {}, out.runs.map(r => h("tr", { class: r.id === out.run ? "chosen" : "" },
                h("td", {}, whenText(r.start)), h("td", {}, r.result === "running" ? "—" : duration(r.end - r.start)),
                h("td", {}, resultBadge(r.result)), h("td", { class: "mono" }, r.exit ?? "—"),
                h("td", { class: "act" }, r.id === out.run ? h("span", { class: "sub" }, "Shown below") : button("Show output", () => void hookDo(x, "output", r.id)))))))] : null,
        h("pre", { class: "install-log task-output" }, out.text),
        h("div", { class: "toolbar" }, button("Refresh", () => void hookDo(x, "output")), button("Close", () => { state.hookOutput = null; render() }))));
}
function listenerPanel(l) {
    const enabled = h("input", { type: "checkbox", checked: l.enabled });
    const port = h("input", { type: "number", class: "short", min: 1024, max: 65535, value: l.port, "aria-label": "Port" });
    const tls = h("select", { "aria-label": "Protocol" }, [["https", "HTTPS, with Cockpit's certificate"], ["http", "HTTP (only on a private network such as Tailscale, or behind a proxy)"]]
        .map(([v, t]) => h("option", { value: v, selected: (v === "https") === l.tls }, t)));
    const all = l.binds.includes("all");
    const mode = h("div", { class: "seg bind-mode", role: "radiogroup", "aria-label": "Listen on" });
    const picks = h("div", { class: "bind-list", hidden: all });
    const setMode = everything => {
        mode.querySelectorAll("button").forEach(b => { b.classList.toggle("on", (b.dataset.mode === "all") === everything); b.setAttribute("aria-checked", String((b.dataset.mode === "all") === everything)) });
        picks.hidden = everything;
    };
    mode.append(...[["all", "All addresses"], ["some", "Chosen interfaces or addresses"]].map(([v, t]) =>
        h("button", { type: "button", class: "btn", role: "radio", "data-mode": v, onclick: () => setMode(v === "all") }, t)));
    const ifaceLabel = name => name === "lo" ? "This server only" : /^tailscale/.test(name) ? "Tailscale"
        : /^(wg|tun|tap)/.test(name) ? "VPN" : /^(docker|br-|virbr|cni|podman)/.test(name) ? "Containers"
        : /^(wl|wlan)/.test(name) ? "Wi-Fi" : /^(en|eth)/.test(name) ? "Network" : "";
    const order = i => i.interface === "lo" ? 3 : /^tailscale/.test(i.interface) ? 0 : ifaceLabel(i.interface) === "Network" || ifaceLabel(i.interface) === "Wi-Fi" ? 1 : 2;
    const interfaces = l.interfaces.filter(i => !/^veth/.test(i.interface)).sort((a, b) => order(a) - order(b) || a.interface.localeCompare(b.interface));
    for (const i of interfaces) {
        const whole = h("input", { type: "checkbox", value: `iface:${i.interface}`, checked: l.binds.includes(`iface:${i.interface}`) });
        const addresses = i.addresses.map(a => h("label", { class: "check bind-addr" },
            h("input", { type: "checkbox", value: `addr:${a}`, checked: l.binds.includes(`addr:${a}`) }), h("span", { class: "mono" }, a)));
        addresses.forEach(label => { const box = label.querySelector("input"); box.dataset.own = box.checked ? "1" : "" });
        const sync = () => addresses.forEach(label => {
            const box = label.querySelector("input");
            if (whole.checked && !box.disabled) box.dataset.own = box.checked ? "1" : "";
            box.checked = whole.checked || box.dataset.own === "1";  // shown ticked while the interface covers it
            box.disabled = whole.checked;
            label.classList.toggle("included", whole.checked);
            label.title = whole.checked ? "Included: the whole interface is chosen" : "";
        });
        whole.addEventListener("change", sync);
        sync();
        picks.append(h("div", { class: "bind-if" },
            h("label", { class: "check bind-name" }, whole, h("span", { class: "mono strong" }, i.interface),
                ifaceLabel(i.interface) ? h("span", { class: "sub" }, ifaceLabel(i.interface)) : null),
            h("span", {}, i.up ? null : badge("Down")),
            h("div", { class: "bind-addrs" }, addresses.length ? addresses : h("span", { class: "sub" }, "No addresses right now"))));
    }
    setMode(all);
    const row = (label, ...control) => h("div", { class: "frow" }, h("label", { class: "lbl" }, label), h("div", { class: "ctl" }, ...control));
    const save = async () => {
        const binds = picks.hidden ? ["all"] : [...picks.querySelectorAll("input:checked:not(:disabled)")].map(i => i.value);
        state.hooksBusy = true; render();
        try {
            await SYS.listenerSave({ enabled: enabled.checked, port: Number(port.value), tls: tls.value === "https", binds });
            toast(enabled.checked ? "The webhook listener is on." : "The webhook listener is off.");
            state.hooksBusy = false; await loadHooks();
        } catch (e) { toast(e.message, true) }
        finally { state.hooksBusy = false; render() }
    };
    const status = !l.enabled ? badge("Off") : l.active === "active" ? badge("Listening", "ok") : badge(l.active === "activating" ? "Starting" : "Not running", "bad");
    return panel("Listener",
        h("p", {}, status, l.enabled ? ` · ${l.tls ? "HTTPS" : "HTTP"} on port ${l.port} · ${all ? "all addresses" : l.binds.map(b => b.split(":")[1]).join(", ")}` : " · no calls are accepted"),
        l.problem ? h("pre", { class: "install-log" }, l.problem) : null,
        l.firewall ? banner("warn", l.firewall, button("Open Firewall", () => openNetwork("firewall"))) : null,
        h("div", { class: "form" },
            row("", h("label", { class: "check" }, enabled, " Accept webhook calls")),
            row("Port", port, h("span", { class: "help" }, "Cockpit uses 9090; 9091 is a good choice.")),
            row("Protocol", tls, l.certificate ? null : h("span", { class: "help bad" }, "Cockpit's certificate wasn't found, so only HTTP is possible.")),
            row("Listen on", mode, picks,
                h("span", { class: "help" }, "Tick an interface to take calls on all its addresses, even if they change, or tick single addresses."))),
        h("div", { class: "toolbar" }, button(state.hooksBusy ? "Saving…" : "Save", () => void save(), { kind: "primary", disabled: state.hooksBusy })));
}
function webhooksPage() {
    const data = state.hooks;
    const out = state.hookOutput;
    return [
        title("Webhooks", "A secret link that another system calls to run a command or start a scheduled task on this server."),
        data?.timezone ? h("p", { class: "help zone-note" }, `Times are in the server's time zone, ${data.timezone}.`) : null,
        state.hooksError ? banner("bad", state.hooksError) : null,
        data && !data.systemd ? banner("warn", "Webhooks need systemd, which isn't running here.") : null,
        data && !data.listener.enabled && data.hooks.length ? banner("warn", "The listener is off, so calls to these webhooks aren't accepted. Turn it on in ",
            h("a", { href: "#/settings", onclick: e => { e.preventDefault(); cockpit.location.go(["settings"]) } }, "Settings"), ".") : null,
        panel("Webhooks",
            h("div", { class: "toolbar" }, h("span", { class: "spacer" }),
                button(state.hooksBusy ? "Loading…" : "Refresh", () => void loadHooks(), { disabled: state.hooksBusy }),
                button("New webhook", () => hookEditor(null), { kind: "primary", disabled: !data?.systemd })),
            !data ? h("p", {}, state.hooksBusy ? "Loading webhooks…" : "")
                : data.hooks.length ? h("table", { class: "grid task-table hook-table" },
                    h("colgroup", {}, h("col"), h("col", { class: "c-url" }), h("col", { class: "c-runs" }), h("col", { class: "c-status" }), h("col", { class: "c-act" })),
                    h("thead", {}, h("tr", {}, h("th", {}, "Webhook"), h("th", {}, "Link"), h("th", {}, "Last call"), h("th", {}, "Last status"), h("th", {}, ""))),
                    h("tbody", {}, data.hooks.map(hookRow)))
                : h("p", { class: "empty" }, "No webhooks yet. New webhook makes one.")),
        out ? hookHistory(out) : null,
        h("p", { class: "help" }, "Call a webhook with POST (or GET, if allowed) to its link, for example: curl -X POST LINK. It answers at once with 202 and {\"status\": \"started\"}, or 409 if it is still running; its output is under History. Anyone with the link can start it, so keep it secret: Edit can make a new link, which stops the old one. The request body is ignored. Calls are refused while a webhook is disabled or the listener is off."),
    ];
}
function hookEditor(x) {
    const data = state.hooks;
    const row = (label, ...control) => h("div", { class: "frow" }, h("label", { class: "lbl" }, label), h("div", { class: "ctl" }, ...control));
    const name = h("input", { type: "text", value: x?.id || "", placeholder: "deploy-site", maxlength: 40, disabled: Boolean(x), "aria-label": "Name" });
    const description = h("input", { type: "text", value: x?.description || "", maxlength: 200, placeholder: "What it does", "aria-label": "Description" });
    const kind = h("select", { "aria-label": "What it does" }, [["command", "Run commands"], ["task", "Start a scheduled task"]]
        .map(([v, l]) => h("option", { value: v, selected: (x?.kind || "command") === v }, l)));
    const user = h("select", { "aria-label": "Run as" }, data.accounts.map(a => h("option", { value: a, selected: (x?.user || "root") === a }, a)));
    const command = h("textarea", { rows: 6, class: "mono", placeholder: "#!/bin/sh lines, for example:\ncd /srv/site && git pull", "aria-label": "Command" }, x?.command || "");
    const task = h("select", { "aria-label": "Task" }, data.tasks.map(t => h("option", { value: t.id, selected: x?.task === t.id }, t.name)));
    const timeLimit = h("select", { "aria-label": "Stop after" }, [[0, "No limit"], [15, "15 minutes"], [30, "30 minutes"], [60, "1 hour"], [120, "2 hours"], [360, "6 hours"], [720, "12 hours"], [1440, "24 hours"]]
        .map(([v, l]) => h("option", { value: v, selected: v === (x?.timeLimit || 0) }, l)));
    const allowGet = h("input", { type: "checkbox", checked: Boolean(x?.allowGet) });
    const enabled = h("input", { type: "checkbox", checked: x ? x.enabled : true });
    const newSecret = h("input", { type: "checkbox" });
    const commandRows = [row("Run as", user), row("Command", command, h("span", { class: "help" }, "Runs with /bin/sh in the account's home folder; several lines are fine."))];
    const taskRows = [row("Task", task, h("span", { class: "help" }, "Starts the task's service now, as it would run on its schedule."))];
    const show = () => { commandRows.forEach(r => { r.hidden = kind.value !== "command" }); taskRows.forEach(r => { r.hidden = kind.value !== "task" }) };
    kind.addEventListener("change", show);
    const form = h("div", { class: "form" },
        row("Name", name, h("span", { class: "help" }, x ? "A webhook's name can't be changed." : "Lowercase letters, numbers and dashes.")),
        row("Description", description),
        row("What it does", kind), ...commandRows, ...taskRows,
        row("Stop after", timeLimit),
        row("", h("label", { class: "check" }, allowGet, " Also accept GET (for services that can't send POST)")),
        row("", h("label", { class: "check" }, enabled, " Enabled")),
        x ? row("Links", h("div", { class: "hook-links" }, x.urls.map(u => h("div", { class: "hook-url" }, h("span", { class: "mono" }, u.replace(/\/hook\/.*/, "/hook/•••")),
            button("Copy", () => void copyText(u, "the webhook link"))))),
            h("label", { class: "check" }, newSecret, " Make a new secret link (the old link stops working)")) : null);
    show();
    if (!data.tasks.length) kind.querySelector("option[value=task]").disabled = true;
    modal(x ? `Edit ${x.name}` : "New webhook", form, x ? "Save" : "Create", async () => {
        const saved = await SYS.hookSave({ id: x?.id, name: name.value.trim(), description: description.value.trim(), kind: kind.value,
            user: user.value, command: command.value, task: task.value, timeLimit: Number(timeLimit.value),
            allowGet: allowGet.checked, enabled: enabled.checked, newSecret: newSecret.checked });
        toast(x ? `Saved ${x.name}.` : `Created ${saved.saved}. Copy its link from the list.`);
        await loadHooks();
    });
}


/* ---------- Logs: this page's changes, runs and calls ---------- */
const LOG_TYPES = { tasks: { all: "All", change: "Changes", run: "Runs" }, webhooks: { all: "All", change: "Changes", run: "Runs", call: "Calls" } };
const TYPE_BADGES = { change: ["Change", "info"], run: ["Run", ""], call: ["Call", ""] };
const LOG_HOURS = [[1, "Last hour"], [6, "6 hours"], [24, "24 hours"], [168, "7 days"], [720, "30 days"]];
async function loadLogs() {
    if (state.logsBusy) return;
    state.logsBusy = true; render();
    try { state.logs = await SYS.logs(MODE, state.logHours); state.logsError = "" }
    catch (e) { state.logsError = e.message }
    finally { state.logsBusy = false; render() }
}
async function showChangeLog(entry) {
    const out = h("pre", { class: "task-output" }, "Loading…");
    modal(entry.title, out, null, null);
    try { out.textContent = (await SYS.log(entry.ref)).text } catch (e) { out.textContent = e.message }
}
function logsPage() {
    const data = state.logs;
    const types = LOG_TYPES[MODE];
    const q = state.logSearch.trim().toLowerCase();
    const list = (data?.entries || []).filter(e => (state.logType === "all" || e.type === state.logType)
        && (!q || `${e.title} ${e.message}`.toLowerCase().includes(q)));
    const zone = data?.timezone;
    const when = at => new Date(at * 1000).toLocaleString([], { timeZone: zone || undefined, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    return [
        title("Logs", MODE === "webhooks" ? "Webhook runs, the calls the listener answered, and every change made to webhooks and the listener, with who made it."
            : "Task runs from the system journal, and every change made to scheduled tasks and failure alerts, with who made it."),
        zone ? h("p", { class: "help zone-note" }, `Times are in the server's time zone, ${zone}.`) : null,
        state.logsError ? banner("bad", state.logsError) : null,
        panel("Activity",
            h("div", { class: "toolbar log-toolbar" },
                h("div", { class: "seg", role: "group", "aria-label": "Show" }, Object.entries(types).map(([key, label]) =>
                    h("button", { type: "button", class: `btn ${state.logType === key ? "on" : ""}`, "aria-pressed": String(state.logType === key),
                        onclick: () => { state.logType = key; render() } }, label))),
                h("select", { "aria-label": "Time", onchange: e => { state.logHours = Number(e.target.value); void loadLogs() } },
                    LOG_HOURS.map(([v, l]) => h("option", { value: v, selected: v === state.logHours ? "" : null }, l))),
                h("input", { type: "search", placeholder: "Search", value: state.logSearch, "aria-label": "Search logs", "data-fk": "logsearch",
                    oninput: e => { state.logSearch = e.target.value; const at = e.target.selectionStart; render();
                        const box = document.querySelector("[data-fk=logsearch]"); box?.focus(); box?.setSelectionRange(at, at) } }),
                h("span", { class: "spacer" }),
                button(state.logsBusy ? "Loading…" : "Refresh", () => void loadLogs(), { disabled: state.logsBusy })),
            !data ? h("p", {}, state.logsBusy ? "Loading…" : "")
                : list.length ? h("table", { class: "grid log-table" },
                    h("colgroup", {}, h("col", { class: "c-logwhen" }), h("col", { class: "c-logtype" }), h("col")),
                    h("thead", {}, h("tr", {}, h("th", {}, "When"), h("th", {}, "Type"), h("th", {}, "What"))),
                    h("tbody", {}, list.slice(0, 500).map(e => h("tr", { class: e.level === "error" ? "log-error" : "" },
                        h("td", { class: "nowrap" }, when(e.at)),
                        h("td", {}, badge(...TYPE_BADGES[e.type]), e.level === "error" ? [" ", badge("Failed", "bad")] : e.level === "warning" ? [" ", badge("Refused", "warn")] : null),
                        h("td", {}, h("div", { class: "name" }, e.title),
                            e.message ? h("div", { class: "sub" }, e.message) : null,
                            e.ref ? h("button", { type: "button", class: "linkbtn", onclick: () => void showChangeLog(e) }, "Details") : null)))))
                : h("p", { class: "empty" }, "Nothing in this time range."),
            data?.truncated || list.length > 500 ? h("p", { class: "help" }, "Showing the newest 500 entries. Choose a shorter time or search to narrow it.") : null),
        h("p", { class: "help" }, MODE === "webhooks"
            ? "Each webhook run's own output is under History on the Webhooks page. Changes made in Settings before Scheduled Tasks and Webhooks had their own pages are included."
            : "Each task's own output is under History on the Tasks page. Changes made in Settings before Scheduled Tasks had its own pages are included."),
    ];
}

/* ---------- Settings: failure alerts or the webhook listener, and where things are kept ---------- */
async function loadAbout() {
    try { state.about = await SYS.about() } catch (e) { state.about = { error: e.message } }
    render();
}
function aboutPanel() {
    const a = state.about;
    const fact = (label, value) => h("div", { class: "about-row" }, h("div", { class: "sub" }, label), h("div", { class: "mono" }, value || "—"));
    return panel("About",
        a?.error ? banner("bad", a.error) : null,
        h("div", { class: "about-grid" },
            fact("This page", `${BRAND[0]} ${VERSION}`),
            fact("Helper", a ? `${a.runner || ""} ${a.version ? `(${a.version})` : ""}` : "Loading…"),
            MODE === "webhooks" ? fact("Webhook settings and secrets", a?.settings ? `${a.settings}/webhooks.json (root only)` : "")
                : fact("New tasks' commands", a?.scripts),
            MODE === "webhooks" ? fact("Webhook commands", a?.hookScripts) : fact("Alert settings", a?.settings ? `${a.settings}/task-alerts.json (root only)` : ""),
            fact("Change records", a?.logs)),
        a?.version && a.version !== VERSION ? banner("warn", "This page and its helper are different versions. Update Scheduled Tasks in Settings > Plugins.") : null,
        h("p", { class: "help" }, "Scheduled Tasks and Webhooks come from one plugin, installed, updated and removed in ",
            h("a", { href: "#", onclick: e => { e.preventDefault(); cockpit.jump("/cockpit-settings/plugins") } }, "Settings > Plugins"),
            ". Removing it leaves your tasks running; it turns off failure alerts and the webhook listener, which need its helper."));
}
function settingsPage() {
    if (MODE === "webhooks") {
        const data = state.hooks;
        return [title("Settings", "Where webhook calls are accepted, and where things are kept."),
            state.hooksError ? banner("bad", state.hooksError) : null,
            data ? listenerPanel(data.listener) : h("p", {}, state.hooksBusy ? "Loading…" : ""),
            aboutPanel()];
    }
    return [title("Settings", "Alerts when a task fails, and where things are kept."),
        state.tasksError ? banner("bad", state.tasksError) : null,
        state.tasks ? alertsPanel() : h("p", {}, state.tasksBusy ? "Loading…" : ""),
        aboutPanel()];
}

/* ---------- The page shell ---------- */
const NETWORK = "/cockpit-network";
const openNetwork = page => cockpit.jump(`${NETWORK}/${page}`);
/* Two entries in Cockpit's menu from one plugin: Scheduled Tasks (index.html) and Webhooks (webhooks.html),
   each with its own sidebar: the list, Logs and Settings. */
const MODE = /webhooks\.html$/.test(window.location.pathname) ? "webhooks" : "tasks";
const BRAND = { tasks: ["Scheduled Tasks", "tasks"], webhooks: ["Webhooks", "webhooks"] }[MODE];
const NAV = MODE === "webhooks"
    ? [["webhooks", "Webhooks", "webhooks"], ["logs", "Logs", "logs"], ["settings", "Settings", "settings"]]
    : [["tasks", "Tasks", "tasks"], ["logs", "Logs", "logs"], ["settings", "Settings", "settings"]];
const pages = { tasks: tasksPage, webhooks: webhooksPage, logs: logsPage, settings: settingsPage };
const openWebhooks = () => MODE === "webhooks" ? cockpit.location.go([]) : cockpit.jump("/cockpit-scheduled-tasks/webhooks");
function loadPage() {
    if (state.admin !== true) return;
    if (state.page === "tasks" || (state.page === "settings" && MODE === "tasks")) void loadTasks();
    if (state.page === "webhooks" || (state.page === "settings" && MODE === "webhooks")) void loadHooks();
    if (state.page === "logs") void loadLogs();
    if (state.page === "settings") void loadAbout();
}
async function refresh() { loadPage() }
function lockedView() {
    return h("div", { class: "locked" }, h("div", { class: "panel" }, h("div", { class: "panel-body" },
        h("div", { class: "locked-icon" }, icon("lock")),
        h("h1", {}, "Administrative access needed"),
        h("p", {}, `${BRAND[0]} runs and changes commands as any account on this server, so it only opens with administrative access.`),
        h("p", { class: "sub" }, "Use Turn on administrative access (Limited access) in Cockpit's top bar. This page opens as soon as it's on."))));
}
function render() {
    const root = document.getElementById("app");
    if (!root) return;
    root.replaceChildren(
        h("header", { class: "topbar" }, h("div", { class: "brand", title: `${BRAND[0]} ${VERSION_LABEL}` },
            h("span", { class: "logo" }, icon(BRAND[1])), BRAND[0], h("span", { class: "sub" }, `v${VERSION_LABEL}`)),
            h("span", { class: "spacer" }),
            state.admin === false
                ? h("span", { class: "chip warn", title: "Turn on administrative access in Cockpit's top bar" }, icon("lock"), "Limited access")
                : state.admin ? h("span", { class: "chip" }, icon("shield"), "Administrator") : null,
            state.admin === true ? iconBtn("refresh", "Reload", refresh) : null),
        state.admin !== true ? h("div", { class: "main locked-main" }, state.admin === null ? h("p", { class: "locked" }, "Loading…") : lockedView())
            : h("div", { class: "main" },
                h("nav", { class: "sidebar" }, NAV.map(([id, label, ic]) => h("a", { class: state.page === id ? "active" : "", href: `#/${id}`,
                    onclick: e => { e.preventDefault(); cockpit.location.go([id]) } }, icon(ic), h("span", {}, label)))),
                h("main", { class: "content" }, pages[state.page]())));
}
function route() {
    const p = cockpit.location.path[0];
    // Old links (#/webhooks on the Scheduled Tasks page) open the Webhooks page.
    if (MODE === "tasks" && p === "webhooks") { openWebhooks(); return }
    state.page = NAV.some(([id]) => id === p) ? p : NAV[0][0];
    render();
    loadPage();
}
function watchSuperuser() {
    try {
        const proxy = cockpit.dbus(null, { bus: "internal" }).proxy("cockpit.Superuser", "/superuser");
        const update = () => {
            const before = state.admin;
            state.admin = proxy.Current === "init" ? null : proxy.Current !== "none";
            if (before !== state.admin) {
                if (state.admin !== true) Object.assign(state, { tasks: null, hooks: null, taskOutput: null, hookOutput: null, logs: null, about: null })
                route();
            }
        };
        proxy.wait(update); proxy.addEventListener("changed", update);
    } catch (_) { state.admin = false; render() }
}
document.addEventListener("DOMContentLoaded", () => {
    let style = "auto";
    try { style = localStorage.getItem("shell:style") || "auto" } catch (_) {}
    document.documentElement.classList.toggle("dark", style === "dark" || (style === "auto" && matchMedia("(prefers-color-scheme: dark)").matches));
    cockpit.addEventListener("locationchanged", route);
    route(); watchSuperuser();
});
