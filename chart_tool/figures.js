// The Fundamental side of the chart: a company's results on the same time line as its price. fundamentals.py has the
// figures, and chart.js decides when to draw them.
//
// The first half is plain math and words, so that it can be tested by itself. The rest draws.

const EVERY = { yearly: { name: 'Yearly' }, quarterly: { name: 'Quarterly' } };
const YEAR_SECONDS = 365.25 * 86400;

// What a large number is counted in, as [size, how it is written]. L cr is a lakh crore, and cr a crore, or ten million.
const SIZES = {
  $: [[1e12, 'T'], [1e9, 'B'], [1e6, 'M'], [1e3, 'K']],
  '₹': [[1e12, ' L cr'], [1e7, ' cr'], [1e5, ' L'], [1e3, 'K']],
};
export const sizeOf = (size, money) => (SIZES[money] || SIZES.$).find(([least]) => size >= least) || [1, ''];

function shortNumber(value, money) {
  const size = Math.abs(value), [divide, unit] = sizeOf(size, money);
  const number = size / divide;
  if (unit === ' cr' && number >= 1000) return `${Math.round(number).toLocaleString('en-IN')}${unit}`;
  return `${number.toFixed(number >= 100 ? 0 : number >= 10 ? 1 : 2)}${unit}`;
}

// A value as people write it. short leaves out decimals that an axis doesn't need.
export function writeFigure(value, unit, short = false, money = '$') {
  const sign = value < 0 ? '-' : '', size = Math.abs(value), trim = text => (short ? text.replace(/\.0+(?=\D|$)|(\.\d*?[1-9])0+(?=\D|$)/, '$1') : text);
  if (unit === 'money') return `${sign}${money}${trim(shortNumber(size, money))}`;
  if (unit === 'perShare') return `${sign}${money}${trim(size.toFixed(2))}`;
  if (unit === 'percent') return `${sign}${trim((100 * size).toFixed(size >= 1 ? 0 : 1))}%`;
  if (unit === 'shares') return `${sign}${trim(shortNumber(size, money))}`;
  return `${sign}${trim(size.toFixed(size >= 100 ? 0 : size >= 10 ? 1 : 2))}`;
}

export function middle(values) {
  const sorted = values.filter(value => value !== null).sort((a, b) => a - b), half = sorted.length >> 1;
  return sorted.length % 2 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2;
}

const inYears = years => (Math.round(years) <= 1 ? 'a year' : `${Math.round(years)} years`);

// The trend in one plain sentence, and in a few words for a card. rate is null where growth has no meaning.
export function trendOf(times, values, unit, monthly = false, money = '$') {
  const list = values.map((value, i) => ({ value, time: times[i] })).filter(({ value }) => value !== null && value !== undefined);
  const first = list[0], last = list[list.length - 1], years = (last.time - first.time) / YEAR_SECONDS;
  const say = value => writeFigure(value, unit, false, money);
  const old = times[times.length - 1] - last.time > 1.1 * YEAR_SECONDS, now = old ? `in ${new Date(last.time * 1000).getUTCFullYear()}` : 'now'; // some companies stop reporting a figure
  const told = ({ sentence, few }) => ({ sentence: old && !sentence.includes(now) ? `${sentence.slice(0, -1)}, up to ${now.slice(3)}.` : sentence, few: old ? now[0].toUpperCase() + now.slice(1) : few });
  if (years < 0.9) return told({ sentence: `${say(last.value)} ${now}.`, few: '' });
  if (monthly) {
    const usual = middle(list.map(({ value }) => value)), apart = last.value / usual - 1;
    const place = Math.abs(apart) < 0.1 ? 'close to' : apart > 0 ? 'above' : 'below';
    return told({ sentence: `${say(last.value)} ${now}, ${place} its middle value of ${say(usual)} over ${inYears(years)}.`, few: place === 'close to' ? 'Near usual' : `${place === 'above' ? 'Above' : 'Below'} usual` });
  }
  if (unit === 'percent' || unit === 'times') {
    const [from, to] = [say(first.value), say(last.value)], way = last.value > first.value ? 'up from' : 'down from';
    if (to === from) return told({ sentence: `${to} ${now}, the same as ${inYears(years)} earlier.`, few: 'Unchanged' });
    return told({ sentence: `${to} ${now}, ${way} ${from} ${inYears(years)} earlier.`, few: `Was ${from}` });
  }
  if (!(first.value > 0) || !(last.value > 0)) {
    if (first.value <= 0 && last.value <= 0) return told({ sentence: `Not above zero at the start or now. It was ${say(first.value)} and is ${say(last.value)}.`, few: 'Below zero' });
    return told(last.value > 0 ? { sentence: `Turned positive: from ${say(first.value)} to ${say(last.value)} in ${inYears(years)}.`, few: 'Turned positive' }
      : { sentence: `Turned negative: from ${say(first.value)} to ${say(last.value)} in ${inYears(years)}.`, few: 'Turned negative' });
  }
  const rate = (last.value / first.value) ** (1 / years) - 1, size = `${(100 * Math.abs(rate)).toFixed(Math.abs(rate) < 0.1 ? 1 : 0)}%`;
  if (Math.abs(rate) < 0.005) return told({ sentence: `About the same as ${inYears(years)} earlier.`, few: 'Steady' });
  return told({ sentence: `${rate > 0 ? 'Grew' : 'Shrank'} ${size} a year on average over ${inYears(years)}.`, few: `${rate > 0 ? '+' : '-'}${size} a year` });
}

