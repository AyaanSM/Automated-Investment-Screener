// What the finished pages need in the browser. build.py writes everything else into the pages themselves.
//
// The search, the chart and the market lists are the same files that the Streamlit site uses. mount() gives them what
// Streamlit would: a place on the page, their data and a way to say what the visitor did.

const site = window.offherdSite;
const $ = (find, from = document) => from.querySelector(find);
const all = (find, from = document) => [...from.querySelectorAll(find)];
const fileName = (symbol) => symbol.replace(/[^A-Za-z0-9.-]/g, "_"); // as in build.py
const onPhone = () => innerWidth <= 640;

const loaded = new Map();
function load(address) { // each file once
    if (!loaded.has(address)) {
        loaded.set(address, fetch(address).then((answer) => {
            if (!answer.ok) throw new Error(`${address}: ${answer.status}`);
            return answer.json();
        }).catch((error) => {
            loaded.delete(address); // so that the next try can work
            throw error;
        }));
    }
    return loaded.get(address);
}

const saved = {
    read(name, other) {
        try { return JSON.parse(localStorage.getItem(`offherd:${name}`)) ?? other; } catch { return other; }
    },
    write(name, value) {
        try { localStorage.setItem(`offherd:${name}`, JSON.stringify(value)); } catch { /* a private window can refuse, and then it holds for this page only */ }
    },
};

function openStock(ticker, built = true) {
    location.href = built ? `${site.base}/stock/${ticker}` : `${site.live}/stock?stock=${encodeURIComponent(ticker)}`;
}

// ---------------------------------------------------------------- the search

const PAGES = { "Market Dashboard": "markets", "New listings": "listings", "Results and filings": "filings", "How it works": "methodology" };
const word = (text) => decodeURIComponent(text.replace(/\+/g, " ")).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
// The finished file of an address, as place() in writing.py names it, or the address itself for page.js to draw
function placeOf(link, places) {
    const [page, asked] = link.split("?");
    const file = asked ? [page, ...asked.split("&").map((part) => part.split("=").map(word).join("-"))].join("/") : page;
    return `${site.base}/${places.has(file) ? file : link}`;
}
const VIEWS = { "Build your own": "screener?view=build", "Scan match": "screener?view=match", "Smart Investors": "screener?kind=smart-investors", "Unusual options": "screener?kind=unusual-options", "Option strategies": "strategies?kind=options" };

async function startSearch() {
    const place = $('[data-part="offherd_search"]')?.shadowRoot;
    if (!place || place.started) return;
    place.started = true;
    const [data, { default: run }] = await Promise.all([load(site.search), import(site.code.search)]);
    const built = new Set(data.built), finished = new Set(data.places);
    run({ data, parentElement: place, setTriggerValue: (_, [kind, key]) => {
        if (kind === "stock") return openStock(key, built.has(key));
        const asked = encodeURIComponent(key);
        const places = { screen: `screener?scan=${asked}`, investor: `screener?investor=${asked}`, option: `strategies?kind=options&strategy=${asked}`, tool: VIEWS[key] ?? PAGES[key] ?? key.toLowerCase() };
        location.href = placeOf(places[kind], finished);
    } });
    if (place.activeElement) place.activeElement.dispatchEvent(new Event("focus")); // it was already in use
    if (place.activeElement?.value) place.activeElement.dispatchEvent(new Event("input"));
}

// ---------------------------------------------------------------- the chart

const night = matchMedia("(prefers-color-scheme: dark)");

const pricesOf = (symbol) => load(`${site.base}/prices/${fileName(symbol)}.json`);

// The same with every older day in front. Each list holds its first value and then the steps between values.
const whole = new Map();
function allPricesOf(symbol) {
    if (!whole.has(symbol)) {
        whole.set(symbol, (async () => {
            const recent = await pricesOf(symbol);
            if (!recent.older) return recent;
            const older = await load(`${site.base}/prices/${fileName(symbol)}.older.json`);
            const daily = Object.fromEntries(Object.entries(older).map(([key, steps]) => {
                const [first, ...rest] = recent.daily[key];
                return [key, [...steps, first - steps.reduce((sum, step) => sum + step, 0), ...rest]];
            }));
            return { ...recent, daily };
        })().catch((error) => {
            whole.delete(symbol);
            throw error;
        }));
    }
    return whole.get(symbol);
}

const idle = () => new Promise((done) => (window.requestIdleCallback ? requestIdleCallback(done, { timeout: 1500 }) : setTimeout(done, 300)));

