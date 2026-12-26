// The math behind every indicator on the Charts page. No drawing and no page here, so that it can be tested by itself.
//
// Each calc() takes bars ({timestamp, open, high, low, close, volume}, oldest first) and the settings, and returns
// one object per bar. A value is left out until there are enough bars for it. Averages by Wilder and exponential
// averages start from a simple average, as is usual on professional charts.

const pick = (bars, key) => bars.map(bar => bar[key]);
const typical = bar => (bar.high + bar.low + bar.close) / 3;
const known = value => value !== undefined && !Number.isNaN(value);

function sma(values, count) {
  const out = [];
  let sum = 0, filled = 0;
  values.forEach((value, i) => {
    if (!known(value)) return out.push(undefined);
    sum += value;
    filled += 1;
    if (filled > count) sum -= values[i - count];
    out.push(filled >= count ? sum / count : undefined);
  });
  return out;
}

// An average that gives each new value the share `alpha`. It starts from the simple average of the first `count`.
function smooth(values, count, alpha) {
  let last, sum = 0, filled = 0;
  return values.map(value => {
    if (!known(value)) return undefined;
    if (last === undefined) {
      sum += value;
      filled += 1;
      if (filled === count) last = sum / count;
    } else {
      last += alpha * (value - last);
    }
    return last;
  });
}
const ema = (values, count) => smooth(values, count, 2 / (count + 1));
const wilder = (values, count) => smooth(values, count, 1 / count);

function wma(values, count) {
  const total = count * (count + 1) / 2;
  return values.map((_, i) => {
    if (i < count - 1) return undefined;
    let sum = 0;
    for (let k = 0; k < count; k += 1) sum += values[i - k] * (count - k);
    return sum / total;
  });
}

function extreme(values, count, choose) {
  return values.map((_, i) => (i < count - 1 ? undefined : choose(...values.slice(i - count + 1, i + 1))));
}
const highest = (values, count) => extreme(values, count, Math.max);
const lowest = (values, count) => extreme(values, count, Math.min);

function deviation(values, count) {
  const mean = sma(values, count);
  return values.map((_, i) => {
    if (mean[i] === undefined) return undefined;
    let sum = 0;
    for (let k = i - count + 1; k <= i; k += 1) sum += (values[k] - mean[i]) ** 2;
    return Math.sqrt(sum / count);
  });
}

const trueRange = bars => bars.map((bar, i) => (i === 0 ? bar.high - bar.low
  : Math.max(bar.high, bars[i - 1].close) - Math.min(bar.low, bars[i - 1].close)));
const atr = (bars, count) => wilder(trueRange(bars), count);

// Joins arrays into one object per bar, leaving out what isn't known.
function rows(bars, columns) {
  return bars.map((_, i) => {
    const row = {};
    for (const key in columns) if (known(columns[key][i])) row[key] = columns[key][i];
    return row;
  });
}

function rsi(bars, count) {
  const moves = bars.map((bar, i) => (i ? bar.close - bars[i - 1].close : undefined));
  const up = wilder(moves.map(m => (m === undefined ? undefined : Math.max(m, 0))), count);
  const down = wilder(moves.map(m => (m === undefined ? undefined : Math.max(-m, 0))), count);
  return up.map((u, i) => (u === undefined || u + down[i] === 0 ? undefined : 100 * u / (u + down[i])));
}

function directional(bars, count) {
  const plus = [undefined], minus = [undefined], range = trueRange(bars);
  range[0] = undefined;
  for (let i = 1; i < bars.length; i += 1) {
    const up = bars[i].high - bars[i - 1].high, down = bars[i - 1].low - bars[i].low;
    plus.push(up > down && up > 0 ? up : 0);
    minus.push(down > up && down > 0 ? down : 0);
  }
  const size = wilder(range, count);
  const share = values => wilder(values, count).map((v, i) => (size[i] ? 100 * v / size[i] : undefined));
  const up = share(plus), down = share(minus);
  const gap = up.map((u, i) => (u === undefined ? undefined : u + down[i] ? 100 * Math.abs(u - down[i]) / (u + down[i]) : 0));
  return { up, down, adx: wilder(gap, count) };
}

