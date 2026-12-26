// The pages other than Home and the stocks. pages.py has run every common press ahead and saved what it shows, so a press
// only fetches a small file. Everything else, such as an own rule or a holding, is worked out by runner.js in this browser.
//
// What the page starts with is in window.offherdPage: {address, params, ways, personal}. ways maps a press to the file with its result,
// or to an address. personal names what a visitor's browser may hold that changes the page.

const page = window.offherdPage, site = window.offherdSite;
const $ = (find, from = document) => from.querySelector(find);
const all = (find, from = document) => [...from.querySelectorAll(find)];
const main = $("#page");
const PREFIX = "offherd:";
const FOR_THE_CHART = /^(chart|watched)/; // the chart keeps its own settings, and Python has no use for them
const READY_AFTER = 1500; // ms after the page has loaded, so that Python's download never competes with the page's own

let tools; // what site.js lends: drawChart, load, whenNear, failed, startTabs, startLists
let presses = []; // since the address was opened, for Python to repeat if it has not followed along
let ways = page.ways;
const where = {}; // start holds what the address asks for, if it has no file of its own
let quiet = false;
let shownAs = page.own; // the file with what is on the screen, if live.py draws it again during the day. "python" if the browser drew it
let turn = 0; // the newest press. An answer to an older one comes too late.

// ---------------------------------------------------------------- what the browser keeps for the pages

function kept() {
    const found = {};
    try {
        for (const name of Object.keys(localStorage)) if (name.startsWith(PREFIX) && !FOR_THE_CHART.test(name.slice(PREFIX.length))) found[name.slice(PREFIX.length)] = localStorage.getItem(name);
    } catch { /* a private window can refuse */ }
    return found;
}

function keep(told) {
    try {
        for (const [name, value] of Object.entries(told ?? {})) value === null ? localStorage.removeItem(PREFIX + name) : localStorage.setItem(PREFIX + name, value);
    } catch { /* then it holds for this page only */ }
}

// Whether this browser holds something that the page is about, such as a portfolio. The finished files don't know of it.
const isOwn = () => page.personal.some((name) => name in kept());

// ---------------------------------------------------------------- Python in the background

let worker = null, last = 0;
const waiting = new Map();
const made = new Map(); // files that Python made here, by the address that a page knows them by

function startPython() {
    if (worker) return;
    worker = new Worker(site.runner, { type: "module" });
    worker.onmessage = ({ data }) => {
        if (data.state === "failed") { for (const { no } of waiting.values()) no(new Error(data.error)); worker = null; waiting.clear(); return; }
        const asked = waiting.get(data.id);
        if (!asked) return;
        waiting.delete(data.id);
        data.error ? asked.no(new Error(data.error)) : asked.yes(JSON.parse(data.answer));
    };
    worker.postMessage({ settings: site.engine });
}

let followed = null; // the presses that Python has seen, so that it only has to run the newest one

async function ask(newest, prices = false) {
    startPython();
    const again = newest && followed === JSON.stringify([where.start ?? page.params, presses.slice(0, -1)]);
    const mark = JSON.stringify([where.start ?? page.params, presses]);
    const request = { address: page.address, params: where.start ?? page.params, presses: again ? presses.slice(-1) : presses, again, kept: kept(), phone: innerWidth <= 640, prices };
    followed = null;
    const answer = await new Promise((yes, no) => {
        waiting.set(++last, { yes, no });
        worker.postMessage({ id: last, request });
    });
    followed = mark;
    for (const [address, data] of Object.entries(answer.made ?? {})) {
        const kind = address.endsWith(".json") ? "application/json" : address.endsWith(".html") ? "text/html" : "application/octet-stream";
        if (!made.has(address)) made.set(address, URL.createObjectURL(new Blob([Uint8Array.from(atob(data), (letter) => letter.charCodeAt(0))], { type: kind })));
    }
    return answer;
}

