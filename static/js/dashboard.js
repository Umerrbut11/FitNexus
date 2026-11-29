/*
 * FitNexus role-aware dashboard.
 *
 * Owner / manager: KPI cards with sparklines, an activity chart (revenue,
 * check-ins, bookings), members by plan, today's classes, things that need
 * attention, busiest hours and most active members, with a period switch.
 * Trainer: today's classes and class fill rate.  Member: membership ring,
 * upcoming classes and latest updates.
 *
 * Login uses HttpOnly cookies handled by base.js (FitNexus.api.fetch); this
 * script never sees a token. Every value from the API is escaped before it is
 * put into the page. The page still works if Chart.js cannot load.
 */
(function () {
    "use strict";

    const STORAGE = { role: "fitnexus.gymRole", period: "fitnexus.dashPeriod", series: "fitnexus.dashSeries" };
    const ROLES = ["owner", "manager", "trainer", "front_desk", "member"];
    const CARD_ORDER = ["memberships", "revenue", "bookings", "attendance"];
    const charts = {};
    let lastBusinessData = null;

    const $ = (selector) => document.querySelector(selector);
    const esc = (value) => window.FitNexus.util.escapeHtml(value);

    function apiFetch(url, options = {}) {
        return window.FitNexus.api.fetch(url, options);
    }

    function storeGet(key) { try { return sessionStorage.getItem(key); } catch (e) { return null; } }
    function localGet(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
    function localSet(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* ignore */ } }

    function setText(selector, value) {
        const element = $(selector);
        if (element) element.textContent = value ?? "—";
    }

    function money(value, currency) {
        const amount = Number(value || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        return `${currency || "PKR"} ${amount}`;
    }

    function shortMoney(value) {
        const n = Number(value || 0);
        if (n >= 1e6) return `PKR ${(n / 1e6).toFixed(1)}M`;
        if (n >= 1e3) return `PKR ${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}k`;
        return `PKR ${n.toLocaleString()}`;
    }

    function pct(value) {
        const n = Number(value);
        return Number.isFinite(n) ? `${Math.round(n)}%` : "—";
    }

    function hm(value) { return String(value || "").slice(0, 5); }

    function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

    function showError(message) {
        setText("[data-dashboard-status]", message);
        const error = $("[data-dashboard-error]");
        if (error) {
            error.textContent = message;
            error.classList.remove("d-none");
        }
    }

    /*
     * GymMembership.role is the canonical role for the current gym. The JWT does
     * not contain that per-gym role, and User.role is not a substitute for it.
     */
    async function resolveRole() {
        const cachedRole = String(storeGet(STORAGE.role) || "").toLowerCase();
        if (cachedRole) return cachedRole;
        const response = await apiFetch("/api/v1/tenants/me/");
        if (!response.ok) {
            console.error("Unable to resolve current gym role:", response.status);
            return "";
        }
        const data = await response.json();
        const role = String(data.role || "").toLowerCase();
        if (!ROLES.includes(role)) {
            console.error("Current gym profile did not return a valid GymMembership role.");
            return "";
        }
        try { sessionStorage.setItem(STORAGE.role, role); } catch (e) { /* ignore */ }
        return role;
    }

    function currentRole() {
        return String(storeGet(STORAGE.role) || "").toLowerCase();
    }

    function endpointForRole(role) {
        if (role === "owner" || role === "manager") return "/api/v1/dashboard/business/";
        if (role === "trainer") return "/api/v1/dashboard/trainer/";
        return "/api/v1/dashboard/member/";
    }

    // ---------------------------------------------------------------- header
    function greet() {
        const hour = new Date().getHours();
        const part = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
        const me = window.FitNexus.me || {};
        const name = me.first_name || (me.email || "").split("@")[0];
        setText("#dashGreeting", name ? `${part}, ${name}.` : `${part}.`);
        setText("#dashDate", new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }));
    }

    const ACTIONS = {
        owner: [["members", "bi-person-plus", "Add member"], ["attendance", "bi-check2-circle", "Check in"],
            ["classes", "bi-calendar-plus", "Schedule class"], ["payments", "bi-cash-coin", "Payments"]],
        front_desk: [["attendance", "bi-check2-circle", "Check in"], ["members", "bi-person-plus", "Add member"],
            ["bookings", "bi-journal-check", "Bookings"]],
        trainer: [["classes", "bi-calendar3", "My schedule"], ["workouts", "bi-activity", "Workout plans"]],
        member: [["bookings", "bi-calendar-plus", "Book a class"], ["payments", "bi-wallet2", "My payments"]],
    };
    ACTIONS.manager = ACTIONS.owner;

    function renderActions(role) {
        const box = $("#quickActions");
        if (!box) return;
        box.innerHTML = (ACTIONS[role] || []).map(([page, icon, label]) =>
            `<a class="btn btn-sm quick-action" href="/app/${esc(page)}/"><i class="bi ${esc(icon)}"></i><span>${esc(label)}</span></a>`
        ).join("");
    }

    // ---------------------------------------------------------------- KPI cards
    function setCard(index, label, value, note) {
        const valueEl = document.querySelector(`[data-kpi='${CARD_ORDER[index]}']`);
        if (!valueEl) return;
        const card = valueEl.closest(".module-card");
        card.querySelector(".module-label").textContent = label;
        window.FitNexus.ui.countUp(valueEl, value ?? "—");
        card.querySelector(".module-description").textContent = note || "";
    }

    // Tiny inline SVG line under a KPI value (no chart library needed).
    function sparkline(key, values) {
        const box = document.querySelector(`[data-spark='${key}']`);
        if (!box) return;
        const nums = (values || []).map(Number);
        if (nums.length < 2 || !nums.some((v) => v > 0)) { box.innerHTML = ""; return; }
        const w = 120, h = 32, max = Math.max(...nums) || 1;
        const pts = nums.map((v, i) => [i / (nums.length - 1) * w, h - 3 - (v / max) * (h - 6)]);
        const line = pts.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ");
        const area = `0,${h} ${line} ${w},${h}`;
        box.innerHTML = `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
            <polygon points="${area}" class="spark-area"></polygon><polyline points="${line}" class="spark-line"></polyline></svg>`;
    }

    // Turn [{day, value}] into one value per day for the whole period (missing days = 0).
    function daily(items, field, period) {
        // Long periods come back as monthly buckets ({month, ...}): show one point per month.
        if ((items || []).some((row) => row.month)) {
            const rows = [...items].sort((a, b) => String(a.month).localeCompare(String(b.month)));
            return { labels: rows.map((r) => String(r.month).slice(0, 7) + "-01"), values: rows.map((r) => Number(r[field] || 0)), monthly: true };
        }
        const map = {};
        (items || []).forEach((row) => { map[String(row.day).slice(0, 10)] = Number(row[field] || 0); });
        const start = period && period.start_date ? new Date(`${period.start_date}T00:00:00`) : null;
        const end = period && period.end_date ? new Date(`${period.end_date}T00:00:00`) : new Date();
        const labels = [], values = [];
        if (!start || (end - start) / 86400000 > 400) {
            Object.keys(map).sort().forEach((d) => { labels.push(d); values.push(map[d]); });
            return { labels, values };
        }
        for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
            const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
            labels.push(key);
            values.push(map[key] || 0);
        }
        return { labels, values };
    }

    // ---------------------------------------------------------------- charts
    function chartReady() { return typeof window.Chart !== "undefined"; }

    function destroy(name) { if (charts[name]) { charts[name].destroy(); charts[name] = null; } }

    function renderActivity(data) {
        const period = data.period;
        const series = {
            revenue: { ...daily(data.revenue.revenue_trend, "revenue", period), label: "Revenue", fmt: (v) => money(v) },
            checkins: { ...daily(data.attendance.daily_attendance, "count", period), label: "Check-ins", fmt: (v) => `${v} check-ins` },
            bookings: { ...daily(data.bookings.booking_trends, "count", period), label: "Bookings", fmt: (v) => `${v} bookings` },
        };
        let current = localGet(STORAGE.series);
        if (!series[current]) {
            // No saved choice: start on the series with the most days of activity.
            const busyDays = (key) => series[key].values.filter((v) => v > 0).length;
            current = ["revenue", "checkins", "bookings"].sort((a, b) => busyDays(b) - busyDays(a))[0];
        }

        const summary = {
            revenue: `${money(data.revenue.total_revenue)} collected · expected monthly ${money(data.revenue.estimated_mrr)}`,
            checkins: `${data.attendance.total_check_ins ?? 0} check-ins by ${data.attendance.distinct_attendees ?? 0} members`,
            bookings: `${data.bookings.total_bookings ?? 0} bookings · ${pct(data.bookings.booking_rate_percent)} of class places filled`,
        };

        function draw() {
            const s = series[current];
            document.querySelectorAll("[data-series]").forEach((b) => {
                const on = b.dataset.series === current;
                b.classList.toggle("active", on);
                b.setAttribute("aria-selected", on ? "true" : "false");
            });
            setText("#activitySummary", summary[current]);
            const fallback = $("#activityFallback");
            destroy("activity");
            const total = s.values.reduce((a, b) => a + b, 0);
            if (!chartReady() || total === 0) {
                fallback.hidden = false;
                fallback.textContent = total === 0 ? `No ${s.label.toLowerCase()} in this period yet.` : "Chart could not load. The numbers above are still up to date.";
                $("#activityChart").hidden = true;
                return;
            }
            fallback.hidden = true;
            $("#activityChart").hidden = false;
            const accent = css("--fn-accent"), grid = css("--fn-grid"), text = css("--fn-muted-text");
            const ctx = $("#activityChart").getContext("2d");
            const gradient = ctx.createLinearGradient(0, 0, 0, 260);
            gradient.addColorStop(0, css("--fn-accent-soft"));
            gradient.addColorStop(1, "rgba(0,0,0,0)");
            charts.activity = new window.Chart(ctx, {
                type: current === "revenue" ? "line" : "bar",
                data: {
                    labels: s.labels.map((d) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined,
                        s.monthly ? { month: "short", year: "2-digit" } : { day: "numeric", month: "short" })),
                    datasets: [{
                        data: s.values, label: s.label, borderColor: accent, backgroundColor: current === "revenue" ? gradient : accent,
                        fill: current === "revenue", tension: 0.35, pointRadius: 0, pointHoverRadius: 5, borderWidth: 2.5,
                        borderRadius: 6, maxBarThickness: 22,
                    }],
                },
                options: {
                    responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
                    animation: window.FitNexus.ui.reduceMotion ? false : { duration: 500 },
                    scales: {
                        x: { grid: { display: false }, ticks: { color: text, maxTicksLimit: 8, maxRotation: 0 } },
                        y: { beginAtZero: true, grid: { color: grid }, border: { display: false },
                            ticks: { color: text, precision: 0, callback: (v) => current === "revenue" ? shortMoney(v) : v } },
                    },
                    plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => " " + s.fmt(c.raw) } } },
                },
            });
        }

        document.querySelectorAll("[data-series]").forEach((b) => {
            b.onclick = () => { current = b.dataset.series; localSet(STORAGE.series, current); draw(); };
        });
        draw();
        return series;
    }

    const PALETTE = ["--fn-accent", "--fn-c2", "--fn-c3", "--fn-c4", "--fn-c5", "--fn-c6"];

    function renderPlans(data) {
        const plans = (data.membership.plan_distribution || []).filter((p) => p.count > 0);
        const total = plans.reduce((a, p) => a + p.count, 0);
        setText("#planTotal", total);
        const legend = $("#planLegend");
        destroy("plans");
        if (!plans.length) {
            legend.innerHTML = '<li class="text-muted">No active members yet.</li>';
            return;
        }
        const colors = plans.map((_, i) => css(PALETTE[i % PALETTE.length]));
        legend.innerHTML = plans.map((p, i) =>
            `<li data-index="${i}" title="Click to hide or show"><span class="dot" data-color="${i}"></span>${esc(p.plan_name)}<strong>${esc(p.count)}</strong><em>${Math.round(p.count / total * 100)}%</em></li>`
        ).join("");
        legend.querySelectorAll(".dot").forEach((dot) => { dot.style.background = colors[Number(dot.dataset.color)]; });
        if (!chartReady()) return;
        charts.plans = new window.Chart($("#planChart"), {
            type: "doughnut",
            data: { labels: plans.map((p) => p.plan_name), datasets: [{ data: plans.map((p) => p.count), backgroundColor: colors, borderColor: css("--fn-card"), borderWidth: 3, hoverOffset: 8 }] },
            options: { responsive: true, maintainAspectRatio: false, cutout: "72%", plugins: { legend: { display: false } } },
        });
        legend.querySelectorAll("li[data-index]").forEach((li) => {
            li.onclick = () => {
                charts.plans.toggleDataVisibility(Number(li.dataset.index));
                charts.plans.update();
                li.classList.toggle("off");
            };
        });
    }

    // ---------------------------------------------------------------- lists
    function sessionState(s) {
        const today = window.FitNexus.util.localDate(new Date());
        const now = new Date();
        const nowHm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
        if (s.status === "cancelled") return ["cancelled", "Cancelled"];
        if (s.status === "completed") return ["done", "Done"];
        if (s.date && s.date !== today) return ["later", ""];
        if (hm(s.end_time) <= nowHm) return ["done", "Finished"];
        if (hm(s.start_time) <= nowHm) return ["live", "On now"];
        return ["upcoming", ""];
    }

    function renderSessions(target, sessions, emptyText) {
        const list = $(target);
        if (!list) return;
        const sorted = [...(sessions || [])].sort((a, b) => String(a.start_time).localeCompare(String(b.start_time)));
        if (!sorted.length) {
            list.innerHTML = `<li class="empty-state"><i class="bi bi-calendar-x"></i>${esc(emptyText)}</li>`;
            return;
        }
        let nextMarked = false;
        list.innerHTML = sorted.map((s) => {
            let [state, tag] = sessionState(s);
            if (state === "upcoming" && !nextMarked) { nextMarked = true; state = "next"; tag = "Next"; }
            return `<li class="tl-item is-${state}">
                <div class="tl-time">${esc(hm(s.start_time))}<small>${esc(hm(s.end_time))}</small></div>
                <div class="tl-body"><strong>${esc(s.class_type_name)}</strong>
                    <span>${esc(s.instructor_name || "")}${s.location ? " · " + esc(s.location) : ""}${s.capacity ? " · " + esc(s.capacity) + " places" : ""}</span></div>
                ${tag ? `<span class="tl-tag">${esc(tag)}</span>` : ""}
            </li>`;
        }).join("");
    }

    function renderAttention(data) {
        const items = [];
        (data.pending_payments || []).forEach((p) => items.push({
            tone: p.is_overdue ? "danger" : "warning", icon: "bi-cash-stack",
            title: `${p.user_name} · ${money(p.amount_due, p.currency)}`,
            note: p.is_overdue ? `Payment overdue since ${window.FitNexus.util.date(p.due_date)}` : `Payment due ${window.FitNexus.util.date(p.due_date)}`,
            href: "/app/payments/", action: "Collect",
        }));
        (data.expiring_memberships || []).forEach((m) => items.push({
            tone: m.days_remaining <= 3 ? "danger" : "warning", icon: "bi-hourglass-split",
            title: `${m.user_name} · ${m.plan_name}`,
            note: m.days_remaining <= 0 ? "Membership ends today" : `Membership ends in ${m.days_remaining} day${m.days_remaining === 1 ? "" : "s"}`,
            href: "/app/members/", action: "Renew",
        }));
        setText("#attentionCount", items.length);
        $("#attentionCount").classList.toggle("is-zero", items.length === 0);
        const list = $("#attentionList");
        list.innerHTML = items.length ? items.slice(0, 6).map((it) => `
            <li class="att-item tone-${it.tone}">
                <span class="att-icon"><i class="bi ${it.icon}"></i></span>
                <div class="att-body"><strong>${esc(it.title)}</strong><span>${esc(it.note)}</span></div>
                <a class="btn btn-sm btn-outline-secondary" href="${it.href}">${it.action}</a>
            </li>`).join("")
            : '<li class="empty-state"><i class="bi bi-check2-all"></i>All clear: no overdue payments or expiring memberships.</li>';
    }

    // The API returns the five busiest hours (in the gym's time zone). Show them in time order.
    function renderPeakHours(data) {
        const box = $("#peakHours");
        const rows = (data.attendance.peak_attendance_hours || []).filter((r) => r.count > 0);
        if (!rows.length) { box.innerHTML = '<p class="empty-state"><i class="bi bi-clock"></i>No check-ins in this period yet.</p>'; return; }
        const max = Math.max(...rows.map((r) => r.count));
        const label = (h) => `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`;
        box.innerHTML = [...rows].sort((a, b) => a.hour - b.hour).map((r) => `
            <div class="peak-row${r.count === max ? " is-peak" : ""}">
                <span class="peak-time">${esc(label(r.hour))} – ${esc(label((r.hour + 1) % 24))}</span>
                <span class="peak-track"><span class="peak-fill" data-w="${Math.round(r.count / max * 100)}"></span></span>
                <span class="peak-count">${esc(r.count)}</span>
            </div>`).join("");
        requestAnimationFrame(() => box.querySelectorAll(".peak-fill").forEach((f) => { f.style.width = f.dataset.w + "%"; }));
    }

    function renderTopMembers(data) {
        const list = $("#topMembers");
        const rows = data.attendance.most_active_members || [];
        if (!rows.length) { list.innerHTML = '<li class="empty-state"><i class="bi bi-people"></i>No check-ins in this period yet.</li>'; return; }
        const max = rows[0].check_in_count || 1;
        list.innerHTML = rows.slice(0, 5).map((m, i) => {
            const name = m.user_name || "Member";
            const initials = name.split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
            return `<li><span class="rank">${i + 1}</span><span class="avatar-sm">${esc(initials)}</span>
                <div class="lb-body"><strong>${esc(name)}</strong><span class="lb-track"><span class="lb-fill" data-w="${Math.round(m.check_in_count / max * 100)}"></span></span></div>
                <span class="lb-count">${esc(m.check_in_count)}</span></li>`;
        }).join("");
        requestAnimationFrame(() => list.querySelectorAll(".lb-fill").forEach((f) => { f.style.width = f.dataset.w + "%"; }));
    }

    function ring(el, percent, color) {
        if (!el) return;
        const p = Math.max(0, Math.min(100, Number(percent) || 0));
        el.style.setProperty("--p", p);
        if (color) el.style.setProperty("--ring", color);
    }

    // ---------------------------------------------------------------- per role
    function renderBusiness(data) {
        lastBusinessData = data;
        const m = data.membership || {};
        const r = data.revenue || {};
        const a = data.attendance || {};
        const b = data.bookings || {};
        setCard(0, "Active members", m.active_members ?? 0,
            `${m.new_members ?? 0} new · ${m.expired_memberships ?? 0} expired in this period`);
        setCard(1, "Revenue", money(r.total_revenue),
            `Expected monthly income from active memberships: ${money(r.estimated_mrr)}`);
        setCard(2, "Bookings", b.total_bookings ?? 0,
            `${pct(b.cancellation_rate_percent)} cancelled · ${pct(b.no_show_rate_percent)} no-show`);
        setCard(3, "Attendance", pct(a.attendance_rate_percent),
            `of active members visited · ${a.total_check_ins ?? 0} check-ins in total`);

        $("#bizPanels").hidden = false;
        const series = renderActivity(data);
        sparkline("revenue", series.revenue.values);
        sparkline("bookings", series.bookings.values);
        sparkline("attendance", series.checkins.values);
        renderPlans(data);
        renderSessions("#bizSessions", data.todays_sessions, "No classes scheduled today.");
        renderAttention(data);
        renderPeakHours(data);
        renderTopMembers(data);

        const label = $("#dashPeriod") ? $("#dashPeriod").selectedOptions[0].textContent.toLowerCase() : "the last 30 days";
        setText("[data-dashboard-status]", `Showing ${label}. More detail on the Reports page.`);
    }

    function renderTrainer(data) {
        const rows = (data.trainer && data.trainer.trainers) || [];
        const me = rows[0] || {};
        const today = Array.isArray(data.todays_sessions) ? data.todays_sessions : [];
        const now = new Date();
        const nowHm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
        const next = today
            .filter((s) => s.status === "scheduled" && hm(s.start_time) > nowHm)
            .sort((x, y) => String(x.start_time).localeCompare(String(y.start_time)))[0];
        setCard(0, "My clients", me.clients_reached ?? 0, "Members who came to your classes in the last 30 days.");
        setCard(1, "Classes taught", me.sessions_conducted ?? 0, "Completed classes in the last 30 days.");
        setCard(2, "Today's classes", today.length,
            next ? `Next: ${next.class_type_name} at ${hm(next.start_time)}` : "No more classes today.");
        setCard(3, "Class fill rate", pct(me.utilization_percent), "How full your classes were (last 30 days).");
        $("#trainerPanels").hidden = false;
        renderSessions("#trainerSessions", today, "No classes for you today.");
        ring($("#trainerRing"), me.utilization_percent);
        setText("#trainerRingText", pct(me.utilization_percent));
        setText("[data-dashboard-status]", "Your trainer summary.");
    }

    function renderMember(data) {
        const m = data.membership;
        const bookings = Array.isArray(data.upcoming_bookings) ? data.upcoming_bookings : [];
        const ringEl = $("#memberRing");
        if (m) {
            const start = new Date(`${m.start_date}T00:00:00`);
            const end = new Date(`${m.end_date}T00:00:00`);
            const todayDate = new Date(new Date().toDateString());
            const days = Math.ceil((end - todayDate) / 86400000);
            const length = Math.max(1, Math.round((end - start) / 86400000));
            const active = m.status === "active";
            setCard(0, "My membership", m.plan_name || "Membership", `Status: ${m.status}`);
            setCard(1, "Days left", active ? Math.max(days, 0) : "—",
                `Ends ${end.toLocaleDateString(undefined, { dateStyle: "medium" })}`);
            const left = active ? Math.max(0, Math.min(days, length)) : 0;
            ring(ringEl, left / length * 100, left <= 7 ? css("--fn-warn") : null);
            setText("#memberRingText", active ? left : "—");
            setText("#memberRingSub", active ? "days left" : m.status);
            setText("#memberRingNote", active
                ? `${m.plan_name} · ends ${end.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}${left <= 7 ? " · renew soon" : ""}`
                : "Your membership is not active. Ask the front desk to renew it.");
        } else {
            setCard(0, "My membership", "None", "Ask the front desk to start a membership.");
            setCard(1, "Days left", "—", "");
            ring(ringEl, 0);
            setText("#memberRingText", "—");
            setText("#memberRingNote", "You don't have a membership yet.");
        }
        setCard(2, "Upcoming bookings", bookings.length, "Book classes on the Bookings page.");
        setCard(3, "Unread notifications", data.unread_notification_count ?? 0, "See them on the Notifications page.");

        $("#memberPanels").hidden = false;
        const list = $("#memberBookings");
        list.innerHTML = bookings.length ? bookings.slice(0, 5).map((bk) => {
            const d = new Date(`${bk.session_date}T00:00:00`);
            return `<li class="tl-item is-upcoming">
                <div class="tl-time">${esc(d.toLocaleDateString(undefined, { day: "numeric", month: "short" }))}<small>${esc(hm(bk.session_start_time))}</small></div>
                <div class="tl-body"><strong>${esc(bk.class_name)}</strong><span>${esc(d.toLocaleDateString(undefined, { weekday: "long" }))}</span></div>
                <span class="tl-tag">Booked</span></li>`;
        }).join("") : '<li class="empty-state"><i class="bi bi-calendar-plus"></i><span>No classes booked. <a href="/app/bookings/">Book one now</a></span></li>';

        const feed = $("#memberFeed");
        const notes = Array.isArray(data.recent_notifications) ? data.recent_notifications : [];
        feed.innerHTML = notes.length ? notes.slice(0, 4).map((n) => `
            <li class="${n.is_read ? "" : "is-unread"}"><strong>${esc(n.title)}</strong><span>${esc(n.body || "")}</span>
                <small>${esc(window.FitNexus.util.dateTime(n.created_at))}</small></li>`).join("")
            : '<li class="empty-state"><i class="bi bi-bell"></i>Nothing new.</li>';
        setText("[data-dashboard-status]", "Your membership at a glance.");
    }

    // ---------------------------------------------------------------- load
    async function fetchAndRender(role) {
        let endpoint = endpointForRole(role);
        const periodSelect = $("#dashPeriod");
        if ((role === "owner" || role === "manager") && periodSelect) endpoint += `?period=${encodeURIComponent(periodSelect.value)}`;
        document.body.classList.add("dash-loading");
        try {
            const response = await apiFetch(endpoint);
            if (response.status === 401) return; // base.js sends the user to the login page
            if (!response.ok) {
                console.error("Dashboard request failed:", response.status, await response.text());
                showError(`Dashboard API returned HTTP ${response.status}.`);
                return;
            }
            const data = await response.json();
            if (role === "trainer") renderTrainer(data);
            else if (role === "owner" || role === "manager") renderBusiness(data);
            else renderMember(data);
        } finally {
            document.body.classList.remove("dash-loading");
        }
    }

    async function loadDashboard() {
        // base.js checks the login (and redirects if needed) before this runs.
        if (!(await window.FitNexus.ready)) return;
        greet();
        if (new URLSearchParams(window.location.search).get("welcome") === "1") {
            document.getElementById("welcomeGymId").textContent = window.FitNexus.auth.getTenantId() || "";
            document.getElementById("welcomeBox").hidden = false;
        }
        try {
            const role = await resolveRole();
            if (!role) {
                showError("Unable to determine your role for the current gym.");
                return;
            }
            renderActions(role);
            const periodSelect = $("#dashPeriod");
            if ((role === "owner" || role === "manager") && periodSelect) {
                const saved = localGet(STORAGE.period);
                if (saved && periodSelect.querySelector(`option[value="${CSS.escape(saved)}"]`)) periodSelect.value = saved;
                periodSelect.hidden = false;
                periodSelect.addEventListener("change", () => {
                    localSet(STORAGE.period, periodSelect.value);
                    fetchAndRender(role).catch(() => showError("Unable to connect to the FitNexus dashboard API."));
                });
            }
            await fetchAndRender(role);
        } catch (error) {
            console.error("Dashboard connection error:", error);
            showError("Unable to connect to the FitNexus dashboard API.");
        }
    }

    // Charts read colours from CSS, so redraw them when the theme changes.
    document.addEventListener("fitnexus:themechange", () => { if (lastBusinessData) renderBusiness(lastBusinessData); });

    window.FitNexus = window.FitNexus || {};
    window.FitNexusDashboard = { loadDashboard, apiFetch, resolveRole, currentRole };

    document.addEventListener("DOMContentLoaded", loadDashboard);
})();