// Trailing stop that only moves with the trend, and flips once the close crosses it.
function supertrend(bars, count, times) {
  const range = atr(bars, count);
  let top, bottom, rising = true;
  return bars.map((bar, i) => {
    if (range[i] === undefined) return {};
    const middle = (bar.high + bar.low) / 2, before = i ? bars[i - 1].close : bar.close;
    const newTop = middle + times * range[i], newBottom = middle - times * range[i];
    const oldTop = top, oldBottom = bottom;
    top = oldTop === undefined || newTop < oldTop || before > oldTop ? newTop : oldTop;
    bottom = oldBottom === undefined || newBottom > oldBottom || before < oldBottom ? newBottom : oldBottom;
    if (oldTop !== undefined) {
      if (rising && bar.close < bottom) rising = false;
      else if (!rising && bar.close > top) rising = true;
    }
    return rising ? { up: bottom } : { down: top };
  });
}

function parabolic(bars, step, most) {
  if (bars.length < 2) return bars.map(() => ({}));
  let rising = bars[1].close >= bars[0].close, speed = step;
  let stop = rising ? bars[0].low : bars[0].high, peak = rising ? bars[0].high : bars[0].low;
  return bars.map((bar, i) => {
    if (!i) return {};
    stop += speed * (peak - stop);
    const last = bars[i - 1], older = bars[Math.max(i - 2, 0)];
    // The stop may never sit inside the last two bars
    stop = rising ? Math.min(stop, last.low, older.low) : Math.max(stop, last.high, older.high);
    if (rising ? bar.low < stop : bar.high > stop) {
      rising = !rising;
      stop = rising ? Math.min(peak, bar.low) : Math.max(peak, bar.high);
      peak = rising ? bar.high : bar.low;
      speed = step;
    } else if (rising ? bar.high > peak : bar.low < peak) {
      peak = rising ? bar.high : bar.low;
      speed = Math.min(speed + step, most);
    }
    return { sar: stop };
  });
}

const HOUR = 3600e3;
export const isWithinDay = bars => bars.slice(1, 4).some((bar, i) => bar.timestamp - bars[i].timestamp < 20 * HOUR);
const isDaily = bars => bars.slice(1, 6).some((bar, i) => bar.timestamp - bars[i].timestamp < 40 * HOUR);

function vwap(bars) {
  // US trading hours never cross midnight in UTC, so the UTC date is the trading day
  const length = isWithinDay(bars) ? 10 : isDaily(bars) ? 7 : 4;
  let since, money = 0, shares = 0;
  return bars.map(bar => {
    const now = new Date(bar.timestamp).toISOString().slice(0, length);
    if (now !== since) [since, money, shares] = [now, 0, 0];
    money += typical(bar) * bar.volume;
    shares += bar.volume;
    return shares ? { vwap: money / shares } : {};
  });
}

const line = (key, title) => ({ key, title: `${title}: `, type: 'line' });
const whole = (label, value) => ({ label, value, min: 1, max: 500, step: 1 });
const decimal = (label, value, max) => ({ label, value, min: 0.01, max, step: 0.01 });