const file = (address) => made.get(address) ?? address;

// The text in a file that packed() in writing.py wrote. Some hosts unpack such files themselves
async function unpacked(address) {
    const answer = await fetch(file(address));
    if (!answer.ok) throw new Error(`${address}: ${answer.status}`);
    const data = await answer.arrayBuffer(), [first, second] = new Uint8Array(data);
    return new Response(first === 0x1f && second === 0x8b ? new Blob([data]).stream().pipeThrough(new DecompressionStream("gzip")) : data).text();
}

const piece = (name) => unpacked(`${site.base}/pieces/${name}.gz`).then(JSON.parse, () => null);

// ---------------------------------------------------------------- a press

const busy = (on) => { busy.on = on; clearTimeout(busy.timer); if (on) busy.timer = setTimeout(() => document.documentElement.toggleAttribute("data-busy", true), 120); else document.documentElement.removeAttribute("data-busy"); };

async function press(name, sent = null) {
    const mine = ++turn, way = ways[`${name} ${JSON.stringify(sent)}`];
    if (way?.startsWith("/") || way?.startsWith("http")) { location.href = way; return; }
    presses.push([name, sent]);
    busy(true);
    try {
        const ready = way && !isOwn() && self.DecompressionStream;
        const found = ready ? await piece(way) : null, shown = found ?? await ask(true); // a piece can be gone after a new build
        if (mine !== turn) return;
        if (shown.go) { location.href = shown.go; return; }
        arrive(shown);
        put(shown);
        shownAs = found ? way : "python";
        remember(shown);
    } catch (error) {
        console.error(error);
        presses.pop();
        if (mine === turn) say("That didn't load. Check your connection and try again.");
    } finally {
        if (mine === turn) busy(false);
    }
}

// Only the presses from the first screen of an address are known ahead. A press can lead to another address, though, and that has its own.
function arrive(shown) {
    ways = shown.start?.ways ?? {};
    if (!shown.start) return;
    Object.assign(page, shown.start);
    presses = [];
    followed = null;
    delete where.start;
}

// The address follows what is on the screen, so that Back and a copied link both work
function remember(shown) {
    const link = shown.link.startsWith("/") ? shown.link : location.pathname + location.search;
    const entry = entryOf(shown.html, link);
    link === location.pathname + location.search ? history.replaceState(entry, "") : history.pushState(entry, "", link);
}

const entryOf = (html, link) => ({ presses: [...presses], ways, page: { ...page }, start: where.start, shownAs, shown: { html, link } });

addEventListener("popstate", ({ state }) => {
    if (!state?.shown) return location.reload();
    turn += 1;
    Object.assign(page, state.page);
    [presses, ways, where.start, followed, shownAs] = [[...state.presses], state.ways, state.start, null, state.shownAs];
    put(state.shown);
});

// ---------------------------------------------------------------- new prices during the day

// Something that a new version of the page would take away from the visitor's hands
const inUse = () => busy.on || $("dialog[open], [data-testid=stPopoverButton][aria-expanded=true], .finder ul:not([hidden]), th[aria-sort]", main) || !getSelection().isCollapsed
    || document.activeElement?.matches("#page :is(input, textarea)") || all(".stDataFrame", main).some((table) => table.scrollTop > 0);

async function freshen() {
    if (inUse()) return;
    const mine = turn, live = shownAs?.startsWith("live-");
    if (!live && !(shownAs === "python" && page.personal.length)) return;
    const shown = live ? await piece(shownAs) : await ask(false, true);
    if (!shown) return; // the host has nothing newer than this page
    if (mine !== turn || inUse() || shown.go || shown.html === freshen.last) return;
    freshen.last = shown.html;
    if (live) arrive(shown);
    put(shown);
    history.replaceState(entryOf(shown.html, location.pathname + location.search), "");
}

