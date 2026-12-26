// Brings along what a visitor kept at the site's earlier address. That page (moved_view.py) puts it behind the # of the link
// to here, a part of an address that browsers never send to a server.
//
// Anybody can make such a link. So nothing is saved before the visitor agrees, only names that the site uses are taken,
// and what this browser already keeps for the new address stays.

const $ = (find) => document.querySelector(find);
const { root, base } = window.offherdSite;
const NAMES = { portfolio: "portfolio", watchlist: "watchlist", "portfolio-in": "Indian portfolio", "watchlist-in": "Indian watchlist" };
const KNOWN = /^offherd:[\w-]{1,40}$/, MOST = 200_000;
const say = (text) => { $("#move-text").textContent = text; };

function brought() {
    try {
        const text = new TextDecoder().decode(Uint8Array.from(atob(decodeURIComponent(location.hash.slice(1))), (letter) => letter.charCodeAt(0)));
        const pairs = Object.entries(JSON.parse(text)).filter(([name, value]) => KNOWN.test(name) && typeof value === "string" && value.length < MOST);
        return pairs.filter(([, value]) => { try { JSON.parse(value); return true; } catch { return false; } });
    } catch { // no list, or a cut-off link
        return [];
    }
}

const found = brought().filter(([name]) => localStorage.getItem(name) === null), button = $("#move-button");
if (!found.length) {
    say("There is nothing to bring along: this browser already keeps your lists here, or you had none.");
    button.textContent = "Go to Home";
    button.onclick = () => { location.href = `${base}/`; };
} else {
    const names = found.map(([name]) => name.slice(8)), known = Object.keys(NAMES).filter((name) => names.includes(name));
    const words = [...known.map((name) => NAMES[name]), "settings"], first = known[0];
    say(`Your ${words.join(", ").replace(/, ([^,]*)$/, " and $1")} can come along from the earlier address. They stay in this browser and are never sent to us.`);
    button.onclick = () => {
        try {
            found.forEach(([name, value]) => localStorage.setItem(name, value));
            location.replace(first ? `${window.offherdSite.countries[first.endsWith("-in") ? "in" : "us"] ?? root}/${first.replace("-in", "")}` : `${root}/`);
        } catch {
            say("This browser doesn't let the page keep anything. A private window can be the reason.");
        }
    };
}
