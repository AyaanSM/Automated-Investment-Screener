// The one chart used across the site: its toolbar, menus, drawing tools and what it remembers. chart_tool.py joins this file
// with klinecharts.min.js (as KLine) and indicators.js, and hands it to Streamlit.
//
// Everything the visitor sets or draws is kept in their own browser and never sent to the server. The server is
// only asked for prices: setTriggerValue("symbol", ...) for another stock, and ("compare", [...]) for lines to compare.
//
// data.options says how a page uses it: store (a name when the page keeps its own settings, otherwise they are shared),
// start (settings to begin with), search and choose (whether the visitor may pick the stock and the lines to compare),
// only ("lines" for values that aren't stock prices), rebase (whether compared lines start where the first one does),
// candles (whether lines are drawn as candles, made of their closing values), unit, digits and height. choices fills the list under the title, as {group: {key: name}}, and chosen is the key on show.
// A key is a symbol, or any other text that only the page understands, such as "all sectors".

const STORE = 'offherd:chart';
const MOST_CHOSEN = 4; // lines a visitor can add. A page may send more.
const MOST_INDICATORS = 10;
const MOST_STEPS = 50;
const LONG_PRESS = 500; // milliseconds, as in the library
const PRICE_PANE = 'candle_pane';
const DRAWN = 'drawing';
const FONT = 'Inter, sans-serif';

const TYPES = {
  candles: { name: 'Candles', style: 'candle_solid' }, hollow: { name: 'Hollow candles', style: 'candle_up_stroke' },
  bars: { name: 'Bars', style: 'ohlc' }, line: { name: 'Line', style: 'area' }, area: { name: 'Area', style: 'area' },
  heikin: { name: 'Heikin Ashi', style: 'candle_solid', about: 'Averaged candles that make trends easier to see. Their prices are not real ones.' },
};
const MODES = {
  technical: { name: 'Technical', about: 'The price, with indicators and drawing tools' }, fundamental: { name: 'Fundamental', about: 'The price with sales, profit, P/E and the rest of the business' },
};
const SCALES = {
  normal: { name: 'Price', axis: 'normal' }, percentage: { name: 'Percent', axis: 'offherdPercent', about: 'Change since the first bar in view' },
  logarithm: { name: 'Log', axis: 'logarithm', about: 'Equal steps are equal percentage gains' },
};
// The bars that suit each stretch of time, with a coarser choice for narrow screens
const RANGES = {
  '1D': { period: '15m', days: 1, about: '1 day' }, '5D': { period: '15m', days: 5, about: '5 days' }, '1M': { period: '1h', months: 1, about: '1 month' }, '3M': { period: 'D', months: 3, about: '3 months' },
  '6M': { period: 'D', months: 6, about: '6 months' }, YTD: { period: 'D', about: 'This year' }, '1Y': { period: 'D', months: 12, narrow: 'W', about: '1 year' },
  '3Y': { period: 'D', months: 36, narrow: 'W', about: '3 years' }, '5Y': { period: 'W', months: 60, narrow: 'M', about: '5 years' }, '10Y': { period: 'W', months: 120, narrow: 'M', about: '10 years' },
  '20Y': { period: 'W', months: 240, narrow: 'M', about: '20 years' }, All: { period: 'M', all: true, about: 'Everything on file' },
};
const START = {
  mode: 'technical', figures: ['revenue', 'grossProfit', 'netIncome', 'netMargin'], every: 'yearly', other: { period: 'W', range: '10Y' },
  period: 'D', type: 'candles', scale: 'normal', magnet: false, compare: [], range: '6M',
  indicators: [{ key: 'SMA', settings: [50] }, { key: 'SMA', settings: [200] }, { key: 'VOLUME', settings: [20] }],
};

// Whole sets of indicators for people who don't want to choose one by one
const SETUPS = {
  simple: { name: 'Simple', about: 'Only the price and the volume', list: ['VOLUME'] },
  trend: { name: 'Trend', about: 'Is it going up or down over months?', list: [['SMA', 50], ['SMA', 200], 'VOLUME', 'MACD'] },
  speed: { name: 'Momentum', about: 'Did it rise or fall too fast lately?', list: [['EMA', 20], 'RSI', 'STOCHASTIC'] },
  swings: { name: 'Swings', about: 'How wild are the moves?', list: ['BOLLINGER', 'ATR', 'VOLUME'] },
  business: { name: 'Price and business', about: 'The price with its P/E and earnings', list: [['SMA', 200], 'FIGURE_pe', 'FIGURE_yearEps'], company: true },
};