function say(text) {
    const box = document.createElement("div");
    box.className = "toast";
    box.setAttribute("role", "status");
    box.textContent = text;
    document.body.append(box);
    setTimeout(() => box.remove(), 5000);
}

// ---------------------------------------------------------------- putting it on the screen

const chartOf = (box) => $("script", box)?.textContent ?? box.chart;
const charts = '[data-part="offherd_chart"]';

function put(shown) {
    const next = document.createElement("template");
    next.innerHTML = shown.html;
    if (shown.styles) {
        const sheet = $("#more-styles") ?? document.head.appendChild(Object.assign(document.createElement("style"), { id: "more-styles" }));
        sheet.textContent = shown.styles;
    }
    // A chart that stays on the page keeps its zoom, and one that changes doesn't flicker
    const old = new Map(all(charts, main).map((box) => [box.dataset.id ?? box.closest("[class*=st-key-]")?.className, box]));
    const changed = [];
    for (const box of all(charts, next.content)) {
        const before = old.get(box.dataset.id ?? box.closest("[class*=st-key-]")?.className);
        if (!before?.shadowRoot) continue;
        const chart = chartOf(box);
        if (chart !== before.chart) changed.push([before, chart]);
        before.chart = chart;
        box.replaceWith(before);
    }
    const open = all("details[open] > summary", main).map((title) => title.textContent);
    const names = (tabs) => $('[role="tablist"]', tabs).textContent;
    const picked = new Map(all('[data-testid="stTabs"][data-picked]', main).map((tabs) => [names(tabs), all('[role="tab"]', tabs).findIndex((tab) => tab.ariaSelected === "true")]));
    const popovers = () => all('[data-testid="stPopoverButton"]', main), opened = popovers().findIndex((button) => button.getAttribute("aria-expanded") === "true");
    const place = popovers()[opened]?.closest("[class*=st-key-]")?.className;
    const focused = document.activeElement?.closest("#page [data-id]"), at = document.activeElement?.dataset?.at;
    const typed = document.activeElement?.matches("#page input") ? document.activeElement.selectionStart : null;
    main.style.minHeight = `${main.offsetHeight}px`; // so that the page doesn't jump up while its lower part is replaced
    main.replaceChildren(next.content);
    all("details:not([open])", main).forEach((part) => { if (open.includes($("summary", part)?.textContent)) part.open = true; });
    requestAnimationFrame(() => requestAnimationFrame(() => { main.style.minHeight = ""; }));
    wire();
    for (const tabs of all('[data-testid="stTabs"]', main)) if (picked.has(names(tabs))) all('[role="tab"]', tabs)[picked.get(names(tabs))].click();
    if (opened >= 0 && popovers()[opened]?.closest("[class*=st-key-]")?.className === place) popovers()[opened].click();
    for (const [box, chart] of changed) draw(box, JSON.parse(chart));
    if (focused) {
        const again = $(`[data-id="${CSS.escape(focused.dataset.id)}"]${at === undefined ? "" : `[data-at="${at}"]`}`, main);
        const field = again?.matches("input, select, button, textarea") ? again : again && $("input", again);
        quiet = true; // a list to search in opens when a visitor turns to it, and not now
        field?.focus({ preventScroll: true });
        quiet = false;
        if (typed !== null && field?.type === "text") field.setSelectionRange(typed, typed);
    }
    keep(shown.told);
    (shown.messages ?? []).forEach(say);
}

function draw(box, chart) {
    box.chart ??= JSON.stringify(chart);
    const pick = box.dataset.id && (chart.options.search || chart.options.choices) ? (symbol) => press(box.dataset.id, { symbol }) : () => {};
    const compare = box.dataset.id && chart.options.choose ? (symbols) => press(box.dataset.id, { compare: symbols }) : null;
    tools.drawChart(box, chart, { pick, compare }).catch(tools.failed(box));
}

const styleOf = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const resolved = (text) => text.replace(/var\((--[\w-]+)\)/g, (_, name) => styleOf(name));

