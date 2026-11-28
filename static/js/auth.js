/*
 * Login page. Posts email + password to the cookie login endpoint; the server
 * answers with HttpOnly cookies (no token ever reaches this script).
 */
(function () {
    "use strict";

    const form = document.getElementById("loginForm");
    if (!form) return;

    const emailInput = document.getElementById("email");
    const passwordInput = document.getElementById("password");
    const tenantInput = document.getElementById("tenantId");
    const errorBox = document.getElementById("loginError");
    const button = document.getElementById("loginButton");
    const buttonText = document.getElementById("loginButtonText");
    const spinner = document.getElementById("loginSpinner");
    const urls = window.FitNexus.urls;
    const auth = window.FitNexus.auth;

    function showError(message) {
        errorBox.textContent = message;
        errorBox.classList.remove("d-none");
    }

    function setBusy(busy) {
        button.disabled = busy;
        buttonText.classList.toggle("d-none", busy);
        spinner.classList.toggle("d-none", !busy);
    }

    form.addEventListener("submit", async function (event) {
        event.preventDefault();
        errorBox.classList.add("d-none");
        form.classList.add("was-validated");
        if (!form.checkValidity()) return;

        setBusy(true);
        auth.clearLocal();
        try {
            const response = await fetch(urls.webLogin, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "X-CSRFToken": window.FitNexus.api.csrfToken()
                },
                body: JSON.stringify({ email: emailInput.value.trim(), password: passwordInput.value })
            });

            if (!response.ok) {
                if (response.status === 401 || response.status === 400) showError("Invalid email or password.");
                else if (response.status === 429) showError("Too many attempts. Please wait a minute and try again.");
                else if (response.status === 403) showError("Your session form expired. Reload the page and try again.");
                else showError("Unable to sign in. Please try again.");
                return;
            }

            const data = await response.json();
            auth.setEmail(data.email || emailInput.value.trim());
            auth.setTenantId(tenantInput.value.trim());
            window.location.replace(urls.appPage);
        } catch (_) {
            showError("Could not reach the FitNexus server. Make sure it is running.");
        } finally {
            setBusy(false);
        }
    });
})();
