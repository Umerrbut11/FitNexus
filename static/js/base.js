/*
 * FitNexus web app: shared layout, login session and API client.
 *
 * Login tokens live in HttpOnly cookies set by /api/v1/accounts/web/... so no
 * script on the page can read them (security review 2026-11-28). This file:
 *   - FitNexus.api.fetch(url, options): calls the API with the cookies, the
 *     CSRF header on POST/PUT/PATCH/DELETE and the X-Tenant-ID header; on a
 *     401 it refreshes the login once and retries, else goes to the login page.
 *   - FitNexus.auth: session check, logout, current email / gym id / role.
 *   - FitNexus.util: small helpers shared by the page scripts.
 *
 * sessionStorage only keeps non-secret display values (email, gym id, role).
 */
(function () {
    "use strict";

    const urls = (window.FitNexus && window.FitNexus.urls) || {};
    const KEYS = { email: "fitnexus.email", tenantId: "fitnexus.tenantId", role: "fitnexus.gymRole", gymName: "fitnexus.gymName" };
    // Keys used by the old token-in-storage login: removed on sight.
    const LEGACY_KEYS = ["fitnexus.access", "fitnexus.refresh"];

    function store(key, value) {
        try {
            if (value === null || value === undefined || value === "") sessionStorage.removeItem(key);
            else sessionStorage.setItem(key, value);
        } catch (_) { /* storage blocked: the app still works, just shows less */ }
    }

    function read(key) {
        try { return sessionStorage.getItem(key); } catch (_) { return null; }
    }

    LEGACY_KEYS.forEach(function (key) { store(key, null); });

    // ---------- sidebar ----------
    const sidebar = document.getElementById("appSidebar");
    const toggle = document.getElementById("sidebarToggle");
    const backdrop = document.getElementById("sidebarBackdrop");

    function setSidebar(open) {
        if (!sidebar || !backdrop) return;
        sidebar.classList.toggle("is-open", open);
        backdrop.classList.toggle("is-visible", open);
        if (toggle) toggle.setAttribute("aria-expanded", String(open));
        document.body.classList.toggle("sidebar-open", open);
    }

    if (toggle) toggle.addEventListener("click", function () { setSidebar(!sidebar.classList.contains("is-open")); });
    if (backdrop) backdrop.addEventListener("click", function () { setSidebar(false); });
    document.querySelectorAll(".sidebar-link").forEach(function (link) {
        link.addEventListener("click", function () { if (window.innerWidth < 992) setSidebar(false); });
    });
    window.addEventListener("resize", function () { if (window.innerWidth >= 992) setSidebar(false); });

    const navPage = document.body.dataset.navPage;
    if (navPage) {
        const active = document.querySelector('.sidebar-link[data-nav-page="' + navPage + '"]');
        if (active) active.classList.add("active");
    }

    // ---------- API client ----------
    function csrfToken() {
        const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : "";
    }

    const UNSAFE = /^(POST|PUT|PATCH|DELETE)$/i;

    function buildInit(options) {
        options = options || {};
        const headers = new Headers(options.headers || {});
        const method = (options.method || "GET").toUpperCase();
        headers.set("Accept", "application/json");
        if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
            headers.set("Content-Type", "application/json");
        }
        if (UNSAFE.test(method)) headers.set("X-CSRFToken", csrfToken());
        const tenantId = read(KEYS.tenantId);
        if (tenantId && !headers.has("X-Tenant-ID")) headers.set("X-Tenant-ID", tenantId);
        return Object.assign({}, options, { method: method, headers: headers, credentials: "same-origin" });
    }

    function goToLogin() {
        if (urls.loginPage && window.location.pathname !== urls.loginPage) window.location.replace(urls.loginPage);
    }

    let refreshPromise = null;

    function refreshSession() {
        if (!refreshPromise) {
            refreshPromise = fetch(urls.webRefresh, buildInit({ method: "POST" }))
                .then(function (response) { return response.ok; })
                .catch(function () { return false; })
                .finally(function () { refreshPromise = null; });
        }
        return refreshPromise;
    }

    async function apiFetch(url, options) {
        let response = await fetch(url, buildInit(options));
        if (response.status === 401) {
            if (await refreshSession()) {
                response = await fetch(url, buildInit(options));
            }
            if (response.status === 401) goToLogin();
        }
        return response;
    }

    async function errorText(response, fallback) {
        try {
            const data = await response.json();
            if (data.detail) return String(data.detail);
            const first = Object.keys(data)[0];
            if (first) {
                const value = String(Array.isArray(data[first]) ? data[first][0] : data[first]);
                // Only name the field when the message itself doesn't say what is wrong.
                const generic = /^(This field|Ensure|Enter a valid|A valid|Invalid|"?[^ ]+"? is not a valid)/i.test(value);
                if (first === "non_field_errors" || first === "detail" || !generic) return value;
                const label = first.replace(/_id$/, "").replace(/_/g, " ");
                return label.charAt(0).toUpperCase() + label.slice(1) + ": " + value;
            }
        } catch (_) { /* not JSON */ }
        return fallback;
    }

    // Follows DRF pagination ("next") or accepts a plain list.
    async function loadAll(url, maxPages) {
        let next = url;
        const items = [];
        let pages = 0;
        while (next && pages < (maxPages || 20)) {
            const response = await apiFetch(next);
            if (!response.ok) throw new Error(await errorText(response, "Could not load data (" + response.status + ")."));
            const data = await response.json();
            if (Array.isArray(data)) return items.concat(data);
            items.push.apply(items, data.results || []);
            next = data.next;
            pages += 1;
        }
        return items;
    }

    // ---------- session ----------
    async function resolveRole() {
        const cached = String(read(KEYS.role) || "").toLowerCase();
        if (cached && read(KEYS.gymName)) return cached;
        const response = await apiFetch("/api/v1/tenants/me/");
        if (!response.ok) return "";
        const gym = await response.json();
        const role = String(gym.role || "").toLowerCase();
        store(KEYS.role, role);
        store(KEYS.gymName, gym.name);
        return role;
    }

    async function ensureAuthenticated() {
        if (!document.body.classList.contains("app-shell-body")) return true;
        try {
            const response = await apiFetch(urls.webSession);
            if (!response.ok) { goToLogin(); return false; }
            const data = await response.json();
            store(KEYS.email, data.email);
            window.FitNexus.me = data;
            return true;
        } catch (_) {
            goToLogin();
            return false;
        }
    }

    function clearLocal() {
        Object.values(KEYS).forEach(function (key) { store(key, null); });
    }

    async function logout() {
        try {
            await fetch(urls.webLogout, buildInit({ method: "POST" }));
        } catch (_) { /* local clean-up still happens */ }
        clearLocal();
        goToLogin();
    }

    const logoutButton = document.getElementById("logoutButton");
    if (logoutButton) {
        logoutButton.addEventListener("click", function (event) { event.preventDefault(); logout(); });
    }

    // ---------- helpers for page scripts ----------
    function escapeHtml(value) {
        return String(value ?? "").replace(/[&<>"']/g, function (c) {
            return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
        });
    }

    function money(value) {
        const n = Number(value);
        return Number.isFinite(n) ? "PKR " + n.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 }) : "—";
    }

    function dateTime(value) {
        if (!value) return "—";
        const d = new Date(value);
        return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    }

    function date(value) {
        if (!value) return "—";
        const d = new Date(value.length === 10 ? value + "T00:00:00" : value);
        return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleDateString(undefined, { dateStyle: "medium" });
    }

    function badge(text, tone) {
        return '<span class="badge text-bg-' + escapeHtml(tone || "secondary") + '">' + escapeHtml(text || "—") + "</span>";
    }

    function showMessage(element, message, isError) {
        if (!element) return;
        element.textContent = message || "";
        element.classList.toggle("d-none", !message);
        element.classList.toggle("alert-danger", !!isError);
        element.classList.toggle("alert-success", !isError);
    }

    // Fill a <tbody>: rows(tbody, items, item => "<tr>…</tr>", colspan, "Nothing yet.")
    function rows(tbody, items, render, colspan, emptyText) {
        if (!tbody) return;
        tbody.innerHTML = items.length
            ? items.map(render).join("")
            : '<tr><td colspan="' + colspan + '" class="text-center text-muted py-4">' + escapeHtml(emptyText || "Nothing to show yet.") + "</td></tr>";
    }

    // Fill a <select> with options; keeps a first placeholder option if given.
    function fillSelect(select, items, value, label, placeholder) {
        if (!select) return;
        const head = placeholder ? '<option value="">' + escapeHtml(placeholder) + "</option>" : "";
        select.innerHTML = head + items.map(function (item) {
            return '<option value="' + escapeHtml(value(item)) + '">' + escapeHtml(label(item)) + "</option>";
        }).join("");
    }

    // Read a form's named fields into an object. Checkboxes -> true/false;
    // empty optional fields are left out (so the server uses its default).
    function formValues(form) {
        const out = {};
        Array.from(form.elements).forEach(function (el) {
            if (!el.name || el.disabled) return;
            if (el.type === "checkbox") { out[el.name] = el.checked; return; }
            const v = el.value.trim();
            if (v !== "") out[el.name] = v;
        });
        return out;
    }

    // YYYY-MM-DD in the user's own time zone (toISOString() would use UTC,
    // which is "yesterday" in Pakistan between midnight and 5 am).
    function localDate(d) {
        d = d || new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    }

    function showIf(element, show) {
        if (element) element.hidden = !show;
    }

    function time(value) {
        return value ? String(value).slice(0, 5) : "—";
    }

    function roleIn(role, roles) {
        return roles.indexOf(role) !== -1;
    }

    // Open / close a Bootstrap modal. If Bootstrap's script failed to load
    // (CDN blocked or offline) the modal still works with this simple fallback
    // (found in user acceptance testing 2026-11-28: "Add member" did nothing).
    function showModal(el) {
        if (!el) return;
        if (window.bootstrap && window.bootstrap.Modal) { window.bootstrap.Modal.getOrCreateInstance(el).show(); return; }
        el.style.display = "block";
        el.classList.add("show");
        el.removeAttribute("aria-hidden");
        el.setAttribute("aria-modal", "true");
        document.body.classList.add("modal-open");
        el.querySelectorAll("[data-bs-dismiss='modal']").forEach(function (b) {
            if (!b.dataset.fallbackBound) { b.dataset.fallbackBound = "1"; b.addEventListener("click", function () { hideModal(el); }); }
        });
    }

    function hideModal(el) {
        if (!el) return;
        if (window.bootstrap && window.bootstrap.Modal) { window.bootstrap.Modal.getOrCreateInstance(el).hide(); return; }
        el.style.display = "none";
        el.classList.remove("show");
        el.setAttribute("aria-hidden", "true");
        el.removeAttribute("aria-modal");
        document.body.classList.remove("modal-open");
    }

    // Two-step button for actions that are hard to undo (no browser dialogs).
    function confirmClick(button, action) {
        if (button.dataset.confirming === "1") {
            button.dataset.confirming = "";
            return action();
        }
        const original = button.textContent;
        button.dataset.confirming = "1";
        button.textContent = "Click again to confirm";
        setTimeout(function () {
            if (button.dataset.confirming === "1") { button.dataset.confirming = ""; button.textContent = original; }
        }, 4000);
        return Promise.resolve();
    }

    window.FitNexus = window.FitNexus || {};
    window.FitNexus.api = { fetch: apiFetch, loadAll: loadAll, errorText: errorText, csrfToken: csrfToken };
    window.FitNexus.auth = {
        ensureAuthenticated: ensureAuthenticated,
        refreshSession: refreshSession,
        logout: logout,
        resolveRole: resolveRole,
        clearLocal: clearLocal,
        getTenantId: function () { return read(KEYS.tenantId); },
        getEmail: function () { return read(KEYS.email); },
        setTenantId: function (value) { store(KEYS.tenantId, value); },
        setEmail: function (value) { store(KEYS.email, value); }
    };
    // Checklist 2027-01-02: one random key per user action that moves money; the server does a
    // repeated POST with the same key only once (apps/core/idempotency.py).
    function newIdempotencyKey() {
        if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
        const bytes = new Uint8Array(16);
        window.crypto.getRandomValues(bytes);
        return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    }

    // Feature flags from the server (apps/core/features.py); the server enforces them too.
    const featureTag = document.getElementById("fn-features");
    window.FitNexus.features = featureTag ? JSON.parse(featureTag.textContent) : {};

    window.FitNexus.util = {
        newIdempotencyKey: newIdempotencyKey,
        escapeHtml: escapeHtml, money: money, dateTime: dateTime, date: date, badge: badge, showMessage: showMessage,
        rows: rows, fillSelect: fillSelect, formValues: formValues, toggle: showIf, localDate: localDate, time: time, roleIn: roleIn,
        confirmClick: confirmClick, showModal: showModal, hideModal: hideModal
    };

    // Sidebar shows only the pages a role can use (the server still checks
    // every request; this just avoids sending people to pages that say "not
    // available for your role").
    const NAV_BY_ROLE = {
        owner: null, // everything
        manager: null,
        front_desk: ["dashboard", "members", "classes", "bookings", "attendance", "memberships", "payments", "reports", "team", "workouts", "notifications"],
        trainer: ["dashboard", "trainers", "classes", "bookings", "workouts", "reports", "notifications"],
        member: ["dashboard", "bookings", "attendance", "memberships", "payments", "notifications"],
    };
    const NAV_LABEL_BY_ROLE = {
        member: { attendance: "My visits", memberships: "My membership", payments: "My payments" },
    };

    function applyRoleNav(role) {
        const allowed = NAV_BY_ROLE[role];
        const labels = NAV_LABEL_BY_ROLE[role] || {};
        document.querySelectorAll(".sidebar-link[data-nav-page]").forEach(function (link) {
            const page = link.dataset.navPage;
            if (allowed && allowed.indexOf(page) === -1) link.hidden = true;
            if (labels[page]) {
                const span = link.querySelector("span");
                if (span) span.textContent = labels[page];
            }
        });
        document.querySelectorAll(".sidebar-section-title").forEach(function (title) {
            let el = title.nextElementSibling;
            let visible = false;
            while (el && !el.classList.contains("sidebar-section-title")) {
                if (!el.hidden) visible = true;
                el = el.nextElementSibling;
            }
            title.hidden = !visible;
        });
    }

    // Use the role remembered from earlier pages right away (no flash of links
    // the role can't use); it is re-checked with the server below.
    if (read(KEYS.role) && document.querySelector(".app-sidebar")) applyRoleNav(read(KEYS.role));

    window.FitNexus.ready = ensureAuthenticated().then(function (authenticated) {
        if (!authenticated) return false;
        const email = read(KEYS.email);
        const emailTarget = document.getElementById("currentUserEmail");
        if (emailTarget && email) emailTarget.textContent = email;
        const avatarTarget = document.getElementById("currentUserAvatar");
        if (avatarTarget && email) avatarTarget.textContent = email.charAt(0).toUpperCase();
        const tenantTarget = document.getElementById("currentTenantId");
        const tenantId = read(KEYS.tenantId);
        if (tenantTarget && tenantId) tenantTarget.textContent = tenantId;
        if (document.querySelector(".app-sidebar")) {
            resolveRole().then(function (role) {
                applyRoleNav(role);
                const gymName = read(KEYS.gymName);
                if (tenantTarget && gymName) {
                    tenantTarget.textContent = gymName;
                    tenantTarget.title = "Gym ID: " + (read(KEYS.tenantId) || "");
                }
            }).catch(function () { /* keep full menu */ });
        }
        return true;
    });
})();
