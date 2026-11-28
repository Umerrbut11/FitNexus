/*
 * FitNexus Step 2.3
 * Role-aware dashboard client.
 *
 * Login uses HttpOnly cookies handled by base.js (FitNexus.api.fetch);
 * this script never sees a token.
 */
(function () {
    "use strict";

    const STORAGE = {
        email: "fitnexus.email",
        tenantId: "fitnexus.tenantId",
        role: "fitnexus.gymRole"
    };

    function getTenantId() {
        return window.FitNexus.auth.getTenantId();
    }

    // Shared client in base.js: HttpOnly cookie login, CSRF, gym header, refresh-on-401.
    function apiFetch(url, options = {}) {
        return window.FitNexus.api.fetch(url, options);
    }

    function setText(selector, value) {
        const element = document.querySelector(selector);
        if (element) element.textContent = value ?? "—";
    }

    function number(value) {
        return Number(value || 0).toLocaleString();
    }

    function money(value, currency) {
        const amount = Number(value || 0).toLocaleString(undefined, {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
        return `${currency || "PKR"} ${amount}`;
    }

    function showError(message) {
        setText("[data-dashboard-status]", message);

        const error = document.querySelector("[data-dashboard-error]");
        if (error) {
            error.textContent = message;
            error.classList.remove("d-none");
        }
    }

    /*
     * GymMembership.role is the canonical role for the currently
     * resolved tenant. The standard JWT does not contain that
     * per-gym role, and User.role is not a substitute for it.
     */
    async function resolveRole() {
        const cachedRole = String(
            sessionStorage.getItem(STORAGE.role) || ""
        ).toLowerCase();

        if (cachedRole) return cachedRole;

        const response = await apiFetch("/api/v1/tenants/me/");

        if (!response.ok) {
            console.error(
                "Unable to resolve current gym role:",
                response.status
            );
            return "";
        }

        const data = await response.json();
        const role = String(data.role || "").toLowerCase();

        if (!["owner", "manager", "trainer", "front_desk", "member"].includes(role)) {
            console.error("Current gym profile did not return a valid GymMembership role.");
            return "";
        }

        sessionStorage.setItem(STORAGE.role, role);
        return role;
    }

    function currentRole() {
        return String(
            sessionStorage.getItem(STORAGE.role) || ""
        ).toLowerCase();
    }

    function endpointForRole(role) {
        if (role === "owner" || role === "manager") {
            return "/api/v1/dashboard/business/";
        }

        if (role === "trainer") {
            return "/api/v1/dashboard/trainer/";
        }

        return "/api/v1/dashboard/member/";
    }

    // Each card has a label, a big value and a short note. The dashboard API
    // returns different data per role, so each role gets its own four cards.
    // (Fixed 2026-11-28: the page read field names the API never sent, e.g.
    // active_memberships instead of active_members, so it always showed 0.)
    const CARD_ORDER = ["memberships", "revenue", "bookings", "attendance"];

    function setCard(index, label, value, note) {
        const valueEl = document.querySelector(`[data-kpi='${CARD_ORDER[index]}']`);
        if (!valueEl) return;
        const card = valueEl.closest(".module-card");
        card.querySelector(".module-label").textContent = label;
        valueEl.textContent = value ?? "—";
        card.querySelector(".module-description").textContent = note || "";
    }

    function pct(value) {
        const n = Number(value);
        return Number.isFinite(n) ? `${Math.round(n)}%` : "—";
    }

    function renderBusiness(data) {
        const m = data.membership || {};
        const r = data.revenue || {};
        const a = data.attendance || {};
        const b = data.bookings || {};
        setCard(0, "Active members", m.active_members ?? 0,
            `${m.new_members ?? 0} new · ${m.expired_memberships ?? 0} expired in the last 30 days`);
        setCard(1, "Revenue (30 days)", money(r.total_revenue),
            `Expected monthly income from active memberships: ${money(r.estimated_mrr)}`);
        setCard(2, "Bookings (30 days)", b.total_bookings ?? 0,
            `${pct(b.cancellation_rate_percent)} cancelled · ${pct(b.no_show_rate_percent)} no-show`);
        setCard(3, "Attendance", pct(a.attendance_rate_percent),
            `of active members visited in the last 30 days · ${a.total_check_ins ?? 0} check-ins in total`);
        setText("[data-dashboard-status]", "Showing the last 30 days. More detail on the Reports page.");
    }

    function renderTrainer(data) {
        const rows = (data.trainer && data.trainer.trainers) || [];
        const me = rows[0] || {};
        const today = Array.isArray(data.todays_sessions) ? data.todays_sessions : [];
        const now = new Date();
        const nowHm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
        const next = today
            .filter((s) => s.status === "scheduled" && String(s.start_time).slice(0, 5) > nowHm)
            .sort((x, y) => String(x.start_time).localeCompare(String(y.start_time)))[0];
        setCard(0, "My clients", me.clients_reached ?? 0, "Members who came to your classes in the last 30 days.");
        setCard(1, "Classes taught", me.sessions_conducted ?? 0, "Completed classes in the last 30 days.");
        setCard(2, "Today's classes", today.length,
            next ? `Next: ${next.class_type_name} at ${String(next.start_time).slice(0, 5)}` : "No more classes today.");
        setCard(3, "Class fill rate", pct(me.utilization_percent), "How full your classes were (last 30 days).");
        setText("[data-dashboard-status]", "Your trainer summary.");
    }

    function renderMember(data) {
        const m = data.membership;
        const bookings = Array.isArray(data.upcoming_bookings) ? data.upcoming_bookings : [];
        if (m) {
            const end = new Date(`${m.end_date}T00:00:00`);
            const days = Math.ceil((end - new Date(new Date().toDateString())) / 86400000);
            setCard(0, "My membership", m.plan_name || "Membership", `Status: ${m.status}`);
            setCard(1, "Days left", m.status === "active" ? Math.max(days, 0) : "—",
                `Ends ${end.toLocaleDateString(undefined, { dateStyle: "medium" })}`);
        } else {
            setCard(0, "My membership", "None", "Ask the front desk to start a membership.");
            setCard(1, "Days left", "—", "");
        }
        setCard(2, "Upcoming bookings", bookings.length, "Book classes on the Bookings page.");
        setCard(3, "Unread notifications", data.unread_notification_count ?? 0, "See them on the Notifications page.");
        setText("[data-dashboard-status]", "Your membership at a glance.");
    }


    async function loadDashboard() {
        // base.js checks the login (and redirects if needed) before this runs.
        if (!(await window.FitNexus.ready)) return;
        if (new URLSearchParams(window.location.search).get("welcome") === "1") {
            document.getElementById("welcomeGymId").textContent = window.FitNexus.auth.getTenantId() || "";
            document.getElementById("welcomeBox").hidden = false;
        }

        let role;

        try {
            role = await resolveRole();

            if (!role) {
                showError(
                    "Unable to determine your role for the current gym."
                );
                return;
            }

            const endpoint = endpointForRole(role);
            const response = await apiFetch(endpoint);

            if (response.status === 401) return; // base.js sends the user to the login page

            if (!response.ok) {
                const body = await response.text();
                console.error(
                    "Dashboard request failed:",
                    response.status,
                    body
                );

                showError(
                    `Dashboard API returned HTTP ${response.status}.`
                );
                return;
            }

            const data = await response.json();

            if (role === "trainer") {
                renderTrainer(data);
            } else if (role === "owner" || role === "manager") {
                renderBusiness(data);
            } else {
                renderMember(data);
            }
        } catch (error) {
            console.error("Dashboard connection error:", error);
            showError("Unable to connect to the FitNexus dashboard API.");
        }
    }

    window.FitNexus = window.FitNexus || {};
    window.FitNexusDashboard = {
        loadDashboard,
        apiFetch,
        resolveRole,
        currentRole
    };

    document.addEventListener("DOMContentLoaded", loadDashboard);
})();
