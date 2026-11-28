/* Team page: list staff; owner/manager add, change role, remove, restore. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const LABEL = { owner: "Owner", manager: "Manager", front_desk: "Front desk", trainer: "Trainer" };
    const HELP = {
        manager: "Managers run the gym day to day and can add front desk and trainers.",
        front_desk: "Front desk add members, check people in, take payments and make bookings.",
        trainer: "Trainers teach classes; a trainer profile is created for them automatically.",
    };
    const MANAGEABLE = { owner: ["manager", "front_desk", "trainer"], manager: ["front_desk", "trainer"] };
    const state = { role: "", staff: [] };

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }
    const canManage = (s) => (MANAGEABLE[state.role] || []).includes(s.role) && s.user_id !== window.FitNexus.me.id;

    function roleCell(s) {
        if (!canManage(s) || !s.is_active) return util.escapeHtml(LABEL[s.role] || s.role);
        return `<select class="form-select form-select-sm w-auto" data-change-role="${util.escapeHtml(s.id)}" aria-label="Role">
            ${(MANAGEABLE[state.role] || []).map((r) => `<option value="${r}" ${r === s.role ? "selected" : ""}>${LABEL[r]}</option>`).join("")}
        </select>`;
    }

    function render() {
        util.rows($("staffBody"), state.staff, (s) => `
            <tr class="${s.is_active ? "" : "text-muted"}">
                <td><strong>${util.escapeHtml(s.name)}</strong>${s.user_id === window.FitNexus.me.id ? ' <span class="badge text-bg-light">You</span>' : ""}
                    <div class="small text-muted">${util.escapeHtml(s.email)}</div></td>
                <td>${roleCell(s)}</td>
                <td>${s.is_active ? util.badge("Active", "success") : util.badge("Removed", "secondary")}</td>
                <td class="text-end">${!canManage(s) ? "" : s.is_active
                    ? `<button class="btn btn-sm btn-outline-danger" data-remove="${util.escapeHtml(s.id)}">Remove</button>`
                    : `<button class="btn btn-sm btn-outline-success" data-restore="${util.escapeHtml(s.id)}">Restore</button>`}</td>
            </tr>`, 4, "No staff yet.");
    }

    async function load() {
        const response = await api.fetch(`/api/v1/tenants/staff/${$("showRemoved").checked ? "?include_inactive=true" : ""}`);
        if (!response.ok) { error(await api.errorText(response, "Could not load the team.")); return; }
        state.staff = await response.json();
        render();
    }

    async function patch(id, body, message) {
        const response = await api.fetch(`/api/v1/tenants/staff/${encodeURIComponent(id)}/`, { method: "PATCH", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not update.")); load(); return; }
        util.showMessage($("pageError"), "");
        notice(message);
        load();
    }

    document.addEventListener("change", (event) => {
        const select = event.target.closest("[data-change-role]");
        if (select) patch(select.dataset.changeRole, { role: select.value }, `Role changed to ${LABEL[select.value]}.`);
    });

    document.addEventListener("click", (event) => {
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle($("staffForm"), false); return; }
        const remove = event.target.closest("[data-remove]");
        if (remove) {
            util.confirmClick(remove, async () => {
                const response = await api.fetch(`/api/v1/tenants/staff/${encodeURIComponent(remove.dataset.remove)}/`, { method: "DELETE" });
                if (!response.ok) { error(await api.errorText(response, "Could not remove.")); return; }
                notice("Removed from the team. They can no longer use this gym's FitNexus. Turn on 'Show removed staff' to restore them.");
                load();
            });
        }
        const restore = event.target.closest("[data-restore]");
        if (restore) patch(restore.dataset.restore, { is_active: true }, "Access restored.");
    });

    $("staffRole").addEventListener("change", () => { $("roleHelp").textContent = HELP[$("staffRole").value] || ""; });
    $("showRemoved").addEventListener("change", load);
    $("addStaffButton").addEventListener("click", () => { util.toggle($("staffForm"), true); $("staffFirst").focus(); });

    $("staffForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const body = util.formValues(form);
        const response = await api.fetch("/api/v1/tenants/staff/", { method: "POST", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not add the staff member.")); return; }
        const added = await response.json();
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        notice(`${added.name} added as ${LABEL[added.role]}. They log in with ${added.email}.`);
        load();
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        if (!["owner", "manager", "front_desk"].includes(state.role)) {
            error("The team list is for the owner and managers.");
            util.rows($("staffBody"), [], () => "", 4, "Not available for your role.");
            return;
        }
        const roles = MANAGEABLE[state.role] || [];
        util.toggle($("addStaffButton"), roles.length > 0);
        util.fillSelect($("staffRole"), roles, (r) => r, (r) => LABEL[r]);
        $("roleHelp").textContent = HELP[roles[0]] || "";
        load();
    });
})();
