/*
 * FitNexus Step 2.3
 * Role-aware dashboard client.
 *
 * Authentication storage is shared with auth.js/base.js:
 *   fitnexus.access
 *   fitnexus.refresh
 *   fitnexus.email
 *   fitnexus.tenantId
 *
 * The backend API and JWT implementation are not changed here.
 */
(function () {
    "use strict";

    const STORAGE = {
        access: "fitnexus.access",
        refresh: "fitnexus.refresh",
        email: "fitnexus.email",
        tenantId: "fitnexus.tenantId",
        role: "fitnexus.gymRole"
    };

    function getAccessToken() {
        return sessionStorage.getItem(STORAGE.access);
    }

    function getRefreshToken() {
        return sessionStorage.getItem(STORAGE.refresh);
    }

    function getTenantId() {
        return sessionStorage.getItem(STORAGE.tenantId);
    }

    async function refreshAccess() {
    if (window.FitNexus?.auth?.refreshAccessToken) {
        return window.FitNexus.auth.refreshAccessToken();
    }

    return false;
}

    // async function refreshAccess() {
    //     const refresh = getRefreshToken();
    //     if (!refresh || !window.FitNexus?.api?.refreshUrl) return false;

    //     try {
    //         const response = await fetch(window.FitNexus.api.refreshUrl, {
    //             method: "POST",
    //             headers: {
    //                 "Content-Type": "application/json",
    //                 "Accept": "application/json"
    //             },
    //             body: JSON.stringify({ refresh })
    //         });

    //         if (!response.ok) return false;

    //         const data = await response.json();
    //         if (!data.access) return false;

    //         sessionStorage.setItem(STORAGE.access, data.access);
    //         return true;
    //     } catch (_) {
    //         return false;
    //     }
    // }

    async function apiFetch(url, options = {}, retry = true) {
        const headers = new Headers(options.headers || {});
        const access = getAccessToken();

        if (access) {
            headers.set("Authorization", `Bearer ${access}`);
        }

        const tenantId = getTenantId();
        if (tenantId) {
            headers.set("X-Tenant-ID", tenantId);
        }

        const response = await fetch(url, {
            ...options,
            headers
        });

        if (response.status === 401 && retry && await refreshAccess()) {
            return apiFetch(url, options, false);
        }

        return response;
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
        const access = getAccessToken();
        const refresh = getRefreshToken();

        if (!access || !refresh) {
            /*
             * base.js is responsible for authentication redirects.
             * Do not create a second redirect loop here.
             */
            return;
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

            if (response.status === 401) {
                if (window.FitNexus?.auth?.clearAuth) {
                    window.FitNexus.auth.clearAuth();
                }
                if (window.FitNexus?.api?.loginUrl) {
                    window.location.replace(window.FitNexus.api.loginUrl);
                }
                return;
            }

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
        refreshAccess,
        resolveRole,
        currentRole
    };

    document.addEventListener("DOMContentLoaded", loadDashboard);
})();
