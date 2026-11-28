/* Classes page: upcoming sessions (calendar API), class types, add session / type, cancel session. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const STAFF = ["owner", "manager", "trainer", "front_desk"];
    const INSTRUCTOR_ROLES = ["owner", "manager", "trainer"];
    const state = { role: "", types: [], sessions: [] };
    const STATUS_TONE = { scheduled: "primary", cancelled: "danger", completed: "secondary" };

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }
    function isoDate(d) { return d.toISOString().slice(0, 10); }

    async function loadSessions() {
        const start = new Date();
        const end = new Date(start.getTime() + Number($("rangeSelect").value) * 86400000);
        const params = new URLSearchParams({ start_date: isoDate(start), end_date: isoDate(end) });
        if ($("statusSelect").value) params.set("status", $("statusSelect").value);
        const response = await api.fetch("/api/v1/classes/calendar/?" + params);
        if (!response.ok) throw new Error(await api.errorText(response, "Could not load sessions."));
        state.sessions = (await response.json()).sessions || [];
        const canCancel = util.roleIn(state.role, ["owner", "manager"]);
        util.rows($("sessionsBody"), state.sessions, (s) => `
            <tr>
                <td>${util.escapeHtml(util.date(s.date))}</td>
                <td>${util.escapeHtml(util.time(s.start_time))}–${util.escapeHtml(util.time(s.end_time))}</td>
                <td><strong>${util.escapeHtml(s.class_type_name)}</strong></td>
                <td>${util.escapeHtml(s.instructor_name)}</td>
                <td>${util.escapeHtml(s.location || "—")}</td>
                <td>${util.escapeHtml(s.capacity)}</td>
                <td>${util.badge(s.status, STATUS_TONE[s.status])}</td>
                <td class="text-end">${canCancel && s.status === "scheduled"
                    ? `<button class="btn btn-sm btn-outline-danger" data-cancel-session="${util.escapeHtml(s.id)}">Cancel</button>` : ""}</td>
            </tr>`, 8, "No sessions in this period.");
        $("sessionCount").textContent = `${state.sessions.length} session(s)`;
    }

    async function loadTypes() {
        state.types = await api.loadAll("/api/v1/classes/types/");
        util.rows($("typesBody"), state.types, (t) => `
            <tr><td><strong>${util.escapeHtml(t.name)}</strong><div class="small text-muted">${util.escapeHtml(t.description)}</div></td>
            <td>${util.escapeHtml(t.default_duration_minutes)} min</td><td>${util.escapeHtml(t.default_capacity)}</td>
            <td>${t.is_active ? util.badge("Active", "success") : util.badge("Inactive", "secondary")}</td></tr>`,
            4, "No class types yet. Add one to start scheduling.");
        util.fillSelect($("sessionType"), state.types.filter((t) => t.is_active), (t) => t.id, (t) => t.name, "Choose a class");
    }

    async function loadInstructors() {
        let people = [];
        const response = await api.fetch("/api/v1/tenants/staff/");
        if (response.ok) {
            people = (await response.json()).filter((p) => INSTRUCTOR_ROLES.includes(p.role));
        } else if (window.FitNexus.me) {
            // Trainers cannot list staff: they can schedule themselves.
            const me = window.FitNexus.me;
            people = [{ user_id: me.id, name: `${me.first_name} ${me.last_name}`.trim() || me.email }];
        }
        util.fillSelect($("sessionInstructor"), people, (p) => p.user_id, (p) => p.name, "Choose an instructor");
    }

    async function load() {
        try {
            await Promise.all([loadSessions(), loadTypes()]);
        } catch (e) {
            error(e.message);
        }
    }

    function openForm(form) {
        ["sessionForm", "typeForm"].forEach((id) => util.toggle($(id), $(id) === form));
    }

    async function post(form, url, message) {
        if (!form.reportValidity()) return;
        const response = await api.fetch(url, { method: "POST", body: JSON.stringify(util.formValues(form)) });
        if (!response.ok) { error(await api.errorText(response, "Could not save.")); return; }
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        notice(message);
        load();
    }

    $("sessionType").addEventListener("change", () => {
        const type = state.types.find((t) => t.id === $("sessionType").value);
        if (!type) return;
        $("sessionCapacity").value = type.default_capacity;
        const start = $("sessionStart").value;
        if (start) {
            const [h, m] = start.split(":").map(Number);
            const total = h * 60 + m + type.default_duration_minutes;
            if (total < 24 * 60) $("sessionEnd").value = `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
        }
    });
    $("sessionStart").addEventListener("change", () => $("sessionType").dispatchEvent(new Event("change")));

    $("addSessionButton").addEventListener("click", () => openForm($("sessionForm")));
    $("addTypeButton").addEventListener("click", () => openForm($("typeForm")));
    $("sessionForm").addEventListener("submit", (e) => { e.preventDefault(); post(e.currentTarget, "/api/v1/classes/sessions/", "Session added."); });
    $("typeForm").addEventListener("submit", (e) => { e.preventDefault(); post(e.currentTarget, "/api/v1/classes/types/", "Class type added."); });
    $("rangeSelect").addEventListener("change", () => loadSessions().catch((e) => error(e.message)));
    $("statusSelect").addEventListener("change", () => loadSessions().catch((e) => error(e.message)));

    document.addEventListener("click", (event) => {
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle(close.closest("form"), false); return; }
        const button = event.target.closest("[data-cancel-session]");
        if (!button) return;
        util.confirmClick(button, async () => {
            const response = await api.fetch(`/api/v1/classes/sessions/${encodeURIComponent(button.dataset.cancelSession)}/`, {
                method: "PATCH", body: JSON.stringify({ status: "cancelled" }),
            });
            if (!response.ok) { error(await api.errorText(response, "Could not cancel the session.")); return; }
            notice("Session cancelled.");
            loadSessions();
        });
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        if (!util.roleIn(state.role, STAFF)) {
            error("The class timetable is managed by gym staff. Your bookings are on the Bookings page.");
            util.rows($("sessionsBody"), [], () => "", 8, "Not available for your role.");
            util.rows($("typesBody"), [], () => "", 4, "Not available for your role.");
            return;
        }
        util.toggle($("addSessionButton"), true);
        util.toggle($("addTypeButton"), true);
        $("sessionDate").value = isoDate(new Date());
        loadInstructors();
        load();
    });
})();
