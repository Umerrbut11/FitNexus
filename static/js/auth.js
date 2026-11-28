(function () {
    "use strict";

    const form = document.getElementById("loginForm");
    const emailInput = document.getElementById("email");
    const passwordInput = document.getElementById("password");
    const tenantInput = document.getElementById("tenantId");
    const errorBox = document.getElementById("loginError");
    const button = document.getElementById("loginButton");
    const buttonText = document.getElementById("loginButtonText");
    const spinner = document.getElementById("loginSpinner");

    const STORAGE = {
        access: "fitnexus.access",
        refresh: "fitnexus.refresh",
        email: "fitnexus.email",
        tenantId: "fitnexus.tenantId",
        role: "fitnexus.gymRole"
    };

    function showError(message) {
        if (!errorBox) return;
        errorBox.textContent = message;
        errorBox.classList.remove("d-none");
    }

    function setBusy(busy) {
        if (!button) return;
        button.disabled = busy;
        if (buttonText) buttonText.classList.toggle("d-none", busy);
        if (spinner) spinner.classList.toggle("d-none", !busy);
    }

    function clearTokens() {
        Object.values(STORAGE).forEach(function (key) {
            sessionStorage.removeItem(key);
        });
    }

    if (!form) return;

    /*
     * Do not redirect merely because storage contains tokens.
     * base.js owns authenticated-page checks and this avoids a
     * login/app redirect race.
     */
    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        errorBox.classList.add("d-none");
        form.classList.add("was-validated");

        if (!form.checkValidity()) return;

        setBusy(true);

        try {
            const response = await fetch(window.FitNexus.api.loginUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json"
                },
                body: JSON.stringify({
                    email: emailInput.value.trim(),
                    password: passwordInput.value
                })
            });

            let data = {};
            try {
                data = await response.json();
            } catch (_) {
                data = {};
            }

            if (!response.ok || !data.access || !data.refresh) {
                clearTokens();

                if (response.status === 401) {
                    showError("Invalid email or password.");
                } else {
                    showError(
                        data.detail ||
                        "Unable to sign in. Please try again."
                    );
                }
                return;
            }

            clearTokens();

            sessionStorage.setItem(STORAGE.access, data.access);
            sessionStorage.setItem(STORAGE.refresh, data.refresh);
            sessionStorage.setItem(
                STORAGE.email,
                emailInput.value.trim()
            );

            const tenantId = tenantInput.value.trim();
            if (tenantId) {
                sessionStorage.setItem(STORAGE.tenantId, tenantId);
            }

            /*
             * The current JWT uses SimpleJWT's default claims and does
             * not carry GymMembership.role. Do not invent a business
             * role here. dashboard.js uses member as the safe fallback
             * until a tenant role is explicitly supplied by the backend.
             */
            sessionStorage.removeItem(STORAGE.role);

            window.location.replace(window.FitNexus.api.appUrl);
        } catch (_) {
            clearTokens();
            showError(
                "Could not reach the FitNexus API. Make sure the Django server is running."
            );
        } finally {
            setBusy(false);
        }
    });
})();
