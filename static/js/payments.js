(function () {
    "use strict";

    // Payments page: lists payments (members see their own, staff see all), starts a
    // JazzCash / Easypaisa checkout, and lets owners/managers confirm one by hand.
    const PAYMENTS_API = "/api/v1/payments/";
    const METHODS_API = "/api/v1/payment-methods/";
    const CHECKOUT_API = "/api/v1/gateway/checkout/";
    const CHECKOUTS_API = "/api/v1/gateway/checkouts/";
    const ONLINE_TYPES = ["jazzcash", "easypaisa"];
    const VERIFY_ROLES = ["owner", "manager"];
    const state = { payments: [], methods: [], checkouts: [], role: "" };

    const $ = (id) => document.getElementById(id);

    function escapeHtml(value) {
        return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    }

    function setStatus(message, error) {
        $("paymentsStatus").textContent = message || "";
        const box = $("paymentsError");
        box.textContent = error || "";
        box.classList.toggle("d-none", !error);
    }

    // Shared client in base.js: HttpOnly cookie login, CSRF, gym header, refresh-on-401.
    function apiFetch(url, options = {}) {
        return window.FitNexus.api.fetch(url, options);
    }

    async function errorText(response, fallback) {
        try {
            const data = await response.json();
            return data.detail || fallback;
        } catch (e) {
            return fallback;
        }
    }

    async function resolveRole() {
        const cached = String(sessionStorage.getItem("fitnexus.gymRole") || "").toLowerCase();
        if (cached) return cached;
        const response = await apiFetch("/api/v1/tenants/me/");
        if (!response.ok) return "";
        const role = String((await response.json()).role || "").toLowerCase();
        if (role) sessionStorage.setItem("fitnexus.gymRole", role);
        return role;
    }

    async function loadAll(url) {
        const items = [];
        let next = url;
        while (next) {
            const response = await apiFetch(next);
            if (!response.ok) throw new Error(await errorText(response, `Could not load data (HTTP ${response.status}).`));
            const data = await response.json();
            if (Array.isArray(data)) return data;
            items.push(...(data.results || []));
            next = data.next ? new URL(data.next).pathname + new URL(data.next).search : null;
        }
        return items;
    }

    function statusBadge(status) {
        const cls = {
            paid: "text-bg-success", partially_paid: "text-bg-info", pending: "text-bg-warning",
            failed: "text-bg-danger", refunded: "text-bg-secondary", initiated: "text-bg-light",
            awaiting_verification: "text-bg-warning",
        }[status] || "text-bg-light";
        return `<span class="badge ${cls}">${escapeHtml(String(status || "").replace(/_/g, " "))}</span>`;
    }

    function payButtons(payment) {
        if (window.FitNexus.features.online_payments === false) return '<span class="text-muted small">Pay at the front desk</span>';
        if (Number(payment.outstanding) <= 0 || payment.currency !== "PKR" || !state.methods.length) return '<span class="text-muted small">—</span>';
        return state.methods.map((m) =>
            `<button class="btn btn-sm ${m.method_type === "jazzcash" ? "btn-danger" : "btn-success"} ms-1" data-pay="${escapeHtml(payment.id)}" data-method="${escapeHtml(m.id)}">${escapeHtml(m.display_name)}</button>`
        ).join("");
    }

    function renderPayments() {
        const body = $("paymentsTableBody");
        if (!state.payments.length) {
            body.innerHTML = '<tr><td colspan="7" class="text-center text-muted py-5">No payments yet.</td></tr>';
            return;
        }
        body.innerHTML = state.payments.map((p) => `<tr>
            <td><div class="fw-semibold">${escapeHtml(p.member_name)}</div><div class="small text-muted">${escapeHtml(p.member_email)}</div></td>
            <td>${escapeHtml(p.plan_name || "—")}</td>
            <td>${escapeHtml(p.due_date)}</td>
            <td>${escapeHtml(p.currency)} ${escapeHtml(p.amount_due)}</td>
            <td>${escapeHtml(p.currency)} ${escapeHtml(p.outstanding)}</td>
            <td>${statusBadge(p.status)}</td>
            <td class="text-end text-nowrap">${payButtons(p)}</td>
        </tr>`).join("");
        body.querySelectorAll("[data-pay]").forEach((b) => b.addEventListener("click", () => startCheckout(b, b.dataset.pay, b.dataset.method)));
    }

    function renderCheckouts() {
        const body = $("checkoutsTableBody");
        const canVerify = VERIFY_ROLES.includes(state.role);
        $("checkoutActionHead").classList.toggle("d-none", !canVerify);
        if (!state.checkouts.length) {
            body.innerHTML = '<tr><td colspan="6" class="text-center text-muted py-4">No online payments yet.</td></tr>';
            return;
        }
        body.innerHTML = state.checkouts.map((c) => {
            const open = !["paid", "failed"].includes(c.status);
            const actions = canVerify && open
                ? `${c.provider === "easypaisa" ? `<button class="btn btn-sm btn-outline-secondary" data-recheck="${escapeHtml(c.id)}">Check again</button>` : ""}
                   <button class="btn btn-sm btn-outline-dark ms-1" data-confirm="${escapeHtml(c.id)}">Confirm…</button>`
                : "";
            return `<tr>
                <td class="small">${escapeHtml(new Date(c.created_at).toLocaleString())}</td>
                <td>${c.provider === "jazzcash" ? "JazzCash" : "Easypaisa"}</td>
                <td class="font-monospace small">${escapeHtml(c.reference)}</td>
                <td>${escapeHtml(c.currency)} ${escapeHtml(c.amount)}</td>
                <td>${statusBadge(c.status)}${c.gateway_message ? `<div class="small text-muted">${escapeHtml(c.gateway_message)}</div>` : ""}</td>
                <td class="text-end text-nowrap ${canVerify ? "" : "d-none"}">${actions}</td>
            </tr>`;
        }).join("");
        body.querySelectorAll("[data-recheck]").forEach((b) => b.addEventListener("click", () => verify(b.dataset.recheck, {})));
        body.querySelectorAll("[data-confirm]").forEach((b) => b.addEventListener("click", () => openConfirm(b.dataset.confirm)));
    }

    // The gateway expects a normal browser form post, so build one and submit it.
    function submitGatewayForm(redirect) {
        const form = document.createElement("form");
        form.method = redirect.method || "POST";
        form.action = redirect.action_url;
        Object.entries(redirect.fields || {}).forEach(([name, value]) => {
            const input = document.createElement("input");
            input.type = "hidden";
            input.name = name;
            input.value = value ?? "";
            form.appendChild(input);
        });
        document.body.appendChild(form);
        form.submit();
    }

    async function startCheckout(button, paymentId, methodId) {
        button.disabled = true;
        setStatus("Opening the secure payment page…");
        try {
            const response = await apiFetch(CHECKOUT_API, {
                method: "POST",
                headers: { "Idempotency-Key": window.FitNexus.util.newIdempotencyKey() },
                body: JSON.stringify({ payment_id: paymentId, payment_method_id: methodId }),
            });
            if (!response.ok) throw new Error(await errorText(response, `Could not start the payment (HTTP ${response.status}).`));
            submitGatewayForm((await response.json()).redirect);
        } catch (error) {
            button.disabled = false;
            setStatus("", error.message);
        }
    }

    async function verify(checkoutId, body) {
        setStatus("Checking…");
        const response = await apiFetch(`${CHECKOUTS_API}${encodeURIComponent(checkoutId)}/verify/`, { method: "POST", body: JSON.stringify(body) });
        if (!response.ok) {
            setStatus("", await errorText(response, `Could not verify (HTTP ${response.status}).`));
            return false;
        }
        await refresh();
        return true;
    }

    function openConfirm(checkoutId) {
        $("confirmCheckoutId").value = checkoutId;
        $("confirmNote").value = "";
        window.FitNexus.util.showModal($("confirmModal"));
    }

    async function refresh() {
        const [payments, methods, checkouts] = await Promise.all([
            loadAll(PAYMENTS_API),
            loadAll(METHODS_API),
            loadAll(CHECKOUTS_API),
        ]);
        state.payments = payments;
        state.methods = methods.filter((m) => ONLINE_TYPES.includes(m.method_type) && m.is_active !== false);
        // Members: list every active way to pay, with the gym's account details.
        const ways = methods.filter((m) => m.is_active !== false);
        const showWays = !RECORD_ROLES.includes(state.role) && ways.length > 0;
        $("waysToPay").classList.toggle("d-none", !showWays);
        $("waysToPayList").innerHTML = ways.map((m) => `<li>${escapeHtml(m.display_name)}${m.provider_metadata && m.provider_metadata.account
            ? `: <span class="text-muted">${escapeHtml(m.provider_metadata.account)}</span>` : ""}</li>`).join("");
        state.checkouts = checkouts;
        $("noOnlineMethods").classList.toggle("d-none", state.methods.length > 0);
        renderPayments();
        renderCheckouts();
        setStatus(`${state.payments.length} payment${state.payments.length === 1 ? "" : "s"}`);
    }

    // ---- Front desk: record money received (POST /api/v1/payments/record/) ----
    const RECORD_ROLES = ["owner", "manager", "front_desk"];
    let memberships = [];
    let planPrices = {};

    function owedFor(membershipId) {
        return state.payments
            .filter((p) => p.membership === membershipId && Number(p.outstanding) > 0)
            .sort((a, b) => String(a.due_date).localeCompare(String(b.due_date)))[0];
    }

    function updateOwed() {
        const id = $("recordMembership").value;
        const bill = owedFor(id);
        const m = memberships.find((x) => x.id === id);
        if (bill) {
            $("recordAmount").value = bill.outstanding;
            $("recordAmount").max = bill.outstanding;
            $("recordOwed").textContent = `Unpaid bill: ${bill.currency} ${bill.outstanding} still owed.`;
        } else {
            $("recordAmount").removeAttribute("max");
            $("recordAmount").value = m && planPrices[m.plan] ? planPrices[m.plan] : "";
            $("recordOwed").textContent = m ? "No unpaid bill: a new one will be created (filled in with the plan price)." : "";
        }
    }

    let recordKey = null;

    async function openRecordForm() {
        try {
            const [all, plans] = await Promise.all([
                loadAll("/api/v1/memberships/members/"),
                loadAll("/api/v1/memberships/plans/"),
            ]);
            memberships = all.filter((m) => ["active", "pending", "frozen"].includes(m.status));
            planPrices = Object.fromEntries(plans.map((p) => [p.id, p.price]));
        } catch (error) {
            setStatus("", error.message);
            return;
        }
        $("recordMembership").innerHTML = '<option value="">Choose a member</option>' + memberships
            .sort((a, b) => a.member_name.localeCompare(b.member_name))
            .map((m) => `<option value="${escapeHtml(m.id)}">${escapeHtml(m.member_name)} — ${escapeHtml(m.plan_name)} (${escapeHtml(m.status)})</option>`)
            .join("");
        $("recordOwed").textContent = "";
        recordKey = window.FitNexus.util.newIdempotencyKey(); // the same key if "Save" is pressed again
        $("recordPaymentForm").hidden = false;
        $("recordMembership").focus();
    }

    async function saveRecordedPayment(event) {
        event.preventDefault();
        const form = $("recordPaymentForm");
        if (!form.reportValidity()) return;
        const body = window.FitNexus.util.formValues(form);
        const response = await apiFetch("/api/v1/payments/record/", {
            method: "POST",
            body: JSON.stringify(body),
            headers: { "Idempotency-Key": recordKey },
        });
        if (!response.ok) {
            setStatus("", (await errorText(response, "Could not save the payment.")).replace(/^amount: /, ""));
            return;
        }
        const bill = await response.json();
        setStatus("");
        form.reset();
        form.hidden = true;
        window.FitNexus.util.showMessage($("paymentsNotice"),
            `Payment of ${bill.currency} ${body.amount} saved for ${bill.member_name}. The bill is now ${bill.status.replace("_", " ")}.`, false);
        await refresh();
    }

    document.addEventListener("DOMContentLoaded", async () => {
        document.querySelector(".sidebar-link[data-nav-page='payments']")?.classList.add("active");
        $("recordPaymentButton").addEventListener("click", openRecordForm);
        $("recordCancel").addEventListener("click", () => { $("recordPaymentForm").hidden = true; });
        $("recordMembership").addEventListener("change", updateOwed);
        $("recordPaymentForm").addEventListener("submit", saveRecordedPayment);
        $("confirmForm").addEventListener("submit", async (event) => {
            event.preventDefault();
            const note = $("confirmNote").value.trim();
            if (!note) return;
            if (await verify($("confirmCheckoutId").value, { confirm: true, note })) {
                window.FitNexus.util.hideModal($("confirmModal"));
            }
        });
        try {
            state.role = await resolveRole();
            $("recordPaymentButton").hidden = !RECORD_ROLES.includes(state.role);
            await refresh();
        } catch (error) {
            setStatus("", error.message);
        }
    });
})();