// where: "price" is drawn over the bars, "below" gets a part of its own. levels are guide lines.
export const INDICATORS = {
  SMA: {
    name: 'Moving average', where: 'price', about: 'The average price of the past bars. It smooths out the daily ups and downs.',
    settings: [whole('Bars', 50)], lines: [line('sma', 'MA')], calc: (bars, [n]) => rows(bars, { sma: sma(pick(bars, 'close'), n) }),
  },
  EMA: {
    name: 'Exponential average', where: 'price', about: 'Like a moving average, but recent prices count more, so it turns sooner.',
    settings: [whole('Bars', 20)], lines: [line('ema', 'EMA')], calc: (bars, [n]) => rows(bars, { ema: ema(pick(bars, 'close'), n) }),
  },
  WMA: {
    name: 'Weighted average', where: 'price', about: 'An average whose weights fall evenly with age.',
    settings: [whole('Bars', 20)], lines: [line('wma', 'WMA')], calc: (bars, [n]) => rows(bars, { wma: wma(pick(bars, 'close'), n) }),
  },
  HULL: {
    name: 'Hull average', where: 'price', about: 'An average built to follow the price closely and still be smooth.',
    settings: [{ ...whole('Bars', 20), min: 2 }], lines: [line('hull', 'HMA')],
    calc: (bars, [n]) => {
      const closes = pick(bars, 'close'), half = wma(closes, Math.floor(n / 2)), all = wma(closes, n);
      return rows(bars, { hull: wma(half.map((v, i) => 2 * v - all[i]), Math.max(Math.floor(Math.sqrt(n)), 1)) });
    },
  },
  VWAP: {
    name: 'VWAP', where: 'price', about: 'The average price paid per share. Starts over each day, or each month on daily bars and each year on longer ones.',
    settings: [], lines: [line('vwap', 'VWAP')], calc: vwap,
  },
  BOLLINGER: {
    name: 'Bollinger bands', where: 'price', about: 'A band around the average that widens when prices swing more.',
    settings: [whole('Bars', 20), decimal('Width', 2, 10)], lines: [line('top', 'Top'), line('middle', 'Middle'), line('bottom', 'Bottom')],
    calc: (bars, [n, width]) => {
      const closes = pick(bars, 'close'), middle = sma(closes, n), spread = deviation(closes, n);
      return rows(bars, { top: middle.map((m, i) => m + width * spread[i]), middle, bottom: middle.map((m, i) => m - width * spread[i]) });
    },
  },
  KELTNER: {
    name: 'Keltner channel', where: 'price', about: 'A band around the average, as wide as a few typical daily moves.',
    settings: [whole('Bars', 20), decimal('Width', 2, 10), whole('Range bars', 10)], lines: [line('top', 'Top'), line('middle', 'Middle'), line('bottom', 'Bottom')],
    calc: (bars, [n, width, m]) => {
      const middle = ema(pick(bars, 'close'), n), range = atr(bars, m);
      return rows(bars, { top: middle.map((v, i) => v + width * range[i]), middle, bottom: middle.map((v, i) => v - width * range[i]) });
    },
  },
  DONCHIAN: {
    name: 'Donchian channel', where: 'price', about: 'The highest and lowest price of the past bars.',
    settings: [whole('Bars', 20)], lines: [line('top', 'High'), line('middle', 'Middle'), line('bottom', 'Low')],
    calc: (bars, [n]) => {
      const top = highest(pick(bars, 'high'), n), bottom = lowest(pick(bars, 'low'), n);
      return rows(bars, { top, middle: top.map((v, i) => (v + bottom[i]) / 2), bottom });
    },
  },
  ICHIMOKU: {
    name: 'Ichimoku cloud', where: 'price', about: 'Midpoints over short, medium and long stretches. The cloud marks the long-run middle.',
    settings: [whole('Short', 9), whole('Medium', 26), whole('Long', 52)],
    lines: [line('conversion', 'Conversion'), line('base', 'Base'), line('spanA', 'Cloud A'), line('spanB', 'Cloud B')],
    calc: (bars, [short, medium, long]) => {
      const middle = n => {
        const top = highest(pick(bars, 'high'), n), bottom = lowest(pick(bars, 'low'), n);
        return top.map((v, i) => (v + bottom[i]) / 2);
      };
      const later = values => values.map((_, i) => values[i - medium + 1]);
      const conversion = middle(short), base = middle(medium);
      return rows(bars, { conversion, base, spanA: later(conversion.map((v, i) => (v + base[i]) / 2)), spanB: later(middle(long)) });
    },
  },
  SUPERTREND: {
    name: 'Supertrend', where: 'price', about: 'A line that trails below a rising price and above a falling one.',
    settings: [whole('Bars', 10), decimal('Width', 3, 20)], lines: [line('up', 'Rising'), line('down', 'Falling')],
    calc: (bars, [n, times]) => supertrend(bars, n, times),
  },
  PARABOLIC: {
    name: 'Parabolic SAR', where: 'price', about: 'Dots that follow the price and switch sides when it turns.',
    settings: [decimal('Step', 0.02, 1), decimal('Most', 0.2, 1)], lines: [{ key: 'sar', title: 'SAR: ', type: 'circle' }],
    calc: (bars, [step, most]) => parabolic(bars, step, most),
  },
  VOLUME: {
    name: 'Volume', where: 'below', about: 'How many shares changed hands, with its average.', big: true, zero: true,
    settings: [whole('Average', 20)], lines: [{ key: 'volume', title: 'Volume: ', type: 'bar', by: 'candle' }, line('average', 'Average')],
    calc: (bars, [n]) => rows(bars, { volume: pick(bars, 'volume'), average: sma(pick(bars, 'volume'), n) }),
  },
  RSI: {
    name: 'RSI', where: 'below', about: '0 to 100. Above 70 follows steady gains, and below 30 steady losses.', range: [0, 100], levels: [30, 70],
    settings: [whole('Bars', 14)], lines: [line('rsi', 'RSI')], calc: (bars, [n]) => rows(bars, { rsi: rsi(bars, n) }),
  },
  MACD: {
    name: 'MACD', where: 'below', about: 'The gap between a fast and a slow average. The bars show whether that gap is growing.', levels: [0],
    settings: [whole('Fast', 12), whole('Slow', 26), whole('Signal', 9)],
    lines: [{ key: 'gap', title: 'Gap: ', type: 'bar', by: 'sign' }, line('macd', 'MACD'), line('signal', 'Signal')],
    calc: (bars, [fast, slow, n]) => {
      const closes = pick(bars, 'close'), a = ema(closes, fast), b = ema(closes, slow);
      const macd = a.map((v, i) => (known(v) && known(b[i]) ? v - b[i] : undefined)), signal = ema(macd, n);
      return rows(bars, { gap: macd.map((v, i) => v - signal[i]), macd, signal });
    },
  },
  STOCHASTIC: {
    name: 'Stochastic', where: 'below', about: 'Where the price sits between its recent low (0) and high (100).', range: [0, 100], levels: [20, 80],
    settings: [whole('Bars', 14), whole('Smooth', 3), whole('Average', 3)], lines: [line('k', '%K'), line('d', '%D')],
    calc: (bars, [n, m, average]) => {
      const top = highest(pick(bars, 'high'), n), bottom = lowest(pick(bars, 'low'), n);
      const k = sma(bars.map((bar, i) => (top[i] === undefined ? undefined : top[i] === bottom[i] ? 50 : 100 * (bar.close - bottom[i]) / (top[i] - bottom[i]))), m);
      return rows(bars, { k, d: sma(k, average) });
    },
  },
  ATR: {
    name: 'Average true range', where: 'below', about: 'How far the price typically moves in one bar, in dollars.',
    settings: [whole('Bars', 14)], lines: [line('atr', 'ATR')], calc: (bars, [n]) => rows(bars, { atr: atr(bars, n) }),
  },
  ADX: {
    name: 'ADX', where: 'below', about: 'How strong a trend is, in either direction. Above 25 is usually called a trend.', levels: [25],
    settings: [whole('Bars', 14)], lines: [line('adx', 'ADX'), line('up', '+DI'), line('down', '-DI')], calc: (bars, [n]) => rows(bars, directional(bars, n)),
  },
  OBV: {
    name: 'On-balance volume', where: 'below', about: 'Adds the volume of days that rose and takes away that of days that fell.', big: true,
    settings: [], lines: [line('obv', 'OBV')],
    calc: bars => {
      let sum = 0;
      return bars.map((bar, i) => ({ obv: sum += i ? Math.sign(bar.close - bars[i - 1].close) * bar.volume : 0 }));
    },
  },
  MFI: {
    name: 'Money flow index', where: 'below', about: 'Like RSI, but days with heavy trading count more.', range: [0, 100], levels: [20, 80],
    settings: [whole('Bars', 14)], lines: [line('mfi', 'MFI')],
    calc: (bars, [n]) => {
      const flow = way => sma(bars.map((bar, i) => (i ? (Math.sign(typical(bar) - typical(bars[i - 1])) === way ? typical(bar) * bar.volume : 0) : undefined)), n);
      const up = flow(1), down = flow(-1);
      return rows(bars, { mfi: up.map((v, i) => (known(v) && v + down[i] > 0 ? 100 * v / (v + down[i]) : undefined)) });
    },
  },
  CCI: {
    name: 'CCI', where: 'below', about: 'How far the price is from its average, in units of its usual distance.', levels: [-100, 100],
    settings: [whole('Bars', 20)], lines: [line('cci', 'CCI')],
    calc: (bars, [n]) => {
      const values = bars.map(typical), mean = sma(values, n);
      return rows(bars, { cci: values.map((v, i) => {
        if (mean[i] === undefined) return undefined;
        let sum = 0;
        for (let k = i - n + 1; k <= i; k += 1) sum += Math.abs(values[k] - mean[i]);
        return sum ? (v - mean[i]) / (0.015 * sum / n) : 0;
      }) });
    },
  },
  WILLIAMS: {
    name: 'Williams %R', where: 'below', about: 'Where the price sits below its recent high, from 0 (at it) to -100.', range: [-100, 0], levels: [-80, -20],
    settings: [whole('Bars', 14)], lines: [line('r', '%R')],
    calc: (bars, [n]) => {
      const top = highest(pick(bars, 'high'), n), bottom = lowest(pick(bars, 'low'), n);
      return rows(bars, { r: bars.map((bar, i) => (top[i] === undefined || top[i] === bottom[i] ? undefined : -100 * (top[i] - bar.close) / (top[i] - bottom[i]))) });
    },
  },
  ROC: {
    name: 'Rate of change', where: 'below', about: 'How much the price changed over the past bars, in percent.', levels: [0],
    settings: [whole('Bars', 12)], lines: [line('roc', 'ROC')],
    calc: (bars, [n]) => rows(bars, { roc: bars.map((bar, i) => (i < n ? undefined : 100 * (bar.close / bars[i - n].close - 1))) }),
  },
  STOCHRSI: {
    name: 'Stochastic RSI', where: 'below', about: 'Where the RSI sits between its own recent low (0) and high (100). It moves faster than the RSI.', range: [0, 100], levels: [20, 80],
    settings: [whole('RSI bars', 14), whole('Range bars', 14), whole('Smoothing', 3)], lines: [line('k', '%K'), line('d', '%D')],
    calc: (bars, [n, span, smoothing]) => {
      const values = rsi(bars, n);
      const place = values.map((value, i) => {
        const last = values.slice(Math.max(i - span + 1, 0), i + 1);
        if (last.length < span || !last.every(known)) return undefined;
        const low = Math.min(...last), high = Math.max(...last);
        return high > low ? 100 * (value - low) / (high - low) : undefined;
      });
      const k = sma(place, smoothing);
      return rows(bars, { k, d: sma(k, smoothing) });
    },
  },
  AROON: {
    name: 'Aroon', where: 'below', about: 'How recently the price made its high and its low. Up near 100 means a new high just now.', range: [0, 100], levels: [30, 70],
    settings: [whole('Bars', 25)], lines: [line('up', 'Up'), line('down', 'Down')],
    calc: (bars, [n]) => {
      const since = (key, better) => bars.map((_, i) => {
        if (i < n) return undefined;
        let best = i - n;
        for (let k = i - n; k <= i; k += 1) if (!better(bars[best][key], bars[k][key])) best = k; // the newest of equals
        return 100 * (n - (i - best)) / n;
      });
      return rows(bars, { up: since('high', (a, b) => a > b), down: since('low', (a, b) => a < b) });
    },
  },
  CMF: {
    name: 'Chaikin money flow', where: 'below', about: 'Above 0, most shares traded on days that closed near their high. Below 0, near their low.', levels: [0],
    settings: [whole('Bars', 20)], lines: [line('cmf', 'CMF')],
    calc: (bars, [n]) => {
      const flow = bars.map(({ high, low, close, volume }) => (high > low ? (2 * close - high - low) / (high - low) * volume : 0));
      const money = sma(flow, n), shares = sma(pick(bars, 'volume'), n);
      return rows(bars, { cmf: money.map((v, i) => (shares[i] ? v / shares[i] : undefined)) });
    },
  },
};

