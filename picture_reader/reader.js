// Reads the words in a picture inside the visitor's browser. The picture itself is never sent anywhere. See
// picture_reader.py for what the page gets back.

const MOST_PICTURES = 6, MOST_BYTES = 25_000_000, MOST_PIXELS = 11_000_000;
const PHONE_WIDTH = 1300, COMPUTER_WIDTH = 3400; // the widths at which ordinary text is tall enough to read well

let engine = null; // one reader for the whole visit, because starting it takes seconds

// Streamlit's free hosting serves the app from a folder of its own
const files = () => new URL((location.pathname.match(/^.*\/~\/\+\//) || ["/"])[0] + "app/static/picture_reader/", location.origin).href;

function addScript(address) {
    return new Promise((done, fail) => {
        const script = document.createElement("script");
        script.src = address;
        script.onload = done;
        script.onerror = () => fail(new Error("The reader could not be loaded"));
        document.head.append(script);
    });
}

async function startEngine() {
    const place = files();
    if (!window.Tesseract) await addScript(`${place}tesseract.min.js`);
    const worker = await window.Tesseract.createWorker("eng", 1, {
        workerPath: `${place}worker.min.js`, corePath: `${place}tesseract-core-simd-lstm.wasm.js`, langPath: place.replace(/\/$/, ""),
        logger: (message) => message.status === "recognizing text" && engine?.report?.(message.progress),
    });
    // 11 looks for text anywhere, which suits lists with wide gaps between the columns
    await worker.setParameters({ tessedit_pageseg_mode: "11", preserve_interword_spaces: "1" });
    return worker;
}

function getEngine() {
    if (!engine) {
        const own = engine = { report: null, worker: null };
        own.worker = startEngine().catch((error) => {
            if (engine === own) engine = null; // the next picture may try again
            throw error;
        });
    }
    return engine;
}

// Dark text on white at a size the reader does well with, whatever the colors of the app in the picture.
function prepare(image) {
    const phone = image.naturalHeight > image.naturalWidth * 1.2;
    let scale = Math.min(Math.max((phone ? PHONE_WIDTH : COMPUTER_WIDTH) / image.naturalWidth, 0.4), 3);
    scale = Math.min(scale, Math.sqrt(MOST_PIXELS / (image.naturalWidth * image.naturalHeight)));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.naturalWidth * scale);
    canvas.height = Math.round(image.naturalHeight * scale);
    const paint = canvas.getContext("2d", { willReadFrequently: true });
    paint.fillStyle = "#fff";
    paint.fillRect(0, 0, canvas.width, canvas.height);
    paint.imageSmoothingQuality = "high";
    paint.drawImage(image, 0, 0, canvas.width, canvas.height);
    const pixels = paint.getImageData(0, 0, canvas.width, canvas.height), values = pixels.data;
    let light = 0, seen = 0;
    for (let at = 0; at < values.length; at += 4 * 97, seen++) light += values[at] + values[at + 1] + values[at + 2];
    const dark = light / seen / 3 < 110;
    for (let at = 0; at < values.length; at += 4) {
        // Green and red numbers come out as dark as black ones this way
        const value = dark ? 255 - Math.max(values[at], values[at + 1], values[at + 2]) : Math.min(values[at], values[at + 1], values[at + 2]);
        values[at] = values[at + 1] = values[at + 2] = value;
    }
    paint.putImageData(pixels, 0, 0);
    return canvas;
}

// An account number has no use here, so it stays on the device.
const hide = (text) => /@\w+\./.test(text) || (/^[^.,$]*$/.test(text) && text.replace(/\D/g, "").length >= 7) ? "" : text;

async function read(image, report) {
    const own = getEngine(), worker = await own.worker;
    own.report = report;
    const canvas = prepare(image);
    const { data } = await worker.recognize(canvas, {}, { blocks: true, text: false });
    own.report = null;
    const words = [];
    for (const block of data.blocks || []) for (const paragraph of block.paragraphs) for (const line of paragraph.lines) for (const word of line.words) {
        const text = hide(word.text.trim()).slice(0, 60), { x0, y0, x1, y1 } = word.bbox;
        if (text) words.push([text, x0, y0, x1, y1, Math.round(word.confidence)]);
    }
    return { width: canvas.width, height: canvas.height, words: words.slice(0, 3000) };
}

function openPicture(file) {
    return new Promise((done, fail) => {
        const image = new Image();
        image.onload = () => done(image);
        image.onerror = () => {
            URL.revokeObjectURL(image.src);
            fail(new Error("not a picture"));
        };
        image.src = URL.createObjectURL(file);
    });
}

function build(root) {
    const input = root.querySelector("input"), drop = root.querySelector(".drop"), shelf = root.querySelector(".shelf");
    const status = root.querySelector(".status"), bar = root.querySelector(".bar"), problem = root.querySelector(".problem");
    const box = { send: null, pictures: [], busy: false, gone: false };

    const say = (text) => {
        problem.textContent = text;
        problem.hidden = !text;
    };

    const send = () => box.send(box.pictures.filter((picture) => picture.found).map((picture) => picture.found));

    const draw = () => {
        drop.classList.toggle("small", box.pictures.length > 0);
        drop.querySelector("b").textContent = box.pictures.length ? "Add another screenshot" : "Choose a screenshot";
        shelf.hidden = !box.pictures.length;
        shelf.replaceChildren(...box.pictures.map((picture, at) => {
            const card = document.createElement("div"), remove = document.createElement("button");
            card.className = "card";
            picture.image.alt = `Your picture ${at + 1}`;
            const frame = document.createElement("div");
            frame.className = picture.image.naturalHeight > picture.image.naturalWidth * 1.2 ? "frame tall" : "frame";
            frame.tabIndex = 0;
            frame.setAttribute("role", "group");
            frame.setAttribute("aria-label", `Your picture ${at + 1}`);
            frame.append(picture.image);
            remove.type = "button";
            remove.textContent = "Remove";
            remove.setAttribute("aria-label", `Remove picture ${at + 1}`);
            remove.addEventListener("click", () => {
                URL.revokeObjectURL(picture.image.src);
                box.pictures = box.pictures.filter((other) => other !== picture);
                draw();
                if (picture.found) send();
            });
            card.append(frame, remove);
            return card;
        }));
    };

    const work = async () => {
        if (box.busy) return;
        box.busy = true;
        let picture;
        while ((picture = box.pictures.find((other) => !other.found))) {
            const place = box.pictures.indexOf(picture) + 1, which = box.pictures.length > 1 ? `picture ${place} of ${box.pictures.length}` : "your picture";
            const report = (share) => {
                status.querySelector("span").textContent = `Reading ${which}. This takes a few seconds.`;
                bar.style.width = `${Math.round(10 + share * 90)}%`;
            };
            status.hidden = false;
            status.querySelector("span").textContent = "Getting ready to read. The first time takes a little longer.";
            bar.style.width = "8%";
            try {
                picture.found = await read(picture.image, report);
            } catch (error) {
                console.error("Picture reader:", error);
                box.pictures = box.pictures.filter((other) => other !== picture);
                draw();
                say("Reading pictures didn't work in this browser. Check your connection and try again, or use a CSV file or a pasted list.");
            }
        }
        status.hidden = true;
        box.busy = false;
        if (!box.gone && box.pictures.length) send();
    };

    const take = async (list) => {
        say("");
        for (const file of list) {
            if (box.pictures.length >= MOST_PICTURES) {
                say(`You can add ${MOST_PICTURES} pictures at a time.`);
                break;
            }
            if (file.size > MOST_BYTES) {
                say("That picture is larger than 25 MB. A screenshot is much smaller.");
                continue;
            }
            try {
                box.pictures.push({ image: await openPicture(file), found: null });
            } catch {
                say("That file isn't a picture this browser can open. A PNG or JPG screenshot works.");
            }
        }
        draw();
        work();
    };

    input.addEventListener("change", () => {
        take([...input.files]);
        input.value = "";
    });
    for (const name of ["dragenter", "dragover"]) drop.addEventListener(name, (event) => {
        event.preventDefault();
        drop.classList.add("over");
    });
    for (const name of ["dragleave", "drop"]) drop.addEventListener(name, () => drop.classList.remove("over"));
    drop.addEventListener("drop", (event) => {
        event.preventDefault();
        take([...event.dataTransfer.files]);
    });
    box.paste = (event) => {
        const pasted = [...(event.clipboardData?.files || [])].filter((file) => file.type.startsWith("image/"));
        if (!pasted.length || !root.offsetParent) return; // text, or another tab is open
        event.preventDefault();
        take(pasted);
    };
    return box;
}

const boxes = new WeakMap();

export default function ({ data, parentElement, setStateValue }) {
    const root = parentElement.querySelector(".reader"), opened = !boxes.has(root);
    if (!boxes.has(root)) boxes.set(root, build(root));
    const box = boxes.get(root);
    box.send = (found) => setStateValue("found", found);
    box.gone = false;
    if (opened && data.known) box.send([]); // the window was closed and opened again, and its pictures are gone
    document.addEventListener("paste", box.paste);
    return () => {
        box.gone = true;
        document.removeEventListener("paste", box.paste);
    };
}
