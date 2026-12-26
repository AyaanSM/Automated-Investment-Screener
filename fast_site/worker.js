// The site's own code at Cloudflare. Nearly every request gets a file that build.py wrote, and those never come here.
//
// What changes during the day does: Home, the market pages and the prices. live.py draws them on GitHub about once a minute
// and puts them all into one release file for each country. This keeps the newest copy in memory and cuts out what is asked for.
// So does signing in, see sign_in.js.

import { signIn } from "./sign_in.js";

const FILES = "https://github.com/AyaanSM/Automated-Investment-Screener/releases/download/market-data/";
const LOOK_EVERY = 20; // seconds between looks for a newer file. Meanwhile everybody gets the copy in memory
const WAIT = 5; // seconds for GitHub to answer. After that a visitor gets what was built in the evening
const TYPES = { html: "text/html; charset=utf-8", json: "application/json", gz: "application/octet-stream" };

const kept = {}; // by country: {next, busy, bundle}
const built = {}; // by country: when its files on this site were made

async function download(env, code) {
    const answer = await fetch(`${env.LIVE_FILES ?? FILES}live_${code}.bin`, { signal: AbortSignal.timeout(WAIT * 1000), cf: { cacheEverything: true, cacheTtlByStatus: { "200-299": LOOK_EVERY, "400-599": 5 } } });
    if (!answer.ok) throw new Error(`live_${code}.bin: ${answer.status}`);
    const data = await answer.arrayBuffer(), size = new DataView(data).getUint32(0, true);
    return { ...JSON.parse(new TextDecoder().decode(new Uint8Array(data, 4, size))), data, start: 4 + size };
}

// The newest bundle, or null when there is none that fits the files of this site
async function live(env, context, code) {
    built[code] ??= await env.ASSETS.fetch(`https://site${code === "us" ? "" : `/${code}`}/live.json`).then((answer) => answer.json()).then((about) => about.built);
    const mine = kept[code] ??= { next: 0, busy: null, bundle: null };
    if (Date.now() >= mine.next && !mine.busy) {
        mine.busy = download(env, code)
            .then((bundle) => { mine.bundle = bundle; }, (error) => console.warn(String(error)))
            .finally(() => { mine.next = Date.now() + LOOK_EVERY * 1000; mine.busy = null; });
        context.waitUntil(mine.busy);
    }
    if (!mine.bundle) await mine.busy;
    return mine.bundle?.built === built[code] ? mine.bundle : null;
}

// Each country's files count from its own folder
const countryOf = (path) => (/^\/in(\/|$)/.test(path) ? ["in", path.slice(3) || "/"] : ["us", path]);
const nameOf = (path) => (path === "/" ? "index.html" : /\.\w+$/.test(path) ? path.slice(1) : `${path.slice(1).replace(/\/$/, "")}.html`);

async function fromLive(request, env, context, path) {
    const [code, rest] = countryOf(decodeURIComponent(path)), name = nameOf(rest);
    const bundle = await live(env, context, code).catch((error) => console.error(String(error)));
    const place = bundle?.files[name];
    if (!place) return null;
    const [at, length, mark] = place, tag = `"${mark}"`;
    const headers = { "content-type": TYPES[name.split(".").pop()] ?? "application/octet-stream", etag: tag, "cache-control": name.startsWith("live/assets/") ? "public, max-age=31536000, immutable" : "no-cache", vary: "accept-encoding" };
    if (request.headers.get("if-none-match")?.includes(tag)) return new Response(null, { status: 304, headers });
    const bytes = new Uint8Array(bundle.data, bundle.start + at, length);
    if (name.endsWith(".gz")) return new Response(bytes, { headers }); // page.js and runner.py unpack these themselves
    return new Response(bytes, { headers: { ...headers, "content-encoding": "gzip" }, encodeBody: "manual" });
}

export default {
    async fetch(request, env, context) {
        const url = new URL(request.url), { pathname } = url;
        const account = await signIn(request, env, url);
        if (account) return account;
        if (request.method === "GET" || request.method === "HEAD") {
            const found = await fromLive(request, env, context, pathname);
            if (found) return found;
        }
        return env.ASSETS.fetch(request); // also gives the page for an address that isn't here
    },
};
