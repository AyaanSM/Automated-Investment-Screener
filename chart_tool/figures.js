// The Fundamental side of the chart: a company's results over time. chart.js opens it, and fundamentals.py has the figures.
//
// The first half is plain math and words, so that it can be tested by itself. The rest draws.

const EVERY = { yearly: { name: 'Yearly' }, quarterly: { name: 'Quarterly' } };
const YEAR_SECONDS = 365.25 * 86400;

function shortNumber(value) {
  const size = Math.abs(value), [divide, unit] = size >= 1e12 ? [1e12, 'T'] : size >= 1e9 ? [1e9, 'B'] : size >= 1e6 ? [1e6, 'M'] : size >= 1e3 ? [1e3, 'K'] : [1, ''];
  const number = size / divide;
  return `${number.toFixed(number >= 100 ? 0 : number >= 10 ? 1 : 2)}${unit}`;
}

// A value as people write it. short leaves out decimals that an axis doesn't need.
export function writeFigure(value, unit, short = false) {
  const sign = value < 0 ? '-' : '', size = Math.abs(value), trim = text => (short ? text.replace(/\.0+(?=\D|$)|(\.\d*?[1-9])0+(?=\D|$)/, '$1') : text);
  if (unit === 'money') return `${sign}$${trim(shortNumber(size))}`;
  if (unit === 'perShare') return `${sign}$${trim(size.toFixed(2))}`;
  if (unit === 'percent') return `${sign}${trim((100 * size).toFixed(size >= 1 ? 0 : 1))}%`;
  if (unit === 'shares') return `${sign}${trim(shortNumber(size))}`;
  return `${sign}${trim(size.toFixed(size >= 100 ? 0 : size >= 10 ? 1 : 2))}`;
}

export function middle(values) {
  const sorted = values.filter(value => value !== null).sort((a, b) => a - b), half = sorted.length >> 1;
  return sorted.length % 2 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2;
}

const inYears = years => (Math.round(years) <= 1 ? 'a year' : `${Math.round(years)} years`);

// The trend in one plain sentence, and in a few words for a card. rate is null where growth has no meaning.
export function trendOf(times, values, unit, monthly = false) {
  const list = values.map((value, i) => ({ value, time: times[i] })).filter(({ value }) => value !== null && value !== undefined);
  const first = list[0], last = list[list.length - 1], years = (last.time - first.time) / YEAR_SECONDS;
  const say = value => writeFigure(value, unit);
  if (years < 0.9) return { sentence: `${say(last.value)} now.`, few: '' };
  if (monthly) {
    const usual = middle(list.map(({ value }) => value)), apart = last.value / usual - 1;
    const place = Math.abs(apart) < 0.1 ? 'close to' : apart > 0 ? 'above' : 'below';
    return { sentence: `${say(last.value)} now, ${place} its middle value of ${say(usual)} over ${inYears(years)}.`, few: place === 'close to' ? 'Near usual' : `${place === 'above' ? 'Above' : 'Below'} usual` };
  }
  if (unit === 'percent' || unit === 'times') {
    const [from, to] = [say(first.value), say(last.value)], way = last.value > first.value ? 'up from' : 'down from';
    if (to === from) return { sentence: `${to} now, the same as ${inYears(years)} earlier.`, few: 'Unchanged' };
    return { sentence: `${to} now, ${way} ${from} ${inYears(years)} earlier.`, few: `Was ${from}` };
  }
  if (!(first.value > 0) || !(last.value > 0)) {
    if (first.value <= 0 && last.value <= 0) return { sentence: `Not above zero at the start or now. It was ${say(first.value)} and is ${say(last.value)}.`, few: 'Below zero' };
    return last.value > 0 ? { sentence: `Turned positive: from ${say(first.value)} to ${say(last.value)} in ${inYears(years)}.`, few: 'Turned positive' }
      : { sentence: `Turned negative: from ${say(first.value)} to ${say(last.value)} in ${inYears(years)}.`, few: 'Turned negative' };
  }
  const rate = (last.value / first.value) ** (1 / years) - 1, size = `${(100 * Math.abs(rate)).toFixed(Math.abs(rate) < 0.1 ? 1 : 0)}%`;
  if (Math.abs(rate) < 0.005) return { sentence: `About the same as ${inYears(years)} earlier.`, few: 'Steady' };
  return { sentence: `${rate > 0 ? 'Grew' : 'Shrank'} ${size} a year on average over ${inYears(years)}.`, few: `${rate > 0 ? '+' : '-'}${size} a year` };
}

