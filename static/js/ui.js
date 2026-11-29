/*
 * FitNexus interface extras shared by every page:
 *   - light / dark mode switch (remembered on this device)
 *   - success messages appear as a toast that fades away
 *   - click a table heading to sort the table
 *   - press "/" to jump to the search box
 *   - FitNexus.ui.countUp(): numbers on the dashboard count up when they load
 * Pure front-end: nothing here talks to the server.
 */
(function () {
    "use strict";
    const root = document.documentElement;
    const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // ---------- theme ----------
    const toggle = document.getElementById("themeToggle");
    function themeIcon() {
        if (!toggle) return;
        const dark = root.getAttribute("data-bs-theme") === "dark";
        toggle.innerHTML = dark ? '<i class="bi bi-sun"></i>' : '<i class="bi bi-moon-stars"></i>';
        toggle.setAttribute("aria-pressed", dark ? "true" : "false");
    }
    if (toggle) {
        themeIcon();
        toggle.addEventListener("click", function () {
            const next = root.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
            root.setAttribute("data-bs-theme", next);
            try { localStorage.setItem("fitnexus.theme", next); } catch (e) { /* ignore */ }
            themeIcon();
            document.dispatchEvent(new CustomEvent("fitnexus:themechange", { detail: next }));
        });
    }

    // ---------- toasts: the page's success notice floats and fades ----------
    // Careful: classList.add/remove always fire a new mutation (even when nothing changes),
    // so the observer only touches the class list when the state really has to change.
    const notice = document.getElementById("pageNotice");
    if (notice && window.MutationObserver) {
        let timer = null;
        let shownText = "";
        const hide = function () {
            if (!notice.classList.contains("d-none")) notice.classList.add("d-none");
            if (notice.classList.contains("is-toast")) notice.classList.remove("is-toast");
        };
        const observer = new MutationObserver(function () {
            const visible = !notice.classList.contains("d-none") && notice.classList.contains("alert-success");
            const text = notice.textContent;
            if (!visible || !text) {
                shownText = "";
                if (notice.classList.contains("is-toast")) notice.classList.remove("is-toast");
                return;
            }
            if (text === shownText) return; // already showing this message
            shownText = text;
            observer.disconnect();
            notice.classList.remove("is-toast");
            void notice.offsetWidth; // restart the animation
            notice.classList.add("is-toast");
            observe();
            clearTimeout(timer);
            timer = setTimeout(function () { if (notice.textContent === text) hide(); }, 6000);
        });
        const observe = function () {
            observer.observe(notice, { attributes: true, attributeFilter: ["class"], childList: true, characterData: true, subtree: true });
        };
        observe();
        notice.addEventListener("click", function () { if (notice.classList.contains("is-toast")) hide(); });
        notice.title = "Click to close";
    }

    // ---------- sortable tables ----------
    function cellValue(row, index) {
        const cell = row.children[index];
        if (!cell) return "";
        const text = cell.innerText.trim();
        const num = text.replace(/[^\d.\-]/g, "");
        if (/^(PKR|Rs|₨)?\s?-?[\d,]+(\.\d+)?\s?%?$/.test(text) && num !== "" && !Number.isNaN(Number(num))) return Number(num);
        if (/^\d{4}-\d{2}-\d{2}/.test(text) || /^[A-Z][a-z]{2} \d{1,2}, \d{4}/.test(text)) {
            const t = Date.parse(text);
            if (!Number.isNaN(t)) return t;
        }
        return text.toLowerCase();
    }
    function sortable(th) {
        const label = th.textContent.trim().toLowerCase();
        return label && !["action", "actions", ""].includes(label) && !th.classList.contains("no-sort");
    }
    document.querySelectorAll(".app-content table thead th").forEach(function (th) {
        if (!sortable(th)) return;
        th.classList.add("is-sortable");
        th.setAttribute("tabindex", "0");
        th.setAttribute("aria-sort", "none");
        th.title = "Sort by " + th.textContent.trim();
    });
    function sortBy(th) {
        const table = th.closest("table");
        const tbody = table && table.tBodies[0];
        if (!tbody) return;
        const index = Array.prototype.indexOf.call(th.parentNode.children, th);
        const rows = Array.from(tbody.rows).filter(function (r) { return r.cells.length > 1; });
        if (rows.length < 2) return;
        const asc = th.getAttribute("aria-sort") !== "ascending";
        th.parentNode.querySelectorAll("th").forEach(function (h) { if (h.classList.contains("is-sortable")) h.setAttribute("aria-sort", "none"); });
        th.setAttribute("aria-sort", asc ? "ascending" : "descending");
        rows.sort(function (a, b) {
            const x = cellValue(a, index), y = cellValue(b, index);
            const r = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
            return asc ? r : -r;
        }).forEach(function (r) { tbody.appendChild(r); });
    }
    document.addEventListener("click", function (e) {
        const th = e.target.closest("th.is-sortable");
        if (th) sortBy(th);
    });
    document.addEventListener("keydown", function (e) {
        if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches("th.is-sortable")) { e.preventDefault(); sortBy(e.target); }
        if (e.key === "/" && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) && !document.activeElement.isContentEditable) {
            const search = document.querySelector(".app-content input[type=search], .app-content input[id*='earch']");
            if (search) { e.preventDefault(); search.focus(); }
        }
    });

    // ---------- count-up numbers ----------
    // countUp(el, finalText): animates the leading number in finalText and always ends on exactly finalText.
    function countUp(el, finalText) {
        if (!el) return;
        finalText = String(finalText ?? "—");
        const match = finalText.match(/^(\D*?)([\d,]+(?:\.\d+)?)(.*)$/);
        const target = match ? Number(match[2].replace(/,/g, "")) : NaN;
        if (reduceMotion || !match || !Number.isFinite(target) || target < 10) { el.textContent = finalText; return; }
        const decimals = (match[2].split(".")[1] || "").length;
        const start = performance.now(), duration = 600;
        function frame(now) {
            const p = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - p, 3);
            if (p < 1) {
                el.textContent = match[1] + (target * eased).toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) + match[3];
                requestAnimationFrame(frame);
            } else {
                el.textContent = finalText;
            }
        }
        requestAnimationFrame(frame);
    }

    window.FitNexus = window.FitNexus || {};
    window.FitNexus.ui = { countUp: countUp, reduceMotion: reduceMotion };
})();
