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

    function renderBusiness(data) {
        const revenue = data.revenue || {};
        const membership = data.membership || {};
        const attendance = data.attendance || {};
        const bookings = data.bookings || {};

        setText(
            "[data-kpi='revenue']",
            money(revenue.total_revenue ?? revenue.revenue, revenue.currency)
        );
        setText(
            "[data-kpi='memberships']",
            membership.active_memberships ?? membership.active ?? 0
        );
        setText(
            "[data-kpi='attendance']",
            attendance.attendance_rate != null
                ? `${attendance.attendance_rate}%`
                : attendance.rate != null
                    ? `${attendance.rate}%`
                    : "0%"
        );
        setText(
            "[data-kpi='bookings']",
            bookings.total_bookings ?? bookings.total ?? 0
        );

        setText(
            "[data-dashboard-status]",
            "Live Owner/Manager dashboard data loaded."
        );
    }

    function renderTrainer(data) {
        const trainer = data.trainer || {};
        const workouts = data.workouts || {};

        setText("[data-kpi='revenue']", "—");
        setText(
            "[data-kpi='memberships']",
            trainer.total_clients ?? trainer.clients ?? "—"
        );
        setText(
            "[data-kpi='attendance']",
            trainer.attendance_rate != null
                ? `${trainer.attendance_rate}%`
                : "—"
        );
        setText(
            "[data-kpi='bookings']",
            workouts.total_workouts ?? workouts.total ?? 0
        );

        setText(
            "[data-dashboard-status]",
            "Live Trainer dashboard data loaded."
        );
    }
    function renderMember(data) {
    const membership = data.membership || null;

    if (membership) {
        const planName =
            membership.plan_name ||
            membership.plan?.name ||
            "Active Membership";

        setText("[data-kpi='memberships']", planName);
    } else {
        setText("[data-kpi='memberships']", "No Membership");
    }

    setText("[data-kpi='revenue']", "—");

    setText(
        "[data-kpi='attendance']",
        data.attendance_rate != null
            ? `${data.attendance_rate}%`
            : "—"
    );

    setText(
        "[data-kpi='bookings']",
        Array.isArray(data.upcoming_bookings)
            ? data.upcoming_bookings.length
            : 0
    );

    setText(
        "[data-dashboard-status]",
        "Live Member dashboard data loaded."
    );
}

    // function renderMember(data) {
    //     setText("[data-kpi='revenue']", "—");
    //     setText(
    //         "[data-kpi='memberships']",
    //         data.membership ? "Active" : "None"
    //     );
    //     setText("[data-kpi='attendance']", "—");
    //     setText(
    //         "[data-kpi='bookings']",
    //         Array.isArray(data.upcoming_bookings)
    //             ? data.upcoming_bookings.length
    //             : 0
    //     );

    //     setText(
    //         "[data-dashboard-status]",
    //         "Live Member dashboard data loaded."
    //     );
    // }

    async function loadDashboard() {
        // base.js checks the login (and redirects if needed) before this runs.
        if (!(await window.FitNexus.ready)) return;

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
