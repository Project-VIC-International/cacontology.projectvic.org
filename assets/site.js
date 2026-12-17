"use strict";

(() => {
    // Each namespace index supplies its own map of fragment names to pages.
    function followFragment() {
        const map = window.entityMap;
        const status = document.getElementById("fragment-status");
        if (status) status.hidden = true;
        if (!map || !location.hash) return;
        const unknown = () => {
            if (status) {
                status.textContent = "This link did not match a term. Browse this topic or search the A–Z list.";
                status.hidden = false;
            }
        };
        let name, target;
        try {
            name = decodeURIComponent(location.hash.slice(1));
            if (!Object.hasOwn(map, name)) {
                // Leave real page anchors such as #main and #root-terms to the browser.
                if (!document.getElementById(name)) unknown();
                return;
            }
            if (typeof map[name] !== "string") return unknown();
            target = new URL(map[name], location.href);
        } catch {
            return unknown();
        }
        if (target.origin !== location.origin || !/^https?:$/.test(target.protocol) ||
            target.username || target.password || target.hash || target.search ||
            !target.pathname.endsWith(".html") || target.pathname === location.pathname) return unknown();
        location.replace(target.href);
    }
    window.addEventListener("hashchange", followFragment);
    followFragment();

    const input = document.getElementById("filter");
    if (input) {
        input.closest(".toolbar").hidden = false;
        input.hidden = false;
        const results = document.getElementById("results");
        const groups = document.querySelectorAll("[data-group]");
        const records = Array.from(document.querySelectorAll("[data-search]"), node => ({
            node, text: (node.dataset.search || node.textContent).toLowerCase()
        }));
        function filter() {
            const words = input.value.trim().toLowerCase().split(/\s+/);
            let count = 0;
            for (const {node, text} of records) {
                const match = words.every(word => text.includes(word));
                if (node.hidden === match) node.hidden = !match;
                if (match) count++;
            }
            for (const group of groups) {
                group.hidden = !group.querySelector("[data-search]:not([hidden])");
            }
            if (results) {
                results.textContent = count ? `${count.toLocaleString()} of ${records.length.toLocaleString()}` :
                    "No matches. Try a shorter search.";
            }
        }
        const query = new URLSearchParams(location.search).get("q");
        if (query !== null) input.value = query;
        filter();
        let frame;
        input.addEventListener("input", () => {
            if (frame !== undefined) return;
            frame = requestAnimationFrame(() => {
                frame = undefined;
                filter();
            });
        });
        input.addEventListener("keydown", event => {
            if (event.key !== "Escape" || event.isComposing) return;
            event.preventDefault();
            input.value = "";
            filter();
            input.blur();
        });
        document.addEventListener("keydown", event => {
            if (event.key !== "/" || event.defaultPrevented || event.altKey || event.ctrlKey ||
                event.metaKey || event.isComposing || !(event.target instanceof Element) ||
                event.target.isContentEditable ||
                event.target.matches("input, textarea, select")) return;
            event.preventDefault();
            input.focus();
            input.select();
        });
    }

    for (const button of document.querySelectorAll("button[data-copy]")) {
        const original = button.textContent;
        button.hidden = false;
        const status = document.createElement("span");
        status.className = "sr-only";
        status.setAttribute("role", "status");
        status.setAttribute("aria-live", "polite");
        button.after(status);
        let timer;
        button.addEventListener("click", async () => {
            clearTimeout(timer);
            try {
                await navigator.clipboard.writeText(button.dataset.copy);
                button.textContent = "Copied";
                status.textContent = "Link copied to the clipboard.";
            } catch {
                const code = button.closest(".iri")?.querySelector("code");
                if (code) window.getSelection()?.selectAllChildren(code);
                button.textContent = "Copy manually";
                status.textContent = "Automatic copying failed. Select and copy the link manually.";
            }
            timer = setTimeout(() => {
                button.textContent = original;
                status.textContent = "";
            }, 2500);
        });
    }
})();