// A company's own figures under its price, as they were known at the time. The third argument has them, oldest first.
const company = (name, title, about, more = {}) => ({
  name, where: 'company', about, settings: [], lines: [line('value', title)], ...more,
  calc: (bars, _, figures = []) => rows(bars, { value: alignCloses(bars, figures) }),
});
Object.assign(INDICATORS, {
  FIGURE_pe: company('P/E', 'P/E', 'Share price divided by a year of earnings per share.'),
  FIGURE_peg: company('PEG', 'PEG', 'P/E divided by the yearly growth of earnings per share.'),
  FIGURE_ps: company('Price to sales', 'P/S', 'Value of the company divided by a year of revenue.'),
  FIGURE_pb: company('Price to book', 'P/B', 'Value of the company divided by what it owns less what it owes.'),
  FIGURE_evEbitda: company('EV to EBITDA', 'EV/EBITDA', 'Price of the company with its debt, divided by EBITDA.'),
  FIGURE_yearEps: company('Earnings per share, 12 months', 'EPS', 'What the company earned for each share over the last year.'),
  FIGURE_yearSales: company('Revenue, 12 months', 'Revenue', 'What customers paid the company over the last year.', { big: true }),
});

// ---------------------------------------------------------------- bars

// Fifteen-minute bars start at the opening bell, 9:30 in New York and 9:15 in India, and the times here are the start of each bar.
const DAY_KEY = stamp => Math.floor(stamp / (24 * HOUR));
export const PERIODS = {
  '15m': { name: '15 minutes', short: '15m', from: 'intraday', type: 'minute', span: 15, key: stamp => stamp },
  '30m': { name: '30 minutes', short: '30m', from: 'intraday', type: 'minute', span: 30, minutes: 30 },
  '1h': { name: '1 hour', short: '1h', from: 'intraday', type: 'hour', span: 1, minutes: 60 },
  D: { name: 'Day', short: 'D', from: 'daily', type: 'day', span: 1, key: stamp => stamp },
  W: { name: 'Week', short: 'W', from: 'daily', type: 'week', span: 1, key: stamp => Math.floor((DAY_KEY(stamp) + 3) / 7) }, // January 1, 1970 was a Thursday
  M: { name: 'Month', short: 'M', from: 'daily', type: 'month', span: 1, key: stamp => new Date(stamp).toISOString().slice(0, 7) },
};