// Round numbers for an axis that covers low to high
export function axisTicks(low, high, count = 5) {
  const rough = (high - low) / count || 1, power = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 2.5, 5, 10].find(times => times * power >= rough * 0.999) * power;
  const ticks = [];
  for (let k = Math.ceil(low / step - 1e-9); k * step <= high + step * 1e-9; k += 1) ticks.push(k * step);
  return ticks;
}

// The value one year before, for "up 12% on a year before"
export function yearBefore(times, values, at) {
  const wanted = times[at] - YEAR_SECONDS;
  const place = times.findIndex((time, i) => i < at && Math.abs(time - wanted) < 20 * 86400 && values[i] !== null);
  return place < 0 ? null : values[place];
}

// ---------------------------------------------------------------- drawing

const monthOf = (second, options) => new Date(second * 1000).toLocaleDateString('en-US', { timeZone: 'UTC', ...options });

function shape(tag, attributes, ...children) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

// A line that breaks where a value is missing
function pathOf(points) {
  let open = false;
  return points.map(point => {
    if (!point) { open = false; return ''; }
    const step = `${open ? 'L' : 'M'}${point[0].toFixed(1)} ${point[1].toFixed(1)}`;
    open = true;
    return step;
  }).join('');
}

class Figures {
  constructor(tool) {
    this.tool = tool;
    this.root = el('div', { class: 'figures' });
    this.width = 0;
    this.sizes = new ResizeObserver(() => { if (this.root.clientWidth && this.root.clientWidth !== this.width) this.draw(); });
    this.sizes.observe(this.root);
  }

  // What a measure has to show: every month for a price multiple, and otherwise each year or quarter
  part(key, company = this.own, every = this.tool.layout.every) {
    if (!company) return null;
    const names = this.all.measures[key].monthly ? ['monthly'] : every === 'quarterly' ? ['quarterly', 'yearly'] : ['yearly', 'quarterly'];
    const name = names.find(kind => company[kind].values[key]);
    return name ? { kind: name, t: company[name].t, v: company[name].values[key], latest: company[name].latest } : null;
  }

  title() {
    return this.all.measures[this.key].name;
  }

  draw() {
    const { tool } = this, { layout } = tool;
    this.all = tool.data.figures;
    this.own = this.all[tool.symbol];
    this.width = this.root.clientWidth;
    if (!this.width) return;
    const { measures, groups } = this.all, shown = Object.keys(measures).filter(key => this.part(key));
    this.key = shown.includes(layout.figure) ? layout.figure : shown[0];
    const spec = measures[this.key], group = spec.group;
    const show = key => { layout.figure = key; tool.save(); this.draw(); };
    const press = (text, on, onclick) => {
      const node = el('button', { type: 'button', class: on ? 'on' : '', 'aria-pressed': String(on), onclick }, text);
      return node;
    };
    const tabs = el('div', { class: 'tabs', role: 'group', 'aria-label': 'What to look at' }, ...Object.entries(groups).filter(([key]) => shown.some(name => measures[name].group === key))
      .map(([key, name]) => press(name, key === group, () => show(shown.find(other => measures[other].group === key)))));
    const cards = el('div', { class: 'cards' }, ...shown.filter(key => measures[key].group === group).map(key => this.card(key, () => show(key))));
    const scrolled = this.cards && this.cards.group === group ? this.cards.node.scrollLeft : 0;

    const part = this.part(this.key), { t, v } = part, story = trendOf(t, v, spec.unit, spec.monthly);
    const choices = [];
    if (!spec.monthly && this.own.yearly.values[this.key] && this.own.quarterly.values[this.key]) {
      choices.push(el('div', { class: 'modes', role: 'group', 'aria-label': 'How often' }, ...Object.entries(EVERY).map(([key, { name }]) => press(name, part.kind === key, () => { layout.every = key; tool.save(); this.draw(); }))));
    }
    choices.push(press('Share price', layout.price, () => { layout.price = !layout.price; tool.save(); this.draw(); }));
    choices[choices.length - 1].classList.add('toggle');
    this.readout = el('div', { class: 'readout', 'aria-live': 'polite' });
    this.keys = el('div', { class: 'keys' });
    this.stage = el('div', { class: 'plot' });
    this.root.replaceChildren(tabs, cards, el('div', { class: 'head' }, el('div', { class: 'now' }, el('h3', {}, spec.name), this.readout), el('div', { class: 'choices' }, ...choices)),
      this.keys, this.stage, el('p', { class: 'story' }, el('b', {}, story.sentence), ` ${spec.about}`),
      el('p', { class: 'source' }, `From the company's filings with the SEC.${part.latest ? ' The last point is the last 12 months.' : ''}${spec.monthly ? ' Each month uses the results that were out by then.' : ''}`));
    cards.scrollLeft = scrolled;
    this.cards = { group, node: cards };
    const on = cards.querySelector('.on');
    if (on && (on.offsetLeft < cards.scrollLeft || on.offsetLeft + on.offsetWidth > cards.scrollLeft + cards.clientWidth)) cards.scrollLeft = on.offsetLeft - 8;
    this.plot(part, spec);
  }