// Draws the newest years first, and again with all of them once the browser has nothing else to do
async function drawChart(box, chart, { pick, compare = null, compared = chart.compare } = {}) {
    const wanted = box.wanted = Symbol("the newest request");
    box.again = () => drawChart(box, chart, { pick, compare, compared });
    const symbols = [chart.symbol, ...compared];
    const [shared, { default: run }, styles] = await Promise.all([load(site.shared), import(site.code.chart), box.shadowRoot ? null : fetch(site.chartStyles).then((answer) => answer.text())]);
    const draw = async (read, span) => {
        const [main, ...others] = await Promise.all([read(chart.symbol), ...compared.map((symbol) => read(symbol).catch(() => null))]);
        if (box.wanted !== wanted) return; // the visitor has picked something else since
        let root = box.shadowRoot;
        if (!root) {
            root = box.attachShadow({ mode: "open" });
            const sheet = document.createElement("style"), place = document.createElement("div");
            sheet.textContent = styles;
            root.append(sheet, place);
        }
        const closes = (bars) => bars && { t: bars.t, c: bars.c };
        const compare = {}, figures = {};
        compared.forEach((symbol, at) => {
            if (!others[at]) return;
            compare[symbol] = { daily: closes(others[at].daily), intraday: closes(others[at].intraday) };
            figures[symbol] = others[at].figures;
        });
        const data = {
            symbol: chart.symbol, daily: main.daily, intraday: main.intraday, names: shared.names, funds: shared.funds, brand: shared.brand, compare, options: chart.options,
            colors: shared[(night.matches ? "dark" : "light") + (chart.options.given ? "Many" : "")], stamp: [...symbols, night.matches, span, JSON.stringify(chart)].join(),
        };
        if (main.figures && !chart.options.given) data.figures = { ...figures, [chart.symbol]: main.figures, groups: shared.groups, measures: shared.measures };
        if (main.quote) window.offherdQuotes = { ...window.offherdQuotes, [chart.symbol]: main.quote };
        box.dataset.ready = "";
        run({ data, parentElement: root.lastChild, setTriggerValue: (name, value) => {
            if (name === "symbol") pick(value);
            if (name !== "compare" || !Array.isArray(value)) return;
            if (compare) compare(value);
            else drawChart(box, chart, { pick, compared: value.filter((symbol) => symbol in shared.names).slice(0, 4) });
        } });
    };
    // Values that the page worked out itself, such as what a portfolio was worth, come with the page
    if (chart.values) return draw(async (symbol) => (symbol === chart.symbol ? { daily: chart.values.daily } : chart.values.compare[symbol]), "own");
    // Somebody who chose a long range on an earlier visit gets it at once
    if (/"range":"(3Y|5Y|10Y|20Y|All)"/.test(JSON.stringify(saved.read("chart", "")))) return draw(allPricesOf, "all");
    await draw(pricesOf, "recent");
    if (!(await Promise.all(symbols.map((symbol) => pricesOf(symbol).then((prices) => prices.older, () => false)))).some(Boolean)) return;
    await idle();
    if (box.wanted !== wanted) return;
    await draw(allPricesOf, "all").catch(console.error); // the newest years are on the screen already
    // The chart counts its bars from the oldest one, so it has to find the start of its range again
    const { chartTool: tool } = box.shadowRoot.lastChild;
    const settle = () => box.wanted === wanted && tool.layout.range && !tool.moved && tool.showRange(tool.layout.range, false);
    settle();
    setTimeout(settle, 500); // the price scale only gives back room that it no longer needs after 0.4 seconds
}

night.addEventListener("change", () => all('[data-part="offherd_chart"]').forEach((box) => box.again?.()));

// Runs once the box is near the screen, so that a chart far down the page doesn't hold up what is on the screen
function whenNear(box, run) {
    const watch = new IntersectionObserver((seen) => {
        if (!seen.some((one) => one.isIntersecting)) return;
        watch.disconnect();
        run();
    }, { rootMargin: "1200px" });
    watch.observe(box);
}

const failed = (box) => (error) => {
    console.error(error);
    if (!box.shadowRoot) box.dataset.ready = "", box.textContent = "The chart didn't load. Check your connection and open the page again.";
};

// ---------------------------------------------------------------- Home: the markets

async function startLists(from, pick) {
    const { default: run } = await import(site.code.market_rows);
    for (const part of all('[data-part="offherd_market_rows"]', from)) {
        const box = $(".mb-box", part);
        run({ data: { html: box.innerHTML, chart: box.dataset.chart }, parentElement: part, setTriggerValue: (_, symbol) => pick(symbol, part) });
    }
}