// The stretch of time each result covers, as [from, to] in seconds. The last 12 months only fill the part after the last year.
export function spansOf(times, every, latest = false) {
  const usual = every === 'yearly' ? YEAR_SECONDS : YEAR_SECONDS / 4;
  return times.map((to, i) => {
    const from = i ? times[i - 1] : to - usual;
    return [latest && i === times.length - 1 ? from : Math.max(from, to - usual * 1.15), to];
  });
}

// Which figures share a part of the chart: those in the same unit, as long as one scale fits them all. sizes holds
// each figure's usual size. Amounts always stay together, since profit is meant to be seen as a slice of the revenue.
const MOST_APART = 4;
export function partsOf(keys, measures, sizes = {}) {
  const parts = [];
  for (const key of keys) {
    const { unit } = measures[key], size = sizes[key] || 1;
    const part = parts.find(other => other.unit === unit && (unit === 'money' || other.keys.every(near => Math.max(size, sizes[near] || 1) <= MOST_APART * Math.min(size, sizes[near] || 1))));
    if (part) part.keys.push(key);
    else parts.push({ unit, keys: [key] });
  }
  return parts;
}

// Companies end their years in different months. To stand side by side, a result takes the place of the other company's
// nearest one, and where two are near the same one, the nearest wins. Results with nothing near keep their own place.
export function alongside(points, others) {
  const taken = new Map(), alone = [];
  for (const point of points) {
    const near = others.reduce((best, other) => (Math.abs(other.to - point.to) < Math.abs(best.to - point.to) ? other : best));
    const apart = Math.abs(near.to - point.to), now = taken.get(near);
    if (apart > (point.to - point.from) / 2 && !point.partial) alone.push(point);
    else if (!now || apart < now.apart) taken.set(near, { apart, point: { ...point, from: near.from, to: near.to } });
  }
  const placed = [...taken.values()].map(({ point }) => point);
  return [...alone.filter(point => placed.every(other => point.to <= other.from || point.from >= other.to)), ...placed].sort((a, b) => a.to - b.to);
}

// ---------------------------------------------------------------- drawing

// Amounts are bars, because their size matters. Rates and ratios are dots on a dotted line, because their direction does.
// Whatever follows the price has a value for every month, and is a plain line.
const formOf = spec => (spec.monthly ? 'line' : ['percent', 'times'].includes(spec.unit) ? 'dots' : 'bars');
const PART_TITLES = { money: 'Amounts', perShare: 'Per share', percent: 'Percent', times: 'Times', shares: 'Shares' };
const monthOf = second => new Date(second * 1000).toLocaleDateString('en-US', { timeZone: 'UTC', month: 'short', year: 'numeric' });