async function figure(box) {
    const text = box.text ??= $("script", box).textContent;
    const plotly = await library();
    const { data, layout } = JSON.parse(resolved(text));
    data.forEach((line) => { if (line.type === "scattergl") line.type = "scatter"; });
    const plain = (from, more) => ({ ...more, ...from });
    const ink = styleOf("--c-ink"), muted = styleOf("--c-muted"), grid = styleOf("--c-line");
    const axis = { gridcolor: grid, zerolinecolor: grid, linecolor: grid, tickfont: { color: muted, size: 13 }, title: { font: { color: muted, size: 13 } }, automargin: true };
    const axes = Object.fromEntries(["xaxis", "yaxis"].map((name) => [name, { ...axis, ...layout[name], tickfont: { ...axis.tickfont, ...layout[name]?.tickfont }, title: plain(layout[name]?.title, axis.title) }]));
    delete layout.template;
    if (!box.place) {
        box.replaceChildren(box.place = document.createElement("div"));
        box.place.style.height = "100%";
    }
    plotly.react(box.place, data, {
        ...layout, ...axes, autosize: true, width: undefined, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: layout.plot_bgcolor ?? "rgba(0,0,0,0)", font: { family: "Inter, sans-serif", color: ink, size: 13, ...layout.font },
        margin: { t: 20, r: 0, b: 0, l: 0, pad: 0, ...layout.margin }, hoverlabel: { bgcolor: styleOf("--c-surface"), bordercolor: grid, font: { color: ink, family: "Inter, sans-serif", size: 13 }, ...layout.hoverlabel }, dragmode: false,
    }, { displayModeBar: false, responsive: true, scrollZoom: false });
}

let loading = null;
const library = () => loading ??= new Promise((yes, no) => {
    const tag = Object.assign(document.createElement("script"), { src: site.plotly, onload: () => yes(window.Plotly), onerror: () => { loading = null; no(new Error("plotly")); } });
    document.head.append(tag);
});

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => all(".stPlotlyChart", main).forEach((box) => box.place && figure(box)));

// Every part of the page that has code of its own. Runs again for each piece, and leaves alone what it has done before.
function wire() {
    tools.startTabs(main);
    if (innerWidth > 640) all(".fold > details", main).forEach((part) => { part.open = true; });
    for (const box of all(charts, main)) {
        if (box.wired) continue;
        box.wired = true;
        tools.whenNear(box, () => draw(box, JSON.parse(box.chart = chartOf(box))));
    }
    for (const box of all(".stPlotlyChart", main)) tools.whenNear(box, () => figure(box).catch(console.error));
    if ($('[data-part="offherd_market_rows"]', main)) tools.startLists(main, (symbol, part) => press(part.dataset.id, { pick: symbol }));
    for (const part of all('[data-part="offherd_pulse_rows"]', main)) part.onclick = (event) => { const row = event.target.closest("[data-key]"); if (row) press(part.dataset.id, { pick: row.dataset.key }); };
    for (const part of all('[data-part="offherd_ticker_picker"], [data-part="offherd_picture_reader"]', main)) startPart(part);
    for (const window of all("dialog", main)) if (!window.open) window.showModal();
    for (const table of all(".stDataFrame", main)) startTable(table);
    for (const link of all('a[href*="/files/"]', main)) if (made.has(link.getAttribute("href"))) link.href = made.get(link.getAttribute("href"));
    for (const row of all(":is(.st-key-mk_views, .st-key-mk_parts) [role=radiogroup]", main)) {
        const chosen = $("[aria-checked=true]", row);
        if (chosen) row.scrollLeft = chosen.offsetLeft - (row.clientWidth - chosen.offsetWidth) / 2;
    }
}

