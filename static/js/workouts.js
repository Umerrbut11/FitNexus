/* Workouts page: plans (with their exercises) and the exercise library.
   Owner/manager edit any plan; a trainer edits only plans they wrote; front desk read only. */
(function () {
    "use strict";

    const { api, auth, util } = window.FitNexus;
    const $ = (id) => document.getElementById(id);
    const GROUPS = { chest: "Chest", back: "Back", legs: "Legs", shoulders: "Shoulders", arms: "Arms", core: "Core", full_body: "Full body", cardio: "Cardio" };
    const LEVEL_TONE = { beginner: "success", intermediate: "warning", advanced: "danger" };
    const state = { role: "", plans: [], exercises: [], trainers: [], myTrainerId: null, open: new Set() };
    const isStaff = () => util.roleIn(state.role, ["owner", "manager"]);
    const canWrite = () => util.roleIn(state.role, ["owner", "manager", "trainer"]);
    const canEdit = (plan) => isStaff() || (state.role === "trainer" && plan.created_by === state.myTrainerId);

    function error(message) { util.showMessage($("pageError"), message, true); }
    function notice(message) { util.showMessage($("pageNotice"), message, false); }

    function planCard(p) {
        const editable = canEdit(p);
        const rows = p.exercises.slice().sort((a, b) => a.order - b.order).map((e) => `
            <tr><td>${e.order}</td><td><strong>${util.escapeHtml(e.exercise_detail.name)}</strong>
                <div class="small text-muted">${util.escapeHtml(GROUPS[e.exercise_detail.muscle_group] || "")}</div></td>
                <td>${e.sets}</td><td>${util.escapeHtml(e.reps)}</td><td>${e.rest_seconds ? e.rest_seconds + " s" : "—"}</td>
                <td class="small">${util.escapeHtml(e.notes)}</td>
                <td class="text-end">${editable ? `<button class="btn btn-sm btn-outline-danger" data-remove-entry="${util.escapeHtml(e.id)}">Remove</button>` : ""}</td></tr>`).join("");
        const open = state.open.has(p.id);
        return `
        <div class="module-card mb-2 ${p.is_active ? "" : "opacity-75"}">
            <div class="d-flex justify-content-between align-items-start gap-2 flex-wrap">
                <div><strong>${util.escapeHtml(p.name)}</strong> ${util.badge(p.difficulty_level, LEVEL_TONE[p.difficulty_level])}
                    ${p.is_active ? "" : util.badge("Archived", "secondary")}
                    <div class="small text-muted">By ${util.escapeHtml(p.created_by_name)} · ${p.exercises.length} exercise(s)${p.description ? " · " + util.escapeHtml(p.description) : ""}</div></div>
                <div class="d-flex gap-1">
                    <button class="btn btn-sm btn-outline-dark" data-toggle-plan="${util.escapeHtml(p.id)}">${open ? "Hide" : "Show"} exercises</button>
                    ${editable ? `<button class="btn btn-sm btn-outline-secondary" data-archive="${util.escapeHtml(p.id)}" data-active="${p.is_active}">${p.is_active ? "Archive" : "Restore"}</button>` : ""}
                </div>
            </div>
            <div ${open ? "" : "hidden"} class="mt-3">
                <div class="table-responsive"><table class="table table-sm align-middle mb-2">
                    <thead><tr><th>#</th><th>Exercise</th><th>Sets</th><th>Reps</th><th>Rest</th><th>Notes</th><th></th></tr></thead>
                    <tbody>${rows || '<tr><td colspan="7" class="text-muted">No exercises yet.</td></tr>'}</tbody></table></div>
                ${editable ? `
                <form class="row g-2 align-items-end" data-add-entry="${util.escapeHtml(p.id)}">
                    <div class="col-md-4"><label class="form-label small">Exercise</label><select class="form-select form-select-sm" name="exercise" required>
                        <option value="">Choose…</option>${state.exercises.filter((x) => x.is_active).map((x) => `<option value="${util.escapeHtml(x.id)}">${util.escapeHtml(x.name)}</option>`).join("")}</select></div>
                    <div class="col-4 col-md-1"><label class="form-label small">Sets</label><input class="form-control form-control-sm" name="sets" type="number" min="1" value="3" required></div>
                    <div class="col-4 col-md-2"><label class="form-label small">Reps</label><input class="form-control form-control-sm" name="reps" maxlength="50" value="10" required></div>
                    <div class="col-4 col-md-2"><label class="form-label small">Rest (s)</label><input class="form-control form-control-sm" name="rest_seconds" type="number" min="0" value="60"></div>
                    <div class="col-md-3"><button class="btn btn-sm btn-dark w-100" type="submit">Add to plan</button></div>
                </form>` : ""}
            </div>
        </div>`;
    }

    function render() {
        $("plansList").innerHTML = state.plans.length ? state.plans.map(planCard).join("")
            : '<div class="module-card text-center text-muted py-4">No workout plans yet.</div>';
        util.rows($("exercisesBody"), state.exercises, (x) => `
            <tr><td><strong>${util.escapeHtml(x.name)}</strong></td><td>${util.escapeHtml(GROUPS[x.muscle_group] || x.muscle_group)}</td>
            <td>${util.escapeHtml(x.equipment_needed || "—")}</td></tr>`, 3, "No exercises yet. Add some to build plans.");
    }

    async function load() {
        try {
            const [plans, exercises] = await Promise.all([api.loadAll("/api/v1/workout-plans/"), api.loadAll("/api/v1/exercises/")]);
            state.plans = plans.sort((a, b) => Number(b.is_active) - Number(a.is_active) || a.name.localeCompare(b.name));
            state.exercises = exercises.sort((a, b) => a.name.localeCompare(b.name));
            render();
        } catch (e) {
            error(e.message);
        }
    }

    async function send(url, method, body, ok) {
        const response = await api.fetch(url, { method, body: body ? JSON.stringify(body) : undefined });
        if (!response.ok) { error(await api.errorText(response, "Could not save.")); return false; }
        util.showMessage($("pageError"), "");
        if (ok) notice(ok);
        await load();
        return true;
    }

    document.addEventListener("click", async (event) => {
        const close = event.target.closest("[data-close-form]");
        if (close) { util.toggle(close.closest("form"), false); return; }
        const toggle = event.target.closest("[data-toggle-plan]");
        if (toggle) {
            const id = toggle.dataset.togglePlan;
            if (state.open.has(id)) state.open.delete(id); else state.open.add(id);
            render();
            return;
        }
        const archive = event.target.closest("[data-archive]");
        if (archive) {
            const active = archive.dataset.active === "true";
            send(`/api/v1/workout-plans/${encodeURIComponent(archive.dataset.archive)}/`, "PATCH", { is_active: !active },
                active ? "Plan archived." : "Plan restored.");
            return;
        }
        const remove = event.target.closest("[data-remove-entry]");
        if (remove) send(`/api/v1/workout-plan-exercises/${encodeURIComponent(remove.dataset.removeEntry)}/`, "DELETE", null, "Exercise removed from the plan.");
    });

    document.addEventListener("submit", async (event) => {
        const form = event.target.closest("[data-add-entry]");
        if (!form) return;
        event.preventDefault();
        if (!form.reportValidity()) return;
        const planId = form.dataset.addEntry;
        const plan = state.plans.find((p) => p.id === planId);
        const v = util.formValues(form);
        const order = Math.max(0, ...plan.exercises.map((e) => e.order)) + 1;
        send("/api/v1/workout-plan-exercises/", "POST", { workout_plan: planId, order, ...v }, "Exercise added.");
    });

    $("addPlanButton").addEventListener("click", () => { util.toggle($("exerciseForm"), false); util.toggle($("planForm"), true); $("planName").focus(); });
    $("addExerciseButton").addEventListener("click", () => { util.toggle($("planForm"), false); util.toggle($("exerciseForm"), true); $("exName").focus(); });

    $("planForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        const body = util.formValues(form);
        if (!isStaff()) body.created_by = state.myTrainerId;
        const response = await api.fetch("/api/v1/workout-plans/", { method: "POST", body: JSON.stringify(body) });
        if (!response.ok) { error(await api.errorText(response, "Could not create the plan.")); return; }
        const plan = await response.json();
        util.showMessage($("pageError"), "");
        form.reset();
        util.toggle(form, false);
        state.open.add(plan.id);
        notice("Plan created. Now add its exercises below.");
        load();
    });

    $("exerciseForm").addEventListener("submit", async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        if (await send("/api/v1/exercises/", "POST", util.formValues(form), "Exercise added to the library.")) {
            form.reset();
            util.toggle(form, false);
        }
    });

    document.addEventListener("DOMContentLoaded", async () => {
        if (!(await window.FitNexus.ready)) return;
        state.role = await auth.resolveRole();
        if (!util.roleIn(state.role, ["owner", "manager", "trainer", "front_desk"])) {
            error("Workout plans are written by trainers. Ask your trainer for a plan.");
            $("plansList").innerHTML = "";
            util.rows($("exercisesBody"), [], () => "", 3, "Not available for your role.");
            return;
        }
        util.fillSelect($("exGroup"), Object.keys(GROUPS), (k) => k, (k) => GROUPS[k]);
        if (canWrite()) {
            util.toggle($("addPlanButton"), true);
            util.toggle($("addExerciseButton"), true);
            const trainers = await api.loadAll("/api/v1/trainers/").catch(() => []);
            state.trainers = trainers.filter((t) => t.is_active);
            const mine = trainers.find((t) => window.FitNexus.me && t.user === window.FitNexus.me.id);
            state.myTrainerId = mine ? mine.id : null;
            if (isStaff()) {
                util.fillSelect($("planAuthor"), state.trainers, (t) => t.id, (t) => t.user_name, "Choose a trainer");
            } else {
                util.toggle($("planAuthorBox"), false);
                $("planAuthor").required = false;
                $("planAuthor").disabled = true;
            }
        }
        load();
    });
})();