function registerFigures(money) {
  for (const unit of Object.keys(PART_TITLES)) {
    const write = value => writeFigure(+value, unit, true, money);
    KLine.registerYAxis({ name: `offherd ${unit} ${money}`, displayValueToText: write, createTicks: ({ defaultTicks }) => defaultTicks.map(tick => ({ ...tick, text: write(tick.value) })) });
  }
  KLine.registerIndicator({
    name: 'OFFHERD_FIGURES', shortName: '', series: 'normal', precision: 2, shouldFormatBigNumber: true, figures: [], shouldUpdate: () => true,
    // One row per price bar, with the value of the result it falls in, so that the scale and the crosshair find it
    calc: (bars, { extendData }) => {
      const rows = bars.map(() => ({})), { series = [] } = extendData || {};
      const placeOf = second => { // the bar in which a moment falls, counted in parts of a bar
        const stamp = second * 1000, after = bars.findIndex(bar => bar.timestamp > stamp);
        if (after < 0) return bars.length - 1;
        if (!after) return -1;
        return after - 1 + (stamp - bars[after - 1].timestamp) / (bars[after].timestamp - bars[after - 1].timestamp);
      };
      for (const line of series) {
        line.places = line.points.map(({ from, to }) => [placeOf(from), placeOf(to)]);
        line.points.forEach(({ value, period }, i) => {
          const [from, to] = line.places[i];
          for (let k = Math.max(Math.floor(from) + 1, 0); k <= to; k += 1) Object.assign(rows[k], { [line.id]: value, ...(line.form === 'bars' && { zero: 0 }), [`${line.id} period`]: period });
        });
        if (line.form === 'line') { // each month's value stays until the next
          let last;
          rows.forEach(row => { if (row[line.id] === undefined) { if (last) Object.assign(row, last); } else last = { [line.id]: row[line.id], [`${line.id} period`]: row[`${line.id} period`] }; });
        }
      }
      // After the newest result, it stays the one to read
      for (const line of series) {
        const last = rows.findLastIndex(row => row[line.id] !== undefined);
        if (last >= 0) for (let k = last + 1; k < rows.length; k += 1) Object.assign(rows[k], { [line.id]: rows[last][line.id], [`${line.id} period`]: rows[last][`${line.id} period`] });
      }
      return rows;
    },
    draw: ({ ctx, bounding, xAxis, yAxis, indicator }) => {
      const { series = [], colors, unit } = indicator.extendData || {}, bars = series.filter(({ form }) => form === 'bars'), write = value => writeFigure(value, unit, false, money);
      const xOf = place => xAxis.convertToPixel(Math.floor(place)) + (place - Math.floor(place)) * (xAxis.convertToPixel(1) - xAxis.convertToPixel(0)), inside = (a, b) => b >= 0 && a <= bounding.width;
      ctx.save();
      ctx.font = `600 11px ${FONT}`;
      ctx.textAlign = 'center';
      if (bars.length) {
        const zero = yAxis.convertToPixel(0);
        ctx.fillStyle = colors.edge;
        ctx.fillRect(0, Math.round(zero), bounding.width, 1);
        const typical = line => middle(line.places.map(([a, b]) => xOf(b) - xOf(a))) * 0.84;
        const named = bars.every(line => line.points.every(({ value }) => ctx.measureText(write(value)).width < Math.min(typical(line) / bars.length, 90) - 2)); // every bar gets its number, or none
        bars.forEach((line, k) => line.places.forEach(([a, b], i) => {
          const from = xOf(a), to = xOf(b), { value, partial } = line.points[i], room = (to - from) * 0.84, width = Math.min(room / bars.length, 90);
          if (!inside(from, to) || b < 0) return;
          const x = (from + to) / 2 - width * bars.length / 2 + k * width, y = yAxis.convertToPixel(value), gap = width > 8 ? 1.5 : 0;
          ctx.globalAlpha = partial ? 0.55 : 1;
          ctx.fillStyle = line.color;
          ctx.fillRect(x + gap / 2, Math.min(y, zero), Math.max(width - gap, 1), Math.max(Math.abs(zero - y), 1));
          ctx.globalAlpha = 1;
          const text = write(value);
          if (named && ctx.measureText(text).width < width + 8) {
            ctx.fillStyle = colors.ink;
            ctx.textBaseline = value < 0 ? 'top' : 'bottom';
            ctx.fillText(text, x + width / 2, y + (value < 0 ? 3 : -3));
          }
        }));
      }
      for (const line of series.filter(({ form }) => form !== 'bars')) {
        const dots = line.form === 'dots', points = line.places.map(([a, b], i) => ({ x: dots ? (xOf(a) + xOf(b)) / 2 : xOf(b), y: yAxis.convertToPixel(line.points[i].value), wide: xOf(b) - xOf(a), value: line.points[i].value, seen: b >= 0 })).filter(({ seen }) => seen);
        ctx.strokeStyle = ctx.fillStyle = line.color;
        ctx.lineWidth = 2;
        ctx.lineJoin = 'round';
        ctx.setLineDash(dots ? [2, 4] : []);
        ctx.lineCap = dots ? 'round' : 'butt';
        ctx.beginPath();
        points.forEach(({ x, y }, i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.stroke();
        ctx.setLineDash([]);
        if (!dots) continue;
        const usual = middle(points.map(({ wide }) => wide)), named = series.length === 1 && points.every(({ value }) => ctx.measureText(write(value)).width + 4 < usual);
        for (const [i, { x, y, wide, value }] of points.entries()) {
          ctx.beginPath();
          ctx.arc(x, y, wide > 14 ? 4 : 2.5, 0, 2 * Math.PI);
          ctx.fillStyle = line.color;
          ctx.fill();
          if (named) {
            ctx.fillStyle = colors.ink;
            const valley = [points[i - 1], points[i + 1]].every(near => !near || near.y < y); // the lines go up from here
            ctx.textBaseline = valley ? 'top' : 'bottom';
            ctx.fillText(write(value), x, y + (valley ? 7 : -7));
          }
        }
      }
      ctx.restore();
      return true;
    },
  });
}

// Ready-made sets, by the question they answer. Their names are the groups in fundamentals.py.
const FIGURE_SETS = {
  growth: ['revenue', 'grossProfit', 'netIncome', 'netMargin'], value: ['pe', 'ps', 'peg'], quality: ['grossMargin', 'operatingMargin', 'netMargin', 'roe'],
  safety: ['cash', 'debt', 'currentRatio'], owners: ['eps', 'dividendPerShare', 'shares'],
};
const MOST_FIGURES = 8;

// The rows around the chart on the Fundamental side: which figures are on it, and what they say. chart.js owns the chart.
class Figures {
  constructor(tool) {
    this.tool = tool;
    this.top = el('div', { class: 'figures' });
    this.words = el('div', { class: 'figures words' });
  }

  get all() {
    return this.tool.data.figures;
  }

  // What a company reported for one measure: every month for a price multiple, otherwise each year or quarter
  part(key, ticker = this.tool.symbol) {
    const company = (this.all || {})[ticker], spec = this.all.measures[key];
    if (!company || !spec) return null;
    const names = spec.monthly ? ['monthly'] : this.tool.layout.every === 'quarterly' ? ['quarterly', 'yearly'] : ['yearly', 'quarterly'];
    const kind = names.find(name => company[name].values[key]);
    return kind ? { kind, t: company[kind].t, v: company[kind].values[key], latest: Boolean(company[kind].latest) } : null;
  }

  // The chosen figures this company has. Another company may lack some, and they come back with the next one.
  shown() {
    return this.tool.layout.figures.filter(key => this.all.measures[key] && this.part(key));
  }

  // The parts below the price, each with its lines for the drawing above
  parts() {
    const { tool } = this, { measures } = this.all, rivals = Object.keys(tool.data.compare).filter(ticker => this.all[ticker]);
    let used = 0;
    const sizes = Object.fromEntries(this.shown().map(key => [key, middle(this.part(key).v.map(value => (value === null ? null : Math.abs(value))))]));
    if (rivals.length) { // one part for each figure, where a company has the color of its price line
      const colorOf = Object.fromEntries([[tool.symbol, tool.colors.figures[0]], ...tool.layout.compare.map((ticker, i) => [ticker, tool.colors.compared[i]])]);
      return this.shown().map(key => {
        const [own, ...others] = [tool.symbol, ...rivals].map(ticker => ({ ticker, line: this.line(key, ticker, true) })).filter(({ line }) => line);
        return { unit: measures[key].unit, series: [own, ...others.map(({ ticker, line }) => ({ ticker, line: line.form === 'line' ? line : { ...line, points: alongside(line.points, own.line.points) } }))].map(({ ticker, line }) => ({ ...line, color: colorOf[ticker] })) };
      });
    }
    return partsOf(this.shown(), measures, sizes).map(({ unit, keys }) => ({
      unit,
      series: keys.flatMap(key => [tool.symbol, ...rivals].map(ticker => this.line(key, ticker, rivals.length > 0)).filter(Boolean)).map(line => ({ ...line, color: tool.colors.figures[used++ % tool.colors.figures.length] })),
    }));
  }

  line(key, ticker, named) {
    const spec = this.all.measures[key], part = this.part(key, ticker);
    if (!part) return null;
    const { kind, t, v, latest } = part, spans = kind === 'monthly' ? t.map(second => [second - 30 * 86400, second]) : spansOf(t, kind, latest);
    const periodOf = i => (kind === 'monthly' ? monthOf(t[i]) : `${kind === 'quarterly' ? '3 months' : latest && i === t.length - 1 ? '12 months' : 'year'} to ${monthOf(t[i])}`);
    return {
      id: `${ticker} ${key}`, key, name: named ? `${this.tool.short(ticker)} ${spec.name}` : spec.name, form: formOf(spec),
      points: v.map((value, i) => ({ value, from: spans[i][0], to: spans[i][1], period: periodOf(i), partial: latest && i === t.length - 1 })).filter(({ value }) => value !== null),
    };
  }

  choose(keys) {
    const { layout } = this.tool;
    layout.figures = keys.slice(0, MOST_FIGURES);
    this.tool.save();
    this.tool.drawIndicators();
  }

  draw() {
    const { tool } = this, { measures, groups } = this.all, shown = this.shown(), money = tool.money;
    const colorOf = Object.fromEntries(tool.figureParts.flatMap(({ series }) => series).reverse().map(({ key, color }) => [key, color])); // the company's own color, where others are compared
    const has = key => measures[key] && this.part(key);
    const sets = Object.entries(FIGURE_SETS).map(([name, keys]) => [name, keys.filter(has)]).filter(([, keys]) => keys.length);
    const tabs = el('div', { class: 'tabs', role: 'group', 'aria-label': 'Ready-made sets' }, ...sets.map(([name, keys]) => {
      const on = keys.join() === shown.join(), node = el('button', { type: 'button', class: on ? 'on' : '', 'aria-pressed': String(on), onclick: () => this.choose(FIGURE_SETS[name]) }, groups[name]);
      return node;
    }));
    const add = tool.button('plus', 'Choose what to show with the price', () => (tool.menuButton === add ? tool.closeMenu() : tool.openMenu(add, () => this.menu())), 'Add figures');
    add.classList.add('add');
    add.setAttribute('aria-haspopup', 'true');
    this.top.replaceChildren(tabs, el('div', { class: 'chosen' }, ...shown.map(key => {
      const { t, v } = this.part(key), spec = measures[key], known = v.filter(value => value !== null), { few } = trendOf(t, v, spec.unit, spec.monthly, money);
      const node = el('div', { class: 'figure' }, el('span', {}, el('i', { class: formOf(spec) }), spec.name), el('b', {}, writeFigure(known[known.length - 1], spec.unit, false, money)), el('small', {}, few),
        tool.button('close', `Remove ${spec.name}`, () => this.choose(shown.filter(other => other !== key))));
      node.style.setProperty('--swatch', colorOf[key]);
      node.figure = key;
      return node;
    }), add));
    this.words.replaceChildren(...shown.map(key => {
      const { t, v } = this.part(key), spec = measures[key];
      return el('p', {}, el('b', {}, `${spec.name}: ${trendOf(t, v, spec.unit, spec.monthly, money).sentence}`), ` ${spec.about}`);
    }), el('p', { class: 'source' }, `From the company's filings.${shown.some(key => this.part(key).latest) ? ' The paler bar at the end is the last 12 months.' : ''}${shown.some(key => measures[key].monthly) ? ' Price multiples use the results that were out by then.' : ''}`));
  }

  // On a phone the values under the finger are written in the boxes above, where nothing covers them
  writeAt(row) {
    for (const node of this.top.querySelectorAll('.figure')) {
      const id = `${this.tool.symbol} ${node.figure}`, spec = this.all.measures[node.figure];
      if (!row || row[id] === undefined) continue;
      node.querySelector('b').textContent = writeFigure(row[id], spec.unit, false, this.tool.money);
      node.querySelector('small').textContent = row[`${id} period`];
    }
  }

  // Every figure this company has, by group. The list stays open, so that several can be picked.
  menu() {
    const { tool } = this, { measures, groups } = this.all, shown = this.shown();
    const again = keys => { const top = tool.menu.scrollTop; this.choose(keys); tool.menuButton = this.top.querySelector('.add'); tool.menu.replaceChildren(...this.menu()); tool.menu.scrollTop = top; };
    const row = key => {
      const on = shown.includes(key);
      return el('button', { type: 'button', class: `choice${on ? ' on' : ''}`, 'aria-pressed': String(on), disabled: !on && shown.length >= MOST_FIGURES, onclick: () => again(on ? shown.filter(other => other !== key) : [...shown, key]) },
        el('b', {}, `${on ? '✓ ' : ''}${measures[key].name}`), el('small', {}, measures[key].about));
    };
    return [...(shown.length >= MOST_FIGURES ? [el('p', {}, `Up to ${MOST_FIGURES} at a time. Remove one to add another.`)] : []),
      ...Object.entries(groups).flatMap(([group, name]) => {
        const keys = Object.keys(measures).filter(key => measures[key].group === group && this.part(key));
        return keys.length ? [el('h3', {}, name), ...keys.map(row)] : [];
      })];
  }
}
