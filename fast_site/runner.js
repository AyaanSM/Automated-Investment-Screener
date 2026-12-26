// Runs runner.py, the site's own Python, beside the page. page.js starts it when a visitor may need it and sends it
// what they do. Nothing leaves the browser: everything it loads is a file of the site.
//
// In:   {settings}               the address of the list that engine.py saved, once
//       {id, request}            what runner.py's use() takes
// Out:  {state: "ready"}         it can answer at once from now on
//       {id, answer} or {id, error}

let python = null;

// Python can't wait for a download, and a worker may: this holds up nothing on the screen
function now(address) {
    const ask = new XMLHttpRequest();
    ask.open("GET", address, false);
    ask.responseType = "arraybuffer";
    ask.send();
    if (ask.status !== 200) throw new Error(`${address}: ${ask.status}`);
    return new Uint8Array(ask.response);
}

async function begin(address) {
    const text = await fetch(address).then((answer) => answer.text());
    const settings = JSON.parse(text), folder = new URL(settings.python.folder, location.origin).href;
    const file = (name) => fetch(folder + name).then((answer) => answer.arrayBuffer());
    const [{ loadPyodide }, packages, code] = await Promise.all([import(`${folder}pyodide.mjs`), file("packages.zip"), fetch(settings.code).then((answer) => answer.arrayBuffer())]);
    const started = await loadPyodide({ indexURL: folder });
    started.unpackArchive(packages, "zip", { extractDir: "/packages" });
    started.unpackArchive(code, "zip", { extractDir: "/site" });
    started.globals.set("settings", text);
    started.globals.set("fetch_now", now);
    started.globals.set("unpack_plotly", () => started.unpackArchive(now(`${folder}plotly.zip`).buffer, "zip", { extractDir: "/packages" }));
    started.runPython(`
import sys
sys.path[:0] = ["/site/fast_site", "/site", "/packages"]
import runner
runner.begin(settings, lambda address: fetch_now(address).to_py(), unpack_plotly)
`);
    return started.pyimport("runner");
}

self.onmessage = async ({ data }) => {
    if (data.settings) {
        python = begin(data.settings);
        python.then(() => self.postMessage({ state: "ready" }), (error) => self.postMessage({ state: "failed", error: String(error) }));
        return;
    }
    try {
        self.postMessage({ id: data.id, answer: (await python).use(JSON.stringify(data.request)) });
    } catch (error) {
        self.postMessage({ id: data.id, error: String(error) });
    }
};