  card(key, onclick) {
    const spec = this.all.measures[key], { t, v } = this.part(key, this.own, 'yearly'), known = v.filter(value => value !== null), on = key === this.key;
    const width = 120, height = 34, c = this.tool.colors, low = Math.min(...known, spec.monthly ? Infinity : 0), high = Math.max(...known, spec.monthly ? -Infinity : 0);
    const y = value => height - 2 - (height - 4) * (value - low) / (high - low || 1), step = width / v.length;
    const picture = shape('svg', { viewBox: `0 0 ${width} ${height}`, preserveAspectRatio: 'none', 'aria-hidden': 'true' });
    if (spec.monthly) picture.append(shape('path', { d: pathOf(v.map((value, i) => (value === null ? null : [i * step, y(value)]))), fill: 'none', stroke: c.accent, 'stroke-width': 1.6, 'vector-effect': 'non-scaling-stroke' }));
    else v.forEach((value, i) => { if (value !== null) picture.append(shape('rect', { x: i * step + step * 0.15, width: step * 0.7, y: Math.min(y(value), y(0)), height: Math.max(Math.abs(y(value) - y(0)), 0.8), fill: value < 0 ? c.down : c.accent })); });
    const { few } = trendOf(t, v, spec.unit, spec.monthly);
    return el('button', { type: 'button', class: `card${on ? ' on' : ''}`, 'aria-pressed': String(on), onclick }, el('span', {}, spec.name), el('b', {}, writeFigure(known[known.length - 1], spec.unit)), picture, el('small', {}, few || '\u00a0'));
  }

  // How the period of one point is called
  period({ kind, t, latest }, i, axis = false) {
    if (kind === 'monthly') return monthOf(t[i], { month: 'long', year: 'numeric' });
    if (axis) return kind === 'yearly' ? (latest && i === t.length - 1 ? 'Now' : monthOf(t[i], { year: 'numeric' })) : `${monthOf(t[i], { month: 'short' })} ’${monthOf(t[i], { year: '2-digit' })}`;
    const end = monthOf(t[i], { month: 'long', year: 'numeric' });
    return kind === 'yearly' ? (latest && i === t.length - 1 ? `12 months to ${end}` : `Year to ${end}`) : `3 months to ${end}`;
  }