// Joins small bars into larger ones. Each is dated by its first small bar, so that an unfinished one keeps its date.
// pastHalf is how long after a full or half hour the market opens: nothing in New York, and 15 minutes in India.
export function group(bars, period, pastHalf = 0) {
  const { key, minutes } = PERIODS[period], out = [];
  let last, day, opened;
  for (const bar of bars) {
    // A thinly traded stock may miss the first bar, so the half hour it falls in counts as the opening
    if (DAY_KEY(bar.timestamp) !== day) [day, opened] = [DAY_KEY(bar.timestamp), bar.timestamp - (bar.timestamp - pastHalf) % (HOUR / 2)];
    const now = minutes ? `${day}:${Math.floor((bar.timestamp - opened) / (minutes * 60e3))}` : key(bar.timestamp);
    if (now !== last) {
      out.push({ ...bar });
      last = now;
    } else {
      const open = out[out.length - 1];
      open.high = Math.max(open.high, bar.high);
      open.low = Math.min(open.low, bar.low);
      open.close = bar.close;
      open.volume += bar.volume;
    }
  }
  return out;
}

// Candles for values that are only known once a day: each goes from the last value to the next one. Weeks and months made
// of them reach their highest and lowest daily value.
export function fromCloses(bars) {
  return bars.map((bar, i) => {
    const open = i ? bars[i - 1].close : bar.close;
    return { ...bar, open, high: Math.max(open, bar.close), low: Math.min(open, bar.close) };
  });
}