const icon = path => `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
const dot = (x, y) => `<circle cx="${x}" cy="${y}" r="1.8"/>`;
const ICONS = {
  plus: '<path d="M12 5v14M5 12h14"/>', search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>', down: '<path d="m7 10 5 5 5-5"/>', tools: '<path d="M4 7h9m5 0h2M4 17h2m5 0h9"/><circle cx="15.5" cy="7" r="2.5"/><circle cx="8.5" cy="17" r="2.5"/>',
  candles: '<path d="M7 4v3m0 9v4M17 3v4m0 7v5"/><rect x="4.5" y="7" width="5" height="9"/><rect x="14.5" y="7" width="5" height="7"/>',
  indicators: '<path d="M3 17c3 0 3-10 6-10s3 8 6 8 3-9 6-9"/><path d="M3 21h18" opacity=".45"/>',
  compare: '<path d="m3 17 6-6 4 3 8-9"/><path d="m3 9 6 2 5 6 7-1" opacity=".5"/>', scale: '<path d="M8 4v16m0-16L5 7m3-3 3 3m5 13V4m0 16-3-3m3 3 3-3"/>',
  undo: '<path d="M8 5 4 9l4 4"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>', redo: '<path d="m16 5 4 4-4 4"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
  picture: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="m8 7 1.5-3h5L16 7"/><circle cx="12" cy="13.3" r="3.4"/>',
  expand: '<path d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/>', shrink: '<path d="M9 4v5H4m16 0h-5V4m0 16v-5h5M4 15h5v5"/>', more: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  cursor: '<path d="m6 3 13 9.5-6 1.2L9.8 20z"/>', close: '<path d="m6 6 12 12M18 6 6 18"/>', trash: '<path d="M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13"/>',
  magnet: '<path d="M5 4v8a7 7 0 0 0 14 0V4h-4v8a3 3 0 0 1-6 0V4z"/><path d="M5 8h4m6 0h4"/>', eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  trend: `<path d="M6.3 17.7 17.7 6.3"/>${dot(5, 19)}${dot(19, 5)}`, ray: `<path d="M6.5 16.5 21 5"/>${dot(5, 18)}${dot(13, 11.4)}`,
  extended: `<path d="M3 20 21 4"/>${dot(9, 14.7)}${dot(15, 9.3)}`, arrow: '<path d="M5 19 19 5m-8 0h8v8"/>',
  level: `<path d="M3 12h7m4 0h7"/>${dot(12, 12)}`, vertical: `<path d="M12 3v7m0 4v7"/>${dot(12, 12)}`,
  channel: `<path d="M3 15 16 4M8 20 21 9"/>${dot(9.5, 9.5)}${dot(14.5, 14.5)}`, fib: '<path d="M3 4h18M3 10h18M3 14.5h18M3 20h18"/>',
  fork: '<path d="M4 12h17M9 5h12M9 19h12M9 5v14"/>',
  box: '<rect x="4" y="6" width="16" height="12" rx="1"/>', brush: '<path d="M4 20c4 0 5-2 5-4s2-3 3.5-1.5S13 19 9 20zM12 14 20 4"/>',
  text: '<path d="M5 6V4h14v2M12 4v16m-3 0h6"/>', measure: '<path d="m3 16 13-13 5 5L8 21z"/><path d="m7 12 2 2m1-5 3 3m0-6 2 2"/>',
};
const TOOLS = {
  segment: { icon: 'trend', name: 'Trend line' }, rayLine: { icon: 'ray', name: 'Ray, a line that goes on one way' },
  straightLine: { icon: 'extended', name: 'Line that goes on both ways' }, offherdArrow: { icon: 'arrow', name: 'Arrow' },
  offherdLevel: { icon: 'level', name: 'Price level' }, verticalStraightLine: { icon: 'vertical', name: 'Moment in time' },
  parallelStraightLine: { icon: 'channel', name: 'Channel, two parallel lines' }, offherdFib: { icon: 'fib', name: 'Fibonacci levels' },
  offherdFork: { icon: 'fork', name: 'Pitchfork, three points' }, offherdBox: { icon: 'box', name: 'Box' }, brush: { icon: 'brush', name: 'Brush, drawn by hand' }, offherdNote: { icon: 'text', name: 'Text' },
  offherdMeasure: { icon: 'measure', name: 'Measure the change between two points' },
};

// ---------------------------------------------------------------- drawing tools the library doesn't have

const twoPoints = { totalStep: 3, needDefaultPointFigure: true };
const FIBONACCI = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
const DAY = 864e5, YEAR = 365.25 * DAY;
// A share that has split many times was worth cents in its early years, so those need more decimals
// How numbers are grouped: 1,234,567 in the USA and 12,34,567 in India. A page holds one country's charts
let locale = 'en-US';
const localeOf = currency => (currency === '₹' ? 'en-IN' : 'en-US');

const written = (value, digits = 2) => {
  const places = digits === 2 && value > 0 && value < 1 ? 4 : digits;
  return value.toLocaleString(locale, { minimumFractionDigits: places, maximumFractionDigits: places });
};
const dollars = value => written(value);
const between = ([a, b]) => ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(a.x - b.x), height: Math.abs(a.y - b.y) });

function registerTools() {
  KLine.registerOverlay({
    ...twoPoints, name: 'offherdBox',
    createPointFigures: ({ coordinates }) => (coordinates.length < 2 ? [] : { type: 'rect', attrs: between(coordinates), styles: { style: 'stroke_fill' } }),
  });
  KLine.registerOverlay({
    ...twoPoints, name: 'offherdArrow',
    createPointFigures: ({ coordinates }) => {
      if (coordinates.length < 2) return [];
      const [a, b] = coordinates, angle = Math.atan2(b.y - a.y, b.x - a.x);
      const wing = turn => ({ x: b.x - 13 * Math.cos(angle + turn), y: b.y - 13 * Math.sin(angle + turn) });
      return [{ type: 'line', attrs: { coordinates: [a, b] } }, { type: 'line', attrs: { coordinates: [wing(0.45), b, wing(-0.45)] } }];
    },
  });
  KLine.registerOverlay({
    name: 'offherdLevel', totalStep: 2, needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay, bounding }) => [
      { type: 'line', attrs: { coordinates: [{ x: 0, y: coordinates[0].y }, { x: bounding.width, y: coordinates[0].y }] } },
      { type: 'text', attrs: { x: bounding.width - 4, y: coordinates[0].y - 2, text: dollars(overlay.points[0].value || 0), align: 'right', baseline: 'bottom' } },
    ],
  });
  KLine.registerOverlay({
    ...twoPoints, name: 'offherdFib',
    createPointFigures: ({ coordinates, overlay, bounding, yAxis }) => {
      if (coordinates.length < 2) return [];
      const [from, to] = overlay.points, left = Math.min(coordinates[0].x, coordinates[1].x);
      const levels = FIBONACCI.map(part => {
        const value = to.value + (from.value - to.value) * part;
        return { part, value, y: yAxis ? yAxis.convertToPixel(value) : coordinates[1].y + (coordinates[0].y - coordinates[1].y) * part };
      });
      return [
        { type: 'line', attrs: levels.map(({ y }) => ({ coordinates: [{ x: left, y }, { x: bounding.width, y }] })), styles: { size: 1 } },
        { type: 'line', attrs: { coordinates }, styles: { size: 1, style: 'dashed', dashedValue: [4, 4] } },
        { type: 'text', attrs: levels.map(({ part, value, y }) => ({ x: bounding.width - 4, y: y - 1, text: `${(100 * part).toFixed(1)}%  ${dollars(value)}`, align: 'right', baseline: 'bottom' })), styles: { size: 11 }, ignoreEvent: true },
      ];
    },
  });
  KLine.registerOverlay({
    name: 'offherdFork', totalStep: 4, needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, bounding }) => {
      if (coordinates.length < 3) return coordinates.length < 2 ? [] : { type: 'line', attrs: { coordinates } };
      const [a, b, c] = coordinates, middle = { x: (b.x + c.x) / 2, y: (b.y + c.y) / 2 }, run = { x: middle.x - a.x, y: middle.y - a.y };
      const on = from => { // the same direction, up to the edge of the chart
        const times = run.x ? Math.max((run.x > 0 ? bounding.width - from.x : -from.x) / run.x, 0) : 10;
        return { coordinates: [from, { x: from.x + run.x * times, y: from.y + run.y * times }] };
      };
      return [{ type: 'line', attrs: [on(a), on(b), on(c), { coordinates: [b, c] }] }];
    },
  });
  KLine.registerOverlay({
    name: 'offherdNote', totalStep: 2, needDefaultPointFigure: true,
    createPointFigures: ({ coordinates, overlay }) => ({
      type: 'text', attrs: { x: coordinates[0].x, y: coordinates[0].y - 6, text: String(overlay.extendData || '…'), baseline: 'bottom' },
    }),
  });
  KLine.registerOverlay({
    ...twoPoints, name: 'offherdMeasure',
    createPointFigures: ({ coordinates, overlay, chart }) => {
      if (coordinates.length < 2) return [];
      const [from, to] = overlay.points, change = to.value - from.value, up = change >= 0;
      const place = point => (Number.isFinite(point.dataIndex) ? point.dataIndex : 0);
      const count = Math.abs(Math.round(place(to) - place(from)));
      const sign = up ? '+' : '-', part = from.value ? `${sign}${Math.abs(100 * change / from.value).toFixed(2)}%  ` : '';
      const area = between(coordinates);
      return [
        { type: 'rect', attrs: area, styles: { style: 'stroke_fill' } },
        { type: 'text', attrs: { x: area.x + area.width / 2, y: up ? area.y - 6 : area.y + area.height + 6, align: 'center', baseline: up ? 'bottom' : 'top',
          text: `${part}(${sign}${Math.abs(change).toFixed(2)}), ${count} bar${count === 1 ? '' : 's'}` } },
      ];
    },
  });
}

function registerIndicators(colors) {
  for (const [key, spec] of Object.entries(INDICATORS)) {
    const barColor = by => ({ data }) => {
      const now = data.current || {};
      const up = by === 'candle' ? now.rose !== false : (now.gap ?? 0) >= 0;
      return { style: 'fill', color: up ? colors.upSoft : colors.downSoft };
    };
    KLine.registerIndicator({
      name: `OFFHERD_${key}`, shortName: `${spec.name} `, precision: 2, shouldFormatBigNumber: Boolean(spec.big), series: spec.where === 'price' ? 'price' : 'normal',
      calcParams: spec.settings.map(setting => setting.value), ...(spec.range && { minValue: spec.range[0], maxValue: spec.range[1] }), ...(spec.zero && { minValue: 0 }),
      figures: spec.lines.map(({ by, ...figure }) => ({
        ...figure, ...(by && { baseValue: 0, styles: barColor(by) }), ...(figure.type === 'circle' && { styles: () => ({ style: 'fill', color: colors.accent }) }),
      })),
      calc: (bars, indicator) => {
        const values = spec.calc(bars, indicator.calcParams, indicator.extendData);
        if (key === 'VOLUME') bars.forEach((bar, i) => { values[i].rose = bar.close >= bar.open; });
        return values;
      },
      draw: ({ ctx, bounding, yAxis, indicator, xAxis }) => {
        ctx.save();
        ctx.strokeStyle = colors.edge;
        ctx.setLineDash([3, 4]);
        for (const level of spec.levels || []) {
          const y = Math.round(yAxis.convertToPixel(level)) + 0.5;
          if (y > 0 && y < bounding.height) {
            ctx.beginPath();
            ctx.moveTo(0, y);
            ctx.lineTo(bounding.width, y);
            ctx.stroke();
          }
        }
        ctx.restore();
        if (key === 'ICHIMOKU') fillCloud(ctx, indicator.result, xAxis, yAxis, colors);
        return false; // the library still draws the lines
      },
    });
  }
}

function fillCloud(ctx, result, xAxis, yAxis, colors) {
  ctx.save();
  for (let i = 1; i < result.length; i += 1) {
    const a = result[i - 1], b = result[i];
    if (a.spanB === undefined || b.spanB === undefined) continue;
    const x0 = xAxis.convertToPixel(i - 1), x1 = xAxis.convertToPixel(i);
    if (x1 < 0 || x0 > ctx.canvas.width) continue;
    ctx.beginPath();
    ctx.moveTo(x0, yAxis.convertToPixel(a.spanA));
    ctx.lineTo(x1, yAxis.convertToPixel(b.spanA));
    ctx.lineTo(x1, yAxis.convertToPixel(b.spanB));
    ctx.lineTo(x0, yAxis.convertToPixel(a.spanB));
    ctx.fillStyle = b.spanA >= b.spanB ? colors.upFaint : colors.downFaint;
    ctx.fill();
  }
  ctx.restore();
}

// The library's own percent scale starts from a bar well left of the picture, so its numbers don't fit what is on show
const toolOf = new WeakMap();
function registerPercentScale() {
  KLine.registerYAxis({
    name: 'offherdPercent', minSpan: () => 0.01, displayValueToText: value => `${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`,
    valueToRealValue: (value, { range }) => (range.range ? (value - range.from) / range.range * range.realRange + range.realFrom : range.realFrom),
    realValueToValue: (value, { range }) => (range.realRange ? (value - range.realFrom) / range.realRange * range.range + range.from : range.from),
    createRange: ({ chart, defaultRange }) => {
      const tool = toolOf.get(chart), base = tool && tool.bars && tool.bars[tool.baseBar()];
      if (!base || !base.close) return defaultRange;
      const part = value => 100 * (value / base.close - 1), from = part(defaultRange.from), to = part(defaultRange.to);
      return { ...defaultRange, realFrom: from, realTo: to, realRange: to - from, displayFrom: from, displayTo: to, displayRange: to - from };
    },
  });
}

function registerCompare() {
  // Other stocks, moved to start where this one does at the left edge of the picture, so that the gap is the difference in return
  KLine.registerIndicator({
    name: 'OFFHERD_COMPARE', shortName: 'Compare', series: 'price', figures: [], shouldUpdate: () => true, // a new left edge changes every value
    calc: (bars, { extendData }) => {
      const { lines = [], from = 0, rebase = true } = extendData || {};
      if (!rebase) return bars.map((_, i) => Object.fromEntries(lines.filter(({ closes }) => closes[i] !== undefined).map(({ ticker, closes }) => [ticker, closes[i]])));
      const factors = lines.map(({ closes }) => {
        const first = closes.findIndex((value, i) => i >= from && value !== undefined);
        return first < 0 || !bars[first] ? undefined : { start: closes[first], times: bars[first].close / closes[first] };
      });
      return bars.map((_, i) => {
        const row = {};
        lines.forEach(({ ticker, closes }, k) => {
          if (!factors[k] || closes[i] === undefined) return;
          row[ticker] = closes[i] * factors[k].times;
          row[`${ticker} change`] = closes[i] / factors[k].start - 1;
        });
        return row;
      });
    },
  });
}

// ---------------------------------------------------------------- small helpers

function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
    else if (name === 'svg') node.innerHTML = icon(ICONS[value]);
    else if (value !== undefined && value !== false) node.setAttribute(name, value === true ? '' : value);
  }
  node.append(...children.filter(child => child !== null && child !== undefined));
  return node;
}

const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const isTicker = value => typeof value === 'string' && /^[A-Z0-9.^=-]{1,10}$/.test(value);

// The visitor can change what their browser holds, and older versions of this page may have saved it.
export function cleanLayout(saved, start = START, visitor = true) {
  const layout = structuredClone(start);
  if (!isObject(saved)) return layout;
  if (Object.hasOwn(PERIODS, saved.period)) layout.period = saved.period;
  // Only a type that the visitor picked counts. Older versions also saved the one a page began with.
  if ((saved.picked === true || !visitor) && Object.hasOwn(TYPES, saved.type)) [layout.type, layout.picked] = [saved.type, visitor];
  if (Object.hasOwn(SCALES, saved.scale)) layout.scale = saved.scale;
  if ('range' in saved) layout.range = Object.hasOwn(RANGES, saved.range) ? saved.range : null;
  if (Object.hasOwn(MODES, saved.mode)) layout.mode = saved.mode;
  if (Array.isArray(saved.figures)) layout.figures = [...new Set(saved.figures.filter(key => typeof key === 'string' && key.length < 30))].slice(0, MOST_FIGURES);
  if (isObject(saved.other) && Object.hasOwn(PERIODS, saved.other.period) && Object.hasOwn(RANGES, saved.other.range)) layout.other = { period: saved.other.period, range: saved.other.range };
  if (Object.hasOwn(EVERY, saved.every)) layout.every = saved.every;
  layout.magnet = saved.magnet === true;
  if (layout.mode === 'fundamental' && !isObject(saved.other)) Object.assign(layout, layout.other, { other: { period: layout.period, range: layout.range || '6M' } });
  if (Array.isArray(saved.compare)) layout.compare = [...new Set(saved.compare.filter(isTicker))].slice(0, MOST_CHOSEN);
  if (Array.isArray(saved.indicators)) {
    layout.indicators = saved.indicators.filter(item => isObject(item) && Object.hasOwn(INDICATORS, item.key)).slice(0, MOST_INDICATORS)
      .map(({ key, settings }) => ({ key, settings: INDICATORS[key].settings.map((setting, i) => cleanSetting(setting, Array.isArray(settings) ? settings[i] : undefined)) }));
  }
  return layout;
}

function cleanSetting({ value, min, max, step }, given) {
  const number = Number(given);
  if (given === '' || given === undefined || given === null || !Number.isFinite(number)) return value;
  const inside = Math.min(Math.max(number, min), max);
  return step === 1 ? Math.round(inside) : inside;
}

function cleanDrawings(saved) {
  const out = {};
  if (!isObject(saved)) return out;
  for (const [ticker, list] of Object.entries(saved)) {
    if (ticker.length > 80 || ticker === '__proto__' || !Array.isArray(list)) continue;
    out[ticker] = list.filter(item => isObject(item) && Object.hasOwn(TOOLS, item.name) && Array.isArray(item.points) && item.points.length
      && item.points.every(point => isObject(point) && Number.isFinite(point.value) && Number.isFinite(point.timestamp)))
      .map(({ name, points, color, size, text }) => ({
        name, points: points.map(({ timestamp, value }) => ({ timestamp, value })), color: /^#[0-9a-f]{6}$/i.test(color) ? color : undefined,
        size: [1, 2, 4].includes(size) ? size : 2, text: typeof text === 'string' ? text.slice(0, 200) : undefined,
      }));
  }
  return out;
}

const PRICE_UNIT = 1e4; // prices arrive in hundredths of a cent

// Each list arrives as its first value and then the step from each value to the next
function fromSteps(packed) {
  return Object.fromEntries(Object.entries(packed).map(([key, steps]) => {
    let value = 0;
    return [key, steps.map(step => (value += step))];
  }));
}

function unpack(sent) {
  if (!sent) return [];
  const packed = fromSteps(sent);
  return packed.t.map((second, i) => ({
    timestamp: second * 1000, open: (packed.o || packed.c)[i] / PRICE_UNIT, high: (packed.h || packed.c)[i] / PRICE_UNIT, low: (packed.l || packed.c)[i] / PRICE_UNIT,
    close: packed.c[i] / PRICE_UNIT, volume: packed.v ? packed.v[i] : 0,
  }));
}

// ---------------------------------------------------------------- the chart

class ChartTool {
  constructor(parent, data, ask) {
    this.ask = ask;
    this.data = data;
    this.colors = data.colors;
    this.options = data.options;
    const saved = this.load(), { store, start } = this.options;
    this.layout = cleanLayout(store ? (saved.pages || {})[store] : saved.layout, cleanLayout(start, START, false));
    if (this.options.only) [this.layout.range, this.layout.period] = [start.range, 'D']; // the page chose how far back
    this.drawings = cleanDrawings(saved.drawings);
    this.steps = [];
    this.undone = [];
    this.indicatorIds = [];
    this.build(parent);
    registerTools();
    registerIndicators(this.colors);
    registerCompare();
    registerPercentScale();
    this.money = this.options.currency;
    this.zone = this.options.zone;
    locale = localeOf(this.money);
    registerFigures(this.money);
    this.chart = KLine.init(this.canvas, {
      timezone: this.zone, styles: this.styles(), hotkey: { enabled: false }, zoomAnchor: { main: 'cursor', xAxis: 'last_bar' },
      layout: { barSpaceLimit: { min: 0.05, max: 60 } }, thousandsSeparator: { sign: ',', format: text => grouped(text, locale) }, formatter: { formatDate: params => this.dateText(params), formatBigNumber: value => bigNumber(value, this.money) },
    });
    toolOf.set(this.chart, this);
    this.chart.setOffsetRightDistance(60);
    this.chart.setDataLoader({
      getBars: ({ callback }) => callback(this.bars, false),
      subscribeBar: ({ callback }) => { this.pushBar = callback; }, unsubscribeBar: () => { this.pushBar = null; },
    });
    this.chart.subscribeAction('onVisibleRangeChange', () => this.moveCompareBase());
    this.chart.subscribeAction('onIndicatorTooltipFeatureClick', event => this.removeById((event.indicator || {}).id));
    this.sizes = new ResizeObserver(() => {
      this.fit();
      if (!this.canvas.clientWidth) return; // the Fundamental side is open
      this.chart.resize();
      // The chart measures itself in the next frame
      requestAnimationFrame(() => { if (this.root.isConnected && this.layout.range && !this.moved && this.bars) this.showRange(this.layout.range, false); });
    });
    this.sizes.observe(this.canvas);
    // Once the visitor zooms or drags, the chart no longer shows exactly the chosen range
    const moved = () => { if (!this.moved && !this.tool) { this.moved = true; this.drawFooter(); } };
    this.canvas.addEventListener('wheel', moved, { passive: true });
    this.canvas.addEventListener('pointermove', event => { if (event.buttons && !this.selected && event.pointerType !== 'touch') moved(); });
    this.shareTouch(moved);
    this.onEscape = event => { if (event.key === 'Escape' && this.menuButton) { this.closeMenu(); event.stopPropagation(); } };
    this.onQuote = event => this.takeQuote(event.detail);
    this.onOutside = event => { if (!event.composedPath().some(node => node === this.menu || node === this.menuButton)) this.closeMenu(); };
    window.addEventListener('offherd-quote', this.onQuote);
    document.addEventListener('pointerdown', this.onOutside, true);
    document.addEventListener('keydown', this.onEscape, true);
    this.takeData(data);
    if (this.options.choose && !this.options.given && this.layout.compare.join() !== Object.keys(data.compare).join()) this.ask('compare', this.layout.compare);
  }

  // A finger that moves up or down scrolls the page, as everywhere else on a phone. Sideways, with two fingers, after a
  // long press or while drawing, it moves the chart. The library alone would hold on to every touch.
  shareTouch(moved) {
    let start = null, way = null;
    this.canvas.addEventListener('touchstart', event => {
      const [touch] = event.touches;
      start = { x: touch.clientX, y: touch.clientY, time: event.timeStamp };
      way = event.touches.length > 1 || this.tool || this.selected || this.root.classList.contains('full') ? 'chart' : null;
    }, { capture: true, passive: true });
    this.canvas.addEventListener('touchmove', event => {
      const [touch] = event.touches, x = Math.abs(touch.clientX - start.x), y = Math.abs(touch.clientY - start.y);
      if (event.touches.length > 1) way = 'chart';
      if (!way && event.timeStamp - start.time > LONG_PRESS) way = 'crosshair';
      if (!way && Math.max(x, y) > 4) way = y > x ? 'page' : 'chart';
      if (way === 'chart' && !this.selected) moved();
      if (way === 'page' || !way) event.stopImmediatePropagation();
    }, { capture: true, passive: true });
  }

  destroy() {
    window.removeEventListener('offherd-quote', this.onQuote);
    document.removeEventListener('pointerdown', this.onOutside, true);
    document.removeEventListener('keydown', this.onEscape, true);
    this.sizes.disconnect();
    KLine.dispose(this.canvas);
    this.root.remove();
  }

  // ---- what the browser remembers

  load() {
    if (this.unsaved) return this.unsaved;
    try {
      const saved = JSON.parse(window.localStorage.getItem(STORE));
      return isObject(saved) ? saved : {};
    } catch {
      return {}; // private windows can refuse storage, and the chart then works for this visit only
    }
  }

  save() {
    // Another tab or another chart may have saved something since, so only this chart's own part is replaced
    const saved = this.load(), { store } = this.options, { [this.symbol]: _, ...others } = cleanDrawings(saved.drawings), own = this.drawings[this.symbol];
    const next = {
      ...saved, ...(store ? { pages: { ...(isObject(saved.pages) ? saved.pages : {}), [store]: this.layout } } : { layout: this.layout }),
      drawings: { ...others, ...(own && { [this.symbol]: own }) },
    };
    try {
      window.localStorage.setItem(STORE, JSON.stringify(next));
    } catch {
      this.unsaved = next; // see load
    }
  }

  // ---- prices

  takeData(data) {
    const first = !this.symbol, moved = data.symbol !== this.symbol;
    this.data = data;
    this.options = data.options;
    if (moved) this.drawings = cleanDrawings(this.load().drawings);
    if (this.options.height) this.root.style.setProperty('--height', `${this.options.height}px`);
    if (this.options.given) this.layout.compare = Object.keys(data.compare);
    if (JSON.stringify(data.colors) !== JSON.stringify(this.colors)) {
      this.colors = data.colors;
      registerIndicators(this.colors);
      this.chart.setStyles(this.styles());
      this.paint();
    }
    this.root.classList.remove('waiting');
    this.symbol = data.symbol;
    this.symbolButton.querySelector('.words').textContent = this.heading();
    const began = this.daily && this.daily[0].timestamp;
    this.daily = this.options.candles ? fromCloses(unpack(data.daily)) : unpack(data.daily);
    if (this.options.only && began && began !== this.daily[0].timestamp) [this.layout.range, this.moved] = [this.options.start.range, false];
    this.intraday = unpack(data.intraday);
    this.others = Object.fromEntries(Object.entries(data.compare).map(([ticker, packed]) => [ticker, {
      daily: unpackCloses(packed.daily), intraday: unpackCloses(packed.intraday),
    }]));
    if (PERIODS[this.layout.period].from === 'intraday' && !this.intraday.length) {
      this.layout.period = 'D';
      this.layout.range = '6M';
    }
    if (this.layout.range && !this.reaches(this.layout.range)) this.layout.range = 'All';
    this.applyOtherQuotes();
    this.applyQuote();
    if (moved) {
      this.steps = [];
      this.undone = [];
    }
    if (first) this.drawBarButtons();
    this.reload(moved);
    this.drawIndicators();
    this.drawScale();
    if (moved) this.restoreDrawings();
    if ((moved || (this.options.only && !this.moved)) && this.layout.range) this.showRange(this.layout.range, false);
    this.drawFooter();
    this.showMode();
  }

  // Only small-bar periods and the current day change while the market is open
  takeQuote(quote) {
    if (!quote || quote.symbol !== this.symbol) return;
    this.quote = quote;
    if (this.applyOtherQuotes() && this.compareLines) this.moveCompare();
    if (!this.applyQuote()) return;
    this.makeBars();
    if (PERIODS[this.layout.period].from === 'daily' && this.pushBar && this.bars.length) this.pushBar({ ...this.bars[this.bars.length - 1] });
    if (this.compareLines) this.moveCompare(); // there may be one bar more now
    this.drawFooter();
  }

  // Today's price of the compared lines, so that every line ends on the same day
  applyOtherQuotes() {
    const quote = this.quote || (window.offherdQuotes || {})[this.symbol];
    let changed = false;
    if (!quote || quote.symbol !== this.symbol) return changed;
    for (const [ticker, { time, close }] of Object.entries(quote.others || {})) {
      const list = (this.others[ticker] || {}).daily, last = list && list[list.length - 1], timestamp = time * 1000;
      if (!last || timestamp < last.timestamp || (timestamp === last.timestamp && !last.live)) continue;
      if (last.live) list.pop();
      list.push({ timestamp, close, live: true });
      changed = true;
    }
    return changed;
  }

  applyQuote() {
    const quote = this.quote || (window.offherdQuotes || {})[this.symbol], last = this.daily[this.daily.length - 1];
    if (!quote || quote.symbol !== this.symbol || !quote.bar || !last) return false;
    const bar = { ...quote.bar, timestamp: quote.bar.time * 1000 };
    if (bar.timestamp < last.timestamp) return false;
    if (bar.timestamp === last.timestamp) {
      if (!last.live) return false; // the saved close is final
      this.daily.pop();
    }
    this.daily.push({ ...bar, live: true });
    this.quoteText = quote.text;
    return true;
  }

  makeBars() {
    const { period, type } = this.layout;
    // Growth is counted from the very first value, so that one stays a bar of its own
    const bars = this.options.candles && period !== 'D' ? [this.daily[0], ...group(this.daily.slice(1), period)]
      : group(PERIODS[period].from === 'daily' ? this.daily : this.intraday, period, this.options.pastHalf * 60e3);
    this.bars = type === 'heikin' ? heikinAshi(bars) : bars;
  }

  reload(changedSymbol) {
    this.makeBars();
    const { type, span } = PERIODS[this.layout.period];
    const now = this.chart.getPeriod();
    if (changedSymbol) this.chart.setSymbol({ ticker: this.symbol, pricePrecision: this.options.digits, volumePrecision: 0 });
    if (!now || now.type !== type || now.span !== span) this.chart.setPeriod({ type, span });
    else if (!changedSymbol) this.chart.resetData();
  }

  // ---- looks

  styles() {
    const c = this.colors, text = { family: FONT, size: 13, weight: 500 };
    const candle = TYPES[this.layout.type], onlyLine = this.layout.type === 'line';
    const marks = !(this.options.candles && this.root.classList.contains('narrow')); // there they would touch the value on top
    const mark = { upColor: c.up, downColor: c.down, noChangeColor: c.muted };
    return {
      grid: { horizontal: { color: c.grid, style: 'solid' }, vertical: { color: c.grid, style: 'solid' } },
      candle: {
        type: candle.style,
        bar: { ...mark, upBorderColor: c.up, downBorderColor: c.down, noChangeBorderColor: c.muted, upWickColor: c.up, downWickColor: c.down, noChangeWickColor: c.muted },
        area: { lineColor: c.accent, lineSize: 2, point: { show: false, animation: false },
          backgroundColor: onlyLine ? 'transparent' : [{ offset: 0, color: `${c.accent}08` }, { offset: 1, color: `${c.accent}40` }] },
        priceMark: { high: { show: marks, color: c.muted, textFamily: FONT, textSize: 13 }, low: { show: marks, color: c.muted, textFamily: FONT, textSize: 13 },
          last: { ...mark, compareRule: 'previous_close', text: { ...text, color: c.onMark, borderRadius: 3 } } },
        tooltip: {
          title: { show: false }, offsetTop: 8, offsetLeft: 6,
          legend: { ...text, size: 13, color: c.muted, marginLeft: 6, marginRight: 4, template: near => this.legend(near) },
        },
      },
      indicator: {
        lines: c.lines.map(color => ({ color, size: 1.5, style: 'solid', smooth: false })),
        bars: [{ style: 'fill', borderSize: 0, upColor: c.upSoft, downColor: c.downSoft, noChangeColor: c.edge }],
        tooltip: {
          offsetLeft: 6, title: { ...text, color: c.ink, marginLeft: 6 }, legend: { ...text, color: c.muted, marginLeft: 4, marginRight: 4, defaultValue: '' },
          features: this.root.classList.contains('narrow') ? [] : [{ id: 'remove', position: 'right', marginLeft: 4, marginTop: 3, marginRight: 4, marginBottom: 0, paddingLeft: 3, paddingTop: 3, paddingRight: 3, paddingBottom: 3,
            size: 9, color: c.muted, activeColor: c.ink, backgroundColor: 'transparent', activeBackgroundColor: c.grid, borderRadius: 3, type: 'path',
            content: { style: 'stroke', path: 'M1 1 L8 8 M8 1 L1 8', lineWidth: 1.4 } }],
        },
      },
      xAxis: { axisLine: { color: c.edge }, tickLine: { show: false }, tickText: { ...text, color: c.muted } },
      yAxis: { axisLine: { show: false }, tickLine: { show: false }, tickText: { ...text, color: c.muted } },
      separator: { color: c.edge, size: 1, activeBackgroundColor: `${c.accent}22` },
      crosshair: ['horizontal', 'vertical'].reduce((out, way) => ({
        ...out, [way]: { line: { color: c.muted, dashedValue: [4, 4] }, text: { ...text, color: c.surface, backgroundColor: c.ink, borderColor: c.ink, borderRadius: 3 } },
      }), {}),
      overlay: {
        point: { color: c.surface, borderColor: c.accent, borderSize: 1.5, radius: 4, activeColor: c.surface, activeBorderColor: c.accent, activeBorderSize: 2, activeRadius: 5 },
        ...this.drawingStyle(c.accent, 2),
      },
    };
  }

  drawingStyle(color, size) {
    const text = { color, size: 13, family: FONT, weight: 600, style: 'fill', backgroundColor: 'transparent', borderSize: 0, paddingLeft: 2, paddingRight: 2, paddingTop: 1, paddingBottom: 1 };
    return { line: { color, size, style: 'solid' }, rect: { color: `${color}1f`, borderColor: color, borderSize: size, style: 'stroke_fill' }, text };
  }

  legend({ prev, current }) {
    if (!current) return [];
    const c = this.colors;
    // On week and month bars the newest one says how the day went, as every list on the site does, and older ones say what they cover
    const { period } = this.layout, days = this.daily, wide = { W: ' in the week', M: ' in the month' }[period] || '';
    const newest = wide && days.length > 1 && current.timestamp === this.bars[this.bars.length - 1].timestamp;
    const before = newest ? days[days.length - 2].close : prev ? prev.close : current.open, change = before ? current.close / before - 1 : 0, color = change >= 0 ? c.up : c.down;
    const part = (title, value) => ({ title: { text: `${title} `, color: c.muted }, value: { text: `${written(value, this.options.digits)}${this.options.unit === '%' ? '%' : ''}`, color: c.ink } });
    if (this.options.only) return [part(this.title(), current.close)];
    if (this.options.given && this.options.rebase) return []; // every line's gain is written with the lines
    const small = this.root.classList.contains('narrow');
    const parts = small || ['line', 'area'].includes(this.layout.type) ? [part('Close', current.close)]
      : [part('Open', current.open), part('High', current.high), part('Low', current.low), part('Close', current.close)];
    return [...parts, { title: { text: '', color }, value: { text: `${change >= 0 ? '+' : ''}${(100 * change).toFixed(2)}%${newest ? '' : wide}`, color } }];
  }

  dateText({ timestamp, type }) {
    const within = PERIODS[this.layout.period].from === 'intraday', zone = { timeZone: this.zone };
    const say = options => new Date(timestamp).toLocaleString('en-US', { ...zone, ...options });
    if (type !== 'xAxis') return say({ month: 'short', day: 'numeric', year: 'numeric', ...(within && { hour: 'numeric', minute: '2-digit' }) });
    const range = this.chart.getVisibleRange(), bars = this.bars;
    const first = bars[Math.max(range.from, 0)], last = bars[Math.min(range.to, bars.length) - 1];
    const days = first && last ? (last.timestamp - first.timestamp) / 864e5 : 0;
    if (within && days < 3) return say({ hour: 'numeric', minute: '2-digit' });
    if (days < 300) return say({ month: 'short', day: 'numeric' });
    return days < 1500 ? say({ month: 'short', year: 'numeric' }) : say({ year: 'numeric' });
  }

  // ---- indicators, scale and comparison

  drawIndicators() {
    this.indicatorIds.filter(Boolean).forEach(id => this.chart.removeIndicator({ id }));
    this.indicatorIds = [];
    let used = 0, below = 0;
    const business = this.isBusiness();
    this.under = {};
    this.lineKeys.hidden = true;
    this.lineKeys.replaceChildren();
    const { lines } = this.colors;
    this.drawCompare();
    if (business) this.drawFigures();
    (business ? [] : this.layout.indicators).forEach(({ key, settings }, place) => {
      const spec = INDICATORS[key];
      const figures = spec.where === 'company' ? this.figureLine(key) : null;
      if (figures && !figures.length) return; // an index, or a company without this figure
      if (key === 'VOLUME' && !this.daily.some(bar => bar.volume)) return; // an index or a currency
      const id = `indicator_${place}`, onPrice = spec.where === 'price';
      const start = onPrice ? used : 0;
      const palette = lines.map((_, k) => ({ color: lines[(start + k) % lines.length], size: 1.5, style: 'solid', smooth: false }));
      if (onPrice) used += spec.lines.filter(item => item.type === 'line').length;
      else below += 1;
      this.chart.createIndicator({ name: `OFFHERD_${key}`, id, paneId: onPrice ? PRICE_PANE : `pane_${place}`, calcParams: settings, styles: { lines: palette }, ...(figures && { extendData: figures }),
        ...(onPrice && this.root.classList.contains('narrow') && { createTooltipDataSource: ({ indicator, crosshair }) => {
          const row = indicator.result[Math.min(crosshair.dataIndex ?? Infinity, indicator.result.length - 1)] || {};
          return this.writeUnder(id, spec.lines.map((item, k) => [spec.lines.length > 1 ? item.title.replace(': ', '') : `${spec.name}${settings.length ? ` ${settings[0]}` : ''}`, row[item.key], palette[k % palette.length].color])
            .filter(([, value]) => value !== undefined).map(([name, value, color]) => [name, written(value, this.options.digits), color]));
        } }) }, true);
      if (!onPrice) this.chart.setPaneOptions({ id: `pane_${place}`, height: this.root.classList.contains('narrow') ? 60 : 104, minHeight: 50 });
      this.indicatorIds[place] = id;
    });
    // Parts below the price make the chart taller, so that the price never gets squeezed
    if (!business) this.canvas.style.setProperty('--extra', `${Math.max(below - 2, 0) * 104}px`);
  }

  // One of the company's own figures by the time it was known, such as FIGURE_pe
  figureLine(key) {
    const { t = [], values = {} } = ((this.data.figures || {})[this.symbol] || {}).monthly || {}, list = values[key.slice('FIGURE_'.length)] || [];
    return t.map((second, i) => ({ timestamp: second * 1000, close: list[i] })).filter(({ close }) => close !== null && close !== undefined);
  }

  // Each side keeps its own range, as results take years and indicators mostly months
  setMode(mode) {
    if (mode === this.layout.mode) return;
    const { other, period, range } = this.layout;
    this.layout.mode = mode;
    this.layout.other = { period, range: range || (mode === 'technical' ? '10Y' : '6M') };
    this.closeMenu();
    this.showMode();
    this.drawIndicators();
    this.showRange(this.reaches(other.range) ? other.range : 'All');
  }

  isBusiness() {
    return Boolean(this.data.figures) && this.layout.mode === 'fundamental';
  }

  // The chosen figures in parts below the price, on the price's own time line
  drawFigures() {
    const narrow = this.root.classList.contains('narrow'), height = narrow ? 118 : 130;
    this.figureParts = this.figures.parts();
    this.figureParts.forEach(({ unit, series }, i) => {
      const id = `figures_${i}`, paneId = `pane_figures_${i}`;
      this.chart.createIndicator({
        name: 'OFFHERD_FIGURES', id, paneId, extendData: { series, unit, colors: this.colors },
        figures: [{ key: 'zero' }, ...series.map(line => ({ key: line.id }))],
        createTooltipDataSource: ({ indicator, crosshair }) => {
          const row = indicator.result[Math.min(crosshair.dataIndex ?? Infinity, indicator.result.length - 1)] || {}, known = series.filter(line => row[line.id] !== undefined), periods = new Set(known.map(line => row[`${line.id} period`]));
          if (narrow) {
            if (crosshair.dataIndex !== undefined && crosshair.paneId) this.figures.writeAt(row);
            return { name: '', calcParamsText: '', features: [], legends: series.map(line => ({ title: { text: '', color: line.color }, value: { text: line.name, color: line.color } })) };
          }
          return { name: '', calcParamsText: '', features: [], legends: [
            ...series.map(line => ({ title: { text: `${line.name} `, color: line.color }, value: { text: row[line.id] === undefined ? 'n/a' : writeFigure(row[line.id], unit, false, this.money), color: line.color } })),
            ...(periods.size === 1 ? [{ title: { text: '', color: this.colors.muted }, value: { text: [...periods][0], color: this.colors.muted } }] : []),
          ] };
        },
      }, true);
      this.chart.setPaneOptions({ id: paneId, height, minHeight: 60 });
      this.chart.overrideYAxis({ paneId, name: `offherd ${unit} ${this.money}`, gap: { top: 0.32, bottom: series.some(line => line.form === 'bars') ? 0.02 : 0.22 } });
      this.indicatorIds[i] = id;
    });
    this.canvas.style.setProperty('--extra', `${Math.max(this.figureParts.length * height - (narrow ? height : 200), 0)}px`);
    this.figures.draw();
  }

  showMode() {
    const has = Boolean(this.data.figures), on = this.isBusiness();
    this.modes.hidden = !has;
    this.root.classList.toggle('business', on);
    [...this.modes.children].forEach((button, i) => {
      const chosen = Object.keys(MODES)[i] === (on ? 'fundamental' : 'technical');
      button.classList.toggle('on', chosen);
      button.setAttribute('aria-pressed', chosen);
    });
    this.drawBarButtons();
    this.drawFooter();
  }

  removeById(id) {
    const place = this.indicatorIds.indexOf(id);
    if (place >= 0) this.setIndicators(this.layout.indicators.filter((_, i) => i !== place));
    else if (id === 'compare') this.setCompare([]);
  }

  setIndicators(list) {
    this.layout.indicators = list;
    this.drawIndicators();
    this.save();
  }

  drawCompare() {
    this.chart.removeIndicator({ id: 'compare' });
    this.compareLines = null;
    const tickers = this.layout.compare.filter(ticker => this.others[ticker]);
    if (!tickers.length) return;
    const from = PERIODS[this.layout.period].from, { compared } = this.colors, { rebase, unit, digits } = this.options;
    this.compareFrom = this.baseBar();
    this.compareLines = tickers.map(ticker => ({ ticker, closes: alignCloses(this.bars, this.others[ticker][from]) }));
    this.chart.createIndicator({
      name: 'OFFHERD_COMPARE', id: 'compare', paneId: PRICE_PANE, extendData: { lines: this.compareLines, from: this.compareFrom, rebase },
      figures: tickers.map(ticker => ({ key: ticker, title: `${ticker}: `, type: 'line' })), styles: { lines: tickers.map((_, i) => ({ color: compared[i], size: this.options.candles && this.root.classList.contains('narrow') ? 1.5 : 2, style: 'solid', smooth: false })) },
      createTooltipDataSource: ({ indicator, crosshair }) => {
        const row = indicator.result[Math.min(crosshair.dataIndex ?? Infinity, indicator.result.length - 1)] || {};
        const say = (name, value, color) => ({ title: { text: `${name} `, color }, value: { text: value, color } });
        const percent = change => (change === undefined ? 'n/a' : `${change >= 0 ? '+' : ''}${(100 * change).toFixed(1)}%`);
        const features = this.options.choose ? this.chart.getStyles().indicator.tooltip.features : [];
        const own = this.bars[Math.min(crosshair.dataIndex ?? Infinity, this.bars.length - 1)], first = this.bars[this.compareFrom];
        const narrow = this.root.classList.contains('narrow');
        if (!rebase) {
          const value = number => (number === undefined ? 'n/a' : `${written(number, digits)}${unit === '%' ? '%' : ''}`);
          const values = tickers.map((ticker, i) => [this.short(ticker), value(row[ticker]), compared[i]]);
          if (narrow) return this.writeUnder('compare', [[this.title(), value(own?.close), this.ownColor()], ...values]);
          return { name: '', calcParamsText: '', features, legends: values.map(line => say(...line)) };
        }
        const gains = [[this.title(), percent(own && first ? own.close / first.close - 1 : undefined), this.ownColor()],
          ...tickers.map((ticker, i) => [this.short(ticker), percent(row[`${ticker} change`]), compared[i]])];
        const under = this.options.given && (gains.length > 5 || narrow); // too many to write over the lines
        if (under) return this.writeUnder('compare', gains);
        return { name: 'Since the left edge', calcParamsText: '', features, legends: gains.map(gain => say(...gain)) };
      },
    }, true);
  }

  // On a phone, names and values stand under the chart, as they would cover the lines
  writeUnder(id, entries) {
    this.under[id] = entries;
    this.lineKeys.hidden = false;
    this.lineKeys.replaceChildren(...Object.values(this.under).flat().map(([name, value, color]) => {
      const node = el('span', {}, el('i'), name, el('b', {}, value));
      node.style.setProperty('--swatch', color);
      return node;
    }));
    return { name: '', calcParamsText: '', features: [], legends: [] };
  }

  // A narrow or low chart has its drawing tools in a row on top, as they don't fit beside it
  fit() {
    const narrow = this.root.clientWidth < 700, changed = narrow !== this.root.classList.contains('narrow');
    this.root.classList.toggle('narrow', narrow);
    if (changed && this.bars) requestAnimationFrame(() => { if (this.root.isConnected) { this.chart.setStyles(this.styles()); this.drawIndicators(); } });
    this.root.classList.toggle('flat', narrow || (this.options.height && this.options.height < 590 && !this.root.classList.contains('full')));
    this.toolsButton.querySelector('.words').textContent = narrow ? 'Tools' : 'Draw';
  }

  title() {
    return this.options.title || this.symbol;
  }

  // What the whole chart shows, where title() is only its main line
  heading() {
    const { choices, chosen, given, only } = this.options, rest = given && !only ? Object.keys(this.data.compare).length : 0;
    const group = Object.values(choices || {}).find(items => Object.hasOwn(items, chosen));
    return group && !this.data.figures ? group[chosen] : `${this.title()}${rest ? ` and ${rest} more` : ''}`;
  }

  short(ticker) {
    return (this.options.labels || {})[ticker] || ticker;
  }

  ownColor() {
    return ['line', 'area'].includes(this.layout.type) ? this.colors.accent : this.colors.ink;
  }

  // Whether the prices go back far enough for this range to show more than the one before it
  reaches(name) {
    const { months } = RANGES[name];
    if (!months || months <= 6 || !this.daily.length) return true;
    const shorter = Math.max(...Object.values(RANGES).map(range => range.months || 0).filter(count => count < months));
    return this.daily[this.daily.length - 1].timestamp - this.daily[0].timestamp > shorter / 12 * YEAR;
  }

  // The bar that gains are counted from: where the chosen range starts, and otherwise the first one in the picture
  baseBar() {
    const last = Math.max((this.bars || []).length - 1, 0);
    if (this.rangeStart !== null && this.rangeStart !== undefined && !this.moved && this.layout.range) return Math.min(this.rangeStart, last);
    return Math.min(Math.max(Math.ceil(this.chart.getVisibleRange().realFrom), 0), last);
  }

  // The compared lines again, after a new price or a new left edge
  moveCompare() {
    const from = PERIODS[this.layout.period].from;
    this.compareLines = this.compareLines.map(({ ticker }) => ({ ticker, closes: alignCloses(this.bars, this.others[ticker][from]) }));
    this.chart.overrideIndicator({ id: 'compare', name: 'OFFHERD_COMPARE', extendData: { lines: this.compareLines, from: this.compareFrom, rebase: this.options.rebase } });
  }

  moveCompareBase() {
    if (!this.compareLines || !this.layout.compare.length || this.moving) return;
    this.moving = requestAnimationFrame(() => {
      this.moving = 0;
      const from = this.baseBar();
      if (from === this.compareFrom) return;
      this.compareFrom = from;
      this.chart.overrideIndicator({ id: 'compare', name: 'OFFHERD_COMPARE', extendData: { lines: this.compareLines, from, rebase: this.options.rebase } });
    });
  }

  setCompare(tickers) {
    const wasPercent = this.layout.compare.length > 0;
    this.layout.compare = tickers;
    // Different prices only compare as percentages. The visitor can still pick another scale afterwards.
    if (tickers.length && !wasPercent && this.options.rebase) this.layout.scale = 'percentage';
    if (!tickers.length && this.layout.scale === 'percentage') this.layout.scale = 'normal';
    this.drawCompare();
    this.drawScale();
    this.save();
    this.ask('compare', tickers);
  }

  drawScale() {
    this.chart.overrideYAxis({ paneId: PRICE_PANE, name: SCALES[this.layout.scale].axis });
    this.scaleButton.classList.toggle('on', this.layout.scale !== 'normal');
  }

  // ---- period and range

  setPeriod(period, range = null) {
    const changed = period !== this.layout.period;
    this.layout.period = period;
    this.layout.range = range;
    if (changed) {
      this.reload(false);
      this.drawIndicators();
    }
    this.drawBarButtons();
    this.drawFooter();
    this.save();
  }

  // The shortest candles that are still wide enough to tell apart. A day's candle has no thin lines, so a year is clearer in weeks
  roomyPeriod(range) {
    const months = range.months || new Date(this.daily[this.daily.length - 1].timestamp).getUTCMonth() + 1;
    const days = range.all ? this.daily.length : Math.min(21 * months, this.daily.length), width = this.canvas.clientWidth || 800, room = width / (width < 500 ? 5 : 7);
    return days <= room ? 'D' : days / 5 <= room ? 'W' : 'M';
  }

  showRange(name, remember = true) {
    const range = RANGES[name], narrow = this.root.clientWidth < 500;
    // Lines stay clear with small bars, and then a phone gives the same gains as a computer
    let period = narrow && range.narrow && !['line', 'area'].includes(this.layout.type) ? range.narrow : range.period;
    // A company with a short past gets smaller bars
    if (this.options.candles && !['line', 'area'].includes(this.layout.type)) period = this.roomyPeriod(range);
    else if (this.options.only) period = this.daily.length > 6000 ? 'W' : 'D'; // days, so that the change shown is from the very first value
    else if (range.all && this.daily.length && Date.now() - this.daily[0].timestamp < 21 * YEAR) period = Date.now() - this.daily[0].timestamp < 3 * YEAR ? 'D' : 'W';
    if (PERIODS[period].from === 'intraday' && !this.intraday.length) period = 'D';
    if (remember || period !== this.layout.period) this.setPeriod(period, name);
    this.moved = false;
    this.drawFooter();
    if (!this.bars.length) return;
    let since;
    this.rangeStart = null;
    const newest = PERIODS[period].from === 'daily' ? this.daily : this.bars, last = new Date(newest[newest.length - 1].timestamp); // a week's bar is dated by its first day
    if (range.all) {
      since = -Infinity;
    } else if (range.days) {
      const days = [...new Set(this.bars.map(bar => new Date(bar.timestamp).toISOString().slice(0, 10)))];
      since = Date.parse(days[Math.max(days.length - range.days, 0)]);
    } else {
      since = range.months ? new Date(last).setUTCMonth(last.getUTCMonth() - range.months) : Date.UTC(last.getUTCFullYear(), 0, 1);
    }
    // Gains count from the last close before the range, as everywhere else: a year's gain starts at the close a year ago
    const start = startOfRange(this.bars, since, ['W', 'M'].includes(period), Boolean(range.days));
    this.rangeStart = Math.max(Math.min(start, this.bars.length - 5), 0);
    const count = this.bars.length - this.rangeStart, gap = narrow ? 20 : 60;
    const place = again => {
      const { width } = this.chart.getSize(PRICE_PANE, 'main') || { width: 800 };
      this.chart.setOffsetRightDistance(gap);
      this.chart.setBarSpace((width - gap) / count);
      this.chart.scrollToRealTime();
      // New prices can need a wider scale, which leaves less room for the bars
      if (again) requestAnimationFrame(() => { if (this.root.isConnected && !this.moved && this.layout.range === name && this.canvas.clientWidth) place(false); });
    };
    place(true);
    this.moveCompareBase();
  }

  // ---- drawings

  start(name) {
    this.stopDrawing();
    this.tool = name;
    this.paint();
    if (!name) return;
    this.pending = this.chart.createOverlay(this.overlay({ name, size: 2 }));
  }

  stopDrawing() {
    if (this.pending) this.chart.removeOverlay({ id: this.pending });
    this.pending = null;
    this.tool = null;
    this.paint();
  }

  overlay({ name, points, color, size = 2, text }) {
    return {
      name, groupId: DRAWN, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false, points: points || [], mode: this.layout.magnet ? 'strong_magnet' : 'normal', visible: !this.hidden,
      extendData: name === 'offherdNote' ? text : undefined, styles: this.drawingStyle(color || this.colors.accent, size),
      onDrawEnd: ({ overlay }) => {
        this.pending = null;
        this.tool = null;
        this.paint();
        if (overlay.name === 'offherdNote') setTimeout(() => this.write(overlay.id));
        else setTimeout(() => this.keepDrawings());
      },
      onPressedMoveEnd: () => { setTimeout(() => this.keepDrawings()); },
      onSelected: ({ overlay }) => { this.selected = overlay.id; this.drawStyleBar(); },
      onDeselected: () => { this.selected = null; this.drawStyleBar(); },
      onDoubleClick: ({ overlay }) => { if (overlay.name === 'offherdNote') this.write(overlay.id); },
      onRightClick: event => { if (event.preventDefault) event.preventDefault(); },
    };
  }

  drawn() {
    return this.chart.getOverlays({ groupId: DRAWN }).filter(overlay => overlay.id !== this.pending);
  }

  // Remembers the drawings as they are now, as one step that can be undone
  keepDrawings() {
    this.steps.push(this.drawings[this.symbol] || []);
    this.steps = this.steps.slice(-MOST_STEPS);
    this.undone = [];
    this.recordDrawings();
  }

  recordDrawings() {
    const list = this.drawn().map(({ name, points, styles, extendData }) => ({
      name, points: points.map(({ timestamp, value }) => ({ timestamp, value })).map(point => ({ timestamp: Number.isFinite(point.timestamp) ? point.timestamp : this.bars[this.bars.length - 1].timestamp, value: point.value })),
      color: styles.line.color, size: styles.line.size, text: extendData,
    }));
    if (list.length) this.drawings[this.symbol] = list;
    else delete this.drawings[this.symbol];
    this.save();
    this.paint();
  }

  restoreDrawings() {
    this.stopDrawing();
    this.selected = null;
    this.chart.removeOverlay({ groupId: DRAWN });
    (this.drawings[this.symbol] || []).forEach(item => this.chart.createOverlay(this.overlay(item)));
    this.drawStyleBar();
    this.paint();
  }

  step(from, to) {
    if (!from.length) return;
    to.push(this.drawings[this.symbol] || []);
    const list = from.pop();
    if (list.length) this.drawings[this.symbol] = list;
    else delete this.drawings[this.symbol];
    this.restoreDrawings();
    this.save();
  }

  removeDrawing(filter) {
    this.chart.removeOverlay(filter);
    this.selected = null;
    this.drawStyleBar();
    this.keepDrawings();
  }

  restyle(change) {
    const overlay = this.drawn().find(item => item.id === this.selected);
    if (!overlay) return;
    const { color, size } = { color: overlay.styles.line.color, size: overlay.styles.line.size, ...change };
    this.chart.overrideOverlay({ id: overlay.id, styles: this.drawingStyle(color, size) });
    this.keepDrawings();
    this.drawStyleBar();
  }

  // The box to type a note in, at the note's own place
  write(id) {
    const overlay = this.drawn().find(item => item.id === id);
    if (!overlay) return;
    const place = this.chart.convertToPixel(overlay.points[0], { paneId: PRICE_PANE });
    const input = el('input', { class: 'note', type: 'text', maxlength: 200, 'aria-label': 'Text', placeholder: 'Type, then Enter' });
    input.value = overlay.extendData || '';
    input.style.left = `${Math.max(Math.min(place.x, this.canvas.clientWidth - 260), 4)}px`;
    input.style.top = `${Math.max(place.y - 38, 4)}px`;
    let done = false;
    const finish = keep => {
      if (done) return;
      done = true;
      const text = keep ? input.value.trim() : overlay.extendData;
      input.remove();
      if (text) this.chart.overrideOverlay({ id, extendData: text });
      else this.chart.removeOverlay({ id });
      this.keepDrawings();
    };
    input.addEventListener('blur', () => finish(true));
    input.addEventListener('keydown', event => {
      event.stopPropagation();
      if (event.key === 'Enter') finish(true);
      if (event.key === 'Escape') finish(false);
    });
    this.stage.append(input);
    input.focus();
  }

  // ---- toolbar and menus

  button(svg, label, onclick, text) {
    const node = el('button', { type: 'button', title: label, 'aria-label': text ? `${label}: ${text}` : label, onclick });
    if (svg) node.append(el('span', { class: 'icon', svg }));
    if (text) node.append(el('span', { class: 'words' }, text));
    return node;
  }

  build(parent) {
    const menu = (svg, label, open, text = label) => {
      const node = this.button(svg, label, () => (this.menuButton === node ? this.closeMenu() : this.openMenu(node, open)), text);
      node.setAttribute('aria-haspopup', 'true');
      return node;
    };
    const { search, choices } = this.options;
    if (choices) this.symbolButton = menu(null, 'Change the chart', () => this.choicesMenu(), this.heading());
    else if (search) this.symbolButton = menu('search', 'Change stock', () => this.searchMenu('Find a stock', this.data.names, ticker => this.changeSymbol(ticker)), this.heading());
    else this.symbolButton = el('b', {}, el('span', { class: 'words' }, this.heading()));
    this.symbolButton.classList.add('symbol');
    if (choices || search) this.symbolButton.append(el('span', { class: 'icon', svg: 'down' }));
    this.periods = el('div', { class: 'group periods', role: 'group', 'aria-label': 'Length of each bar' });
    this.typeButton = menu('candles', 'Chart type', () => this.typeMenu(), null);
    this.scaleButton = menu('scale', 'Price scale', () => this.choiceMenu('Price scale', SCALES, this.layout.scale, key => { this.layout.scale = key; this.drawScale(); this.save(); }), null);
    this.undoButton = this.button('undo', 'Undo', () => this.step(this.steps, this.undone));
    this.redoButton = this.button('redo', 'Redo', () => this.step(this.undone, this.steps));
    this.expandButton = this.button('expand', 'Fill the window', () => this.expand());
    // Where there is little room, the tools wait behind this one button
    this.toolsButton = this.button('tools', 'Show or hide the tools', () => {
      this.toolsButton.setAttribute('aria-expanded', this.root.classList.toggle('open'));
      this.closeMenu();
    }, 'Tools');
    this.toolsButton.classList.add('tools');
    this.indicatorButton = menu('indicators', 'Indicators', () => this.indicatorMenu());
    this.indicatorButton.classList.add('indicators');
    this.compareButton = this.options.choose ? menu('compare', 'Compare', () => this.compareMenu()) : null;
    if (this.compareButton) this.compareButton.classList.add('compare');
    this.toolsButton.setAttribute('aria-expanded', false);
    this.modes = el('div', { class: 'modes', role: 'group', 'aria-label': 'What the chart shows' }, ...Object.entries(MODES).map(([key, mode]) => {
      const node = this.button(null, mode.about, () => this.setMode(key), mode.name);
      node.setAttribute('aria-label', mode.name);
      return node;
    }));
    this.figures = new Figures(this);
    this.bar = el('div', { class: 'bar' }, this.symbolButton, this.modes, this.toolsButton, this.periods, el('div', { class: 'group' }, this.typeButton,
      this.indicatorButton, this.compareButton, this.options.rebase ? this.scaleButton : null),
      el('div', { class: 'group end' }, this.undoButton, this.redoButton, this.button('picture', 'Save as a picture', () => this.savePicture()), this.expandButton));

    this.toolButtons = { '': this.button('cursor', 'Move around, and select drawings', () => this.start(null)) };
    for (const [name, tool] of Object.entries(TOOLS)) this.toolButtons[name] = this.button(tool.icon, tool.name, () => this.start(this.tool === name ? null : name));
    this.magnetButton = this.button('magnet', 'Magnet: snap drawings to the bars', () => { this.layout.magnet = !this.layout.magnet; this.save(); this.paint(); });
    this.hideButton = this.button('eye', 'Hide or show drawings', () => {
      this.hidden = !this.hidden;
      this.drawn().forEach(({ id }) => this.chart.overrideOverlay({ id, visible: !this.hidden }));
      this.paint();
    });
    this.clearButton = this.button('trash', 'Remove all drawings on this stock', () => { this.stopDrawing(); this.removeDrawing({ groupId: DRAWN }); });
    this.rail = el('div', { class: 'rail', role: 'toolbar', 'aria-label': 'Drawing tools' }, ...Object.values(this.toolButtons), el('hr'), this.magnetButton, this.hideButton, this.clearButton);

    this.canvas = el('div', { class: 'canvas' });
    this.styleBar = el('div', { class: 'style-bar', hidden: true });
    this.stage = el('div', { class: 'stage' }, this.canvas, this.styleBar, el('div', { class: 'wait' }, 'Loading prices'));
    this.lineKeys = el('div', { class: 'keys', hidden: true });
    this.footer = el('div', { class: 'footer' });
    this.menu = el('div', { class: 'menu', hidden: true });
    this.root = el('div', { class: 'tool', tabindex: -1, onkeydown: event => this.keys(event) }, this.bar, this.figures.top, el('div', { class: 'middle' }, this.rail, this.stage), this.lineKeys, this.footer, this.figures.words, this.menu);
    parent.append(this.root);
    this.fit();
    this.paint();
  }

  // Which buttons look pressed or unavailable, and the colors
  paint() {
    const set = (button, on) => { button.classList.toggle('on', on); button.setAttribute('aria-pressed', on); };
    const c = this.colors;
    for (const name of ['ink', 'muted', 'surface', 'line', 'edge', 'tint', 'accent', 'panel']) this.root.style.setProperty(`--${name}`, c[name]);
    for (const [name, button] of Object.entries(this.toolButtons)) set(button, (this.tool || '') === name);
    set(this.magnetButton, this.layout.magnet);
    set(this.hideButton, Boolean(this.hidden));
    const list = this.drawings[this.symbol] || [];
    this.clearButton.disabled = this.hideButton.disabled = !list.length;
    this.undoButton.disabled = !this.steps.length;
    this.redoButton.disabled = !this.undone.length;
  }

  drawBarButtons() {
    if (this.isBusiness()) {
      this.periods.replaceChildren(...Object.entries(EVERY).map(([key, { name }]) => {
        const node = this.button(null, `${name} results`, () => this.setEvery(key), name);
        node.classList.toggle('on', key === this.layout.every);
        node.setAttribute('aria-pressed', key === this.layout.every);
        return node;
      }));
      return;
    }
    this.periods.replaceChildren(...Object.entries(PERIODS).filter(([, period]) => !this.options.only || period.from === 'daily').map(([key, period]) => {
      const node = this.button(null, `${period.name} bars`, () => this.setPeriod(key), period.short);
      node.disabled = period.from === 'intraday' && !this.intraday.length;
      node.classList.toggle('on', key === this.layout.period);
      node.setAttribute('aria-pressed', key === this.layout.period);
      return node;
    }));
  }

  // Quarterly results are on file for about three years, and yearly ones for ten or more
  setEvery(every) {
    this.layout.every = every;
    this.drawIndicators();
    this.showRange(every === 'quarterly' && this.reaches('3Y') ? '3Y' : this.reaches('10Y') ? '10Y' : 'All');
    this.drawBarButtons();
  }

  drawFooter() {
    const ranges = Object.entries(RANGES).filter(([name, range]) => this.reaches(name) && !(this.options.only && range.days) && !(this.isBusiness() && (range.days || !range.all && !(range.months >= 12 && range.months <= 120)))).map(([key, range]) => {
      const node = this.button(null, range.about, () => this.showRange(key), key);
      node.classList.toggle('on', key === this.layout.range && !this.moved);
      node.disabled = Boolean(range.days) && !this.intraday.length; // longer ones can use daily bars
      return node;
    });
    const within = PERIODS[this.layout.period].from === 'intraday', list = within ? this.intraday : this.daily, last = list[list.length - 1];
    let text = '';
    if (last && last.live) text = this.quoteText;
    else if (last) text = `Through ${new Date(last.timestamp).toLocaleDateString('en-US', { timeZone: this.zone, month: 'long', day: 'numeric', year: 'numeric' })}`;
    this.footer.replaceChildren(el('div', { class: 'group', role: 'group', 'aria-label': 'How far back' }, ...ranges), el('span', { class: 'fresh' }, text));
  }

  drawStyleBar() {
    const overlay = this.selected && this.drawn().find(item => item.id === this.selected);
    this.styleBar.hidden = !overlay;
    if (!overlay) return;
    const { color, size } = overlay.styles.line;
    const swatch = value => {
      const node = el('button', { type: 'button', class: `swatch${value === color ? ' on' : ''}`, 'aria-label': `Color ${value}`, title: 'Color', onclick: () => this.restyle({ color: value }) });
      node.style.setProperty('--swatch', value);
      return node;
    };
    const width = value => el('button', { type: 'button', class: `width${value === size ? ' on' : ''}`, title: 'Thickness', 'aria-label': `Thickness ${value}`, onclick: () => this.restyle({ size: value }) }, el('i', { style: `height:${value}px` }));
    this.styleBar.replaceChildren(...this.colors.drawing.map(swatch), el('hr'), ...[1, 2, 4].map(width), el('hr'),
      ...(overlay.name === 'offherdNote' ? [this.button('text', 'Change the text', () => this.write(overlay.id))] : []),
      this.button('trash', 'Remove this drawing', () => this.removeDrawing({ id: overlay.id })));
  }

  openMenu(button, fill) {
    this.closeMenu();
    this.menuButton = button;
    button.setAttribute('aria-expanded', 'true');
    this.menu.hidden = false;
    this.menu.scrollTop = 0;
    this.menu.replaceChildren(...fill());
    const at = button.getBoundingClientRect(), root = this.root.getBoundingClientRect();
    this.menu.style.top = `${at.bottom - root.top + 6}px`;
    this.menu.style.left = `${Math.max(Math.min(at.left - root.left, root.width - this.menu.offsetWidth - 8), 8)}px`;
    const input = this.menu.querySelector('input[type=search]');
    if (input && !(this.options.choices && window.matchMedia('(pointer: coarse)').matches)) input.focus(); // on a phone the keyboard would cover the list
  }

  closeMenu() {
    if (!this.menuButton) return;
    this.menuButton.setAttribute('aria-expanded', 'false');
    this.menuButton = null;
    this.menu.hidden = true;
  }

  choices(options, current, pick) {
    return Object.entries(options).map(([key, { name, about }]) => el('button', { type: 'button', class: `choice${key === current ? ' on' : ''}`, onclick: () => { pick(key); this.closeMenu(); } },
      el('b', {}, name), about ? el('small', {}, about) : null));
  }

  choiceMenu(title, options, current, pick) {
    return [el('h3', {}, title), ...this.choices(options, current, pick)];
  }

  typeMenu() {
    const types = this.options.only && !this.options.candles ? { line: TYPES.line, area: TYPES.area } : TYPES;
    return this.choiceMenu('Chart type', types, this.layout.type, key => {
      const rebuilt = (key === 'heikin') !== (this.layout.type === 'heikin');
      this.layout.type = key;
      this.layout.picked = true;
      this.chart.setStyles(this.styles());
      if (this.options.candles && this.layout.range && !this.moved) this.showRange(this.layout.range, false);
      if (rebuilt) {
        this.reload(false);
        this.drawIndicators();
      }
      this.save();
    });
  }

  searchMenu(title, names, pick) {
    const list = el('div', { class: 'found' });
    const input = el('input', { type: 'search', placeholder: 'Ticker or company', 'aria-label': title, autocomplete: 'off', spellcheck: 'false' });
    let found = [];
    const show = () => {
      const typed = input.value.trim().toLowerCase();
      const rank = ([ticker, name]) => (ticker.toLowerCase() === typed ? 0 : ticker.toLowerCase().startsWith(typed) ? 1 : name.toLowerCase().startsWith(typed) ? 2 : 3);
      found = Object.entries(names).filter(([ticker, name]) => `${ticker} ${name}`.toLowerCase().includes(typed));
      if (typed) found.sort((a, b) => rank(a) - rank(b));
      found = found.slice(0, 40);
      list.replaceChildren(...(found.length ? found.map(([ticker, name]) => el('button', { type: 'button', class: 'choice row', onclick: () => { this.closeMenu(); pick(ticker); } }, el('b', {}, isTicker(ticker) ? ticker : name), isTicker(ticker) ? el('small', {}, name) : null))
        : [el('p', {}, 'Nothing found. This chart covers about 5,100 companies listed in the US, and the main indexes, funds, currencies and commodities.')]));
    };
    input.addEventListener('input', show);
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && found.length) {
        this.closeMenu();
        pick(found[0][0]);
      } else if (event.key === 'ArrowDown' && list.querySelector('button')) {
        event.preventDefault();
        list.querySelector('button').focus();
      }
    });
    list.addEventListener('keydown', event => {
      const next = { ArrowDown: 'nextElementSibling', ArrowUp: 'previousElementSibling' }[event.key];
      if (!next) return;
      event.preventDefault();
      (event.target[next] || input).focus();
    });
    show();
    return [el('h3', {}, title), input, list];
  }

  // The page's own list, one group at a time, with a search through all of it
  choicesMenu() {
    const { choices, chosen, search } = this.options, everything = Object.assign({}, ...Object.values(choices));
    const pick = key => { if (key !== chosen) this.changeSymbol(key); };
    const [title, input, found] = this.searchMenu('Show on the chart', { ...everything, ...(search ? this.data.names : {}) }, pick);
    const tabs = el('div', { class: 'tabs', role: 'group', 'aria-label': 'Kinds of markets' }), list = el('div', {});
    const open = name => {
      tabs.replaceChildren(...Object.keys(choices).map(other => {
        const tab = this.button(null, other, () => open(other), other);
        tab.setAttribute('aria-label', other);
        tab.setAttribute('aria-pressed', other === name);
        tab.classList.toggle('on', other === name);
        return tab;
      }));
      const items = Object.entries(choices[name] || {}).map(([key, label]) => [key, { name: label }]);
      list.replaceChildren(...this.choices(Object.fromEntries(items), chosen, pick));
    };
    const show = () => { found.hidden = !input.value.trim(); tabs.hidden = list.hidden = !found.hidden; };
    input.placeholder = search ? 'Search any stock or market' : 'Search';
    input.addEventListener('input', show);
    show();
    open(Object.keys(choices).find(name => Object.hasOwn(choices[name], chosen)) || Object.keys(choices)[0]);
    return [title, input, tabs, list, found];
  }

  changeSymbol(ticker) {
    if (ticker === this.symbol && !this.options.choices) return;
    this.root.classList.add('waiting');
    setTimeout(() => this.root.classList.remove('waiting'), 15000); // the page may have had nothing to change
    this.ask('symbol', ticker);
  }

  compareMenu() {
    const { compare } = this.layout, rows = compare.map((ticker, i) => {
      const chip = el('span', { class: 'chip' }, el('i'), this.short(ticker), this.button('close', `Stop comparing with ${ticker}`, () => { this.closeMenu(); this.setCompare(compare.filter(other => other !== ticker)); }));
      chip.style.setProperty('--swatch', this.colors.compared[i]);
      return chip;
    });
    const names = Object.fromEntries(Object.entries(this.data.names).filter(([ticker]) => ticker !== this.symbol && !compare.includes(ticker)));
    const first = Object.fromEntries(this.data.funds.filter(ticker => names[ticker]).map(ticker => [ticker, names[ticker]]));
    const search = compare.length < MOST_CHOSEN ? this.searchMenu('Compare with', { ...first, ...names }, ticker => this.setCompare([...compare, ticker]))
      : [el('h3', {}, 'Compare with'), el('p', {}, `Up to ${MOST_CHOSEN} at a time. Remove one to add another.`)];
    return rows.length ? [search[0], el('div', { class: 'chips' }, ...rows), ...search.slice(1)] : search;
  }

  indicatorMenu() {
    const again = () => { const top = this.menu.scrollTop; this.menu.replaceChildren(...this.indicatorMenu()); this.menu.scrollTop = top; };
    const list = this.layout.indicators;
    const active = list.map(({ key, settings }, place) => {
      const spec = INDICATORS[key];
      const fields = spec.settings.map((setting, i) => {
        const input = el('input', { type: 'number', min: setting.min, max: setting.max, step: setting.step, 'aria-label': `${spec.name}, ${setting.label}` });
        input.value = settings[i];
        input.addEventListener('change', () => {
          const value = cleanSetting(setting, input.value);
          input.value = value;
          const next = structuredClone(this.layout.indicators);
          next[place].settings[i] = value;
          this.setIndicators(next);
        });
        return el('label', {}, setting.label, input);
      });
      const remove = this.button('close', `Remove ${spec.name}`, () => { this.setIndicators(list.filter((_, i) => i !== place)); again(); });
      const settingsBox = el('div', { class: 'fields' }, ...fields);
      return fields.length > 1 ? el('div', { class: 'active many' }, el('b', {}, spec.name), remove, settingsBox) : el('div', { class: 'active' }, el('b', {}, spec.name), settingsBox, remove);
    });
    const full = list.length >= MOST_INDICATORS;
    const add = where => Object.entries(INDICATORS).filter(([, spec]) => spec.where === where).map(([key, spec]) => el('button', { type: 'button', class: 'choice', disabled: full,
      onclick: () => { this.setIndicators([...this.layout.indicators, { key, settings: spec.settings.map(setting => setting.value) }]); this.menu.scrollTop = 0; again(); } }, el('b', {}, spec.name), el('small', {}, spec.about)));
    const setups = Object.values(SETUPS).filter(setup => !setup.company || this.data.figures).map(({ name, about, list: wanted }) => el('button', { type: 'button', title: about, onclick: () => {
      this.setIndicators(wanted.map(item => {
        const [key, ...values] = [item].flat();
        return { key, settings: INDICATORS[key].settings.map((setting, i) => values[i] ?? setting.value) };
      }));
      again();
    } }, name));
    return [el('h3', {}, 'Ready-made sets'), el('div', { class: 'tabs' }, ...setups), ...(active.length ? [el('h3', {}, 'On your chart'), ...active] : []), ...(full ? [el('p', {}, `Up to ${MOST_INDICATORS} at a time.`)] : []),
      el('h3', {}, 'Add over the price'), ...add('price'), el('h3', {}, 'Add below the price'), ...add('below'),
      ...(this.data.figures ? [el('h3', {}, 'Add the company below the price'), ...add('company')] : [])];
  }

  // ---- the rest

  expand() {
    const full = this.root.classList.toggle('full');
    this.fit();
    this.expandButton.querySelector('.icon').innerHTML = icon(ICONS[full ? 'shrink' : 'expand']);
    const label = full ? 'Back to the page' : 'Fill the window';
    this.expandButton.title = label;
    this.expandButton.setAttribute('aria-label', label);
    this.closeMenu();
    this.showMode();
  }

  // The chart with a line on top that says what it shows, as a picture is often passed on without the page
  async savePicture() {
    const c = this.colors, business = this.isBusiness(), period = PERIODS[this.layout.period], picture = new Image();
    picture.src = this.chart.getConvertPictureUrl(true, 'png', c.surface);
    await picture.decode();
    const scale = window.devicePixelRatio || 1, top = 40, canvas = el('canvas', { width: picture.width, height: picture.height + top * scale }), ctx = canvas.getContext('2d');
    ctx.fillStyle = c.surface;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(picture, 0, top * scale);
    ctx.scale(scale, scale);
    ctx.textBaseline = 'middle';
    ctx.fillStyle = c.ink;
    ctx.font = `600 16px ${FONT}`;
    ctx.fillText(this.heading() === this.symbol ? `${this.symbol}  ${this.data.names[this.symbol] || ''}` : this.heading(), 12, top / 2 + 2, picture.width / scale - 220);
    ctx.fillStyle = c.muted;
    ctx.font = `500 13px ${FONT}`;
    ctx.textAlign = 'right';
    ctx.fillText(`${business ? `${EVERY[this.layout.every].name} results` : `${period.name} bars`}, ${this.data.brand}`, picture.width / scale - 12, top / 2 + 2);
    el('a', { href: canvas.toDataURL('image/png'), download: `${this.title().replace(/[^\w. -]/g, '')}-${business ? 'results' : period.short}.png` }).click();
  }

  keys(event) {
    if (event.target.tagName === 'INPUT' && event.key !== 'Escape') return;
    const command = event.ctrlKey || event.metaKey, key = event.key.toLowerCase();
    if (event.key === 'Escape') {
      if (this.tool) this.start(null);
      else if (this.root.classList.contains('full')) this.expand();
      else return;
    } else if ((key === 'delete' || key === 'backspace') && this.selected) this.removeDrawing({ id: this.selected });
    else if (command && key === 'z') event.shiftKey ? this.step(this.undone, this.steps) : this.step(this.steps, this.undone);
    else return;
    event.preventDefault();
  }
}

function unpackCloses(sent) {
  if (!sent) return [];
  const packed = fromSteps(sent);
  return packed.t.map((second, i) => ({ timestamp: second * 1000, close: packed.c[i] / PRICE_UNIT }));
}

// The commas of a number that is already written, with its decimals left as they are
function grouped(text, where) {
  return String(text).replace(/\d+/, whole => BigInt(whole).toLocaleString(where));
}

function bigNumber(value, money) {
  const number = Number(value), [divide, unit] = sizeOf(Math.abs(number), money);
  return unit ? `${Number((number / divide).toFixed(2))}${unit}` : String(value);
}

export default function ({ data, parentElement, setTriggerValue }) {
  let tool = parentElement.chartTool;
  // The toolbar is built once, so a page that goes from one market to several lines gets a new chart
  const { store, search, choose, given, only, candles, rebase, choices, currency, zone } = data.options;
  const kind = JSON.stringify([store, search, choose, given, only, candles, rebase, Boolean(choices), currency, zone]);
  locale = localeOf(currency);
  if (tool && tool.kind !== kind) {
    tool.destroy();
    tool = null;
  }
  if (!tool) {
    tool = parentElement.chartTool = new ChartTool(parentElement, data, (name, value) => tool ? tool.send(name, value) : setTimeout(() => setTriggerValue(name, value)));
    [tool.stamp, tool.kind] = [data.stamp, kind];
  } else if (tool.stamp !== data.stamp) {
    tool.stamp = data.stamp;
    tool.takeData(data);
  }
  tool.send = setTriggerValue;
  return () => {
    parentElement.chartTool.destroy();
    delete parentElement.chartTool;
  };
}
