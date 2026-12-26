// The visitor's own portfolio on Home, in place of the example. It never leaves the browser, so its sums are done here.
//
// The same sums and words as draw_value in landing_view.py and measure_value in portfolio_engine.py. A change there has to be made here too.

const MOVERS = 5;
const escaped = (text) => String(text).replace(/[&<>"']/g, (letter) => `&#${letter.charCodeAt(0)};`);
const lead = (value) => (value >= 0 ? "+" : "\u2212");
const percent = (change) => `${lead(change)}${(Math.abs(change) * 100).toFixed(2)}%`;
const direction = (value) => (value > 0 ? "up" : value < 0 ? "down" : "");
const sum = (rows, of) => rows.reduce((total, row) => total + of(row), 0);

function money(country) {
    const [sign, words] = country === "in" ? ["₹", "en-IN"] : ["$", "en-US"];
    return (value, signed = false) => {
        const digits = Math.abs(value) >= 100_000 ? 0 : 2;
        return (signed ? lead(value) : "") + sign + Math.abs(value).toLocaleString(words, { minimumFractionDigits: digits, maximumFractionDigits: digits });
    };
}

/** lots is what the browser keeps, and prices is {ticker: [price, change, name]}. Null if nothing has a price. */
export function measure(lots, prices) {
    const rows = lots.map((lot) => {
        const [price, change, name] = "price" in lot ? [lot.price, null, lot.name] : prices[lot.ticker] ?? [];
        return { ...lot, price, change: change ?? null, name: name ?? "", value: lot.shares * price };
    }).filter((row) => row.price > 0);
    if (!rows.length) return null;
    const known = rows.filter((row) => row.change !== null), paid = rows.filter((row) => row.cost !== null && row.cost !== undefined);
    const gained = (row) => row.value - row.value / (1 + row.change);
    const gain = sum(known, gained), before = sum(known, (row) => row.value) - gain, spent = sum(paid, (row) => row.shares * row.cost), worth = sum(paid, (row) => row.value);
    const holdings = new Map();
    for (const row of rows) {
        const one = holdings.get(row.ticker) ?? { ticker: row.ticker, name: row.name, change: row.change, gain: 0 };
        if (row.change !== null) one.gain += gained(row);
        holdings.set(row.ticker, one);
    }
    const moved = [...holdings.values()].filter((one) => one.change !== null).sort((a, b) => b.change - a.change);
    return {
        value: sum(rows, (row) => row.value), count: holdings.size, today: before > 0 ? { gain, change: gain / before } : null,
        paid: spent > 0 ? { gain: worth - spent, change: worth / spent - 1, count: new Set(paid.map((row) => row.ticker)).size } : null,
        up: moved.filter((one) => one.change > 0).slice(0, MOVERS), down: moved.filter((one) => one.change < 0).reverse().slice(0, MOVERS),
    };
}

export function draw(block, lots, prices, country, stockLink) {
    const found = measure(lots, prices), dollars = money(country);
    if (!found) return;
    const move = (words, { gain, change }) => `<div><span>${words}</span><b class="${direction(change)}">${dollars(gain, true)} (${percent(change)})</b></div>`;
    const total = `<span>Total value</span><p>${dollars(found.value)}</p>`;
    const today = found.today ? move("Today", found.today) : "";
    const paid = found.paid ? move(`Total gain or loss${found.paid.count === found.count ? "" : ` on ${found.paid.count} of ${found.count} holdings`}`, found.paid) : "";
    const list = (title, rows) => `<section><h3>${title}</h3><ul>${rows.map((row) => `<li><a href="${escaped(stockLink(row.ticker))}"><b>${escaped(row.ticker.replace(/\.NS$/, ""))}</b><span>${escaped(row.name)}</span></a>`
        + `<em>${dollars(row.gain, true)}</em><strong class="${direction(row.change)}">${percent(row.change)}</strong></li>`).join("") || "<li class=none>None today</li>"}</ul></section>`;
    block.querySelector(".tag")?.remove();
    block.querySelector(".worth").innerHTML = total + today + paid;
    block.querySelector(".moves").innerHTML = list("Top gainers", found.up) + list("Top losers", found.down);
    block.querySelector(".st-key-portfolio_open p").textContent = "Open my portfolio";
}
