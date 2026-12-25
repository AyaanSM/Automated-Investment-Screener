// The search in the top bar. See search_box.py for what it does and what it is sent.

const MOST_RESULTS = 8;
const MOST_REMEMBERED = 8;
const FEW = 3;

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

// Without capitals and accents, so that Francois finds François
const plain = (text) => text.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

// Lower is better: the ticker itself, how a ticker starts, how the name starts, a word in it, then anywhere.
function rank([kind, key, label, also], text) {
    const name = plain(label);
    if (kind === "stock") {
        const ticker = key.toLowerCase();
        if (ticker === text) return 0;
        if (name.startsWith(text, ticker.length + 2)) return 1;
        if (ticker.startsWith(text)) return 2;
    } else if (name.startsWith(text)) return 1;
    const at = name.indexOf(text);
    if (at < 0) return also && plain(also).includes(text) ? 5 : -1;
    return /[\s(&-]/.test(name[at - 1] ?? " ") ? 3 : 4;
}

// How many letters to add, drop, change or swap with a neighbor to turn one word into another
function lettersApart(one, other) {
    let before = [], last = [...Array(other.length + 1).keys()];
    for (let i = 1; i <= one.length; i++) {
        const row = [i];
        for (let j = 1; j <= other.length; j++) {
            const same = one[i - 1] === other[j - 1];
            row[j] = Math.min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (same ? 0 : 1));
            if (i > 1 && j > 1 && one[i - 1] === other[j - 2] && one[i - 2] === other[j - 1]) row[j] = Math.min(row[j], before[j - 2] + 1);
        }
        before = last;
        last = row;
    }
    return last[other.length];
}

const inWords = (text) => plain(text).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
const optionWords = new WeakMap(); // kept, because every key press looks at thousands of names

// How far a misspelled search is from an option, or -1 if they have nothing to do with each other. Every word typed has
// to be close to some word of the option, in any order. A word can still be unfinished.
function distance(option, typed) {
    if (!optionWords.has(option)) optionWords.set(option, inWords(`${option[2]} ${option[3] ?? ""}`));
    let total = 0;
    for (const word of typed) {
        const most = word.length < 3 ? 0 : word.length < 4 ? (typed.length > 1 ? 1 : 0) : word.length < 5 ? 1 : word.length < 9 ? 2 : 3;
        let least = Infinity;
        for (const other of optionWords.get(option)) {
            const allowed = other[0] !== word[0] && word.length < 6 ? word.length - 4 : most; // a wrong first letter is rare in a short name
            if (Math.abs(other.length - word.length) <= allowed) {
                const whole = lettersApart(word, other);
                if (whole <= allowed) least = Math.min(least, whole);
            }
            if (other.length > word.length) {
                const start = lettersApart(word, other.slice(0, word.length));
                if (start <= allowed) least = Math.min(least, start + 0.5);
            }
        }
        if (least === Infinity) return -1;
        total += least;
    }
    return total;
}

const best = (options, measure) => options
    .map((option) => [measure(option), option])
    .filter(([place]) => place >= 0)
    .sort((one, other) => one[0] - other[0]) // keeps the order of options that rank the same
    .slice(0, MOST_RESULTS)
    .map(([, option]) => option);

// What matches the search, and whether that took guessing at the spelling
function find(options, typed) {
    const text = plain(typed.trim());
    if (!text) return { found: [], guessed: false };
    const exact = best(options, (option) => rank(option, text));
    const words = inWords(text);
    if (exact.length) { // Cohn is a stock, but it could also be meant for Steve Cohen
        const near = exact.length < FEW && !exact.some(([kind]) => kind === "investor")
            ? options.filter((option) => option[0] === "investor" && Math.abs(distance(option, words) - 0.75) < 0.5) : [];
        return { found: [...exact, ...near].slice(0, MOST_RESULTS), guessed: false };
    }
    return { found: words.length ? best(options, (option) => distance(option, words)) : [], guessed: true };
}

function build(root) {
    const input = root.querySelector("input");
    const panel = root.querySelector(".panel");
    const head = root.querySelector(".head");
    const title = head.querySelector("span");
    const clear = head.querySelector("button");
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
        const { options, place, kinds, first, missing } = box.data;
        const pick = (keys) => keys.map((key) => options.find((option) => same(option, key))).filter(Boolean);
        // A remembered stock or screen that has since left the app is passed over
        const past = typing ? [] : pick(remembered(place));
        const { found, guessed } = typing ? find(options, input.value) : { found: past.length ? past : pick(first), guessed: false };
        shown = found;
        if (!typing && !shown.length) return close(); // a first visit: an empty box and nothing under it
        title.textContent = guessed ? "Did you mean" : past.length ? "Recent searches" : "Well known";
        clear.hidden = !past.length;
        head.hidden = typing && !(guessed && shown.length);
        nothing.textContent = missing;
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
    clear.addEventListener("click", () => {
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

const boxes = new WeakMap();

export default function ({ data, parentElement, setTriggerValue }) {
    const root = parentElement.querySelector(".search");
    if (!boxes.has(root)) boxes.set(root, build(root));
    const box = boxes.get(root);
    box.data = data;
    const input = root.querySelector("input");
    input.placeholder = data.hint;
    input.setAttribute("aria-label", data.hint);
    lookAfterPage();
    box.pick = (found) => setTriggerValue("found", found);
}