export function heikinAshi(bars) {
  let last;
  return bars.map(bar => {
    const close = (bar.open + bar.high + bar.low + bar.close) / 4;
    const open = last ? (last.open + last.close) / 2 : (bar.open + bar.close) / 2;
    last = { ...bar, open, close, high: Math.max(bar.high, open, close), low: Math.min(bar.low, open, close) };
    return last;
  });
}

// The place of the last bar that had closed when a range begins. Bars are dated by their start, so a week or a month
// counts as closed when the next one begins within half a week, which allows for the weekend. A range in days begins before that day's first bar.
export function startOfRange(bars, since, wide, byDay) {
  if (!Number.isFinite(since)) return 0;
  const by = since + (byDay ? 0 : wide ? 84 * HOUR : 12 * HOUR), closed = bars.findLastIndex((bar, i) => (wide ? i + 1 < bars.length && bars[i + 1].timestamp <= by : byDay ? bar.timestamp < by : bar.timestamp <= by));
  return Math.max(closed, 0);
}

// The other stock's last close by the end of each bar, whatever the length of the bars.
export function alignCloses(bars, other) {
  let k = -1;
  return bars.map((_, i) => {
    const end = i + 1 < bars.length ? bars[i + 1].timestamp : Infinity;
    while (k + 1 < other.length && other[k + 1].timestamp < end) k += 1;
    return k < 0 ? undefined : other[k].close;
  });
}
