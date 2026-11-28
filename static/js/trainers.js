/* Trainers page: list trainers; owners/managers add trainers, availability and (de)activate. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const state = { role: "", trainers: [], staff: [] };
    const canManage = () => util.roleIn(state.role, ["owner", "manager"]);

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }

    function availabilityText(slots) {
        if (!slots || !slots.length) return '<span class="text-muted">Not set</span>';
        return slots
            .slice()
            .sort((a, b) => a.day_of_week - b.day_of_week || a.start_time.localeCompare(b.start_time))
            .map((s) => util.escapeHtml(`${DAYS[s.day_of_week]} ${util.time(s.start_time)}–${util.time(s.end_time)}`))
            .join("<br>");
    }

    function certText(c) {
        const today = util.localDate();
        const expired = c.expiry_date && c.expiry_date < today;
        const until = c.expiry_date ? ` <span class="small ${expired ? "text-danger" : "text-muted"}">(${expired ? "expired" : "until"} ${util.escapeHtml(util.date(c.expiry_date))})</span>` : "";
        return util.escapeHtml(c.name) + until;
    }

    function render() {
        util.rows($("trainersBody"), state.trainers, (t) => `
            <tr>
                <td><strong>${util.escapeHtml(t.user_name)}</strong><div class="small text-muted">${util.escapeHtml(t.user_email)}</div></td>
                <td>${util.escapeHtml(t.specialties || "—")}</td>
                <td>${util.escapeHtml(t.years_of_experience)} yrs</td>
                <td>${t.certifications.length ? t.certifications.map(certText).join("<br>") : '<span class="text-muted">None</span>'}</td>
                <td class="small">${availabilityText(t.availability_slots)}</td>
                <td>${t.is_active ? util.badge("Active", "success") : util.badge("Inactive", "secondary")}</td>
                <td class="text-end">${canManage()
                    ? `<button class="btn btn-sm btn-outline-secondary" data-toggle-active="${util.escapeHtml(t.id)}" data-active="${t.is_active}">${t.is_active ? "Deactivate" : "Activate"}</button>`
                    : ""}</td>
            </tr>`, 7, "No trainers yet.");
        $("trainersStatus").textContent = `${state.trainers.length} trainer(s).`;
        util.fillSelect($("availabilityTrainer"), state.trainers, (t) => t.id, (t) => t.user_name, "Choose a trainer");
        util.fillSelect($("certTrainer"), state.trainers, (t) => t.id, (t) => t.user_name, "Choose a trainer");
        const taken = new Set(state.trainers.map((t) => t.user));
        util.fillSelect($("trainerUser"), state.staff.filter((s) => !taken.has(s.user_id)),
            (s) => s.user_id, (s) => `${s.name} (${s.role.replace("_", " ")})`, "Choose a staff member");
    }

    async function load() {
        try {
            state.trainers = await api.loadAll("/api/v1/trainers/");
            if (canManage()) state.staff = await api.loadAll("/api/v1/tenants/staff/");
            render();
        } catch (e) {
            error(e.message);
        }
    }

    function openForm(form) {
        ["trainerForm", "availabilityForm", "certForm"].forEach((id) => util.toggle($(id), $(id) === form));
        form.querySelector("select, input")?.focus();
    }

    async function submit(form, url, body) {
        const response = await api.fetch(url, { method: "POST", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not save.")); return false; }
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        await load();
        return true;
    }

    document.addEventListener("click", async (event) => {
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle(close.closest("form"), false); return; }
        const button = event.target.closest("[data-toggle-active]");
        if (!button) return;
        const active = button.dataset.active === "true";
        const response = await api.fetch(`/api/v1/trainers/${encodeURIComponent(button.dataset.toggleActive)}/`, {
            method: "PATCH", body: JSON.stringify({ is_active: !active }),
        });
        if (!response.ok) { error(await api.errorText(response, "Could not update the trainer.")); return; }
        notice(active ? "Trainer deactivated." : "Trainer activated.");
        load();
    });

    $("addTrainerButton").addEventListener("click", () => { openForm($("trainerForm")); applyTrainerMode(); });
    $("addAvailabilityButton").addEventListener("click", () => openForm($("availabilityForm")));
    $("addCertButton").addEventListener("click", () => openForm($("certForm")));

    $("certForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        if (await submit(form, "/api/v1/certifications/", util.formValues(form))) notice("Certification added.");
    });

    // "New person" creates their login + trainer profile in one go;
    // "Someone already on staff" just adds a profile to an existing staff account.
    function trainerMode() {
        return document.querySelector('input[name="trainerMode"]:checked').value;
    }

    function applyTrainerMode() {
        const mode = trainerMode();
        document.querySelectorAll("#trainerForm [data-mode]").forEach((el) => {
            const on = el.dataset.mode === mode;
            el.hidden = !on;
            el.querySelectorAll("input, select").forEach((input) => { input.disabled = !on; });
        });
        $("trainerUser").required = mode === "staff";
    }
    document.querySelectorAll('input[name="trainerMode"]').forEach((el) => el.addEventListener("change", applyTrainerMode));

    $("trainerForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const values = util.formValues(form);
        delete values.trainerMode;
        const url = trainerMode() === "new" ? "/api/v1/trainers/new-account/" : "/api/v1/trainers/";
        if (await submit(form, url, values)) {
            notice(trainerMode() === "new" ? `Trainer added. They can log in with ${values.email}.` : "Trainer added.");
            applyTrainerMode();
        }
    });

    $("availabilityForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        if (await submit(form, "/api/v1/trainer-availability/", util.formValues(form))) notice("Availability added.");
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        util.toggle($("addTrainerButton"), canManage());
        util.toggle($("addAvailabilityButton"), canManage());
        util.toggle($("addCertButton"), canManage());
        if (!util.roleIn(state.role, ["owner", "manager", "trainer"])) {
            error("Trainer profiles are visible to owners, managers and trainers.");
            util.rows($("trainersBody"), [], () => "", 7, "Not available for your role.");
            return;
        }
        load();
    });
})();
