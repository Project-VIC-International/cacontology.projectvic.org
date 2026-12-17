"use strict";

(() => {
    // Each namespace index supplies its own map of fragment names to pages.
    function followFragment() {
        const map = window.entityMap;
        if (!map || !location.hash) return;
        let name, target;
        try {
            name = decodeURIComponent(location.hash.slice(1));
            if (!Object.hasOwn(map, name) || typeof map[name] !== "string") return;
            target = new URL(map[name], location.href);
        } catch {
            return; // Leave malformed fragments on the browsable index.
        }
        if (target.origin !== location.origin || !/^https?:$/.test(target.protocol) ||
            target.username || target.password || target.hash || target.search ||
            !target.pathname.endsWith(".html") || target.pathname === location.pathname) return;
        location.replace(target.href);
    }
    window.addEventListener("hashchange", followFragment);
    followFragment();

    const input = document.getElementById("filter");
    if (input) {
        const results = document.getElementById("results");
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
            if (results) {
                results.textContent = count ? `${count.toLocaleString()} of ${records.length.toLocaleString()}` :
                    "No matches. Try a shorter search.";
            }
        }
        const query = new URLSearchParams(location.search).get("q");
        if (query !== null) input.value = query;
        filter();
        input.addEventListener("input", filter);
        document.addEventListener("keydown", event => {
            if (event.key !== "/" || event.defaultPrevented || event.altKey || event.ctrlKey ||
                event.metaKey || event.isComposing || event.target.isContentEditable ||
                event.target.matches("input, textarea, select")) return;
            event.preventDefault();
            input.focus();
            input.select();
        });
    }

    for (const button of document.querySelectorAll("button[data-copy]")) {
        const original = button.textContent;
        button.setAttribute("aria-live", "polite");
        let timer;
        button.addEventListener("click", async () => {
            clearTimeout(timer);
            try {
                await navigator.clipboard.writeText(button.dataset.copy);
                button.textContent = "Copied";
            } catch {
                const code = button.closest(".iri")?.querySelector("code");
                if (code) window.getSelection()?.selectAllChildren(code);
                button.textContent = "Copy manually";
            }
            timer = setTimeout(() => { button.textContent = original; }, 2500);
        });
    }
})();
