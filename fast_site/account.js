// The Account page. build.py writes it as it is for a visitor who is signed out, with what a signed-in one sees in a template.
// sign_in.js answers at /sign-in, /sign-out and /account.

const $ = (find, from = document) => from.querySelector(find);
const main = $("#page"), root = window.offherdSite.root;
const post = (path) => fetch(root + path, { method: "POST" });

function say(text) {
    const box = Object.assign(document.createElement("div"), { className: "toast", role: "status", textContent: text });
    document.body.append(box);
    setTimeout(() => box.remove(), 8000);
}

// Back to the page that the visitor came from, unless that is this one
function back() {
    const from = document.referrer.startsWith(`${location.origin}${root}/`) ? new URL(document.referrer) : null;
    return from && !from.pathname.endsWith("/account") ? from.pathname + from.search : `${window.offherdSite.base}/`;
}

async function leave(path, failed) {
    const answer = await post(path).catch(() => null);
    if (!answer?.ok) return say(failed);
    location.href = (await answer.json()).to; // by way of Auth0, which forgets the visitor too
}

async function showUser() {
    const answer = document.cookie.includes("offherd_signed_in=1") ? await fetch(`${root}/account/me`).catch(() => null) : null;
    if (answer?.ok) {
        const { name, email } = await answer.json();
        main.replaceChildren($("#signed-in").content);
        const lines = [...main.querySelectorAll("[data-about]")], values = { name: name === email ? "" : name, email };
        lines.forEach((line) => { const value = values[line.dataset.about]; value ? $("span", line).textContent = value : line.remove(); });
    }
    document.documentElement.removeAttribute("data-waiting");
}

main.addEventListener("change", ({ target }) => {
    const button = { delete_sure: "delete_account", browser_sure: "browser_remove" }[target.dataset.id];
    if (button) $(`[data-id="${button}"]`).disabled = !target.checked;
});
main.addEventListener("click", ({ target }) => {
    const id = target.closest("[data-id]")?.dataset.id;
    if (id?.startsWith("way_")) location.href = `${root}/sign-in/${id.slice(4)}?back=${encodeURIComponent(back())}`;
    if (id === "sign_out") leave("/sign-out", "That didn't work. Check your connection and try again.");
    if (id === "delete_account") leave("/account/delete", "Your account couldn't be deleted just now. Please try again in a few minutes.");
    if (id === "browser_remove") {
        try { Object.keys(localStorage).filter((name) => name.startsWith("offherd")).forEach((name) => localStorage.removeItem(name)); } catch { /* then there was nothing */ }
        say("Removed. This browser no longer keeps anything you entered.");
    }
});
if (new URLSearchParams(location.search).get("sign-in") === "stopped") say("You aren't signed in. Please try again.");
showUser();
