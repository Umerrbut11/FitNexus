/*
 * FitNexus user acceptance tests: real-world stories acted out in a browser,
 * starting from an EMPTY database (a brand-new gym).
 *
 *   FITNEXUS_URL=http://127.0.0.1:8000 node tests/uat/uat.js
 *
 * Each story has an acceptance condition; the run prints PASS/FAIL per story and
 * writes tests/uat/uat_results.json. Run it against a fresh local database.
 */
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const BASE = process.env.FITNEXUS_URL || "http://127.0.0.1:8000";
const LOG = process.env.FITNEXUS_SERVER_LOG || "";
const SHOTS = process.env.UAT_SHOTS || "";
const results = [];
const today = new Date();
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const plusDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d; };

async function story(id, role, title, criteria, fn) {
    try {
        const detail = await fn();
        results.push({ id, role, title, criteria, result: "PASS", detail: String(detail || "") });
    } catch (e) {
        results.push({ id, role, title, criteria, result: "FAIL", detail: String(e.message || e).slice(0, 200) });
    }
}
function expect(ok, msg) { if (!ok) throw new Error(msg); }

async function open(browser, opts = {}) {
    const ctx = await browser.newContext({ viewport: { width: 1366, height: 900 }, ...opts });
    const page = await ctx.newPage();
    page.on("dialog", (d) => d.dismiss());
    page.errors = [];
    page.on("pageerror", (e) => page.errors.push(e.message));
    await page.route(/cdn\.jsdelivr\.net/, (r) => r.abort());
    return page;
}
async function login(browser, email, password, gym, opts) {
    const p = await open(browser, opts);
    await p.goto(BASE + "/login/");
    await p.fill("#email", email);
    await p.fill("#password", password);
    await p.fill("#tenantId", gym);
    await p.click("#loginButton");
    await p.waitForURL("**/app/", { timeout: 10000 });
    await p.waitForTimeout(800);
    return p;
}
async function go(p, pg) { await p.goto(`${BASE}/app/${pg ? pg + "/" : ""}`); await p.waitForLoadState("networkidle"); await p.waitForTimeout(400); }
async function notice(p) { await p.waitForTimeout(900); return p.$eval("#pageNotice", (e) => e.classList.contains("d-none") ? "" : e.textContent).catch(() => ""); }
async function errorMsg(p) { return p.$eval("#pageError", (e) => e.classList.contains("d-none") ? "" : e.textContent).catch(() => ""); }

