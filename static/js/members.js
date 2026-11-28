(function () {
    "use strict";

    const API = "/api/v1/members/";
    const PLANS_API = "/api/v1/memberships/plans/";
    const STAFF_ROLES = ["owner", "manager", "front_desk"];
    const state = { members: [], plans: [], editingId: null };

    const $ = (id) => document.getElementById(id);

    function setStatus(message, error) {
        const el = $("membersStatus");
        if (el) el.textContent = message;
        const box = $("membersError");
        if (!box) return;
        box.textContent = error || "";
        box.classList.toggle("d-none", !error);
    }

    function getAccess() {
        return sessionStorage.getItem("fitnexus.access");
    }

    async function apiFetch(url, options = {}, retry = true) {
        const headers = new Headers(options.headers || {});
        const access = getAccess();
        const tenantId = sessionStorage.getItem("fitnexus.tenantId");
        if (access) headers.set("Authorization", "Bearer " + access);
        if (tenantId) headers.set("X-Tenant-ID", tenantId);
        if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
        headers.set("Accept", "application/json");

        const response = await fetch(url, { ...options, headers });
        if (response.status === 401 && retry && window.FitNexus?.auth?.refreshAccessToken) {
            if (await window.FitNexus.auth.refreshAccessToken()) return apiFetch(url, options, false);
        }
        return response;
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
                <td class="text-end"><button class="btn btn-sm btn-outline-secondary" data-edit-member="${escapeHtml(m.membership_role_id)}">Edit</button></td>
            </tr>`;
        }).join("");
        body.querySelectorAll("[data-edit-member]").forEach((button) => button.addEventListener("click", () => openEdit(button.dataset.editMember)));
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
        $("memberStartDate").value = new Date().toISOString().slice(0, 10);
        $("memberEndDate").value = "";
        $("memberFormError").classList.add("d-none");
        $("passwordHint").textContent = "(8+ chars)";
    }

    function calculateEndDate() {
        const option = $("memberPlan").selectedOptions[0];
        const start = $("memberStartDate").value;
        if (!option || !start || $("memberEndDate").value) return;
        const duration = Number(option.dataset.duration || 0);
        if (!duration) return;
        const d = new Date(start + "T00:00:00");
        d.setDate(d.getDate() + duration);
        $("memberEndDate").value = d.toISOString().slice(0, 10);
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
        if (!STAFF_ROLES.includes(role)) {
            setStatus("Member management is available to Owner, Manager, and Front Desk users.", "You do not have permission to manage members.");
            $("addMemberButton").disabled = true;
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
        document.querySelector("[data-nav-page='members']")?.classList.add("active");
        try { await loadPlans(); await loadMembers(); } catch (error) { console.error(error); setStatus("Unable to load member data.", error.message); }
    }

    document.addEventListener("DOMContentLoaded", init);
})();