async function startPart(part) {
    if (part.wired) return;
    part.wired = true;
    const root = part.shadowRoot ?? part.attachShadow({ mode: "open" }), shape = $("template", part);
    if (!root.childElementCount && shape) root.append(shape.content.cloneNode(true)); // a browser only does this by itself for a whole page
    const data = JSON.parse($("script", part).textContent);
    if (typeof data.options === "string") data.options = await tools.load(file(data.options));
    const { default: run } = await import(site.code[part.dataset.part.replace("offherd_", "")]);
    const send = (name, value) => press(part.dataset.id, { [name]: value });
    run({ data, parentElement: root, setTriggerValue: send, setStateValue: send });
}

// ---------------------------------------------------------------- tables

function startTable(box) {
    if (box.wired) return;
    box.wired = true;
    const body = $("tbody", box);
    const rest = async () => {
        if (!box.dataset.more) return;
        const address = box.dataset.more;
        delete box.dataset.more;
        const text = await unpacked(address).catch(() => null);
        if (text === null) box.dataset.more = address; else body.insertAdjacentHTML("beforeend", text);
    };
    box.addEventListener("scroll", () => { if (box.scrollTop + box.clientHeight * 3 > box.scrollHeight) rest(); }, { passive: true });
    $("thead", box).addEventListener("click", async (event) => {
        const head = event.target.closest("th");
        if (!head) return;
        await rest();
        const at = [...head.parentElement.children].indexOf(head), down = head.getAttribute("aria-sort") !== "descending";
        const value = (row) => { const cell = row.children[at]; const text = cell.dataset.v ?? cell.textContent.trim(); return text === "" || text === "n/a" ? null : text !== "" && !isNaN(text) ? Number(text) : text; };
        const rows = [...body.children].map((row) => [value(row), row]).sort(([a], [b]) => {
            if (a === null || b === null) return (a === null) - (b === null);
            const order = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b));
            return down ? -order : order;
        });
        body.append(...rows.map(([, row]) => row));
        all("th", head.parentElement).forEach((one) => one.removeAttribute("aria-sort"));
        head.setAttribute("aria-sort", down ? "descending" : "ascending");
        box.scrollTop = 0;
    });
}

// ---------------------------------------------------------------- controls. One listener for all, as the page is replaced under them

const numbers = (box) => { const found = all("input", box).map((field) => Number(field.value)).sort((a, b) => a - b); return found.length > 1 ? found : found[0]; };

main.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button || button.disabled) return;
    if (button.matches("[data-close]")) return button.closest("dialog").close();
    if (button.matches("[data-drop]")) return pickIn(button.closest(".finder"), Number(button.dataset.drop), false);
    if (button.matches("[data-add], [data-remove]")) return editTable(button);
    if (!button.dataset.id) return;
    if (button.dataset.at === undefined) return press(button.dataset.id);
    if (button.closest("[role=radiogroup]") && button.getAttribute("aria-checked") !== "true") // shown at once, whatever the answer takes
        all("button", button.parentElement).forEach((one) => one.setAttribute("aria-checked", one === button));
    press(button.dataset.id, Number(button.dataset.at));
});

main.addEventListener("change", async ({ target }) => {
    const { id } = target.dataset;
    if (target.closest(".finder")) return;
    if (target.closest(".stDataEditor")) return editTable(target);
    if (target.closest(".range")) return press(target.closest(".range").dataset.id, numbers(target.closest(".range")));
    if (target.closest(".choices")) {
        const box = target.closest(".choices");
        return press(box.dataset.id, all("input", box).flatMap((field, at) => (field.checked ? [at] : [])));
    }
    if (!id) return;
    if (target.type === "file") {
        const chosen = target.files[0];
        if (chosen) press(id, { name: chosen.name, bytes: [...new Uint8Array(await chosen.arrayBuffer())] });
    } else if (target.type === "checkbox") press(id, target.checked);
    else if (target.type === "radio") press(id, Number(target.dataset.at));
    else if (target.type === "number") press(id, target.value === "" ? null : Number(target.value));
    else if (target.matches("select")) press(id, target.value === "" ? null : Number(target.value));
    else press(id, target.value);
});