function startMarkets() {
    const tabs = $(".st-key-tabs_home"), chart = $(".st-key-home_chart [data-part]");
    if (!tabs || !chart) return;
    const left = $('.st-key-explorer_home [data-testid="stColumn"] > .stVerticalBlock');
    const markets = () => load(`${site.base}/explorer.json`);
    let open = "us", picked = null;

    // A key of a tab opens its comparison, and a symbol shows that one alone
    const show = async (key) => {
        const { tabs: groups, picks, choices } = await markets();
        const tab = groups[key] ? key : picks[key]?.tab;
        if (!tab) return openStock(key); // the chart's own search found a company
        picked = groups[key] ? null : key;
        if (tab !== open || !picked) {
            open = tab;
            all("[data-value]", tabs).forEach((button) => button.setAttribute("aria-checked", button.dataset.value === tab));
            left.innerHTML = groups[tab].html;
            startLists(left, choose);
        }
        if (picked) {
            all(".mb-on", left).forEach((row) => { row.classList.remove("mb-on"); row.style.removeProperty("--mb-line"); });
            all("[aria-pressed]", left).forEach((button) => button.setAttribute("aria-pressed", button.dataset.symbol === picked));
            $(`[data-symbol="${CSS.escape(picked)}"]`, left)?.closest("td, tr").classList.add("mb-on");
        }
        const next = picked ? picks[picked].chart : groups[tab].chart;
        await drawChart(chart, { ...next, options: { ...next.options, choices } }, { pick: show });
        const place = chart.getBoundingClientRect();
        if (picked && place.top < 60 && innerWidth <= 900) chart.scrollIntoView({ behavior: "smooth", block: "start" }); // the list is far below the chart there
    };
    const choose = (symbol) => show(symbol === picked ? open : symbol).catch(failed(chart));
    tabs.addEventListener("click", (event) => {
        const button = event.target.closest("[data-value]");
        if (button) show(button.dataset.value).catch(failed(chart));
    });
    startLists(left, choose);
    const first = JSON.parse($("script", chart).textContent);
    drawChart(chart, first, { pick: (key) => show(key).catch(failed(chart)) }).catch(failed(chart));
}

// ---------------------------------------------------------------- a stock's page

function startCompany() {
    const nav = $(".co-nav");
    if (!nav) return;
    const ticker = decodeURIComponent(location.pathname.split("/").pop().replace(/\.html$/, "")).toUpperCase();
    const chart = $(".st-key-stock_chart [data-part]");
    if (chart) whenNear(chart, () => drawChart(chart, JSON.parse($("script", chart).textContent), { pick: (symbol) => symbol !== ticker && openStock(symbol) }).catch(failed(chart)));

    // The watchlist stays in this browser
    const watch = $(`[href="#watch"]`);
    const list = () => { const kept = saved.read("watchlist", []); return Array.isArray(kept) ? kept : []; };
    const label = () => {
        const on = list().includes(ticker);
        $("p", watch).textContent = on ? "On your watchlist" : "Add to watchlist";
        $(".icon", watch).textContent = on ? "bookmark_added" : "bookmark_add";
        watch.dataset.testid = on ? "stBaseButton-secondary" : "stBaseButton-primary";
        watch.setAttribute("aria-pressed", on);
    };
    if (watch) {
        watch.setAttribute("role", "button");
        watch.addEventListener("click", (event) => {
            event.preventDefault();
            const now = list();
            saved.write("watchlist", now.includes(ticker) ? now.filter((one) => one !== ticker) : [...now, ticker]);
            label();
        });
        label();
    }

    // Numbers that the visitor adds to the key numbers
    const grid = $(".co-ratios"), more = $("#more-numbers"), boxes = all(".choices input");
    if (grid && more) {
        const usual = grid.children.length, lines = [...more.content.children], most = Number($(".choices").dataset.most);
        const fill = () => {
            const wanted = boxes.filter((box) => box.checked);
            boxes.forEach((box) => { box.disabled = !box.checked && wanted.length >= most; });
            [...grid.children].slice(usual).forEach((line) => line.remove());
            grid.append(...wanted.map((box) => lines[boxes.indexOf(box)].cloneNode(true)));
            grid.style.setProperty("--wide", Math.ceil(grid.children.length / 4));
            grid.style.setProperty("--narrow", Math.ceil(grid.children.length / 2));
        };
        const kept = saved.read("ratios", []);
        boxes.forEach((box) => { box.checked = Array.isArray(kept) && kept.includes(box.value); });
        boxes.forEach((box) => box.addEventListener("change", () => { fill(); saved.write("ratios", boxes.filter((one) => one.checked).map((one) => one.value)); }));
        if (boxes.some((box) => box.checked)) fill();
    }

    // Every company of the industry in the table of peers
    const everyone = $(".st-key-co_all_peers input");
    if (everyone) {
        let few = null, many = null;
        everyone.checked = false; // a browser can remember it from an earlier visit
        everyone.addEventListener("change", async () => {
            few ??= $(".co-peers:not(.co-est)");
            if (!many && everyone.checked) {
                const place = document.createElement("div");
                place.innerHTML = await fetch(`${site.base}/peers/${fileName(ticker)}.html`).then((answer) => (answer.ok ? answer.text() : ""));
                many = place.firstElementChild;
            }
            if (many) (everyone.checked ? few : many).replaceWith(everyone.checked ? many : few);
        });
    }

    $(".st-key-co_bar .button")?.addEventListener("click", (event) => {
        if (!document.referrer.startsWith(location.origin + site.base) || history.length < 2) return;
        event.preventDefault();
        history.back();
    });
}

