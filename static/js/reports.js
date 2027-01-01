/* Reports page: live analytics cards (each shown only if your role may see it) + saved reports. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    // Which report types each role may generate (mirrors apps/reports REPORT_TYPE_CONFIG).
    const REPORTS = [
        { value: "membership_summary", label: "Membership summary", roles: ["owner", "manager"] },
        { value: "revenue", label: "Revenue", roles: ["owner", "manager"] },
        { value: "attendance", label: "Attendance", roles: ["owner", "manager", "front_desk"] },
        { value: "classes", label: "Classes", roles: ["owner", "manager", "front_desk"] },
        { value: "bookings", label: "Bookings", roles: ["owner", "manager", "front_desk"] },
        { value: "trainers", label: "Trainers", roles: ["owner", "manager", "trainer"] },
        { value: "workouts", label: "Workouts", roles: ["owner", "manager", "trainer"] },
    ];
    const LABEL = Object.fromEntries(REPORTS.map((r) => [r.value, r.label]));
    const TONE = { completed: "success", failed: "danger", pending: "info", generating: "info" };
    let role = "";

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }
    function pct(v) { return `${Math.round(Number(v) || 0)}%`; }

    function kpi(label, value, note) {
        return `<div class="kpi"><div class="kpi-label">${util.escapeHtml(label)}</div><div class="kpi-value">${util.escapeHtml(value)}</div>${note ? `<div class="kpi-note">${util.escapeHtml(note)}</div>` : ""}</div>`;
    }

    function bars(items, label, value, max, format) {
        if (!items.length) return '<div class="text-muted small">No data for this period.</div>';
        return items.map((i) => {
            const v = Number(value(i)) || 0;
            const width = max ? Math.min(100, (v / max) * 100) : 0;
            return `<div class="bar-row"><span class="text-truncate">${util.escapeHtml(label(i))}</span><div class="bar-track"><div class="bar-fill" data-width="${width.toFixed(1)}"></div></div><span class="text-end">${util.escapeHtml(format(v))}</span></div>`;
        }).join("");
    }

    // The bar widths are set from data-width after the HTML is in the page: a style="" attribute
    // inside HTML text is blocked by the Content-Security-Policy, a style set from script is not.
    function sizeBars(root) {
        root.querySelectorAll(".bar-fill[data-width]").forEach((el) => {
            el.style.width = `${Number(el.dataset.width) || 0}%`;
        });
    }

    // Which analytics each role may read (mirrors apps/analytics/views.py), so
    // the page does not ask for data it will be refused.
    const ANALYTICS_ROLES = {
        memberships: ["owner", "manager"],
        revenue: ["owner", "manager"],
        attendance: ["owner", "manager", "front_desk"],
        classes: ["owner", "manager", "front_desk"],
        bookings: ["owner", "manager", "front_desk"],
        trainers: ["owner", "manager", "trainer"],
    };

    async function get(path, period) {
        if (!(ANALYTICS_ROLES[path] || []).includes(role)) return null;
        const response = await api.fetch(`/api/v1/analytics/${path}/?period=${encodeURIComponent(period)}`);
        return response.ok ? response.json() : null; // 403 = not for this role: card simply hidden
    }

    async function loadAnalytics() {
        const period = $("periodSelect").value;
        const [members, revenue, attendance, classes, bookings, trainers] = await Promise.all(
            ["memberships", "revenue", "attendance", "classes", "bookings", "trainers"].map((p) => get(p, period)));
        const cards = [];
        const any = members || revenue || attendance || classes || bookings || trainers;
        if (any) $("periodLabel").textContent = `${util.date(any.period.start_date)} – ${util.date(any.period.end_date)}`;
        if (members) {
            const d = members.data;
            cards.push(kpi("Active members", d.active_members, `${d.new_members} new · ${d.expired_memberships} expired`));
        }
        if (revenue) {
            const d = revenue.data;
            cards.push(kpi("Revenue (period)", util.money(d.total_revenue)));
            cards.push(kpi("Estimated monthly income", util.money(d.estimated_mrr), "From active memberships"));
        }
        if (attendance) cards.push(kpi("Check-ins", attendance.data.total_check_ins, `${attendance.data.distinct_attendees} different members`));
        if (bookings) cards.push(kpi("Bookings", bookings.data.total_bookings, `${pct(bookings.data.cancellation_rate_percent)} cancelled · ${pct(bookings.data.no_show_rate_percent)} no-show`));
        if (classes) cards.push(kpi("Class fill rate", pct(classes.data.average_utilization_percent), `${classes.data.cancelled_sessions} cancelled sessions`));
        $("kpis").innerHTML = cards.join("");
        util.toggle($("kpis"), cards.length > 0);

        util.toggle($("popularClassesCard"), !!classes);
        if (classes) $("popularClasses").innerHTML = bars(classes.data.most_popular_classes, (c) => c.class_type_name, (c) => c.utilization_percent, 100, pct); sizeBars($("popularClasses"));
        util.toggle($("planMixCard"), !!members);
        if (members) {
            const dist = members.data.plan_distribution;
            const max = Math.max(1, ...dist.map((p) => p.count));
            $("planMix").innerHTML = bars(dist, (p) => p.plan_name, (p) => p.count, max, String); sizeBars($("planMix"));
        }
        util.toggle($("activeMembersCard"), !!attendance);
        if (attendance) {
            const top = attendance.data.most_active_members;
            const max = Math.max(1, ...top.map((m) => m.check_in_count));
            $("activeMembers").innerHTML = bars(top, (m) => m.user_name, (m) => m.check_in_count, max, (v) => `${v}×`); sizeBars($("activeMembers"));
        }
        util.toggle($("trainersCard"), !!trainers);
        if (trainers) {
            const list = trainers.data.trainers;
            $("trainerStats").innerHTML = bars(list, (t) => `${t.trainer_name} · ${t.sessions_conducted} sessions`, (t) => t.utilization_percent, 100, pct); sizeBars($("trainerStats"));
        }
    }

    async function loadReports() {
        const reports = await api.loadAll("/api/v1/reports/");
        util.rows($("reportsBody"), reports, (r) => `
            <tr>
                <td><strong>${util.escapeHtml(LABEL[r.report_type] || r.report_type)}</strong></td>
                <td>${r.period_start ? `${util.escapeHtml(util.date(r.period_start))} – ${util.escapeHtml(util.date(r.period_end))}` : "Default period"}</td>
                <td>${util.badge(r.status, TONE[r.status])}${r.error_message ? `<div class="small text-danger">${util.escapeHtml(r.error_message)}</div>` : ""}</td>
                <td class="small text-muted">${util.escapeHtml(util.dateTime(r.requested_at))}</td>
                <td class="text-end">${r.status === "completed" ? `<button class="btn btn-sm btn-outline-dark" data-view-report="${util.escapeHtml(r.id)}">View</button>` : ""}</td>
            </tr>`, 5, "No saved reports yet.");
    }

    async function load() {
        try {
            await Promise.all([loadAnalytics(), loadReports()]);
        } catch (e) {
            error(e.message);
        }
    }

    $("periodSelect").addEventListener("change", () => loadAnalytics().catch((e) => error(e.message)));
    $("closeReportView").addEventListener("click", () => util.toggle($("reportView"), false));

    $("reportForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const response = await api.fetch("/api/v1/reports/", { method: "POST", body: JSON.stringify(util.formValues(form)) });
        if (!response.ok) { error(await api.errorText(response, "Could not generate the report.")); return; }
        util.showMessage($("pageError"), "");
        notice("Report generated.");
        loadReports();
    });

    document.addEventListener("click", async (event) => {
        const button = event.target.closest("[data-view-report]");
        if (!button) return;
        const response = await api.fetch(`/api/v1/reports/${encodeURIComponent(button.dataset.viewReport)}/`);
        if (!response.ok) { error(await api.errorText(response, "Could not open the report.")); return; }
        const report = await response.json();
        $("reportViewTitle").textContent = `${LABEL[report.report_type] || report.report_type} report`;
        $("reportViewData").textContent = JSON.stringify(report.data, null, 2);
        util.toggle($("reportView"), true);
        $("reportView").scrollIntoView({ behavior: "smooth" });
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        role = await auth.resolveRole();
        if (role === "member") {
            error("Reports are for gym staff.");
            util.toggle($("reportForm"), false);
            util.rows($("reportsBody"), [], () => "", 5, "Not available for your role.");
            return;
        }
        const allowed = REPORTS.filter((r) => r.roles.includes(role));
        util.fillSelect($("reportType"), allowed, (r) => r.value, (r) => r.label);
        load();
    });
})();