// The number beside a slider follows the finger, and the page follows once it is let go
main.addEventListener("input", ({ target }) => {
    const box = target.closest(".range");
    if (box) {
        const write = (number) => box.dataset.format.replace(/%([+-]?)(,?)(?:\.(\d+))?([dfg%])/g, (_, sign, commas, digits, kind) => (kind === "%" ? "%"
            : (sign === "+" && number >= 0 ? "+" : "") + number.toLocaleString("en-US", { useGrouping: commas === ",", minimumFractionDigits: kind === "f" ? Number(digits ?? 6) : 0, maximumFractionDigits: kind === "d" ? 0 : Number(digits ?? 6) })));
        $("output", box.parentElement).textContent = [numbers(box)].flat().map(write).join(" – ");
    } else if (target.closest(".finder")) search(target.closest(".finder"));
});

// ---------------------------------------------------------------- a long list to search in

const picks = (box) => all("[data-drop]", box).map((tag) => Number(tag.dataset.drop));

function pickIn(box, at, add = true) {
    const single = box.dataset.most === "1", now = picks(box);
    if (single) return press(box.dataset.id, add ? at : null);
    press(box.dataset.id, add ? [...now.filter((one) => one !== at), at] : now.filter((one) => one !== at));
}

async function search(box) {
    const field = $("input", box), list = $("ul", box), names = await tools.load(file(box.dataset.names)), chosen = new Set(picks(box));
    const text = field.value.trim().toLowerCase();
    const score = (name) => { const low = name.toLowerCase(); return low === text || low.startsWith(`${text},`) || low.startsWith(`${text} `) ? 0 : low.startsWith(text) ? 1 : low.includes(` ${text}`) ? 2 : low.includes(text) ? 3 : 9; };
    const found = names.map((name, at) => [text ? score(name) : 0, at, name]).filter(([order, at]) => order < 9 && !chosen.has(at)).sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, 40);
    list.replaceChildren(...found.map(([, at, name], place) => Object.assign(document.createElement("li"), { textContent: name, id: `${box.dataset.id}-${place}` })));
    [...list.children].forEach((line, place) => { line.dataset.pick = found[place][1]; line.setAttribute("role", "option"); });
    if (!found.length) list.append(Object.assign(document.createElement("li"), { textContent: "Nothing matches", className: "none" }));
    list.hidden = false;
    field.setAttribute("aria-expanded", "true");
}

const closeLists = (but) => all(".finder ul:not([hidden])", main).forEach((list) => { if (list.parentElement !== but) { list.hidden = true; $("input", list.parentElement).setAttribute("aria-expanded", "false"); } });
main.addEventListener("focusin", ({ target }) => { if (!quiet && target.matches(".finder input")) search(target.closest(".finder")).catch(console.error); });
document.addEventListener("pointerdown", ({ target }) => closeLists(target.closest?.(".finder")));
main.addEventListener("pointerdown", (event) => {
    const line = event.target.closest(".finder li[data-pick]");
    if (!line) return;
    event.preventDefault();
});
main.addEventListener("click", ({ target }) => {
    const line = target.closest(".finder li[data-pick]");
    if (line) { const box = line.closest(".finder"); closeLists(); $("input", box).value = ""; pickIn(box, Number(line.dataset.pick)); }
});
main.addEventListener("keydown", (event) => {
    const box = event.target.closest(".finder");
    if (!box) {
        if (event.key === "Enter" && event.target.matches("input[type=text], input[type=number]")) event.target.blur();
        return;
    }
    const lines = all("li[data-pick]", box), at = lines.findIndex((line) => line.ariaSelected === "true");
    const move = (to) => { event.preventDefault(); lines.forEach((line, place) => { line.ariaSelected = place === to; }); lines[to]?.scrollIntoView({ block: "nearest" }); event.target.setAttribute("aria-activedescendant", lines[to]?.id ?? ""); };
    if (event.key === "ArrowDown") move(Math.min(at + 1, lines.length - 1));
    else if (event.key === "ArrowUp") move(Math.max(at - 1, 0));
    else if (event.key === "Enter") (lines[at] ?? lines[0])?.click();
    else if (event.key === "Escape") closeLists();
    else if (event.key === "Backspace" && !event.target.value) $("[data-drop]:last-of-type", box)?.click();
});

