/**
 * ScholarTrack front-end
 *  - live countdown on the detail page + "days left" labels on cards
 *  - "last checked" freshness text
 *  - auto-refresh check: tells the user when the data changed while the page was open
 *  - alert drawer, operator tabs and operator tools
 * Unknown deadlines are never turned into a date or a countdown.
 */

const POLL_SECONDS = 30;

document.addEventListener("DOMContentLoaded", () => {
    initCountdown();
    initCardLabels();
    initFreshness();
    initOperatorTabs();
    initClock();
    initUpdatePolling();
});

/* ---------- helpers ---------- */
function pad(n) { return String(n).padStart(2, "0"); }

function describeLeft(ms) {
    const s = Math.floor(ms / 1000);
    return { d: Math.floor(s / 86400), h: Math.floor((s % 86400) / 3600), m: Math.floor((s % 3600) / 60), s: s % 60 };
}

/* ---------- detail page countdown (ticks every second) ---------- */
function initCountdown() {
    const box = document.querySelector(".deadline-box[data-due-iso]");
    if (!box) return;
    const out = box.querySelector(".countdown-val");
    const due = new Date(box.getAttribute("data-due-iso"));
    if (!out || isNaN(due.getTime())) return;

    const tick = () => {
        const ms = due.getTime() - Date.now();
        if (ms <= 0) { out.textContent = "Closed"; return false; }
        const t = describeLeft(ms);
        out.textContent = (t.d > 0 ? `${t.d}d ` : "") + `${pad(t.h)}h ${pad(t.m)}m ${pad(t.s)}s`;
        return true;
    };
    if (tick()) {
        const id = setInterval(() => { if (!tick()) clearInterval(id); }, 1000);
    }
}

/* ---------- dashboard cards: live timer (ticks every second) ---------- */
function initCardLabels() {
    const timers = document.querySelectorAll(".timer[data-due]");
    if (!timers.length) return;
    const tick = () => {
        timers.forEach(el => {
            const due = new Date(el.getAttribute("data-due"));
            if (isNaN(due.getTime())) return;
            const ms = due.getTime() - Date.now();
            if (ms <= 0) {
                el.textContent = "Closed";
                const box = el.closest(".countdown");
                if (box) box.className = "countdown cd-closed";
                return;
            }
            const t = describeLeft(ms);
            el.textContent = (t.d > 0 ? `${t.d}d ` : "") + `${pad(t.h)}h ${pad(t.m)}m ${pad(t.s)}s`;
        });
    };
    tick();
    setInterval(tick, 1000);
}

/* ---------- "Last checked 5 min ago" ---------- */
function initFreshness() {
    const el = document.getElementById("fresh-ago");
    if (!el) return;
    const iso = el.getAttribute("data-iso");
    if (!iso) return;
    const tick = () => {
        const s = Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 1000));
        el.textContent = s < 60 ? "just now"
            : s < 3600 ? `${Math.floor(s / 60)} min ago`
            : s < 86400 ? `${Math.floor(s / 3600)} h ago`
            : `${Math.floor(s / 86400)} d ago`;
    };
    tick();
    setInterval(tick, 30000);
}

/* ---------- auto-refresh: notice data changes without a manual reload ---------- */
function initUpdatePolling() {
    let baseline = null;
    const bar = document.getElementById("update-bar");
    const check = async () => {
        try {
            const res = await fetch("/api/status", { cache: "no-store" });
            if (!res.ok) return;
            const data = await res.json();
            if (baseline === null) { baseline = data; return; }
            if (baseline.notices === 0 && data.notices > 0) { window.location.reload(); return; }  // first load finished
            if (data.signature !== baseline.signature && bar) bar.classList.remove("hidden");
        } catch (e) { /* offline: try again next time */ }
    };
    check();
    setInterval(check, POLL_SECONDS * 1000);
}

/* ---------- alert drawer ---------- */
function toggleAlertDrawer() {
    document.getElementById("alert-drawer")?.classList.toggle("open");
    document.getElementById("drawer-backdrop")?.classList.toggle("open");
}

async function markAlertRead(alertId, btn) {
    try {
        const res = await fetch(`/api/alerts/${alertId}/read`, { method: "POST" });
        const data = await res.json();
        if (!data.success) return;
        const counter = document.getElementById("alert-counter");
        if (counter) {
            const left = Math.max(0, (parseInt(counter.textContent, 10) || 0) - 1);
            counter.textContent = left;
            counter.setAttribute("data-zero", left === 0 ? "true" : "false");
        }
        btn.closest(".alert-card")?.classList.remove("unread");
        btn.remove();
    } catch (err) {
        console.error("Could not mark alert as read:", err);
    }
}

/* ---------- operator page ---------- */
function initOperatorTabs() {
    const tabs = document.querySelectorAll(".tab[data-tab]");
    if (!tabs.length) return;
    const show = (name) => {
        tabs.forEach(t => t.setAttribute("aria-selected", String(t.dataset.tab === name)));
        document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === `panel-${name}`));
        history.replaceState(null, "", `#${name}`);
    };
    tabs.forEach(t => t.addEventListener("click", () => show(t.dataset.tab)));
    const start = location.hash.replace("#", "");
    if (start && document.getElementById(`panel-${start}`)) show(start);
}

function initClock() {
    const el = document.getElementById("op-timestamp");
    if (!el) return;
    const tick = () => { el.textContent = new Date().toUTCString().replace("GMT", "UTC"); };
    tick();
    setInterval(tick, 1000);
}

function feedback(msg, ok = true) {
    const box = document.getElementById("action-status-msg");
    if (!box) return;
    box.textContent = msg;
    box.className = `feedback ${ok ? "success" : "error"}`;
    clearTimeout(feedback._t);
    feedback._t = setTimeout(() => box.classList.add("hidden"), 8000);
}

async function operatorPost(url, body) {
    const res = await fetch(url, {
        method: "POST",
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined
    });
    return res.json();
}

async function triggerManualRefresh() {
    feedback("Checking the official websites (this can take a few seconds)…");
    try {
        const data = await operatorPost("/api/refresh?force=true");
        if (data.success) { feedback("Check finished. Reloading…"); setTimeout(() => location.reload(), 900); }
        else feedback(data.message || data.error || "Please wait a moment and try again.", false);
    } catch (e) { feedback(`Could not start the check: ${e}`, false); }
}

async function triggerSimulateFailure() {
    feedback("Simulating a source outage…", false);
    try {
        const data = await operatorPost("/api/simulate-failure", {});
        if (data.success) { feedback("The source was flagged as FAILED and an operator alert was raised. Reloading…", false); setTimeout(() => location.reload(), 1400); }
        else feedback(data.error || "Simulation failed.", false);
    } catch (e) { feedback(`Simulation error: ${e}`, false); }
}

async function triggerSimulateRevision() {
    feedback("Applying a revised notice…");
    try {
        const data = await operatorPost("/api/simulate-revision");
        if (data.success) { feedback("Revised deadline and withdrawn notice ingested. Reloading…"); setTimeout(() => location.reload(), 1200); }
        else feedback(data.error || "Simulation failed.", false);
    } catch (e) { feedback(`Simulation error: ${e}`, false); }
}

async function triggerResetFixtures() {
    feedback("Resetting demo data…");
    try {
        const data = await operatorPost("/api/reset-fixtures");
        if (data.success) { feedback("Demo data restored. Reloading…"); setTimeout(() => location.reload(), 900); }
        else feedback(data.error || "Reset failed.", false);
    } catch (e) { feedback(`Reset error: ${e}`, false); }
}
