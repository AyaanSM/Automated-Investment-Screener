"""The example portfolio on the landing page, as bubbles with weight that the mouse can push and throw.

A bubble's resting place carries the meaning: holdings that move together rest close to each other. So the
physics only disturbs the picture for a moment, and springs pull every bubble home again. Bigger positions are
heavier. The loop stops once everything is at rest. Visitors who ask their device for less motion get a still
picture.
"""

import streamlit as st

# Units are those of the drawing (560 wide), and seconds.
_SCRIPT = r"""
const PULL = 16, DRAG = 2.6;             // spring home, and the air that slows it
const BOUNCE = 0.62, WALL_BOUNCE = 0.5;
const REACH = 12;                        // how far around the pointer counts as touching
const TOP_SPEED = 1500, STEP = 1 / 120;
const NS = "http://www.w3.org/2000/svg";

function make(name, attributes, parent) {
    const node = document.createElementNS(NS, name);
    for (const key in attributes) node.setAttribute(key, attributes[key]);
    parent.appendChild(node);
    return node;
}

export default function ({ data, parentElement }) {
    const root = parentElement.querySelector(".stage");
    const { width, height, balls, links, colors, label } = data;
    root.replaceChildren();
    const svg = make("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": label }, root);
    const lineLayer = make("g", { stroke: colors.ball, "stroke-width": 3 }, svg);
    const lines = links.map(([a, b]) => ({ a, b, node: make("line", {}, lineLayer) }));

    // The page can draw this again at any time. Carry on from where the bubbles were.
    const before = root.offherdBalls;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
    const bodies = balls.map((ball, i) => {
        const old = before?.[i]?.name === ball.name ? before[i] : null;
        const group = make("g", { class: "ball", "data-name": ball.name }, svg);
        make("circle", { r: ball.r, fill: colors.ball, stroke: colors.back, "stroke-width": 2 }, group);
        const inside = ball.r > 22;      // small bubbles carry their name underneath
        make("text", { y: inside ? 5 : ball.r + 16, fill: inside ? colors.ink : colors.text }, group)
            .textContent = ball.name;
        const from = old ?? (calm.matches ? ball : { x: ball.x0, y: ball.y0 });
        return {
            name: ball.name, homeX: ball.x, homeY: ball.y, r: ball.r, mass: ball.r * ball.r,
            below: inside ? ball.r : ball.r + 20, x: from.x, y: from.y, vx: old?.vx ?? 0, vy: old?.vy ?? 0, group,
        };
    });
    root.offherdBalls = bodies;
    const lightest = Math.min(...bodies.map((b) => b.mass));

    let frame = 0, last = 0, owed = 0, held = null, target = null, pointer = null, waiting = 0;

    function draw() {
        for (const b of bodies) b.group.setAttribute("transform", `translate(${b.x.toFixed(2)} ${b.y.toFixed(2)})`);
        for (const { a, b, node } of lines) {
            node.setAttribute("x1", bodies[a].x); node.setAttribute("y1", bodies[a].y);
            node.setAttribute("x2", bodies[b].x); node.setAttribute("y2", bodies[b].y);
        }
    }

    function limit(b) {
        const speed = Math.hypot(b.vx, b.vy);
        if (speed > TOP_SPEED) { b.vx *= TOP_SPEED / speed; b.vy *= TOP_SPEED / speed; }
    }

    function collide(a, b) {
        let nx = b.x - a.x, ny = b.y - a.y;
        const distance = Math.hypot(nx, ny) || 0.01, overlap = a.r + b.r - distance;
        if (overlap <= 0) return;
        nx /= distance; ny /= distance;
        // A held bubble can't be pushed, so it counts as endlessly heavy.
        const wa = a === held ? 0 : 1 / a.mass, wb = b === held ? 0 : 1 / b.mass, total = wa + wb;
        const shift = Math.max(overlap - 0.5, 0) / total;
        a.x -= nx * shift * wa; a.y -= ny * shift * wa;
        b.x += nx * shift * wb; b.y += ny * shift * wb;
        const closing = (b.vx - a.vx) * nx + (b.vy - a.vy) * ny;
        if (closing >= 0) return;
        const hit = -(1 + (closing < -20 ? BOUNCE : 0)) * closing / total;
        a.vx -= nx * hit * wa; a.vy -= ny * hit * wa;
        b.vx += nx * hit * wb; b.vy += ny * hit * wb;
    }

    function wall(b) {
        if (b.x < b.r) { b.x = b.r; b.vx = Math.abs(b.vx) * WALL_BOUNCE; }
        if (b.x > width - b.r) { b.x = width - b.r; b.vx = -Math.abs(b.vx) * WALL_BOUNCE; }
        if (b.y < b.r) { b.y = b.r; b.vy = Math.abs(b.vy) * WALL_BOUNCE; }
        if (b.y > height - b.below) { b.y = height - b.below; b.vy = -Math.abs(b.vy) * WALL_BOUNCE; }
    }

    function step() {
        for (const b of bodies) {
            if (b === held) {
                b.vx = (target.x - b.x) * 22; b.vy = (target.y - b.y) * 22;
            } else {
                b.vx += ((b.homeX - b.x) * PULL - b.vx * DRAG) * STEP;
                b.vy += ((b.homeY - b.y) * PULL - b.vy * DRAG) * STEP;
            }
            limit(b);
            b.x += b.vx * STEP; b.y += b.vy * STEP;
        }
        for (let i = 0; i < bodies.length; i++)
            for (let j = i + 1; j < bodies.length; j++) collide(bodies[i], bodies[j]);
        bodies.forEach(wall);
    }

    function resting() {
        return !held && bodies.every((b) =>
            Math.hypot(b.vx, b.vy) < 1.5 && Math.hypot(b.x - b.homeX, b.y - b.homeY) < 0.8);
    }

    function tick(now) {
        owed += Math.min((now - last) / 1000, 0.05);
        last = now;
        for (; owed >= STEP; owed -= STEP) step();
        if (resting()) {
            for (const b of bodies) { b.x = b.homeX; b.y = b.homeY; b.vx = b.vy = 0; }
            draw();
            frame = 0;
            return;
        }
        draw();
        frame = requestAnimationFrame(tick);
    }

    function wake() {
        clearTimeout(waiting);
        if (frame || calm.matches) return;
        last = performance.now(); owed = 0;
        frame = requestAnimationFrame(tick);
    }

    function locate(event) {
        const box = svg.getBoundingClientRect(), scale = width / box.width;
        return { x: (event.clientX - box.left) * scale, y: (event.clientY - box.top) * scale, at: event.timeStamp };
    }

    /* The pointer acts like a fast, solid ball: what it runs into flies off, light bubbles further than heavy
       ones. A slow pointer hardly pushes, so a bubble can still be caught. */
    function sweep(from, to) {
        const seconds = Math.max((to.at - from.at) / 1000, 0.004);
        const dx = to.x - from.x, dy = to.y - from.y, length = dx * dx + dy * dy;
        if (!length || seconds > 0.2) return;
        const speed = Math.hypot(dx, dy) / seconds, ease = Math.min(1, TOP_SPEED / speed);
        const px = dx / seconds * ease, py = dy / seconds * ease;
        for (const b of bodies) {
            if (b === held) continue;
            // Closest point of the pointer's path, so that a quick flick can't jump over a bubble.
            const along = Math.max(0, Math.min(1, ((b.x - from.x) * dx + (b.y - from.y) * dy) / length));
            let nx = b.x - (from.x + dx * along), ny = b.y - (from.y + dy * along);
            const distance = Math.hypot(nx, ny);
            if (distance > b.r + REACH) continue;
            if (distance < 4) { nx = dx; ny = dy; }
            const size = Math.hypot(nx, ny);
            nx /= size; ny /= size;
            const closing = (px - b.vx) * nx + (py - b.vy) * ny;
            if (closing <= 0) continue;
            const push = closing * 1.1 * Math.sqrt(lightest / b.mass);
            b.vx += nx * push; b.vy += ny * push;
            limit(b);
        }
        wake();
    }

    function onMove(event) {
        const now = locate(event);
        if (held) { target = now; wake(); }
        else if (pointer && event.pointerType !== "touch" && !calm.matches) sweep(pointer, now);
        pointer = now;
    }

    function onDown(event) {
        if (calm.matches || held || event.button > 0) return;
        const spot = locate(event);
        const hit = bodies.find((b) => Math.hypot(b.x - spot.x, b.y - spot.y) <= b.r + 4);
        if (hit) {
            held = hit; target = spot;
            svg.setPointerCapture(event.pointerId);
            svg.classList.add("holding");
            svg.appendChild(hit.group);  // on top while it is held
        } else {
            for (const b of bodies) {    // a tap beside the bubbles sends a small shock through them
                const dx = b.x - spot.x, dy = b.y - spot.y, distance = Math.hypot(dx, dy) || 1;
                const push = 420 * Math.exp(-distance / 110) * Math.sqrt(lightest / b.mass);
                b.vx += dx / distance * push; b.vy += dy / distance * push;
            }
        }
        pointer = spot;
        wake();
    }

    function onUp() {
        held = null;
        svg.classList.remove("holding");
        wake();
    }

    function onLeave() { if (!held) pointer = null; }

    function onCalm() {
        if (!calm.matches) return;
        cancelAnimationFrame(frame); clearTimeout(waiting);
        frame = 0; held = null;
        for (const b of bodies) { b.x = b.homeX; b.y = b.homeY; b.vx = b.vy = 0; }
        draw();
    }

    svg.addEventListener("pointermove", onMove);
    svg.addEventListener("pointerdown", onDown);
    svg.addEventListener("pointerup", onUp);
    svg.addEventListener("pointercancel", onUp);
    svg.addEventListener("pointerleave", onLeave);
    calm.addEventListener("change", onCalm);
    draw();
    // First visit: show the holdings evenly spread for a moment, then let them fall into place.
    waiting = setTimeout(wake, before ? 0 : 700);

    return () => {
        cancelAnimationFrame(frame); clearTimeout(waiting);
        calm.removeEventListener("change", onCalm);
    };
}
"""

# pan-y keeps a phone scrolling when a finger moves up or down over the bubbles.
_STYLE = """
svg {display: block; width: 100%; height: auto; user-select: none; -webkit-user-select: none; touch-action: pan-y;}
text {font: 600 14px system-ui, sans-serif; text-anchor: middle; pointer-events: none;}
.ball {cursor: grab;}
.holding, .holding .ball {cursor: grabbing;}
@media (prefers-reduced-motion: reduce) {.ball {cursor: default;}}
"""

_component = st.components.v2.component(
    "offherd_holdings", html='<div class="stage"></div>', css=_STYLE, js=_SCRIPT,
)


def draw_holdings(balls, links, size, colors, label):
    """Draw the bubbles.

    balls: a list of {"name", "x", "y", "x0", "y0", "r"}, with the resting place and the starting place.
    links: pairs of positions in balls to join with a line. colors: ball, back, ink and text.
    """
    width, height = size
    _component(key="holdings_play", data={
        "width": width, "height": height, "balls": balls, "links": links, "colors": colors, "label": label,
    })
