/*
 * Unit tests for the shared browser helpers in static/js/base.js
 * (FitNexus.util / FitNexus.api), run in a real Chromium page.
 *
 *   FITNEXUS_URL=http://127.0.0.1:8000 node tests/js/base_util.test.js
 *
 * Needs a running dev server (it only opens the public login page).
 */
const { chromium } = require("playwright");
const BASE = process.env.FITNEXUS_URL || "http://127.0.0.1:8000";

(async () => {
    const browser = await chromium.launch();
    const page = await browser.newPage();
    await page.route(/cdn\.jsdelivr\.net/, (r) => r.abort());
    await page.goto(BASE + "/login/");
    const results = await page.evaluate(async () => {
        const u = window.FitNexus.util;
        const out = [];
        const t = (name, ok, got) => out.push({ name, ok: !!ok, got: String(got) });

        t("escapeHtml escapes < > & quotes", u.escapeHtml(`<img src=x onerror="a('b')">&`) === "&lt;img src=x onerror=&quot;a(&#39;b&#39;)&quot;&gt;&amp;", u.escapeHtml(`<img src=x onerror="a('b')">&`));
        t("escapeHtml handles null/undefined/numbers", u.escapeHtml(null) === "" && u.escapeHtml(undefined) === "" && u.escapeHtml(5) === "5", "");
        t("money formats PKR", u.money("5000") === "PKR 5,000" && u.money("13500.50").startsWith("PKR 13,500.5"), u.money("5000"));
        t("money handles bad input", u.money("abc") === "—", u.money("abc"));
        t("time cuts seconds", u.time("07:00:00") === "07:00" && u.time("") === "—", u.time("07:00:00"));
        t("date handles empty", u.date("") === "—", u.date(""));
        t("localDate is local YYYY-MM-DD", u.localDate(new Date(2026, 0, 5, 23, 30)) === "2026-01-05", u.localDate(new Date(2026, 0, 5, 23, 30)));
        t("roleIn", u.roleIn("owner", ["owner", "manager"]) && !u.roleIn("member", ["owner"]), "");
        t("badge escapes text", u.badge("<b>x</b>", "success").includes("&lt;b&gt;"), u.badge("<b>x</b>"));

        const form = document.createElement("form");
        form.innerHTML = '<input name="a" value=" hi "><input name="empty" value=""><input type="checkbox" name="c" checked>' +
            '<input name="off" value="x" disabled><select name="s"><option value="v" selected>V</option></select>';
        const v = u.formValues(form);
        t("formValues trims, skips empty and disabled, reads checkbox", v.a === "hi" && !("empty" in v) && v.c === true && !("off" in v) && v.s === "v", JSON.stringify(v));

        const tbody = document.createElement("tbody");
        u.rows(tbody, [], () => "", 3, "<i>none</i>");
        t("rows empty message is escaped", tbody.innerHTML.includes("&lt;i&gt;none&lt;/i&gt;") && tbody.querySelector("td").colSpan === 3, tbody.innerHTML);

        const sel = document.createElement("select");
        u.fillSelect(sel, [{ id: 1, n: "<A>" }], (x) => x.id, (x) => x.n, "Pick");
        t("fillSelect escapes labels and adds placeholder", sel.options.length === 2 && sel.options[1].textContent === "<A>" && sel.innerHTML.includes("&lt;A&gt;"), sel.innerHTML);

        const err = async (body) => window.FitNexus.api.errorText(new Response(JSON.stringify(body)), "fallback");
        t("errorText: detail", (await err({ detail: "Nope." })) === "Nope.", await err({ detail: "Nope." }));
        t("errorText: specific message has no field prefix", (await err({ email: ["This e-mail already has an account."] })) === "This e-mail already has an account.", await err({ email: ["This e-mail already has an account."] }));
        t("errorText: generic message names the field", (await err({ gym_name: ["This field is required."] })) === "Gym name: This field is required.", await err({ gym_name: ["This field is required."] }));
        t("errorText: non-JSON falls back", (await window.FitNexus.api.errorText(new Response("<html>"), "fallback")) === "fallback", "");

        document.cookie = "csrftoken=abc123; path=/";
        t("csrfToken reads cookie", window.FitNexus.api.csrfToken() === "abc123", window.FitNexus.api.csrfToken());

        const btn = document.createElement("button");
        btn.textContent = "Remove";
        let ran = 0;
        await u.confirmClick(btn, () => { ran++; });
        const first = ran === 0 && btn.textContent.includes("confirm");
        await u.confirmClick(btn, () => { ran++; });
        t("confirmClick needs two clicks", first && ran === 1, `${first} ${ran}`);
        return out;
    });
    let failed = 0;
    for (const r of results) {
        console.log(`${r.ok ? "PASS" : "FAIL"}  ${r.name}${r.ok ? "" : "   got: " + r.got}`);
        if (!r.ok) failed++;
    }
    console.log(`\n${results.length - failed}/${results.length} JavaScript unit tests passed`);
    await browser.close();
    process.exit(failed ? 1 : 0);
})();