// ---------------------------------------------------------------- menus, tabs and the bar

function startMenus() {
    const buttons = () => all('[data-testid="stPopoverButton"]'); // page.js can put new ones in the page
    const set = (button, open) => { button.setAttribute("aria-expanded", open); button.nextElementSibling.hidden = !open; };
    const close = (but) => buttons().forEach((button) => button !== but && set(button, false));
    document.addEventListener("click", ({ target }) => {
        const button = target.closest('[data-testid="stPopoverButton"]');
        if (!button) return;
        close(button);
        const open = button.getAttribute("aria-expanded") !== "true";
        set(button, open);
        document.documentElement.toggleAttribute("data-menu", open && onPhone() && !!button.closest(".st-key-top_bar"));
    });
    document.addEventListener("pointerdown", (event) => event.target.closest(".stPopover") || close());
    document.addEventListener("keydown", (event) => {
        if (event.key !== "Escape") return;
        buttons().find((button) => button.getAttribute("aria-expanded") === "true")?.focus();
        close();
    });
    addEventListener("pageshow", () => close()); // Back can bring a page as it was left, with its menu open
}

function startTabs(from = document) {
    for (const box of all('[data-testid="stTabs"]', from)) {
        const tabs = all('[role="tab"]', box), panels = all('[role="tabpanel"]', box);
        const open = (at) => tabs.forEach((tab, i) => {
            tab.setAttribute("aria-selected", i === at);
            tab.tabIndex = i === at ? 0 : -1;
            panels[i].hidden = i !== at;
        });
        tabs.forEach((tab, at) => {
            tab.addEventListener("click", () => { open(at); box.dataset.picked = ""; });
            tab.addEventListener("keydown", (event) => {
                const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
                if (!step) return;
                const next = (at + step + tabs.length) % tabs.length;
                open(next);
                tabs[next].focus();
            });
        });
    }
}

// Tells the styles in look.py when someone is scrolling down, so that a phone can show more of the page
function followScroll() {
    let last = scrollY;
    addEventListener("scroll", () => {
        if (scrollY > 80 && Math.abs(scrollY - last) < 8) return; // a finger is never quite still
        document.documentElement.toggleAttribute("data-scrolled", scrollY > 80 && scrollY > last);
        last = scrollY;
    }, { passive: true });
}

function startCountry() {
    const pick = $(".st-key-country select");
    pick?.addEventListener("change", () => { if (pick.value !== "us") location.href = `${site.live}/?country=${pick.value}`; });
    addEventListener("pageshow", () => { if (pick) pick.value = "us"; });
}

startMenus();
startTabs();
followScroll();
startCountry();
if (window.offherdPage) import(site.page).then(({ default: open }) => open({ drawChart, load, whenNear, failed, startTabs, startLists })).catch(console.error);
else {
    startMarkets();
    startCompany();
}
// The list of 5,000 names is only needed once somebody turns to the search, or when the browser has nothing else to do
const search = $('[data-part="offherd_search"]');
if (search) {
    const start = () => startSearch().catch(console.error);
    search.addEventListener("focusin", start, { once: true });
    search.addEventListener("pointerenter", start, { once: true });
    addEventListener("load", () => setTimeout(start, 2500), { once: true });
}