(async () => {
    const browser = await chromium.launch();
    const PW = { owner: "Owner-Uat-2026!", desk: "Desk-Uat-2026!", coach: "Coach-Uat-2026!", member: "Member-Uat-2026!", lapsed: "Lapsed-Uat-2026!" };
    let gym = "", owner, desk, coach, member;

    await story("UAT-01", "New owner", "Sign up a new gym from the login page",
        "Account + gym created, owner lands on the dashboard and sees the Gym ID and next steps", async () => {
            const p = await open(browser);
            await p.goto(BASE + "/login/");
            await p.click("text=Create your gym's account");
            await p.fill("#first_name", "Umer"); await p.fill("#last_name", "Butt");
            await p.fill("#email", "owner@uat-gym.pk"); await p.fill("#password", PW.owner);
            await p.fill("#gym_name", "UAT Fitness Multan"); await p.fill("#gym_phone", "0300 0000000"); await p.fill("#gym_city", "Multan");
            await p.click("#signupButton");
            await p.waitForURL("**/app/?welcome=1", { timeout: 10000 });
            await p.waitForTimeout(1000);
            gym = (await p.textContent("#welcomeGymId")).trim();
            expect(gym.length === 36 && await p.isVisible("#welcomeBox"), "welcome box / gym id missing");
            owner = p;
            return `Gym ID ${gym}`;
        });

    await story("UAT-02", "Owner", "Add membership plans", "Plans appear as 'On sale' with the right price", async () => {
        await go(owner, "memberships");
        for (const [name, price, interval] of [["Monthly", "5000", "monthly"], ["Quarterly", "13500", "quarterly"]]) {
            await owner.click("#addPlanButton");
            await owner.fill("#planName", name); await owner.fill("#planPrice", price); await owner.selectOption("#planInterval", interval);
            await owner.click("#planForm button[type=submit]");
            await notice(owner);
        }
        const rows = await owner.$$eval("#plansBody tr", (r) => r.map((x) => x.innerText.replace(/\s+/g, " ")));
        expect(rows.length === 2 && rows.every((r) => r.includes("On sale")) && rows.some((r) => r.includes("PKR 13,500")), rows.join(" | "));
        return rows.join(" | ");
    });

    await story("UAT-03", "Owner", "Set gym details and a JazzCash account", "Top bar shows the new name; the account is listed", async () => {
        await go(owner, "settings");
        await owner.fill("#gName", "UAT Fitness"); await owner.fill("#gAddr1", "Bosan Road");
        await owner.click("#saveGym"); await notice(owner);
        await owner.click("#addMethodButton"); await owner.selectOption("#mType", "cash"); await owner.fill("#mName", "Cash at desk");
        await owner.click("#methodForm button[type=submit]"); await notice(owner);
        await owner.click("#addMethodButton"); await owner.selectOption("#mType", "jazzcash"); await owner.fill("#mName", "JazzCash");
        await owner.fill("#mAccount", "0300-0000000 (UAT Fitness)"); await owner.click("#methodForm button[type=submit]"); await notice(owner);
        const top = await owner.textContent("#currentTenantId");
        const methods = await owner.$$eval("#methodsBody tr", (r) => r.length);
        expect(top.includes("UAT Fitness") && methods === 2, `${top} / ${methods}`);
        return `top bar: ${top}, ${methods} ways to pay`;
    });

    await story("UAT-04", "Owner", "Add a front-desk staff member and a trainer", "Both listed on Team; both can log in with the right menu", async () => {
        await go(owner, "team");
        await owner.click("#addStaffButton");
        await owner.fill("#staffFirst", "Ali"); await owner.fill("#staffLast", "Raza"); await owner.fill("#staffEmail", "desk@uat-gym.pk");
        await owner.fill("#staffPassword", PW.desk); await owner.selectOption("#staffRole", "front_desk");
        await owner.click("#staffForm button[type=submit]"); await notice(owner);
        await go(owner, "trainers");
        await owner.click("#addTrainerButton");
        await owner.fill("#trainerFirst", "Hamza"); await owner.fill("#trainerLast", "Khan"); await owner.fill("#trainerEmail", "coach@uat-gym.pk");
        await owner.fill("#trainerPassword", PW.coach); await owner.fill("#trainerSpecialties", "HIIT, Strength");
        await owner.click("#trainerForm button[type=submit]"); await notice(owner);
        desk = await login(browser, "desk@uat-gym.pk", PW.desk, gym);
        coach = await login(browser, "coach@uat-gym.pk", PW.coach, gym);
        const deskNav = await desk.$$eval(".sidebar-link", (l) => l.filter((x) => x.offsetParent).map((x) => x.textContent.trim()));
        const coachNav = await coach.$$eval(".sidebar-link", (l) => l.filter((x) => x.offsetParent).map((x) => x.textContent.trim()));
        expect(deskNav.includes("Members") && !deskNav.includes("Settings") && coachNav.includes("Workouts") && !coachNav.includes("Payments"),
            `${deskNav} / ${coachNav}`);
        return `front desk menu: ${deskNav.length} links, trainer menu: ${coachNav.length} links`;
    });

    await story("UAT-05", "Front desk", "Register two members (one whose membership has lapsed)", "Both appear in the member list", async () => {
        await go(desk, "members");
        for (const [first, email, pw, start] of [["Ayesha", "ayesha@uat-gym.pk", PW.member, iso(today)], ["Zara", "zara@uat-gym.pk", PW.lapsed, iso(plusDays(-40))]]) {
            await desk.click("#addMemberButton");
            await desk.waitForSelector("#memberModal.show", { timeout: 3000 });
            await desk.fill("#memberFirstName", first); await desk.fill("#memberLastName", "Test"); await desk.fill("#memberEmail", email);
            await desk.fill("#memberPassword", pw); await desk.selectOption("#memberPlan", { label: "Monthly — PKR 5000.00" });
            await desk.fill("#memberStartDate", start); await desk.fill("#memberEndDate", "");
            await desk.dispatchEvent("#memberStartDate", "change");
            if (first === "Zara") await desk.selectOption("#memberStatus", "expired");
            await desk.click("#saveMemberButton");
            await desk.waitForSelector("#memberModal.show", { state: "hidden", timeout: 5000 });
        }
        await desk.selectOption("#memberActiveFilter", ""); await desk.waitForTimeout(700);
        const rows = await desk.$$eval("#membersTableBody tr", (r) => r.map((x) => x.innerText.replace(/\s+/g, " ")));
        expect(rows.length === 2, rows.join(" | "));
        return rows.join(" | ");
    });

    await story("UAT-06", "Trainer", "Schedule a weekly HIIT class (new class type)", "Weekly class listed as Running and its sessions in the timetable", async () => {
        await go(coach, "classes");
        await coach.click("#addSessionButton"); await coach.waitForTimeout(400);
        await coach.selectOption("#sessionType", "__new__");
        await coach.fill("#typeName", "HIIT Blast"); await coach.fill("#typeDuration", "45"); await coach.fill("#typeCapacity", "10");
        await coach.click("#typeForm button[type=submit]"); await coach.waitForTimeout(1000);
        await coach.selectOption("#sessionInstructor", { index: 1 });
        await coach.fill("#sessionDate", iso(plusDays(1))); await coach.fill("#sessionStart", "18:00"); await coach.dispatchEvent("#sessionStart", "change");
        await coach.fill("#sessionLocation", "Main floor"); await coach.check("#sessionRepeat");
        await coach.click("#sessionForm button[type=submit]");
        const msg = await notice(coach);
        const weekly = await coach.$$eval("#schedulesBody tr", (r) => r.map((x) => x.innerText.replace(/\s+/g, " ")));
        expect(msg.includes("Weekly class added") && weekly.some((w) => w.includes("Running")), msg + " | " + weekly);
        return msg;
    });

    await story("UAT-07", "Trainer", "Write a workout plan with exercises", "Plan shows its exercises", async () => {
        await go(coach, "workouts");
        await coach.click("#addExerciseButton"); await coach.fill("#exName", "Burpee"); await coach.selectOption("#exGroup", "full_body");
        await coach.click("#exerciseForm button[type=submit]"); await notice(coach);
        await coach.click("#addPlanButton"); await coach.fill("#planName", "Fat burn 4 weeks"); await coach.selectOption("#planLevel", "intermediate");
        await coach.click("#planForm button[type=submit]"); await notice(coach);
        const f = coach.locator("[data-add-entry]").first();
        await f.locator("select[name=exercise]").selectOption({ label: "Burpee" }); await f.locator("input[name=reps]").fill("15");
        await f.locator("button").click(); await notice(coach);
        const rows = await coach.$$eval("#plansList tbody tr", (r) => r.map((x) => x.innerText.replace(/\s+/g, " ")));
        expect(rows.length === 1 && rows[0].includes("Burpee"), rows.join(" | "));
        return rows[0];
    });

    await story("UAT-08", "Member", "Log in and book tomorrow's class", "Shows 'Booked', appears in My bookings and on the dashboard", async () => {
        member = await login(browser, "ayesha@uat-gym.pk", PW.member, gym);
        await go(member, "bookings");
        await member.locator("[data-book]").first().click();
        const msg = await notice(member);
        const first = await member.$eval("#upcomingBody tr td:last-child", (e) => e.innerText);
        await go(member, "");
        await member.waitForTimeout(800);
        const upcoming = await member.textContent("[data-kpi='bookings']");
        expect(msg.includes("booked in") && first.includes("Booked") && upcoming === "1", `${msg} / ${first} / ${upcoming}`);
        return `${msg} Dashboard upcoming bookings: ${upcoming}`;
    });

    await story("UAT-09", "Trainer", "See who is coming to my class", "Member's name listed under 'Bookings for my classes'", async () => {
        await go(coach, "bookings");
        const title = await coach.textContent("#bookingsListTitle");
        const rows = await coach.$$eval("#bookingsBody tr", (r) => r.map((x) => x.innerText.replace(/\s+/g, " ")));
        expect(title.includes("my classes") && rows.some((r) => r.includes("Ayesha")), rows.join(" | "));
        return rows[0];
    });

    await story("UAT-10", "Front desk", "Check the member in and take her fee in cash", "Check-in counted; bill paid", async () => {
        await go(desk, "attendance");
        const before = Number(await desk.textContent("#kpiToday"));
        await desk.selectOption("#checkInMember", { index: 1 }); await desk.click("#checkInForm button[type=submit]");
        const msg = await notice(desk);
        const after = Number(await desk.textContent("#kpiToday"));
        await go(desk, "payments");
        await desk.click("#recordPaymentButton"); await desk.waitForTimeout(600);
        await desk.selectOption("#recordMembership", { label: (await desk.$$eval("#recordMembership option", (o) => o.map((x) => x.textContent))).find((t) => t.includes("Ayesha")) });
        await desk.dispatchEvent("#recordMembership", "change");
        const amount = await desk.inputValue("#recordAmount");
        await desk.fill("#recordReference", "R-0001"); await desk.click("#recordPaymentForm button[type=submit]");
        await desk.waitForTimeout(1000);
        const paid = await desk.textContent("#paymentsNotice");
        expect(after === before + 1 && amount === "5000.00" && paid.includes("now paid"), `${before}->${after}, ${amount}, ${paid}`);
        return `${msg} ${paid}`;
    });

    await story("UAT-11", "Owner", "Check today's numbers", "Dashboard shows 1 active member, PKR 5,000 revenue, 100% attendance", async () => {
        await go(owner, "");
        await owner.waitForTimeout(1000);
        const cards = await owner.$$eval(".module-card", (c) => c.map((x) => x.innerText.replace(/\s*\n\s*/g, " ")));
        expect(cards[0].includes("1") && cards[1].includes("5,000") && cards[3].includes("100%"), cards.join(" | "));
        return cards.slice(0, 4).join(" | ");
    });

    await story("UAT-12", "Owner", "Move tomorrow's class to another room and time", "Member sees the new time when booking", async () => {
        await go(owner, "classes");
        await owner.locator("[data-edit-session]").first().click(); await owner.waitForTimeout(300);
        await owner.fill("#editStart", "19:00"); await owner.fill("#editEnd", "19:45"); await owner.fill("#editLocation", "Studio B");
        await owner.click("#editForm button[type=submit]");
        const msg = await notice(owner);
        await go(member, "bookings");
        const row = await member.$eval("#upcomingBody tr", (e) => e.innerText.replace(/\s+/g, " "));
        expect(msg.includes("updated") && row.includes("19:00") && row.includes("Studio B"), `${msg} / ${row}`);
        return row;
    });

    await story("UAT-13", "Owner", "Cancel the class", "Member's booking becomes cancelled and she gets a notification", async () => {
        await go(owner, "classes");
        const c = owner.locator("[data-cancel-session]").first();
        await c.click(); await c.click();
        await notice(owner);
        await go(member, "bookings");
        await member.selectOption("#bookingStatusFilter", "cancelled"); await member.waitForTimeout(300);
        const rows = await member.$$eval("#bookingsBody tr", (r) => r.map((x) => x.innerText.replace(/\s+/g, " ")));
        await go(member, "notifications");
        const notes = await member.$$eval(".notification-title", (n) => n.map((x) => x.textContent.trim()));
        expect(rows.some((r) => r.includes("Cancelled")) && notes.some((n) => n.startsWith("Cancelled:")), `${rows} / ${notes}`);
        return notes.find((n) => n.startsWith("Cancelled:"));
    });

    await story("UAT-14", "Member (lapsed)", "Try to book with an expired membership", "Warning shown and no Book buttons", async () => {
        const lapsed = await login(browser, "zara@uat-gym.pk", PW.lapsed, gym);
        await go(lapsed, "bookings");
        const warn = await lapsed.isVisible("#membershipWarning");
        const books = await lapsed.$$eval("[data-book]", (b) => b.length);
        expect(warn && books === 0, `warning ${warn}, book buttons ${books}`);
        return "warning shown, booking blocked";
    });

    await story("UAT-15", "Member", "Forgot password", "Reset link by e-mail works once; new password logs in", async () => {
        if (!LOG) return "SKIPPED (no server log to read the e-mail from)";
        const p = await open(browser);
        await p.goto(BASE + "/login/"); await p.click("text=Forgot password?");
        await p.fill("#id_email", "ayesha@uat-gym.pk"); await p.click("button[type=submit]"); await p.waitForTimeout(1000);
        const links = fs.readFileSync(LOG, "utf8").match(/http:\/\/[^\s]+\/password-reset\/[^\s]+\//g) || [];
        expect(links.length, "no reset e-mail");
        await p.goto(links[links.length - 1]);
        await p.fill("#id_new_password1", "Member-New-2026!"); await p.fill("#id_new_password2", "Member-New-2026!");
        await p.click("button[type=submit]"); await p.waitForLoadState();
        const done = await p.textContent("h1");
        const again = await login(browser, "ayesha@uat-gym.pk", "Member-New-2026!", gym);
        expect(done.includes("Password changed") && again.url().endsWith("/app/"), done);
        PW.member = "Member-New-2026!";
        return "reset and logged in with the new password";
    });

    await story("UAT-16", "Member", "Read and clear notifications", "Unread count goes to 0", async () => {
        member = await login(browser, "ayesha@uat-gym.pk", PW.member, gym);
        await go(member, "notifications");
        const before = await member.textContent("#notificationCount");
        await member.click("#markAllButton"); await notice(member);
        const after = await member.textContent("#notificationCount");
        expect(after.startsWith("0"), `${before} -> ${after}`);
        return `${before} -> ${after}`;
    });

    await story("UAT-17", "Member", "See how to pay the gym", "Payments page lists the gym's ways to pay with the JazzCash account", async () => {
        await go(member, "payments");
        const ways = await member.$$eval("#waysToPayList li", (l) => l.map((x) => x.textContent));
        expect(ways.some((w) => w.includes("0300-0000000")), ways.join(" | "));
        return ways.join(" | ");
    });

    await story("UAT-18", "Owner", "Generate and read a revenue report", "Report completes and its data can be opened", async () => {
        await go(owner, "reports");
        await owner.selectOption("#reportType", "revenue"); await owner.click("#reportForm button[type=submit]"); await notice(owner);
        await owner.click("[data-view-report]"); await owner.waitForTimeout(600);
        const data = await owner.textContent("#reportViewData");
        expect(data.includes("total_revenue"), data.slice(0, 80));
        return "revenue report opened";
    });

    await story("UAT-19", "Owner", "Remove a member who left", "Member moves to Inactive; she can no longer see gym data", async () => {
        await go(owner, "members"); await owner.waitForTimeout(500);
        const rm = owner.locator("[data-remove-member]").first();
        await rm.click(); await rm.click(); await owner.waitForTimeout(1000);
        const status = await owner.textContent("#membersStatus");
        const p = await open(browser);
        await p.goto(BASE + "/login/");
        await p.fill("#email", "ayesha@uat-gym.pk"); await p.fill("#password", PW.member); await p.fill("#tenantId", gym); await p.click("#loginButton");
        await p.waitForTimeout(2500);
        const r = await p.evaluate(async () => (await window.FitNexus.api.fetch("/api/v1/memberships/members/")).status).catch(() => 0);
        expect(status.includes("removed") && r === 403, `${status} / data status ${r}`);
        return `removed; her data requests now get ${r}`;
    });

    await story("UAT-20", "Member", "Use the app on a phone", "Pages fit a phone screen (no sideways scrolling)", async () => {
        const phone = await login(browser, "zara@uat-gym.pk", PW.lapsed, gym, { ...devices["iPhone 13"] });
        const widths = [];
        for (const pg of ["", "bookings", "attendance", "memberships", "payments", "notifications"]) {
            await go(phone, pg);
            widths.push(await phone.evaluate(() => document.documentElement.scrollWidth - window.innerWidth));
        }
        expect(widths.every((w) => w <= 0), widths.join(","));
        return "all member pages fit 390px";
    });

    const all = [owner, desk, coach, member].filter(Boolean);
    const jsErrors = all.flatMap((p) => p.errors);
    let failed = 0;
    for (const r of results) {
        console.log(`${r.id}  ${r.result}  ${r.role.padEnd(16)} ${r.title}\n          -> ${r.detail}`);
        if (r.result === "FAIL") failed++;
    }
    console.log(`\n${results.length - failed}/${results.length} acceptance stories passed; JavaScript errors: ${jsErrors.length ? jsErrors : "none"}`);
    fs.writeFileSync(path.join(__dirname, "uat_results.json"), JSON.stringify(results, null, 1));
    await browser.close();
    process.exit(failed || jsErrors.length ? 1 : 0);
})();
