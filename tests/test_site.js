// Run with node --test tests/test_site.js. Execute the shipped script, no npm dependencies.
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");
const source = readFileSync(join(__dirname, "..", "assets", "site.js"), "utf8");

class Element {
    constructor(props = {}) {
        this.dataset = {};
        this.listeners = {};
        Object.assign(this, props);
    }
    addEventListener(event, fn) { this.listeners[event] = fn; }
    setAttribute(name, value) { this[name] = value; }
    matches() { return this.isInput; }
    focus() { this.focused = true; }
    select() { this.selected = true; }
    blur() { this.focused = false; }
    after(node) { this.sibling = node; }
}

function load(path, map, {search = false, copy = false} = {}) {
    const location = new URL(path, "https://cacontology.projectvic.org/");
    const redirects = [], frames = [], timers = [], clipboard = [];
    location.replace = url => redirects.push(url);
    const status = new Element({ hidden: true });
    const toolbar = new Element({ hidden: true });
    const input = new Element({ isInput: true, value: "", closest: () => toolbar });
    const results = new Element();
    const rows = ["Confirmed CSAM", "Forwarded to LEA"].map(name =>
        new Element({ dataset: { search: name }, hidden: false }));
    const groups = rows.map(row => new Element({querySelector: () => row.hidden ? null : row}));
    const button = new Element({ hidden: true, textContent: "Copy link", dataset: {copy: location.href} });
    const ids = new Map([["fragment-status", status], ["main", new Element()], ["root-terms", new Element()]]);
    if (search) {
        ids.set("filter", input);
        ids.set("results", results);
    }
    const selectors = new Map([["[data-search]", rows], ["[data-group]", groups],
        ["button[data-copy]", copy ? [button] : []]]);
    const document = new Element({
        getElementById: id => ids.get(id) || null,
        createElement: () => new Element(),
        querySelectorAll: selector => selectors.get(selector) || [],
    });
    const window = new Element({entityMap: map});
    vm.runInNewContext(source, {
        window, document, location, Element, URL, URLSearchParams,
        navigator: {clipboard: {writeText: text => clipboard.push(text)}},
        requestAnimationFrame: fn => frames.push(fn),
        setTimeout: fn => timers.push(fn), clearTimeout() {}
    });
    return {window, document, location, redirects, status, toolbar, input, results, rows, groups,
        frames, button, timers, clipboard};
}

test("nested, encoded, root and retired fragments navigate on load and hash change", () => {
    const page = load("/synthesis/shapes/#Old%53hape", {
        OldShape: "../../shape-old.html", Current: "../../shape-current.html"
    });
    assert.deepEqual(page.redirects, ["https://cacontology.projectvic.org/shape-old.html"]);
    page.location.hash = "Current";
    page.window.listeners.hashchange();
    assert.equal(page.redirects[1], "https://cacontology.projectvic.org/shape-current.html");
    const root = load("/#nextStep", {nextStep: "prop-cacontologynextstep.html"});
    assert.equal(root.redirects[0], "https://cacontology.projectvic.org/prop-cacontologynextstep.html");
});

test("unknown fragments are explained, real page anchors keep their native behavior", () => {
    for (const hash of ["missing", "%zz", "constructor", "toString"]) {
        const page = load("/hotlines/#" + hash, {});
        assert.deepEqual(page.redirects, []);
        assert.equal(page.status.hidden, false);
        assert.match(page.status.textContent, /did not match/);
        page.location.hash = "main";
        page.window.listeners.hashchange();
        assert.equal(page.status.hidden, true);
    }
    assert.equal(load("/#root-terms", {}).status.hidden, true);
});

test("fragment destinations must be same-origin HTML pages", () => {
    for (const target of ["//elsewhere.example/test.html", "data:text/plain,test.html",
        "/index.html", "other.html#more", "more.html?preview=1", "data.ttl", null]) {
        assert.deepEqual(load("/index.html#Test", {Test: target}).redirects, []);
    }
});

test("search uses query prefill, matches multiple words and batches input per frame", () => {
    const page = load("/?q=LEA", {}, {search: true});
    assert.equal(page.toolbar.hidden, false);
    assert.deepEqual(page.rows.map(row => row.hidden), [true, false]);
    page.input.value = "Conf";
    page.input.listeners.input();
    page.input.value = "confirmed csam";
    page.input.listeners.input();
    assert.equal(page.frames.length, 1);
    page.frames.shift()();
    assert.deepEqual(page.rows.map(row => row.hidden), [false, true]);
    assert.deepEqual(page.groups.map(group => group.hidden), [false, true]);
    assert.equal(page.results.textContent, "1 of 2");
});

test("slash focuses search outside edit fields, Escape clears results and blurs", () => {
    const {input, document, results} = load("/?q=missing", {}, {search: true});
    const key = (target, overrides = {}) =>
        document.listeners.keydown({target, key: "/", preventDefault() {}, ...overrides});
    key({});
    key(input);
    key(new Element({isContentEditable: true}));
    key(new Element(), {ctrlKey: true});
    assert.equal(input.focused, undefined);
    key(new Element());
    assert.equal(input.focused, true);
    assert.equal(input.selected, true);
    input.listeners.keydown({key: "Escape", preventDefault() {}});
    assert.equal(input.value, "");
    assert.equal(input.focused, false);
    assert.equal(results.textContent, "2 of 2");
});

test("copy status is announced separately from button label", async () => {
    const {button, clipboard, timers} = load("/hotlines/", {}, {copy: true});
    assert.equal(button.hidden, false);
    await button.listeners.click();
    assert.deepEqual(clipboard, ["https://cacontology.projectvic.org/hotlines/"]);
    assert.equal(button["aria-live"], undefined);
    assert.equal(button.sibling["aria-live"], "polite");
    assert.match(button.sibling.textContent, /copied/);
    timers.shift()();
    assert.equal(button.textContent, "Copy link");
    assert.equal(button.sibling.textContent, "");
});
