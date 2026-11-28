/* Notifications page: inbox (read / dismiss) + delivery preferences. */
(function () {
    "use strict";

    const { api, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const PRIORITY = { urgent: "danger", high: "warning", normal: "", low: "" };
    const state = { items: [], preference: null };

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }
    function safeUrl(url) { return /^\/(?!\/)/.test(url || "") ? url : ""; } // same-site links only

    function render() {
        const showAll = $("showAll").checked;
        const visible = state.items.filter((n) => !n.is_dismissed && (showAll || !n.is_read));
        const unread = state.items.filter((n) => !n.is_dismissed && !n.is_read).length;
        $("notificationCount").textContent = `${unread} unread`;
        $("markAllButton").disabled = unread === 0;
        $("notificationList").innerHTML = visible.length ? visible.map((n) => {
            const link = safeUrl(n.action_url);
            const tone = PRIORITY[n.priority];
            return `
            <div class="notification-item ${n.is_read ? "" : "is-unread"}">
                <div class="d-flex justify-content-between gap-3">
                    <div>
                        <div class="notification-title fw-semibold">${util.escapeHtml(n.title)} ${tone ? util.badge(n.priority, tone) : ""}</div>
                        <div class="small">${util.escapeHtml(n.body)}</div>
                        <div class="small text-muted mt-1">${util.escapeHtml(util.dateTime(n.created_at))} · ${util.escapeHtml(n.category)}
                            ${link ? ` · <a href="${util.escapeHtml(link)}">${util.escapeHtml(n.action_label || "Open")}</a>` : ""}</div>
                    </div>
                    <div class="d-flex gap-1 align-items-start flex-shrink-0">
                        ${n.is_read ? "" : `<button class="btn btn-sm btn-outline-dark" data-read="${util.escapeHtml(n.id)}">Mark read</button>`}
                        <button class="btn btn-sm btn-light" data-dismiss-note="${util.escapeHtml(n.id)}" aria-label="Dismiss">Dismiss</button>
                    </div>
                </div>
            </div>`;
        }).join("") : `<div class="text-center text-muted py-5">${showAll ? "No notifications." : "You're all caught up."}</div>`;
    }

    async function load() {
        try {
            state.items = await api.loadAll("/api/v1/notifications/");
            state.items.sort((a, b) => b.created_at.localeCompare(a.created_at));
            render();
        } catch (e) {
            error(e.message);
        }
    }

    async function loadPreferences() {
        const list = await api.loadAll("/api/v1/notification-preferences/").catch(() => []);
        state.preference = list[0] || null;
        const p = state.preference || { email_enabled: true, sms_enabled: false, push_enabled: true };
        $("prefEmail").checked = !!p.email_enabled;
        $("prefSms").checked = !!p.sms_enabled;
        $("prefPush").checked = !!p.push_enabled;
    }

    async function patch(id, body) {
        const response = await api.fetch(`/api/v1/notifications/${encodeURIComponent(id)}/`, { method: "PATCH", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not update the notification.")); return false; }
        const updated = await response.json();
        state.items = state.items.map((n) => (n.id === updated.id ? updated : n));
        return true;
    }

    document.addEventListener("click", async (event) => {
        const read = event.target.closest("[data-read]");
        const dismiss = event.target.closest("[data-dismiss-note]");
        if (read && (await patch(read.dataset.read, { is_read: true }))) render();
        if (dismiss && (await patch(dismiss.dataset.dismissNote, { is_dismissed: true, is_read: true }))) render();
    });
    document.querySelectorAll('input[name="show"]').forEach((el) => el.addEventListener("change", render));

    $("markAllButton").addEventListener("click", async () => {
        const unread = state.items.filter((n) => !n.is_dismissed && !n.is_read);
        for (const n of unread) await patch(n.id, { is_read: true });
        render();
        notice("All notifications marked as read.");
    });

    $("preferencesForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const body = JSON.stringify(util.formValues(event.currentTarget));
        const response = state.preference
            ? await api.fetch(`/api/v1/notification-preferences/${encodeURIComponent(state.preference.id)}/`, { method: "PATCH", body })
            : await api.fetch("/api/v1/notification-preferences/", { method: "POST", body });
        if (!response.ok) { error(await api.errorText(response, "Could not save preferences.")); return; }
        state.preference = await response.json();
        notice("Preferences saved.");
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        load();
        loadPreferences();
    });
})();
