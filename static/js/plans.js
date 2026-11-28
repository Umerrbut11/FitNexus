/* Memberships page: plans (owners/managers create and (de)activate) + membership list. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const INTERVAL = { monthly: "Monthly", quarterly: "Quarterly", semi_annual: "Every 6 months", annual: "Yearly", one_time: "One-time" };
    const TONE = { active: "success", pending: "info", frozen: "warning", expired: "secondary", cancelled: "danger" };
    const state = { role: "", plans: [], memberships: [] };
    const canManage = () => util.roleIn(state.role, ["owner", "manager"]);
    const isStaff = () => util.roleIn(state.role, ["owner", "manager", "front_desk"]);

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }

    function renderPlans() {
        const counts = {};
        state.memberships.filter((m) => m.status === "active").forEach((m) => { counts[m.plan] = (counts[m.plan] || 0) + 1; });
        util.rows($("plansBody"), state.plans.filter((p) => isStaff() || p.is_active), (p) => `
            <tr>
                <td><strong>${util.escapeHtml(p.name)}</strong><div class="small text-muted">${util.escapeHtml(p.description)}</div></td>
                <td>${util.escapeHtml(util.money(p.price))}</td>
                <td>${util.escapeHtml(INTERVAL[p.billing_interval] || p.billing_interval)}</td>
                <td>${util.escapeHtml(p.duration_days)} days</td>
                ${isStaff() ? `<td>${counts[p.id] || 0}</td>` : ""}
                <td>${p.is_active ? util.badge("On sale", "success") : util.badge("Not on sale", "secondary")}</td>
                <td class="text-end">${canManage()
                    ? `<button class="btn btn-sm btn-outline-secondary" data-plan="${util.escapeHtml(p.id)}" data-active="${p.is_active}">${p.is_active ? "Stop selling" : "Start selling"}</button>` : ""}</td>
            </tr>`, isStaff() ? 7 : 6, "No plans yet.");
    }

    function renderMemberships() {
        const status = $("membershipStatusFilter").value;
        const q = $("membershipSearch").value.trim().toLowerCase();
        const items = state.memberships
            .filter((m) => !status || m.status === status)
            .filter((m) => !q || `${m.member_name} ${m.member_email} ${m.plan_name}`.toLowerCase().includes(q));
        util.rows($("membershipsBody"), items, (m) => `
            <tr>
                <td><strong>${util.escapeHtml(m.member_name)}</strong><div class="small text-muted">${util.escapeHtml(m.member_email)}</div></td>
                <td>${util.escapeHtml(m.plan_name)}</td>
                <td>${util.badge(m.status, TONE[m.status])}</td>
                <td>${util.escapeHtml(util.date(m.start_date))}</td>
                <td>${util.escapeHtml(util.date(m.end_date))}</td>
                <td>${m.auto_renew ? "Yes" : "No"}</td>
            </tr>`, 6, "No memberships match.");
        $("membershipCount").textContent = `${items.length} of ${state.memberships.length}`;
    }

    async function load() {
        try {
            const [plans, memberships] = await Promise.all([
                api.loadAll("/api/v1/memberships/plans/"),
                api.loadAll("/api/v1/memberships/members/"),
            ]);
            state.plans = plans;
            state.memberships = memberships;
            renderPlans();
            renderMemberships();
        } catch (e) {
            error(e.message);
        }
    }

    $("planInterval").addEventListener("change", () => {
        $("planDays").value = $("planInterval").selectedOptions[0].dataset.days;
    });
    $("addPlanButton").addEventListener("click", () => util.toggle($("planForm"), true));
    $("membershipStatusFilter").addEventListener("change", renderMemberships);
    $("membershipSearch").addEventListener("input", renderMemberships);

    $("planForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const response = await api.fetch("/api/v1/memberships/plans/", { method: "POST", body: JSON.stringify(util.formValues(form)) });
        if (!response.ok) { error(await api.errorText(response, "Could not save the plan.")); return; }
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        notice("Plan added.");
        load();
    });

    document.addEventListener("click", async (event) => {
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle(close.closest("form"), false); return; }
        const button = event.target.closest("[data-plan]");
        if (!button) return;
        const active = button.dataset.active === "true";
        const response = await api.fetch(`/api/v1/memberships/plans/${encodeURIComponent(button.dataset.plan)}/`, {
            method: "PATCH", body: JSON.stringify({ is_active: !active }),
        });
        if (!response.ok) { error(await api.errorText(response, "Could not update the plan.")); return; }
        notice(active ? "Plan taken off sale. Existing members keep it." : "Plan is on sale again.");
        load();
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        util.toggle($("addPlanButton"), canManage());
        if (!isStaff()) {
            $("membershipsTitle").textContent = "My membership";
            $("plansDescription").textContent = "The plans this gym offers, and your own membership.";
            document.querySelectorAll("[data-staff-col]").forEach((el) => { el.hidden = true; });
            util.toggle($("membershipFilterCard"), false);
            $("plansStaffNote").textContent = "To change or renew your plan, ask at the front desk. You can pay on the Payments page.";
        }
        load();
    });
})();
