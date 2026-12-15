"use strict";

/* Talks to the root helper, never through a shell. */
const SYS = (() => {
    const RUNNER = "/usr/local/sbin/cockpit-scheduled-tasks-runner";
    function run(argv, admin = true) {
        return new Promise((resolve, reject) => {
            const p = cockpit.spawn(argv, { ...(admin ? { superuser: "require" } : {}), err: "message" });
            p.then(resolve, e => {
                const message = (e && e.message) || String(e);
                reject(new Error(e?.problem === "not-found" || /No such file/.test(message)
                    ? "The Scheduled Tasks helper isn't installed. Reinstall Scheduled Tasks from Settings > Plugins." : message));
            });
        });
    }
    /* A helper command that reads a JSON request on standard input. */
    function runWith(argv, request) {
        return new Promise((resolve, reject) => {
            const p = cockpit.spawn(argv, { superuser: "require", err: "message" });
            p.input(JSON.stringify(request));
            p.then(resolve, e => reject(new Error((e && e.message) || String(e))));
        });
    }
    const tasks = async () => JSON.parse(await run([RUNNER, "tasks"]));
    async function taskAction(action, id, run_ = null) {
        if (!["run", "output", "pause", "resume", "delete", "stop", "restore"].includes(action) || typeof id !== "string") throw new Error("Invalid task action.");
        if (run_ !== null && (action !== "output" || !/^[0-9a-f]{32}$/.test(run_))) throw new Error("Invalid run.");
        return JSON.parse(await run([RUNNER, `task-${action}`, id, ...(run_ ? [run_] : [])]));
    }
    const hooks = async () => JSON.parse(await run([RUNNER, "hooks"]));
    async function hookAction(action, name, run_ = null) {
        if (!["run", "stop", "delete", "enable", "disable", "output"].includes(action) || !/^[a-z0-9][a-z0-9-]{0,39}$/.test(name)) throw new Error("Invalid webhook action.");
        if (run_ !== null && (action !== "output" || !/^[0-9a-f]{32}$/.test(run_))) throw new Error("Invalid run.");
        return JSON.parse(await run([RUNNER, `hook-${action}`, name, ...(run_ ? [run_] : [])]));
    }
    const hookSave = async request => JSON.parse(await runWith([RUNNER, "hook-save"], request));
    const listenerSave = async request => JSON.parse(await runWith([RUNNER, "listener-save"], request));
    const alertsSave = async request => JSON.parse(await runWith([RUNNER, "task-alerts-save"], request));
    const alertsTest = async () => JSON.parse(await run([RUNNER, "task-alerts-test"]));
    const taskSave = async request => JSON.parse(await runWith([RUNNER, "task-save"], request));
    const taskPreview = async request => JSON.parse(await runWith([RUNNER, "task-preview"], request));
    const version = async () => JSON.parse(await run([RUNNER, "version"]));
    const about = async () => JSON.parse(await run([RUNNER, "about"]));
    async function logs(kind, hours) {
        if (!["tasks", "webhooks"].includes(kind) || ![1, 6, 24, 168, 720].includes(hours)) throw new Error("Invalid log filter.");
        return JSON.parse(await run([RUNNER, "logs", kind, String(hours)]));
    }
    async function log(id) {
        if (!/^\d{8}T\d{6}Z-[0-9a-f]{8}$/.test(id || "")) throw new Error("Invalid log ID.");
        return JSON.parse(await run([RUNNER, "log", id]));
    }
    return { about, logs, log, tasks, taskAction, hooks, hookAction, hookSave, listenerSave, alertsSave, alertsTest, taskSave, taskPreview, version };
})();
