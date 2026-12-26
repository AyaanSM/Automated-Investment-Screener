// Accounts at Cloudflare. Auth0 keeps them and shows the page where a visitor signs in, as on the Streamlit site (account.py).
//
//   /sign-in/google, /sign-in/email     on to Auth0. ?back=/portfolio is where the visitor goes afterwards
//   /callback                           back from Auth0
//   /account/me                         the visitor's own name and email address
//   /sign-out, /account/delete          only from this site's own buttons
//
// Who is signed in is in a cookie that only this code can read or make. Nothing is kept here. The keys are secrets of the
// Worker: AUTH0_DOMAIN, AUTH0_CLIENT_ID, AUTH0_CLIENT_SECRET, and AUTH0_DELETE_CLIENT_ID and AUTH0_DELETE_CLIENT_SECRET of
// the application that can only delete accounts. Without the first three there is no sign-in.

const WAYS = { google: "google-oauth2", email: "Username-Password-Authentication" };
const DAYS = 30; // signed in, as on the Streamlit site
const MINUTES = 15; // to finish signing in
const USER = "__Host-offherd", START = "__Host-offherd-start"; // a browser only takes these names from this exact site
const SEEN = "offherd_signed_in"; // tells the pages which word to show in the bar, and nothing else
const WAIT = 15_000;

const bytes = (text) => new TextEncoder().encode(text);
const letters = (data) => btoa(String.fromCharCode(...new Uint8Array(data))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unletters = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (letter) => letter.charCodeAt(0));
const random = () => letters(crypto.getRandomValues(new Uint8Array(32)));
const seconds = () => Math.floor(Date.now() / 1000);

// ---------------------------------------------------------------- cookies

// The key follows from Auth0's own secret, so a new secret there signs everybody out
const keyOf = async (env, use) => crypto.subtle.importKey("raw", await crypto.subtle.digest("SHA-256", bytes(`offherd ${use} ${env.AUTH0_CLIENT_SECRET}`)), "AES-GCM", false, ["encrypt", "decrypt"]);

async function sealed(env, use, value, age) {
    const start = crypto.getRandomValues(new Uint8Array(12));
    const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv: start }, await keyOf(env, use), bytes(JSON.stringify({ ...value, until: seconds() + age })));
    return `${letters(start)}.${letters(data)}`;
}

async function opened(env, use, text) {
    try {
        const [start, data] = text.split(".").map(unletters);
        const value = JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: start }, await keyOf(env, use), data)));
        return value.until > seconds() ? value : null;
    } catch { // missing, too old for the key, or not ours
        return null;
    }
}

const cookieOf = (request, name) => (request.headers.get("cookie") ?? "").split(/;\s*/).find((part) => part.startsWith(`${name}=`))?.slice(name.length + 1);
const cookie = (name, value, age, hidden = true) => `${name}=${value}; Path=/; Max-Age=${age}; Secure; SameSite=Lax${hidden ? "; HttpOnly" : ""}`;
const forgotten = () => [cookie(USER, "", 0), cookie(SEEN, "", 0, false)];

function answer(body, status = 200, { cookies = [], to = null } = {}) {
    const headers = new Headers({ "cache-control": "no-store", "referrer-policy": "no-referrer" });
    if (to) headers.set("location", to);
    if (body !== null) headers.set("content-type", "application/json");
    cookies.forEach((one) => headers.append("set-cookie", one));
    return new Response(body === null ? null : JSON.stringify(body), { status, headers });
}

// ---------------------------------------------------------------- signing in and out

// An address on this site, or Home. Browsers read // and /\ as the start of another site's address
const inside = (path) => (/^\/(?![\/\\])[^\s\\]*$/.test(path ?? "") ? path : "/");

async function start(env, url, way) {
    const known = { state: random(), nonce: random(), proof: random(), back: inside(url.searchParams.get("back")) };
    const to = new URL(`https://${env.AUTH0_DOMAIN}/authorize`);
    to.search = new URLSearchParams({
        response_type: "code", client_id: env.AUTH0_CLIENT_ID, redirect_uri: `${url.origin}/callback`, scope: "openid profile email", connection: WAYS[way],
        state: known.state, nonce: known.nonce, code_challenge: letters(await crypto.subtle.digest("SHA-256", bytes(known.proof))), code_challenge_method: "S256",
    });
    return answer(null, 302, { to: to.href, cookies: [cookie(START, await sealed(env, "start", known, MINUTES * 60), MINUTES * 60)] });
}

