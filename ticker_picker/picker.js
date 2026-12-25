// The ticker box on the Portfolio page. See ticker_picker.py for what it is sent.

const MOST_RESULTS = 40;

// Lower is better: the ticker itself, how it starts, how the name starts, a word in the name, then anywhere.
function rank([ticker, name], text) {
    const symbol = ticker.toLowerCase(), words = name.toLowerCase();
    if (symbol === text || symbol.replace("-", ".") === text) return 0;
    if (symbol.startsWith(text)) return 1;
    if (words.startsWith(text)) return 2;
    const at = words.indexOf(text);
    if (at < 0) return -1;
    return /[\s(&-]/.test(words[at - 1]) ? 3 : 4;
}

function build(root) {
    const input = root.querySelector("input"), panel = root.querySelector(".panel");
    const list = root.querySelector("ul"), nothing = root.querySelector(".nothing"), kinds = root.querySelector(".kinds");
    const box = { data: null, pick: null };
    let shown = [], active = -1, kind = "", typed = false;

    const find = () => {
        const text = typed ? input.value.trim().toLowerCase() : "";
        const options = box.data.options.filter((option) => !kind || option[2] === kind);
        if (!text) return options.slice(0, MOST_RESULTS);
        return options
            .map((option) => [rank(option, text), option])
            .filter(([place]) => place >= 0)
            .sort((one, other) => one[0] - other[0]) // keeps the order of options that rank the same
            .slice(0, MOST_RESULTS)
            .map(([, option]) => option);
    };

    const mark = (index) => {
        active = index;
        [...list.children].forEach((row, at) => row.setAttribute("aria-selected", String(at === index)));
        if (index < 0) return input.removeAttribute("aria-activedescendant");
        input.setAttribute("aria-activedescendant", list.children[index].id);
    };

    const drawKinds = () => kinds.replaceChildren(...[["", ["All"]], ...Object.entries(box.data.kinds)].map(([name, [label]]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.setAttribute("aria-pressed", String(kind === name));
        button.addEventListener("click", () => {
            kind = name;
            show();
            input.focus();
        });
        return button;
    }));

    const show = () => {
        shown = find();
        drawKinds();
        nothing.hidden = shown.length > 0;
        list.replaceChildren(...shown.map(([ticker, name, what], at) => {
            const row = document.createElement("li");
            row.id = `match-${at}`;
            row.setAttribute("role", "option");
            const words = document.createElement("div"), symbol = document.createElement("b"), company = document.createElement("span");
            const label = document.createElement("small");
            symbol.textContent = ticker;
            company.textContent = name;
            label.textContent = box.data.kinds[what][1];
            words.append(symbol, company);
            row.append(words, label);
            row.addEventListener("pointermove", () => active !== at && mark(at));
            row.addEventListener("click", () => choose(ticker));
            return row;
        }));
        list.scrollTop = 0;
        panel.hidden = false;
        input.setAttribute("aria-expanded", "true");
        mark(typed && shown.length ? 0 : -1);
    };

    const close = () => {
        panel.hidden = true;
        active = -1;
        input.setAttribute("aria-expanded", "false");
        input.removeAttribute("aria-activedescendant");
    };

    const choose = (ticker) => {
        typed = false;
        input.value = ticker;
        close();
        if (ticker !== box.data.chosen) box.pick(ticker);
    };

    input.addEventListener("input", () => {
        typed = true;
        show();
    });
    input.addEventListener("focus", () => {
        input.select();
        show();
    });
    input.addEventListener("click", () => panel.hidden && show());
    input.addEventListener("blur", () => {
        // A ticker typed in full counts without a click. Anything else goes back to the last choice.
        const text = input.value.trim().toUpperCase().replace(".", "-");
        if (typed && box.data.options.some(([ticker]) => ticker === text)) choose(text);
        else input.value = box.data.chosen;
        typed = false;
        close();
    });
    // Pressing inside the panel must not take the focus, or it would close before the click arrives
    for (const name of ["pointerdown", "mousedown"]) panel.addEventListener(name, (event) => event.preventDefault());
    input.addEventListener("keydown", (event) => {
        if (event.isComposing) return;
        if (event.key === "Escape") close();
        else if (event.key === "Enter") {
            if (active >= 0) choose(shown[active][0]);
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (panel.hidden) return show();
            if (!shown.length) return;
            const step = event.key === "ArrowDown" ? 1 : -1;
            mark(active < 0 && step < 0 ? shown.length - 1 : (active + step + shown.length) % shown.length);
            list.children[active].scrollIntoView({ block: "nearest" });
        }
    });
    return box;
}

const boxes = new WeakMap();

export default function ({ data, parentElement, setTriggerValue }) {
    const root = parentElement.querySelector(".picker"), input = root.querySelector("input");
    if (!boxes.has(root)) boxes.set(root, build(root));
    const box = boxes.get(root), before = box.data;
    box.data = data;
    box.pick = (ticker) => setTriggerValue("picked", ticker);
    // Someone who is typing keeps what they typed
    if (!before || before.chosen !== data.chosen || input.getRootNode().activeElement !== input) input.value = data.chosen;
}
