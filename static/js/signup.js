/* Gym sign-up: one request creates the owner account + gym, then logs in (HttpOnly cookies). */
(function () {
    "use strict";

    const form = document.getElementById("signupForm");
    const errorBox = document.getElementById("signupError");
    const button = document.getElementById("signupButton");
    const slug = document.getElementById("gym_slug");
    let slugTouched = false;

    function toSlug(text) {
        return text.toLowerCase().normalize("NFKD").replace(/[^\w\s-]/g, "").replace(/[\s_]+/g, "-")
            .replace(/-+/g, "-").replace(/^-|-$/g, "").slice(0, 50);
    }

    document.getElementById("gym_name").addEventListener("input", (e) => { if (!slugTouched) slug.value = toSlug(e.target.value); });
    slug.addEventListener("input", () => { slugTouched = true; });

    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        errorBox.classList.add("d-none");
        form.classList.add("was-validated");
        if (!form.checkValidity()) return;
        button.disabled = true;
        try {
            const body = window.FitNexus.util.formValues(form);
            const response = await fetch(window.FitNexus.urls.webSignup, {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRFToken": window.FitNexus.api.csrfToken() },
                body: JSON.stringify(body),
            });
            if (!response.ok) {
                errorBox.textContent = response.status === 429
                    ? "Too many attempts. Please wait a minute and try again."
                    : await window.FitNexus.api.errorText(response, "Could not create the gym.");
                errorBox.classList.remove("d-none");
                return;
            }
            const data = await response.json();
            window.FitNexus.auth.clearLocal();
            window.FitNexus.auth.setEmail(data.email);
            window.FitNexus.auth.setTenantId(data.gym_id);
            window.location.replace(window.FitNexus.urls.appPage + "?welcome=1");
        } catch (_) {
            errorBox.textContent = "Could not reach the FitNexus server.";
            errorBox.classList.remove("d-none");
        } finally {
            button.disabled = false;
        }
    });
})();
