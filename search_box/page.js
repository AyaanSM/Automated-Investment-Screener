// What every page needs from the browser and Streamlit doesn't do. It travels with the search because the top bar is on
// every page. search_box.py puts this file before search.js.

// Tells the styles in look.py when someone is scrolling down through a page, so that a phone can show more of it.
function followScroll() {
    const page = document.querySelector('[data-testid="stMain"]');
    if (!page || page.dataset.followed) return;
    page.dataset.followed = "yes";
    let last = page.scrollTop;
    page.addEventListener("scroll", () => {
        const now = page.scrollTop;
        if (now > 80 && Math.abs(now - last) < 8) return; // a finger is never quite still
        document.documentElement.toggleAttribute("data-scrolled", now > 80 && now > last);
        last = now;
    }, { passive: true });
}

// Picking a page closes the menu. Streamlit leaves it open when the pick is another part of the same page.
function closeMenuOnPick() {
    document.addEventListener("click", (event) => {
        if (!event.target.closest?.(".st-key-menu a, .st-key-full_menu a")) return;
        setTimeout(() => document.querySelector(
            ':is(.st-key-more, .st-key-all_pages) [data-testid="stPopoverButton"][aria-expanded="true"]',
        )?.click());
    });
}

// A list or view that opens inside the same page starts at its top. Streamlit only sees to that between pages, so that a
// screen picked far down the gallery used to open somewhere in the middle.
function toTop() {
    document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);
}

function viewIn(search) {
    const asked = new URLSearchParams(search);
    return [asked.get("view"), asked.get("scan"), asked.get("kind"), asked.has("beat"), asked.get("investor"), asked.get("strategy"), asked.get("pulse")].join();
}

function showNewPortfolio() {
    document.addEventListener("click", (event) => {
        if (event.target.closest?.(".st-key-portfolio_save button")) toTop();
    });
}

// Makes one press of Back undo one step of the visitor. Streamlit adds steps that nobody took: a page that writes what it
// shows into its own address, such as the companies compared, and a page that is left first loses the part of its
// address that says which list was open, so that Back would lead to another list.
function keepBackHonest() {
    const history = window.history;
    const push = history.pushState.bind(history);
    const replace = history.replaceState.bind(history);
    let acted = false; // whether the visitor did something since the last change of address
    let cleared = null; // an address that just lost its end, until it is clear whether the page is being left

    const settle = () => { // it wasn't left, so losing the end was a step of its own, such as from one screen to all of them
        if (!cleared) return;
        const { was, now, timer } = cleared;
        clearTimeout(timer);
        cleared = null;
        replace({}, "", was);
        push({}, "", now);
    };
    const act = (event) => {
        if (!event.isTrusted) return;
        settle();
        acted = true;
    };
    for (const kind of ["pointerdown", "keydown"]) window.addEventListener(kind, act, true);
    window.addEventListener("popstate", () => {
        clearTimeout(cleared?.timer);
        cleared = null;
        acted = false;
    });

    history.pushState = (state, title, url) => {
        const { href, pathname, search } = window.location;
        const next = new URL(url ?? "", href);
        const stays = next.pathname === pathname;
        if (stays && next.search && viewIn(next.search) !== viewIn(search)) toTop();
        if (cleared) {
            clearTimeout(cleared.timer);
            replace({}, "", cleared.was);
            cleared = null;
            push(state, title, url);
        } else if (stays && (!acted || next.href === href)) {
            replace(state, title, url);
        } else if (stays && search && !next.search) {
            replace(state, title, url);
            cleared = { was: href, now: next.href, timer: setTimeout(settle, 4000) };
        } else {
            push(state, title, url);
        }
        acted = false;
    };
}

// A finger that moves over a drawing should scroll the page. Plotly holds on to every touch, to zoom, so it isn't told about
// them. A tap still shows the figures, because that arrives as a click.
function freeFingers() {
    window.addEventListener("touchstart", (event) => {
        if (event.target.closest?.(".js-plotly-plot")) event.stopImmediatePropagation();
    }, { capture: true, passive: true });
}

function lookAfterPage() {
    followScroll();
    const root = document.documentElement;
    if (root.dataset.lookedAfter) return;
    root.dataset.lookedAfter = "yes";
    closeMenuOnPick();
    showNewPortfolio();
    keepBackHonest();
    freeFingers();
}