const post = (env, path, body) => fetch(`https://${env.AUTH0_DOMAIN}${path}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body), signal: AbortSignal.timeout(WAIT) });

async function finish(env, request, url) {
    const known = await opened(env, "start", cookieOf(request, START) ?? ""), done = [cookie(START, "", 0)];
    const stopped = (why) => {
        console.warn(`Sign-in stopped: ${why}`); // never with anything about the visitor
        return answer(null, 302, { to: "/account?sign-in=stopped", cookies: done });
    };
    if (!known || url.searchParams.get("state") !== known.state) return stopped("it wasn't started here");
    if (!url.searchParams.get("code")) return stopped(url.searchParams.get("error") ?? "no code");
    const reply = await post(env, "/oauth/token", {
        grant_type: "authorization_code", client_id: env.AUTH0_CLIENT_ID, client_secret: env.AUTH0_CLIENT_SECRET, code: url.searchParams.get("code"), code_verifier: known.proof, redirect_uri: `${url.origin}/callback`,
    }).catch((error) => ({ ok: false, status: error.name }));
    if (!reply.ok) return stopped(`Auth0 answered ${reply.status}`);
    // The token comes straight from Auth0 over a safe connection, so its signature needs no check (OpenID Connect Core, 3.1.3.7)
    const { id_token: token } = await reply.json();
    const about = JSON.parse(new TextDecoder().decode(unletters(token.split(".")[1])));
    if (about.iss !== `https://${env.AUTH0_DOMAIN}/` || ![about.aud].flat().includes(env.AUTH0_CLIENT_ID) || about.nonce !== known.nonce || !(about.exp > seconds()) || !about.sub) return stopped("the answer was for something else");
    const age = DAYS * 24 * 3600, user = { id: about.sub, name: String(about.name ?? "").slice(0, 200), email: String(about.email ?? "").slice(0, 300) };
    return answer(null, 302, { to: known.back, cookies: [...done, cookie(USER, await sealed(env, "user", user, age), age), cookie(SEEN, "1", age, false)] });
}

function goodbye(env, url) {
    const to = new URL(`https://${env.AUTH0_DOMAIN}/v2/logout`);
    to.search = new URLSearchParams({ client_id: env.AUTH0_CLIENT_ID, returnTo: `${url.origin}/` });
    return answer({ to: to.href }, 200, { cookies: forgotten() });
}

async function remove(env, url, user) {
    const [id, secret] = [env.AUTH0_DELETE_CLIENT_ID, env.AUTH0_DELETE_CLIENT_SECRET];
    try {
        if (!id || !secret) throw new Error("no keys to delete with");
        const allowed = await post(env, "/oauth/token", { grant_type: "client_credentials", client_id: id, client_secret: secret, audience: `https://${env.AUTH0_DOMAIN}/api/v2/` });
        if (!allowed.ok) throw new Error(`the token request answered ${allowed.status}`);
        const { access_token: token } = await allowed.json();
        const done = await fetch(`https://${env.AUTH0_DOMAIN}/api/v2/users/${encodeURIComponent(user.id)}`, { method: "DELETE", headers: { authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(WAIT) });
        if (done.status !== 204) throw new Error(`the delete request answered ${done.status}`);
    } catch (error) {
        console.error(`An account could not be deleted: ${error.message}`);
        return answer({ error: "not deleted" }, 502);
    }
    return goodbye(env, url);
}

/** The answer to an address of sign-in, or null for any other. */
export async function signIn(request, env, url) {
    const way = url.pathname.match(/^\/sign-in\/(\w+)$/)?.[1], known = ["/callback", "/account/me", "/sign-out", "/account/delete"].includes(url.pathname);
    if (!known && !Object.hasOwn(WAYS, way ?? "")) return null;
    if (!env.AUTH0_DOMAIN || !env.AUTH0_CLIENT_ID || !env.AUTH0_CLIENT_SECRET) return answer({ error: "sign-in isn't set up" }, 503);
    const reading = request.method === "GET";
    if (way) return reading ? start(env, url, way) : answer({ error: "not allowed" }, 405);
    if (url.pathname === "/callback") return reading ? finish(env, request, url) : answer({ error: "not allowed" }, 405);
    const user = await opened(env, "user", cookieOf(request, USER) ?? "");
    if (url.pathname === "/account/me") return user ? answer({ name: user.name, email: user.email }) : answer({ error: "signed out" }, 401, { cookies: cookieOf(request, SEEN) ? forgotten() : [] });
    // Another site can send a visitor's browser here, but not with this site's own address
    if (request.method !== "POST" || request.headers.get("origin") !== url.origin) return answer({ error: "not allowed" }, 403);
    if (url.pathname === "/sign-out") return goodbye(env, url);
    return user ? remove(env, url, user) : answer({ error: "signed out" }, 401);
}
