/*
 * Runs in <head> before the page is drawn, so the saved light/dark theme is
 * applied straight away (no white flash). Bootstrap 5.3 reads data-bs-theme.
 */
(function () {
    var theme = null;
    try { theme = localStorage.getItem("fitnexus.theme"); } catch (e) { /* storage blocked: follow the system */ }
    if (theme !== "dark" && theme !== "light") {
        theme = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    document.documentElement.setAttribute("data-bs-theme", theme);
})();
