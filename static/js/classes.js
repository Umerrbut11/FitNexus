/* Classes page: upcoming sessions (calendar API), class types, add session / type, cancel session. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const STAFF = ["owner", "manager", "trainer", "front_desk"];
    const INSTRUCTOR_ROLES = ["owner", "manager", "trainer"];
    const state = { role: "", types: [], sessions: [], instructors: [] };
    const STATUS_TONE = { scheduled: "primary", cancelled: "danger", completed: "secondary" };

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }
    function isoDate(d) { return util.localDate(d); }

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
                <td class="text-end"><div class="d-inline-flex gap-1">${s.status === "scheduled"
                    ? `<button class="btn btn-sm btn-outline-secondary" data-edit-session="${util.escapeHtml(s.id)}">Edit</button>` : ""}
                    ${canCancel && s.status === "scheduled"
                    ? `<button class="btn btn-sm btn-outline-danger" data-cancel-session="${util.escapeHtml(s.id)}">Cancel</button>` : ""}</div></td>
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
        $("sessionType").insertAdjacentHTML("beforeend", '<option value="__new__">+ Add a new class type…</option>');
    }

    async function loadInstructors() {
        let people = [];
        const canListStaff = util.roleIn(state.role, ["owner", "manager", "front_desk"]);
        const response = canListStaff ? await api.fetch("/api/v1/tenants/staff/") : null;
        if (response && response.ok) {
            people = (await response.json()).filter((p) => INSTRUCTOR_ROLES.includes(p.role));
        } else if (window.FitNexus.me) {
            // Trainers cannot list staff: they can schedule themselves.
            const me = window.FitNexus.me;
            people = [{ user_id: me.id, name: `${me.first_name} ${me.last_name}`.trim() || me.email }];
        }
        util.fillSelect($("sessionInstructor"), people, (p) => p.user_id, (p) => p.name, "Choose an instructor");
        util.fillSelect($("editInstructor"), people, (p) => p.user_id, (p) => p.name);
        state.instructors = people;
    }

    const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

    async function loadSchedules() {
        const schedules = await api.loadAll("/api/v1/classes/schedules/");
        const canStop = util.roleIn(state.role, ["owner", "manager"]);
        schedules.sort((a, b) => Number(b.is_active) - Number(a.is_active) || a.day_of_week - b.day_of_week);
        util.rows($("schedulesBody"), schedules, (w) => `
            <tr class="${w.is_active ? "" : "text-muted"}">
                <td><strong>${util.escapeHtml(w.class_type_name)}</strong></td>
                <td>${DAYS[w.day_of_week]}</td>
                <td>${util.escapeHtml(util.time(w.start_time))} (${w.duration_minutes} min)</td>
                <td>${util.escapeHtml(w.instructor_name)}</td>
                <td>${util.escapeHtml(util.date(w.recurrence_start_date))}</td>
                <td>${w.recurrence_end_date ? util.escapeHtml(util.date(w.recurrence_end_date)) : "No end date"}</td>
                <td>${w.is_active ? util.badge("Running", "success") : util.badge("Stopped", "secondary")}</td>
                <td class="text-end">${canStop && w.is_active ? `<button class="btn btn-sm btn-outline-danger" data-stop-schedule="${util.escapeHtml(w.id)}">Stop</button>` : ""}</td>
            </tr>`, 8, "No weekly classes. Tick 'Repeat every week' when adding a session.");
    }

    function openEdit(id) {
        const s = state.sessions.find((x) => x.id === id);
        if (!s) return;
        if (!(state.instructors || []).some((p) => p.user_id === s.instructor)) {
            $("editInstructor").insertAdjacentHTML("beforeend", `<option value="${util.escapeHtml(s.instructor)}">${util.escapeHtml(s.instructor_name)}</option>`);
        }
        $("editId").value = s.id;
        $("editTitle").textContent = `Change: ${s.class_type_name}, ${util.date(s.date)}`;
        $("editDate").value = s.date;
        $("editStart").value = util.time(s.start_time);
        $("editEnd").value = util.time(s.end_time);
        $("editInstructor").value = s.instructor;
        $("editLocation").value = s.location || "";
        $("editCapacity").value = s.capacity;
        ["sessionForm", "typeForm"].forEach((f) => util.toggle($(f), false));
        util.toggle($("editForm"), true);
        $("editForm").scrollIntoView({ behavior: "smooth", block: "center" });
    }

    async function load() {
        try {
            await Promise.all([loadSessions(), loadTypes(), loadSchedules()]);
        } catch (e) {
            error(e.message);
        }
    }

    function openForm(form) {
        state.returnToSession = false;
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
        if ($("sessionType").value === "__new__") {
            // Jump to the class-type form; come back here once it is saved.
            state.returnToSession = true;
            $("sessionType").value = "";
            util.toggle($("typeForm"), true);
            $("typeName").focus();
            return;
        }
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
    $("sessionRepeat").addEventListener("change", () => {
        util.toggle($("repeatUntilBox"), $("sessionRepeat").checked);
        $("sessionRepeatUntil").required = $("sessionRepeat").checked;
        if ($("sessionRepeat").checked && !$("sessionRepeatUntil").value && $("sessionDate").value) {
            const d = new Date($("sessionDate").value + "T00:00:00");
            d.setDate(d.getDate() + 56); // 8 weeks by default
            $("sessionRepeatUntil").value = isoDate(d);
        }
    });

    function minutesBetween(start, end) {
        const [h1, m1] = start.split(":").map(Number);
        const [h2, m2] = end.split(":").map(Number);
        return h2 * 60 + m2 - (h1 * 60 + m1);
    }

    // A repeating class = a weekly schedule + its sessions generated up to "Until".
    async function saveRepeating(form) {
        const v = util.formValues(form);
        const until = $("sessionRepeatUntil").value;
        const duration = minutesBetween(v.start_time, v.end_time);
        if (duration <= 0) { error("The end time must be after the start time."); return; }
        if (until < v.date) { error("'Until' must be on or after the first date."); return; }
        const first = new Date(v.date + "T00:00:00");
        const schedule = await api.fetch("/api/v1/classes/schedules/", {
            method: "POST",
            body: JSON.stringify({
                class_type: v.class_type, instructor: v.instructor, day_of_week: (first.getDay() + 6) % 7,
                start_time: v.start_time, duration_minutes: duration, capacity: v.capacity,
                recurrence_start_date: v.date, recurrence_end_date: until,
            }),
        });
        if (!schedule.ok) { error(await api.errorText(schedule, "Could not create the weekly schedule.")); return; }
        const { id } = await schedule.json();
        const generated = await api.fetch(`/api/v1/classes/schedules/${encodeURIComponent(id)}/generate-sessions/`, {
            method: "POST", body: JSON.stringify({ until_date: until, location: v.location || "" }),
        });
        if (!generated.ok) { error(await api.errorText(generated, "The schedule was saved but its sessions could not be created.")); return; }
        const { created_count: count } = await generated.json();
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle($("repeatUntilBox"), false);
        util.toggle(form, false);
        notice(`Weekly class added: ${count} session(s) created up to ${util.date(until)}.`);
        $("rangeSelect").value = "30";
        load();
    }

    $("sessionForm").addEventListener("submit", (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        if ($("sessionRepeat").checked) {
            if (form.reportValidity()) saveRepeating(form);
            return;
        }
        post(form, "/api/v1/classes/sessions/", "Session added.");
    });

    $("typeForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        if (!form.reportValidity()) return;
        const response = await api.fetch("/api/v1/classes/types/", { method: "POST", body: JSON.stringify(util.formValues(form)) });
        if (!response.ok) { error(await api.errorText(response, "Could not save the class type.")); return; }
        const created = await response.json();
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        notice(`Class type "${created.name}" added.`);
        await loadTypes();
        if (state.returnToSession) {
            state.returnToSession = false;
            util.toggle($("sessionForm"), true);
            $("sessionType").value = created.id;
            $("sessionType").dispatchEvent(new Event("change"));
        }
    });
    $("rangeSelect").addEventListener("change", () => loadSessions().catch((e) => error(e.message)));
    $("statusSelect").addEventListener("change", () => loadSessions().catch((e) => error(e.message)));

    $("editForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const body = util.formValues(form);
        body.location = $("editLocation").value.trim();
        const response = await api.fetch(`/api/v1/classes/sessions/${encodeURIComponent($("editId").value)}/`, {
            method: "PATCH", body: JSON.stringify(body),
        });
        if (!response.ok) { error(await api.errorText(response, "Could not save the changes.")); return; }
        util.showMessage($("pageError"), "");
        util.toggle(form, false);
        notice("Class updated.");
        loadSessions();
    });

    document.addEventListener("click", (event) => {
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle(close.closest("form"), false); return; }
        const edit = event.target.closest("[data-edit-session]");
        if (edit) { openEdit(edit.dataset.editSession); return; }
        const stop = event.target.closest("[data-stop-schedule]");
        if (stop) {
            util.confirmClick(stop, async () => {
                const response = await api.fetch(`/api/v1/classes/schedules/${encodeURIComponent(stop.dataset.stopSchedule)}/stop/`, { method: "POST" });
                if (!response.ok) { error(await api.errorText(response, "Could not stop the weekly class.")); return; }
                const data = await response.json();
                notice(`Weekly class stopped. ${data.cancelled_sessions} upcoming session(s) cancelled; booked members were told.`);
                load();
            });
            return;
        }
        const button = event.target.closest("[data-cancel-session]");
        if (!button) return;
        util.confirmClick(button, async () => {
            const response = await api.fetch(`/api/v1/classes/sessions/${encodeURIComponent(button.dataset.cancelSession)}/`, {
                method: "PATCH", body: JSON.stringify({ status: "cancelled" }),
            });
            if (!response.ok) { error(await api.errorText(response, "Could not cancel the session.")); return; }
            notice("Session cancelled. Anyone booked has been told and their booking cancelled.");
            loadSessions();
        });
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        if (!util.roleIn(state.role, STAFF)) {
            error("The timetable is managed by gym staff. To book a class, open the Bookings page.");
            util.rows($("sessionsBody"), [], () => "", 8, "Not available for your role.");
            util.rows($("typesBody"), [], () => "", 4, "Not available for your role.");
            util.rows($("schedulesBody"), [], () => "", 8, "Not available for your role.");
            return;
        }
        util.toggle($("addSessionButton"), true);
        util.toggle($("addTypeButton"), true);
        $("sessionDate").value = isoDate(new Date());
        loadInstructors();
        load();
    });
})();
