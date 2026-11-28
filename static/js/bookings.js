/* Bookings page: staff see all bookings and can book / mark attended / no-show;
   everyone else sees their own and can cancel them. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const STAFF = ["owner", "manager", "front_desk"];
    const TONE = { confirmed: "primary", attended: "success", no_show: "warning", cancelled: "secondary" };
    const LABEL = { confirmed: "Confirmed", attended: "Attended", no_show: "No-show", cancelled: "Cancelled" };
    const state = { role: "", bookings: [], hasActiveMembership: true };
    const isStaff = () => util.roleIn(state.role, STAFF);

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }

    function actions(b) {
        if (b.status !== "confirmed") return "";
        // Trainers see bookings for their classes, but can only cancel their own.
        if (!isStaff() && window.FitNexus.me && b.user !== window.FitNexus.me.id) return "";
        const id = util.escapeHtml(b.id);
        const staff = isStaff()
            ? `<button class="btn btn-sm btn-outline-success" data-status="attended" data-id="${id}">Attended</button>
               <button class="btn btn-sm btn-outline-warning" data-status="no_show" data-id="${id}">No-show</button>` : "";
        return `<div class="d-inline-flex gap-1">${staff}<button class="btn btn-sm btn-outline-danger" data-status="cancelled" data-id="${id}">Cancel</button></div>`;
    }

    function render() {
        const status = $("bookingStatusFilter").value;
        const q = $("bookingSearch").value.trim().toLowerCase();
        const items = state.bookings
            .filter((b) => !status || b.status === status)
            .filter((b) => !q || `${b.member_name} ${b.member_email} ${b.class_name}`.toLowerCase().includes(q))
            .sort((a, b) => `${a.session_date}${a.session_start_time}`.localeCompare(`${b.session_date}${b.session_start_time}`));
        util.rows($("bookingsBody"), items, (b) => `
            <tr>
                <td><strong>${util.escapeHtml(b.member_name)}</strong><div class="small text-muted">${util.escapeHtml(b.member_email)}</div></td>
                <td>${util.escapeHtml(b.class_name)}</td>
                <td>${util.escapeHtml(util.date(b.session_date))} · ${util.escapeHtml(util.time(b.session_start_time))}</td>
                <td>${util.badge(LABEL[b.status] || b.status, TONE[b.status])}</td>
                <td class="small text-muted">${util.escapeHtml(util.dateTime(b.booked_at))}</td>
                <td class="text-end">${actions(b)}</td>
            </tr>`, 6, "No bookings match.");
        $("bookingCount").textContent = `${items.length} of ${state.bookings.length} booking(s)`;
    }

    async function load() {
        try {
            state.bookings = await api.loadAll("/api/v1/bookings/");
            render();
        } catch (e) {
            error(e.message);
        }
    }

    // Members (and trainers) book themselves from the member-safe timetable.
    function bookCell(c) {
        if (c.my_booking_status === "confirmed") return util.badge("Booked", "success");
        if (c.my_booking_status) return `<span class="small text-muted">${util.escapeHtml(LABEL[c.my_booking_status] || c.my_booking_status)} earlier</span>`;
        if (c.spots_left <= 0) return util.badge("Full", "secondary");
        if (!state.hasActiveMembership) return '<span class="small text-muted">Membership needed</span>';
        return `<button class="btn btn-sm btn-dark" data-book="${util.escapeHtml(c.id)}">Book</button>`;
    }

    // The server makes the real decision (membership must cover the class date);
    // this only warns early and hides the Book buttons.
    async function checkMembership() {
        if (state.role !== "member") return;
        const today = util.localDate();
        const mine = await api.loadAll("/api/v1/memberships/members/").catch(() => []);
        state.hasActiveMembership = mine.some((m) => m.status === "active" && m.end_date >= today);
        $("membershipWarning").classList.toggle("d-none", state.hasActiveMembership);
    }

    async function loadUpcoming() {
        const response = await api.fetch("/api/v1/classes/upcoming/?days=14");
        if (!response.ok) { error(await api.errorText(response, "Could not load the class timetable.")); return; }
        const classes = await response.json();
        util.rows($("upcomingBody"), classes, (c) => `
            <tr>
                <td>${util.escapeHtml(util.date(c.date))} · ${util.escapeHtml(util.time(c.start_time))}–${util.escapeHtml(util.time(c.end_time))}</td>
                <td><strong>${util.escapeHtml(c.class_name)}</strong></td>
                <td>${util.escapeHtml(c.instructor_name)}</td>
                <td>${util.escapeHtml(c.location || "—")}</td>
                <td>${util.escapeHtml(c.spots_left)} of ${util.escapeHtml(c.capacity)}</td>
                <td class="text-end">${bookCell(c)}</td>
            </tr>`, 6, "No classes open for booking in the next 14 days.");
    }

    async function loadFormChoices() {
        try {
            const members = await api.loadAll("/api/v1/members/?active=true");
            util.fillSelect($("bookingMember"), members, (m) => m.id,
                (m) => `${`${m.first_name} ${m.last_name}`.trim() || m.email} — ${m.email}`, "Choose a member");
            const start = new Date();
            const end = new Date(start.getTime() + 14 * 86400000);
            const response = await api.fetch(`/api/v1/classes/calendar/?status=scheduled&start_date=${util.localDate(start)}&end_date=${util.localDate(end)}`);
            const sessions = response.ok ? (await response.json()).sessions : [];
            util.fillSelect($("bookingSession"), sessions, (s) => s.id,
                (s) => `${util.date(s.date)} ${util.time(s.start_time)} — ${s.class_type_name} (${s.instructor_name})`, "Choose a session");
        } catch (e) {
            error(e.message);
        }
    }

    $("bookingStatusFilter").addEventListener("change", render);
    $("bookingSearch").addEventListener("input", render);
    $("addBookingButton").addEventListener("click", () => util.toggle($("bookingForm"), true));

    $("bookingForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const response = await api.fetch("/api/v1/bookings/", { method: "POST", body: JSON.stringify(util.formValues(form)) });
        if (!response.ok) { error(await api.errorText(response, "Could not create the booking.")); return; }
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        notice("Booking created.");
        load();
    });

    document.addEventListener("click", async (event) => {
        const book = event.target.closest("[data-book]");
        if (book) {
            book.disabled = true;
            const response = await api.fetch("/api/v1/bookings/", {
                method: "POST", body: JSON.stringify({ user: window.FitNexus.me.id, session: book.dataset.book }),
            });
            if (!response.ok) {
                error((await api.errorText(response, "Could not book this class.")).replace(/^(membership|session): /, ""));
                book.disabled = false;
                loadUpcoming();
                return;
            }
            util.showMessage($("pageError"), "");
            notice("You're booked in. See you there!");
            loadUpcoming();
            load();
            return;
        }
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle(close.closest("form"), false); return; }
        const button = event.target.closest("[data-status][data-id]");
        if (!button) return;
        const run = async () => {
            const response = await api.fetch(`/api/v1/bookings/${encodeURIComponent(button.dataset.id)}/`, {
                method: "PATCH", body: JSON.stringify({ status: button.dataset.status }),
            });
            if (!response.ok) { error(await api.errorText(response, "Could not update the booking.")); return; }
            notice(`Booking marked ${LABEL[button.dataset.status].toLowerCase()}.`);
            load();
            if (!isStaff()) loadUpcoming();
        };
        if (button.dataset.status === "cancelled") util.confirmClick(button, run); else run();
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        if (isStaff()) {
            util.toggle($("addBookingButton"), true);
            loadFormChoices();
        } else if (state.role === "trainer") {
            $("bookingsListTitle").textContent = "Bookings for my classes";
            util.toggle($("bookingsListTitle"), true);
            $("bookingSearch").placeholder = "Search member or class";
        } else {
            util.toggle($("bookClassSection"), true);
            util.toggle($("bookingsListTitle"), true);
            await checkMembership();
            loadUpcoming();
        }
        load();
    });
})();
