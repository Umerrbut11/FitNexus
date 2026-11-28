/* Attendance page: check-in list + front-desk check-in form (staff). */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const STAFF = ["owner", "manager", "front_desk"];
    const state = { role: "", checkIns: [], bookings: [] };

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }
    function localDay(value) { const d = new Date(value); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }

    function render() {
        const q = $("checkInSearch").value.trim().toLowerCase();
        const items = state.checkIns.filter((c) => !q || `${c.member_name} ${c.member_email}`.toLowerCase().includes(q));
        util.rows($("checkInsBody"), items, (c) => `
            <tr>
                <td><strong>${util.escapeHtml(c.member_name)}</strong><div class="small text-muted">${util.escapeHtml(c.member_email)}</div></td>
                <td>${util.escapeHtml(util.dateTime(c.checked_in_at))}</td>
                <td>${c.booking ? util.badge("Booked class", "primary") : util.badge("Walk-in", "secondary")}
                    ${c.method === "self_service" ? util.badge("Self", "info") : ""}</td>
                <td>${util.escapeHtml(c.checked_in_by_name || "—")}</td>
                <td class="small">${util.escapeHtml(c.notes || "")}</td>
            </tr>`, 5, "No check-ins yet.");
        $("checkInCount").textContent = `${items.length} check-in(s)`;

        const today = localDay(new Date());
        const weekAgo = Date.now() - 7 * 86400000;
        const week = state.checkIns.filter((c) => new Date(c.checked_in_at).getTime() >= weekAgo);
        $("kpiToday").textContent = state.checkIns.filter((c) => localDay(c.checked_in_at) === today).length;
        $("kpiWeek").textContent = week.length;
        $("kpiPeople").textContent = new Set(week.map((c) => c.user)).size;
    }

    async function load() {
        try {
            state.checkIns = await api.loadAll("/api/v1/attendance/");
            state.checkIns.sort((a, b) => b.checked_in_at.localeCompare(a.checked_in_at));
            render();
        } catch (e) {
            error(e.message);
        }
    }

    async function loadFormChoices() {
        try {
            const members = await api.loadAll("/api/v1/members/?active=true");
            util.fillSelect($("checkInMember"), members, (m) => m.id,
                (m) => `${`${m.first_name} ${m.last_name}`.trim() || m.email} — ${m.email}`, "Choose a member");
            state.bookings = (await api.loadAll("/api/v1/bookings/")).filter((b) => b.status === "confirmed");
        } catch (e) {
            error(e.message);
        }
    }

    $("checkInMember").addEventListener("change", () => {
        const userId = Number($("checkInMember").value);
        const today = localDay(new Date());
        const options = state.bookings.filter((b) => b.user === userId && b.session_date === today);
        $("checkInBooking").innerHTML = '<option value="">Walk-in (no booking)</option>' + options.map((b) =>
            `<option value="${util.escapeHtml(b.id)}">${util.escapeHtml(util.time(b.session_start_time))} ${util.escapeHtml(b.class_name)}</option>`).join("");
    });
    $("checkInSearch").addEventListener("input", render);

    $("checkInForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const body = Object.assign(util.formValues(form), { method: "manual", checked_in_by: window.FitNexus.me.id });
        const response = await api.fetch("/api/v1/attendance/", { method: "POST", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not check the member in.")); return; }
        util.showMessage($("pageError"), "");
        const name = $("checkInMember").selectedOptions[0]?.textContent.split(" — ")[0] || "Member";
        form.reset();
        $("checkInBooking").innerHTML = '<option value="">Walk-in (no booking)</option>';
        notice(`${name} checked in.`);
        loadFormChoices();
        load();
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        if (util.roleIn(state.role, STAFF)) {
            util.toggle($("checkInForm"), true);
            loadFormChoices();
        } else {
            // Members (and trainers) only see their own visits.
            $("attendanceDescription").textContent = "Your visits to the gym. The front desk checks you in.";
            util.toggle($("kpiPeopleCard"), false);
            util.toggle($("checkInSearchCard"), false);
        }
        load();
    });
})();
