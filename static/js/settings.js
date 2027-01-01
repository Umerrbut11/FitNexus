/* Settings page: gym details (owner/manager) and ways to pay (payment methods). */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const TYPE = { cash: "Cash", bank_transfer: "Bank transfer", jazzcash: "JazzCash", easypaisa: "Easypaisa" };
    const ZONES = ["Asia/Karachi", "Asia/Dubai", "Asia/Riyadh", "Asia/Kolkata", "Europe/London", "UTC"];
    let role = "";

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }

    async function loadGym() {
        const response = await api.fetch("/api/v1/tenants/me/");
        if (!response.ok) { error(await api.errorText(response, "Could not load the gym.")); return; }
        const gym = await response.json();
        const zones = ZONES.includes(gym.timezone) ? ZONES : [gym.timezone, ...ZONES];
        util.fillSelect($("gTimezone"), zones, (z) => z, (z) => z.replace("_", " "));
        const form = $("gymForm");
        Array.from(form.elements).forEach((el) => { if (el.name && gym[el.name] != null) el.value = gym[el.name]; });
        $("gSlug").readOnly = role !== "owner";
    }

    async function loadMethods() {
        const methods = await api.loadAll("/api/v1/payment-methods/");
        util.rows($("methodsBody"), methods, (m) => `
            <tr class="${m.is_active ? "" : "text-muted"}">
                <td><strong>${util.escapeHtml(m.display_name)}</strong></td>
                <td>${util.escapeHtml(TYPE[m.method_type] || m.method_type)}</td>
                <td class="small">${util.escapeHtml((m.provider_metadata && m.provider_metadata.account) || "—")}</td>
                <td>${m.is_active ? util.badge("On", "success") : util.badge("Off", "secondary")}</td>
                <td class="text-end"><button class="btn btn-sm btn-outline-secondary" data-method="${util.escapeHtml(m.id)}" data-active="${m.is_active}">${m.is_active ? "Turn off" : "Turn on"}</button></td>
            </tr>`, 5, "No ways to pay yet. Add Cash at least.");
    }

    $("gymForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const body = {};
        Array.from(form.elements).forEach((el) => { if (el.name && !(el.name === "slug" && el.readOnly)) body[el.name] = el.value.trim(); });
        const response = await api.fetch("/api/v1/tenants/me/", { method: "PATCH", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not save.")); return; }
        const gym = await response.json();
        util.showMessage($("pageError"), "");
        try { sessionStorage.setItem("fitnexus.gymName", gym.name); } catch (_) { /* ignore */ }
        const topbar = document.getElementById("currentTenantId");
        if (topbar) topbar.textContent = gym.name;
        notice("Gym details saved.");
    });

    $("addMethodButton").addEventListener("click", () => { util.toggle($("methodForm"), true); $("mName").focus(); });
    $("mType").addEventListener("change", () => { if (!$("mName").value) $("mName").placeholder = TYPE[$("mType").value]; });

    $("methodForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const v = util.formValues(form);
        const body = { method_type: v.method_type, display_name: v.display_name, provider_metadata: v.account ? { account: v.account } : {} };
        const response = await api.fetch("/api/v1/payment-methods/", { method: "POST", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not add it.")); return; }
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        notice("Added. Members will see it on their Payments page.");
        loadMethods();
    });

    document.addEventListener("click", async (event) => {
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle(close.closest("form"), false); return; }
        const button = event.target.closest("[data-method]");
        if (!button) return;
        const active = button.dataset.active === "true";
        const response = await api.fetch(`/api/v1/payment-methods/${encodeURIComponent(button.dataset.method)}/`, {
            method: "PATCH", body: JSON.stringify({ is_active: !active }),
        });
        if (!response.ok) { error(await api.errorText(response, "Could not update.")); return; }
        notice(active ? "Turned off. It no longer shows to members." : "Turned on.");
        loadMethods();
    });

    // Built-in error tracking (owner only): GET /api/v1/errors/.
    async function loadErrors() {
        util.toggle($("errorsCard"), true);
        const response = await api.fetch("/api/v1/errors/");
        if (!response.ok) { util.rows($("errorsBody"), [], () => "", 5, "Could not load the errors."); return; }
        const items = (await response.json()).results;
        util.rows($("errorsBody"), items, (e) => `<tr>
            <td>${util.escapeHtml(e.error_type)}<div class="small text-muted">${e.source === "task" ? "Background job" : "Page or API"}</div></td>
            <td><code>${util.escapeHtml(e.route)}</code><div class="small text-muted"><code>${util.escapeHtml(e.location)}</code></div></td>
            <td class="text-end">${util.escapeHtml(String(e.count))}</td>
            <td>${util.escapeHtml(util.dateTime(e.last_seen))}</td>
            <td><code>${util.escapeHtml(e.last_request_id || "—")}</code></td></tr>`, 5, "No errors recorded.");
    }

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        role = await auth.resolveRole();
        if (!["owner", "manager"].includes(role)) {
            error("Settings are for the owner and managers.");
            util.toggle($("gymForm"), false);
            util.toggle($("addMethodButton"), false);
            util.rows($("methodsBody"), [], () => "", 5, "Not available for your role.");
            return;
        }
        try {
            await Promise.all([loadGym(), loadMethods(), role === "owner" ? loadErrors() : null]);
        } catch (e) {
            error(e.message);
        }
    });
})();
