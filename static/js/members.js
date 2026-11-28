(function () {
    "use strict";

    const API = "/api/v1/members/";
    const PLANS_API = "/api/v1/memberships/plans/";
    const STAFF_ROLES = ["owner", "manager", "front_desk"];
    const CAN_REMOVE = ["owner", "manager"];
    const state = { members: [], plans: [], editingId: null, role: "" };

    const $ = (id) => document.getElementById(id);

    function setStatus(message, error) {
        const el = $("membersStatus");
        if (el) el.textContent = message;
        const box = $("membersError");
        if (!box) return;
        box.textContent = error || "";
        box.classList.toggle("d-none", !error);
    }

    // Shared client in base.js: HttpOnly cookie login, CSRF, gym header, refresh-on-401.
    function apiFetch(url, options = {}) {
        return window.FitNexus.api.fetch(url, options);
    }

    async function resolveRole() {
        const cached = String(sessionStorage.getItem("fitnexus.gymRole") || "").toLowerCase();
        if (cached) return cached;
        const response = await apiFetch("/api/v1/tenants/me/");
        if (!response.ok) return "";
        const data = await response.json();
        const role = String(data.role || "").toLowerCase();
        if (role) sessionStorage.setItem("fitnexus.gymRole", role);
        return role;
    }

    function escapeHtml(value) {
        return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[char]));
    }

    function badge(status, active) {
        if (!active) return '<span class="badge text-bg-secondary">Inactive</span>';
        const cls = { active: "text-bg-success", frozen: "text-bg-warning", pending: "text-bg-info", expired: "text-bg-secondary", cancelled: "text-bg-danger" }[status] || "text-bg-secondary";
        return `<span class="badge ${cls}">${escapeHtml(status || "No membership")}</span>`;
    }

    function renderMembers() {
        const body = $("membersTableBody");
        if (!body) return;
        $("memberCount").textContent = `${state.members.length} member${state.members.length === 1 ? "" : "s"}`;
        if (!state.members.length) {
            body.innerHTML = '<tr><td colspan="6" class="text-center text-muted py-5">No members found.</td></tr>';
            return;
        }
        body.innerHTML = state.members.map((m) => {
            const name = `${m.first_name || ""} ${m.last_name || ""}`.trim() || m.email;
            return `<tr>
                <td><div class="fw-semibold">${escapeHtml(name)}</div><div class="small text-muted">${escapeHtml(m.email)}</div></td>
                <td>${escapeHtml(m.plan_name || "No membership")}</td>
                <td>${badge(m.status, m.is_active)}</td>
                <td>${escapeHtml(m.end_date || "—")}</td>
                <td>${m.auto_renew ? "Yes" : "No"}</td>
                <td class="text-end"><div class="d-inline-flex gap-1">
                    <button class="btn btn-sm btn-outline-secondary" data-edit-member="${escapeHtml(m.membership_role_id)}">Edit</button>
                    ${!CAN_REMOVE.includes(state.role) ? "" : m.is_active
                        ? `<button class="btn btn-sm btn-outline-danger" data-remove-member="${escapeHtml(m.membership_role_id)}">Remove</button>`
                        : `<button class="btn btn-sm btn-outline-success" data-restore-member="${escapeHtml(m.membership_role_id)}">Restore</button>`}
                </div></td>
            </tr>`;
        }).join("");
        body.querySelectorAll("[data-edit-member]").forEach((button) => button.addEventListener("click", () => openEdit(button.dataset.editMember)));
        body.querySelectorAll("[data-remove-member]").forEach((button) => button.addEventListener("click", () =>
            window.FitNexus.util.confirmClick(button, () => removeMember(button.dataset.removeMember))));
        body.querySelectorAll("[data-restore-member]").forEach((button) => button.addEventListener("click", () => restoreMember(button.dataset.restoreMember)));
    }

    // Remove = take the member out of this gym. Nothing is erased: their
    // payments, bookings and visits stay; their membership and upcoming
    // bookings are cancelled. "Restore" gives gym access back.
    async function removeMember(id) {
        const member = state.members.find((m) => m.membership_role_id === id);
        const response = await apiFetch(API + id + "/", { method: "DELETE" });
        if (!response.ok) { setStatus("", await window.FitNexus.api.errorText(response, "Could not remove the member.")); return; }
        await loadMembers();
        setStatus(`${member ? member.first_name + " " + member.last_name : "Member"} removed. Their membership and upcoming bookings were cancelled; their history is kept. Find them under "Inactive members" to restore.`);
    }

    async function restoreMember(id) {
        const response = await apiFetch(API + id + "/", { method: "PATCH", body: JSON.stringify({ is_active: true }) });
        if (!response.ok) { setStatus("", await window.FitNexus.api.errorText(response, "Could not restore the member.")); return; }
        await loadMembers();
        setStatus("Gym access restored. Use Edit to set their membership back to Active or give them a new plan.");
    }

    async function loadPlans() {
        const response = await apiFetch(PLANS_API);
        if (!response.ok) throw new Error(`Unable to load membership plans (HTTP ${response.status}).`);
        const data = await response.json();
        state.plans = (data.results || data).filter((p) => p.is_active !== false);
        $("memberPlan").innerHTML = state.plans.length
            ? state.plans.map((p) => `<option value="${escapeHtml(p.id)}" data-duration="${p.duration_days}">${escapeHtml(p.name)} — ${escapeHtml(p.currency)} ${escapeHtml(p.price)}</option>`).join("")
            : '<option value="">No active plans available</option>';
    }

    async function loadMembers() {
        const search = encodeURIComponent($("memberSearch").value.trim());
        const active = encodeURIComponent($("memberActiveFilter").value);
        const query = `?active=${active}${search ? `&search=${search}` : ""}`;
        const response = await apiFetch(API + query);
        if (!response.ok) throw new Error(`Unable to load members (HTTP ${response.status}).`);
        const data = await response.json();
        state.members = data.results || [];
        renderMembers();
        setStatus("Member data loaded.");
    }

    function resetForm() {
        $("memberForm").reset();
        $("memberIsActive").checked = true;
        $("memberStatus").value = "active";
        $("memberStartDate").value = window.FitNexus.util.localDate();
        $("memberEndDate").value = "";
        $("memberFormError").classList.add("d-none");
        $("passwordHint").textContent = "(10+ characters)";
    }

    function calculateEndDate() {
        const option = $("memberPlan").selectedOptions[0];
        const start = $("memberStartDate").value;
        if (!option || !start || $("memberEndDate").value) return;
        const duration = Number(option.dataset.duration || 0);
        if (!duration) return;
        const d = new Date(start + "T00:00:00");
        d.setDate(d.getDate() + duration);
        $("memberEndDate").value = window.FitNexus.util.localDate(d);
    }

    function openAdd() {
        state.editingId = null;
        resetForm();
        $("memberModalTitle").textContent = "Add member";
        $("memberPassword").required = true;
        bootstrap.Modal.getOrCreateInstance($("memberModal")).show();
    }

    function openEdit(id) {
        const member = state.members.find((m) => m.membership_role_id === id);
        if (!member) return;
        state.editingId = id;
        $("memberModalTitle").textContent = "Edit member";
        $("memberFirstName").value = member.first_name || "";
        $("memberLastName").value = member.last_name || "";
        $("memberEmail").value = member.email || "";
        $("memberPassword").value = "";
        $("memberPassword").required = false;
        $("passwordHint").textContent = "(leave blank to keep)";
        $("memberPlan").value = member.plan_id || "";
        $("memberStartDate").value = member.start_date || "";
        $("memberEndDate").value = member.end_date || "";
        $("memberStatus").value = member.status || "active";
        $("memberAutoRenew").checked = !!member.auto_renew;
        $("memberIsActive").checked = !!member.is_active;
        $("memberFormError").classList.add("d-none");
        bootstrap.Modal.getOrCreateInstance($("memberModal")).show();
    }

    async function saveMember(event) {
        event.preventDefault();
        const form = $("memberForm");
        if (!form.checkValidity()) { form.classList.add("was-validated"); return; }
        const payload = {
            email: $("memberEmail").value.trim(),
            first_name: $("memberFirstName").value.trim(),
            last_name: $("memberLastName").value.trim(),
            plan_id: $("memberPlan").value || null,
            start_date: $("memberStartDate").value,
            end_date: $("memberEndDate").value || null,
            status: $("memberStatus").value,
            auto_renew: $("memberAutoRenew").checked,
            is_active: $("memberIsActive").checked
        };
        if ($( "memberPassword").value) payload.password = $("memberPassword").value;
        const isEdit = !!state.editingId;
        const response = await apiFetch(isEdit ? API + state.editingId + "/" : API, {
            method: isEdit ? "PATCH" : "POST",
            body: JSON.stringify(payload)
        });
        if (!response.ok) {
            let message = `Save failed (HTTP ${response.status}).`;
            try { const data = await response.json(); message = Object.entries(data).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(" ") : v}`).join(" | "); } catch (_) {}
            $("memberFormError").textContent = message;
            $("memberFormError").classList.remove("d-none");
            return;
        }
        bootstrap.Modal.getOrCreateInstance($("memberModal")).hide();
        await loadMembers();
    }

    async function init() {
        const role = await resolveRole();
        state.role = role;
        if (!STAFF_ROLES.includes(role)) {
            setStatus("", "Member management is for the owner, managers and front desk.");
            $("addMemberButton").hidden = true;
            $("membersTableBody").innerHTML = '<tr><td colspan="6" class="text-center text-muted py-5">Not available for your role.</td></tr>';
            $("memberCount").textContent = "";
            return;
        }
        $("memberSearch").addEventListener("input", () => { clearTimeout(init.searchTimer); init.searchTimer = setTimeout(loadMembers, 250); });
        $("memberActiveFilter").addEventListener("change", loadMembers);
        $("addMemberButton").addEventListener("click", openAdd);
        $("memberForm").addEventListener("submit", saveMember);
        $("memberPlan").addEventListener("change", calculateEndDate);
        $("memberStartDate").addEventListener("change", () => { $("memberEndDate").value = ""; calculateEndDate(); });
        document.querySelector(".topbar-page-title").textContent = "Members";
        document.querySelectorAll(".sidebar-link").forEach((link) => link.classList.remove("active"));
        document.querySelector(".sidebar-link[data-nav-page='members']")?.classList.add("active");
        try { await loadPlans(); await loadMembers(); } catch (error) { console.error(error); setStatus("Unable to load member data.", error.message); }
    }

    document.addEventListener("DOMContentLoaded", init);
})();