  plot(part, spec) {
    const { tool, width } = this, c = tool.colors, { t, v, kind } = part, small = width < 700, full = tool.root.classList.contains('full');
    const height = full ? Math.max(window.innerHeight - (small ? 440 : 400), 220) : small ? 250 : Math.min(Math.max((tool.options.height || 600) - 150, 280), 420);
    const right = 58, bottom = 26, top = 12, inner = width - right, count = t.length, band = inner / count;
    const rivals = Object.entries(tool.data.compare).map(([ticker], i) => ({ ticker, color: c.compared[i], part: this.part(this.key, this.all[ticker], kind) }));
    const compared = rivals.filter(rival => rival.part && rival.part.kind === kind);
    const asBars = !spec.monthly && !compared.length && !['percent', 'times'].includes(spec.unit);

    // A period's place, and anything in between, such as another company's year end or a day's price
    const at = second => {
      let i = t.findIndex(time => time > second);
      if (i < 0) i = count - 1;
      if (i === 0) i = 1;
      return band * (i - 0.5 + (second - t[i - 1]) / (t[i] - t[i - 1]));
    };
    const inside = x => x >= 0 && x <= inner;
    const lines = compared.map(rival => ({ ...rival, points: rival.part.t.map((time, i) => ({ x: at(time), value: rival.part.v[i], i })).filter(({ x, value }) => value !== null && inside(x)) }));
    const all = [...v.filter(value => value !== null), ...lines.flatMap(({ points }) => points.map(({ value }) => value))];
    let low = Math.min(...all), high = Math.max(...all);
    if (asBars || (low > 0 && low < high * 0.5)) low = Math.min(low, 0);
    if (asBars) high = Math.max(high, 0);
    const spare = (high - low || Math.abs(high) || 1) * 0.06;
    if (high !== 0) high += spare;
    if (low !== 0) low -= spare;
    const y = value => top + (height - top - bottom) * (1 - (value - low) / (high - low));
    const svg = shape('svg', { width, height, viewBox: `0 0 ${width} ${height}`, role: 'img', tabindex: 0, 'aria-label': `${spec.name} over time. ${trendOf(t, v, spec.unit, spec.monthly).sentence}`, 'font-family': FONT, 'font-size': 12, 'font-weight': 500 });

    for (const tick of axisTicks(low, high, small ? 4 : 5)) {
      svg.append(shape('line', { x1: 0, x2: inner, y1: y(tick), y2: y(tick), stroke: Math.abs(tick) < 1e-9 ? c.edge : c.grid }), shape('text', { x: inner + 8, y: y(tick) + 4, fill: c.muted }, writeFigure(tick, spec.unit, true)));
    }
    const wide = kind === 'quarterly' ? 58 : 44;
    if (kind === 'monthly') {
      const starts = t.map((time, i) => [monthOf(time, { year: 'numeric' }), i]).filter(([year], i, list) => i && year !== list[i - 1][0]), skip = Math.ceil(wide * starts.length / inner);
      starts.forEach(([year, i], k) => { if ((starts.length - 1 - k) % skip === 0 && band * i < inner - 20) svg.append(shape('text', { x: band * i, y: height - 6, fill: c.muted, 'text-anchor': i * band < 16 ? 'start' : 'middle' }, year)); });
    } else {
      const skip = Math.ceil(wide / band);
      t.forEach((_, i) => { if ((count - 1 - i) % skip === 0) svg.append(shape('text', { x: band * (i + 0.5), y: height - 6, fill: c.muted, 'text-anchor': 'middle' }, this.period(part, i, true))); });
    }

    const bars = [];
    if (asBars) {
      v.forEach((value, i) => {
        if (value === null) return;
        const w = Math.min(band * 0.68, 64), from = y(Math.max(value, 0)), to = y(Math.min(value, 0));
        bars[i] = shape('rect', { x: band * (i + 0.5) - w / 2, width: w, y: from, height: Math.max(to - from, 1), rx: Math.min(3, w / 4), fill: value < 0 ? c.down : c.accent });
        svg.append(bars[i]);
      });
    } else {
      if (spec.monthly) {
        const usual = middle(v), line = y(usual);
        svg.append(shape('line', { x1: 0, x2: inner, y1: line, y2: line, stroke: c.muted, 'stroke-dasharray': '5 5' }));
      }
      const draw = (points, color, size) => {
        svg.append(shape('path', { d: pathOf(points), fill: 'none', stroke: color, 'stroke-width': size, 'stroke-linejoin': 'round' }));
        if (kind !== 'monthly') points.forEach(point => { if (point) svg.append(shape('circle', { cx: point[0], cy: point[1], r: 3.5, fill: color, stroke: c.surface, 'stroke-width': 1.5 })); });
      };
      lines.forEach(({ points, color }) => draw(points.map(({ x, value }) => [x, y(value)]), color, 2));
      draw(v.map((value, i) => (value === null ? null : [band * (i + 0.5), y(value)])), c.accent, 2.5);
    }

    const { price } = tool.layout, priceColor = c.lines[0];
    if (price) {
      const days = tool.daily.filter(({ timestamp }) => timestamp / 1000 >= t[0]).filter((_, i, list) => i % Math.ceil(list.length / 400) === 0 || i === list.length - 1);
      const least = Math.min(...days.map(({ close }) => close)), most = Math.max(...days.map(({ close }) => close));
      const place = days.map(({ timestamp, close }) => [Math.min(at(timestamp / 1000), inner), top + 6 + (height - top - bottom - 12) * (1 - (close - least) / (most - least || 1))]);
      svg.append(shape('path', { d: pathOf(place), fill: 'none', stroke: c.surface, 'stroke-width': 4, opacity: 0.7 }), shape('path', { d: pathOf(place), fill: 'none', stroke: priceColor, 'stroke-width': 2 }));
    }
    const keyFor = (name, color) => { const node = el('span', {}, el('i'), name); node.style.setProperty('--swatch', color); return node; };
    const missing = rivals.filter(rival => !compared.includes(rival)).map(({ ticker }) => ticker);
    this.keys.replaceChildren(...(compared.length || price ? [keyFor(compared.length ? tool.symbol : spec.name, c.accent)] : []), ...compared.map(({ ticker, color }) => keyFor(ticker, color)),
      ...(price ? [keyFor(small ? 'Share price' : 'Share price, on its own scale', priceColor)] : []), ...(spec.monthly ? [el('span', { class: 'dashed' }, el('i'), `Middle value ${writeFigure(middle(v), spec.unit)}`)] : []),
      ...(missing.length ? [el('span', {}, `No figures for ${missing.join(', ')}`)] : []));

    // The point under the mouse or finger is written out above the chart, where a finger doesn't cover it
    const guide = shape('line', { y1: top, y2: height - bottom, stroke: c.muted, 'stroke-dasharray': '4 4', visibility: 'hidden' }), mark = shape('circle', { r: 5, fill: c.accent, stroke: c.surface, 'stroke-width': 2, visibility: 'hidden' });
    svg.append(guide, mark);
    const lastKnown = v.reduce((found, value, i) => (value === null ? found : i), 0);
    let current = lastKnown;
    const show = (i, active) => {
      current = i;
      const x = band * (i + 0.5), value = v[i], before = value === null ? null : yearBefore(t, v, i), parts = [this.period(part, i)];
      if (before !== null && ['money', 'perShare', 'shares'].includes(spec.unit) && before > 0 && value > 0) parts.push(`${value >= before ? 'up' : 'down'} ${(100 * Math.abs(value / before - 1)).toFixed(0)}% in a year`);
      else if (before !== null && value !== null) parts.push(`${writeFigure(before, spec.unit)} a year before`);
      if (price) {
        const day = tool.daily.findLast(({ timestamp }) => timestamp / 1000 <= t[i] + 4 * 86400);
        if (day) parts.push(`share price $${written(day.close)}`);
      }
      for (const { ticker, part: other } of compared) {
        const near = other.t.map((time, k) => [Math.abs(time - t[i]), k]).filter(([, k]) => other.v[k] !== null).sort((a, b) => a[0] - b[0])[0];
        if (near && near[0] < (kind === 'yearly' ? 190 : 50) * 86400) parts.push(`${ticker} ${writeFigure(other.v[near[1]], spec.unit)}`);
      }
      this.readout.replaceChildren(el('b', {}, value === null ? 'n/a' : writeFigure(value, spec.unit)), el('span', {}, parts.join(', ')));
      for (const node of [guide, mark]) node.setAttribute('visibility', active && (node === guide || (!asBars && value !== null)) ? 'visible' : 'hidden');
      guide.setAttribute('x1', x);
      guide.setAttribute('x2', x);
      if (value !== null) { mark.setAttribute('cx', x); mark.setAttribute('cy', y(value)); }
      bars.forEach((bar, k) => bar.setAttribute('opacity', !active || k === i ? 1 : 0.45));
    };
    const follow = event => show(Math.min(Math.max(Math.floor((event.clientX - svg.getBoundingClientRect().left) / band), 0), count - 1), true);
    svg.addEventListener('pointermove', follow);
    svg.addEventListener('pointerdown', follow);
    svg.addEventListener('mousedown', event => event.preventDefault()); // the outline is for the keyboard
    svg.addEventListener('pointerleave', event => { if (event.pointerType === 'mouse') show(lastKnown, false); });
    svg.addEventListener('keydown', event => {
      const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!move) return;
      event.preventDefault();
      show(Math.min(Math.max(current + move, 0), count - 1), true);
    });
    show(lastKnown, false);
    this.stage.replaceChildren(svg);
    this.svg = svg;
  }

  picture() {
    const copy = this.svg.cloneNode(true), scale = window.devicePixelRatio || 1;
    copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    copy.setAttribute('width', this.svg.clientWidth * scale);
    copy.setAttribute('height', this.svg.clientHeight * scale);
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(copy))}`;
  }

  destroy() {
    this.sizes.disconnect();
  }
}
