(function () {
    "use strict";

    const sidebar = document.getElementById("appSidebar");
    const toggle = document.getElementById("sidebarToggle");
    const backdrop = document.getElementById("sidebarBackdrop");

    function setSidebar(open) {
        if (!sidebar || !backdrop) return;
        sidebar.classList.toggle("is-open", open);
        backdrop.classList.toggle("is-visible", open);
        if (toggle) {
            toggle.setAttribute("aria-expanded", String(open));
        }
        document.body.classList.toggle("sidebar-open", open);
    }

    if (toggle) {
        toggle.addEventListener("click", function () {
            setSidebar(!sidebar.classList.contains("is-open"));
        });
    }

    if (backdrop) {
        backdrop.addEventListener("click", function () {
            setSidebar(false);
        });
    }

    document.querySelectorAll(".sidebar-link").forEach(function (link) {
        link.addEventListener("click", function () {
            if (window.innerWidth < 992) {
                setSidebar(false);
            }
        });
    });

    window.addEventListener("resize", function () {
        if (window.innerWidth >= 992) {
            setSidebar(false);
        }
    });

    const accessKey = "fitnexus.access";
    const refreshKey = "fitnexus.refresh";
    const emailKey = "fitnexus.email";
    const tenantKey = "fitnexus.tenantId";

    function clearAuth() {
        sessionStorage.removeItem(accessKey);
        sessionStorage.removeItem(refreshKey);
        sessionStorage.removeItem(emailKey);
        sessionStorage.removeItem(tenantKey);
    }

    function decodeJwtPayload(token) {
        try {
            const payload = token.split(".")[1];
            const normalized = payload.replace(/-/g, "+").replace(/_/g, "/");
            const decoded = atob(normalized);
            return JSON.parse(decodeURIComponent(Array.from(decoded).map(function (char) {
                return "%" + ("00" + char.charCodeAt(0).toString(16)).slice(-2);
            }).join("")));
        } catch (_) {
            return null;
        }
    }
    let refreshPromise = null;

async function refreshAccessToken() {
    if (refreshPromise) {
        return refreshPromise;
    }

    const refresh = sessionStorage.getItem(refreshKey);

    if (!refresh || !window.FitNexus || !window.FitNexus.api) {
        return false;
    }

    refreshPromise = (async function () {
        try {
            const response = await fetch(window.FitNexus.api.refreshUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json"
                },
                body: JSON.stringify({ refresh: refresh })
            });

            if (!response.ok) {
                clearAuth();
                return false;
            }

            const data = await response.json();

            if (!data.access) {
                clearAuth();
                return false;
            }

            sessionStorage.setItem(accessKey, data.access);
            return true;
        } catch (_) {
            clearAuth();
            return false;
        } finally {
            refreshPromise = null;
        }
    })();

    return refreshPromise;
}

    // async function refreshAccessToken() {
    //     const refresh = sessionStorage.getItem(refreshKey);
    //     if (!refresh || !window.FitNexus || !window.FitNexus.api) return false;

    //     try {
    //         const response = await fetch(window.FitNexus.api.refreshUrl, {
    //             method: "POST",
    //             headers: {
    //                 "Content-Type": "application/json",
    //                 "Accept": "application/json"
    //             },
    //             body: JSON.stringify({ refresh: refresh })
    //         });

    //         if (!response.ok) {
    //             clearAuth();
    //             return false;
    //         }

    //         const data = await response.json();
    //         if (!data.access) {
    //             clearAuth();
    //             return false;
    //         }

    //         sessionStorage.setItem(accessKey, data.access);
    //         return true;
    //     } catch (_) {
    //         clearAuth();
    //         return false;
    //     }
    // }

    async function ensureAuthenticated() {
        if (!document.body.classList.contains("app-shell-body")) return true;

        const access = sessionStorage.getItem(accessKey);
        const refresh = sessionStorage.getItem(refreshKey);

        if (!access || !refresh) {
            window.location.replace(window.FitNexus.api.loginUrl);
            return false;
        }

        const payload = decodeJwtPayload(access);
        const now = Math.floor(Date.now() / 1000);
        if (!payload || !payload.exp || payload.exp <= now + 30) {
            if (!(await refreshAccessToken())) {
                window.location.replace(window.FitNexus.api.loginUrl);
                return false;
            }
        }

        return true;
    }

    async function logout() {
        const refresh = sessionStorage.getItem(refreshKey);
        const logoutUrl = window.FitNexus && window.FitNexus.api
            ? window.FitNexus.api.logoutUrl
            : null;

        if (refresh && logoutUrl) {
            try {
                await fetch(logoutUrl, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "Accept": "application/json"
                    },
                    body: JSON.stringify({ refresh: refresh })
                });
            } catch (_) {
                // Local cleanup still happens if the API is unavailable.
            }
        }

        clearAuth();
        window.location.replace(window.FitNexus.api.loginUrl);
    }

    const logoutButton = document.getElementById("logoutButton");
    if (logoutButton) {
        logoutButton.addEventListener("click", function (event) {
            event.preventDefault();
            logout();
        });
    }

    window.FitNexus = window.FitNexus || {};
    window.FitNexus.auth = {
        refreshAccessToken: refreshAccessToken,
        clearAuth: clearAuth,
        ensureAuthenticated: ensureAuthenticated,
        getAccessToken: function () {
            return sessionStorage.getItem(accessKey);
        },
        getTenantId: function () {
            return sessionStorage.getItem(tenantKey);
        },
        getEmail: function () {
            return sessionStorage.getItem(emailKey);
        }
    };

    ensureAuthenticated().then(function (authenticated) {
        if (!authenticated) return;

        const userEmail = sessionStorage.getItem(emailKey);
        const emailTarget = document.getElementById("currentUserEmail");
        if (emailTarget && userEmail) {
            emailTarget.textContent = userEmail;
        }

        const avatarTarget = document.getElementById("currentUserAvatar");
        if (avatarTarget && userEmail) {
            avatarTarget.textContent = userEmail.charAt(0).toUpperCase();
        }

        const tenantTarget = document.getElementById("currentTenantId");
        const tenantId = sessionStorage.getItem(tenantKey);
        if (tenantTarget && tenantId) {
            tenantTarget.textContent = tenantId;
        }
    });
})();