// ---------------------------------------------------------------- a table to type in

function editTable(part) {
    const box = part.closest("[data-changes]"), changes = { edited_rows: {}, added_rows: [], deleted_rows: [], ...JSON.parse(box.dataset.changes) };
    if (part.matches("[data-add]")) changes.added_rows.push({});
    const shown = part.dataset.remove ?? part.dataset.row, usual = shown === undefined ? 0 : Number(shown);
    // Rows count as in the table that the page file gave, then the added ones
    const kept = all("tbody tr", box).length - changes.added_rows.length + (part.matches("[data-add]") ? 1 : 0);
    const added = usual - kept;
    let original = usual;
    for (const gone of [...changes.deleted_rows].sort((a, b) => a - b)) if (gone <= original) original += 1;
    if (part.matches("[data-remove]")) added >= 0 ? changes.added_rows.splice(added, 1) : changes.deleted_rows.push(original);
    if (part.matches("input")) {
        const value = part.type === "number" ? (part.value === "" ? null : Number(part.value)) : part.value;
        if (added >= 0) changes.added_rows[added][part.dataset.column] = value;
        else changes.edited_rows[original] = { ...changes.edited_rows[original], [part.dataset.column]: value };
    }
    press(box.dataset.id, changes);
}

// ---------------------------------------------------------------- the start

const LAST_SEEN = `offherd-seen:${page.address}`; // the visitor's own version of a page, to show at once on the next visit

async function open(lent) {
    tools = lent;
    const asked = Object.fromEntries(new URLSearchParams(location.search));
    const other = Object.keys(asked).length > 0; // an address that has no file of its own
    if (other) where.start = asked;
    const mine = isOwn();
    if (mine && !other) {
        const before = (() => { try { return localStorage.getItem(LAST_SEEN); } catch { return null; } })();
        if (before) put({ html: before });
    }
    if (!mine && !other) wire();
    if (!other && !mine) history.replaceState(entryOf(main.innerHTML, location.pathname + location.search), "");
    if (other || mine) {
        busy(true);
        try {
            const shown = await ask(false);
            if (shown.go) { location.replace(shown.go); return; }
            if (turn === 0) { ways = {}; shownAs = "python"; put(shown); history.replaceState(entryOf(shown.html, location.pathname + location.search), ""); }
        } catch (error) {
            console.error(error);
            wire();
            say("Part of this page didn't load. Open it again to retry.");
        }
        busy(false);
    }
    document.documentElement.removeAttribute("data-waiting");
    if (site.follow) tools.follow(freshen);
    if (page.personal.length) addEventListener("pagehide", () => { try { if (isOwn() && !other) localStorage.setItem(LAST_SEEN, main.innerHTML); } catch { /* it's only for speed */ } });
    // Python takes seconds to come, so it comes before somebody needs it: by itself on a computer, and on a phone, where 18 MB
    // are more, on a page made for typing or at the first touch of a control
    const early = () => startPython();
    main.addEventListener("pointerdown", ({ target }) => { if (target.closest("[data-id]")) early(); }, { once: true });
    main.addEventListener("focusin", ({ target }) => { if (target.closest("[data-id]")) early(); }, { once: true });
    if (!navigator.connection?.saveData && (matchMedia("(pointer: fine)").matches || $("[data-id]:is(input, textarea, .finder, .range)", main))) setTimeout(early, READY_AFTER);
}

export default open;
