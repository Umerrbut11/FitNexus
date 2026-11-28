(function () {
    "use strict";

    /*
     * FitNexus tenant-aware API fetch patch.
     *
     * Purpose:
     *   The Django tenant middleware resolves localhost API requests from
     *   the X-Tenant-ID header. This wrapper adds that header automatically
     *   to authenticated /api/v1/ requests using the gym UUID saved by auth.js.
     *
     * Safe behavior:
     *   - Does not change request bodies, URLs, methods, or response handling.
     *   - Does not touch authentication/permissions on the server.
     *   - Does not add the header when no tenant ID is available.
     */

    if (window.FitNexus && window.FitNexus.tenantFetchInstalled) {
        return;
    }

    var originalFetch = window.fetch.bind(window);
    var ACCESS_KEY = "fitnexus.access";
    var TENANT_KEY = "fitnexus.tenantId";

    function isApiRequest(input) {
        var url = "";
        if (typeof input === "string") {
            url = input;
        } else if (input && input.url) {
            url = input.url;
        }
        return url.indexOf("/api/v1/") !== -1;
    }

    window.fetch = function (input, init) {
        init = init || {};

        if (!isApiRequest(input)) {
            return originalFetch(input, init);
        }

        var headers = new Headers(init.headers || (input && input.headers) || {});
        var access = sessionStorage.getItem(ACCESS_KEY);
        var tenantId = sessionStorage.getItem(TENANT_KEY);

        if (access && !headers.has("Authorization")) {
            headers.set("Authorization", "Bearer " + access);
        }

        if (tenantId && !headers.has("X-Tenant-ID")) {
            headers.set("X-Tenant-ID", tenantId);
        }

        init.headers = headers;
        return originalFetch(input, init);
    };

    window.FitNexus = window.FitNexus || {};
    window.FitNexus.tenantFetchInstalled = true;
    window.FitNexus.tenantFetch = window.fetch;
})();
