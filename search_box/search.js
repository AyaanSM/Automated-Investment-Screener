// The search in the top bar. See search_box.py for what it does and what it is sent.

const MOST_RESULTS = 8;
const MOST_REMEMBERED = 8;

const same = (one, other) => one[0] === other[0] && one[1] === other[1];

function remembered(place) {
    try {
        const saved = JSON.parse(window.localStorage.getItem(place));
        return Array.isArray(saved) ? saved.filter(Array.isArray) : [];
    } catch (error) {
        return []; // private windows can refuse storage, and a visitor can edit what is stored
    }
}

function remember(place, list) {
    try {
        window.localStorage.setItem(place, JSON.stringify(list));
    } catch (error) {
        // The search still works, it just won't remember.
    }
}

// Lower is better: the ticker itself, how a ticker starts, how the name starts, a word in it, then anywhere.
function rank([kind, key, label], text) {
    const name = label.toLowerCase();
    if (kind === "stock") {
        const ticker = key.toLowerCase();
        if (ticker === text) return 0;
        if (name.startsWith(text, ticker.length + 2)) return 1;
        if (ticker.startsWith(text)) return 2;
    } else if (name.startsWith(text)) return 1;
    const at = name.indexOf(text);
    if (at < 0) return -1;
    return /[\s(&-]/.test(name[at - 1] ?? " ") ? 3 : 4;
}

function find(options, typed) {
    const text = typed.trim().toLowerCase();
    if (!text) return [];
    return options
        .map((option) => [rank(option, text), option])
        .filter(([place]) => place >= 0)
        .sort((one, other) => one[0] - other[0]) // keeps the order of options that rank the same
        .slice(0, MOST_RESULTS)
        .map(([, option]) => option);
}

function build(root) {
    const input = root.querySelector("input");
    const panel = root.querySelector(".panel");
    const head = root.querySelector(".head");
    const list = root.querySelector("ul");
    const nothing = root.querySelector(".nothing");
    const box = { data: null, pick: null };
    let shown = [];
    let active = -1;

    const close = () => {
        panel.hidden = true;
        active = -1;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
    };

    const mark = (index) => {
        active = index;
        [...list.children].forEach((row, at) => row.setAttribute("aria-selected", String(at === index)));
        if (index < 0) input.removeAttribute("aria-activedescendant");
        else input.setAttribute("aria-activedescendant", list.children[index].id);
    };

    const show = () => {
        const typing = input.value.trim() !== "";
        const { options, place, kinds } = box.data;
        // A remembered stock or screen that has since left the app is passed over
        shown = typing
            ? find(options, input.value)
            : remembered(place).map((past) => options.find((option) => same(option, past))).filter(Boolean);
        if (!typing && !shown.length) return close(); // a first visit: an empty box and nothing under it
        head.hidden = typing;
        nothing.hidden = shown.length > 0;
        list.hidden = shown.length === 0;
        list.replaceChildren(...shown.map(([kind, , label], at) => {
            const row = document.createElement("li");
            row.id = `found-${at}`;
            row.setAttribute("role", "option");
            const name = document.createElement("span");
            name.textContent = label;
            const what = document.createElement("small");
            what.textContent = kinds[kind];
            row.append(name, what);
            row.addEventListener("pointermove", () => active !== at && mark(at));
            row.addEventListener("click", () => choose(shown[at]));
            return row;
        }));
        panel.hidden = false;
        input.setAttribute("aria-expanded", "true");
        mark(typing && shown.length ? 0 : -1);
    };

    const choose = ([kind, key]) => {
        const { place } = box.data;
        const past = remembered(place).filter((item) => !same(item, [kind, key]));
        remember(place, [[kind, key], ...past].slice(0, MOST_REMEMBERED));
        input.value = "";
        close();
        input.blur();
        box.pick([kind, key]);
    };

    input.addEventListener("input", show);
    input.addEventListener("focus", show);
    input.addEventListener("click", () => panel.hidden && show());
    input.addEventListener("blur", close);
    // Pressing inside the panel must not take the focus, or it would close before the click arrives
    panel.addEventListener("pointerdown", (event) => event.preventDefault());
    panel.addEventListener("mousedown", (event) => event.preventDefault());
    root.querySelector("button").addEventListener("click", () => {
        remember(box.data.place, []);
        close();
    });
    input.addEventListener("keydown", (event) => {
        if (event.isComposing) return;
        if (event.key === "Escape") {
            if (panel.hidden) input.value = "";
            close();
        } else if (event.key === "Enter") {
            if (active >= 0) choose(shown[active]);
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (panel.hidden) show();
            else if (shown.length) {
                const step = event.key === "ArrowDown" ? 1 : -1;
                mark(active < 0 && step < 0 ? shown.length - 1 : (active + step + shown.length) % shown.length);
            }
        }
    });
    return box;
}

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

const boxes = new WeakMap();

export default function ({ data, parentElement, setTriggerValue }) {
    const root = parentElement.querySelector(".search");
    if (!boxes.has(root)) boxes.set(root, build(root));
    const box = boxes.get(root);
    box.data = data;
    followScroll();
    box.pick = (found) => setTriggerValue("found", found);
}
