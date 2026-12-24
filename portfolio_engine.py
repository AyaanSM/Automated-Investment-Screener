"""Portfolio X-ray math. No Streamlit, no network and no file access, so Stage 2 can import it as is.

The question it answers: how many separate bets does this portfolio really hold, and where is it
crowded? Weights are decimals (0.15 = 15%).

Assumptions that matter when reading the results
- Risk figures use at most one year of daily returns and today's weights throughout. Stocks tend to
  move together more in a crash than they did in the calm before it, so real overlap can be worse.
- Yahoo lists only the ten largest holdings of a fund, so company exposure through funds is a minimum.
- "Balancing" stocks are picked for low past overlap out of many candidates. Some of that is luck,
  and it will partly fade.
"""

import re

import numpy as np
import pandas as pd

from screener_engine import flag_concentration_risk

BENCHMARK = "SPY"
TRADING_DAYS = 252
MIN_HISTORY = 120  # daily returns a holding needs before its risk is measured
OTHER = "Bonds, gold and other"

COMPANY_LIMIT = 0.10  # a single company above this share is called out
SECTOR_GAP = 0.10  # a sector this far above SPY's share is called out

IDEA_SIZE = 0.10  # the size of the new position when testing an idea
PINNED_DAYS, PINNED_VOLATILITY = 60, 0.10  # below this, a stock is probably waiting on a buyout

# The data keeps one share class per company. These trade at nearly the same price as the one kept.
# BRK-A is absent on purpose: one share is worth 1,500 BRK-B shares.
SAME_COMPANY = {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA", "ZG": "Z", "SPLG": "SPYM"}

_NUMBER = re.compile(r"[$]?(\d[\d,]*\.?\d*|\.\d+)%?")
_NOISE = {"shares", "share", "shs", "sh", "of", "x", "@", "-", "–"}


# ---------------------------------------------------------------- reading what people paste

def _split_entries(text):
    """One entry per line, and also per comma when a line lists several holdings."""
    for line in text.splitlines():
        # "AAPL 40%, MSFT 30%": a comma after a number and before a letter starts a new holding.
        yield from re.split(r"(?<=[\d%])\s*[,;]\s+(?=[A-Za-z])", line)


def _tokens(entry):
    # In "AAPL,10,150.25" every comma separates columns. Otherwise commas inside numbers (1,500) stay.
    if re.search(r"[A-Za-z],[$\d]", entry):
        entry = entry.replace(",", " ")
    entry = re.sub(r"[;:=\t|]|,(?!\d{3}(?!\d))|(?<!\d),", " ", entry)
    entry = re.sub(r"\$\s+", "$", entry)
    entry = re.sub(r"(\d)\s+%", r"\1%", entry)
    return entry.split()


def _find_ticker(words, names):
    """Match words to a known symbol, or to the start of exactly one company name."""
    text = " ".join(words)
    symbol = text.upper().replace(".", "-").replace("/", "-")
    symbol = SAME_COMPANY.get(symbol, symbol)
    if symbol in names:
        return symbol
    # An unknown symbol such as ABCD must not turn into a company that happens to start that way.
    lowered = text.lower()
    if lowered != "3m" and (len(text) < 3 or (text.isupper() and len(text) <= 5)):
        return None
    starts = [t for t, name in names.items() if re.match(re.escape(lowered) + r"(?!\w)", name.lower())]
    return starts[0] if len(starts) == 1 else None


def parse_holdings(text, names, unit="shares"):
    """Read pasted holdings.

    names maps every known ticker to its company or fund name. unit says what plain numbers mean:
    "shares", "dollars" or "percent". A $ or % sign on a number wins over it.

    Returns (rows, problems). rows has ticker, amount and unit, and amount is missing where none was
    given. problems lists (entry, reason) for everything that couldn't be read, so nothing
    disappears silently.
    """
    rows, problems = [], []
    for entry in _split_entries(text):
        tokens = [token for token in _tokens(entry) if token.lower() not in _NOISE]
        if not tokens:
            continue
        # The first word may itself look like a number, as in "3M".
        numbers = [token for token in tokens if _NUMBER.fullmatch(token)]
        words = [token for token in tokens if not _NUMBER.fullmatch(token)]
        shown = entry.strip()

        if not words:
            problems.append((shown, "no ticker"))
            continue
        if not numbers:
            # "AAPL MSFT NVDA": a plain list of symbols, unless together they are one company's name.
            whole = _find_ticker(words, names)
            for word_group in ([words] if whole else [[word] for word in words]):
                ticker = _find_ticker(word_group, names)
                if ticker:
                    rows.append((ticker, np.nan, unit))
                else:
                    problems.append((" ".join(word_group), "not in our data"))
            continue

        # "AAPL Apple Inc 10" starts with a symbol; "Eli Lilly 10" is a name.
        ticker = _find_ticker(words, names) or _find_ticker(words[:1], names)
        if ticker is None:
            problems.append((shown, "not in our data"))
            continue
        if len(numbers) > 1:
            marked = [n for n in numbers if "$" in n or "%" in n]
            if len(marked) != 1:
                problems.append((shown, "more than one number"))
                continue
            numbers = marked
        amount = float(re.sub(r"[$,%]", "", numbers[0]))
        if amount <= 0:
            problems.append((shown, "the amount is zero"))
            continue
        own_unit = "dollars" if "$" in numbers[0] else "percent" if "%" in numbers[0] else unit
        rows.append((ticker, amount, own_unit))
    return pd.DataFrame(rows, columns=["ticker", "amount", "unit"]), problems


def compute_weights(rows, last_prices):
    """Turn parsed rows into weights that sum to 1, largest first.

    Returns (weights, problems, stated_total). With no amounts at all, every holding gets the same
    weight. stated_total is what percentages added up to before scaling, or None.
    Raises ValueError if percentages are mixed with shares or dollars, which can't be combined.
    """
    problems = []
    rows = rows.copy()
    if rows.empty:
        return pd.Series(dtype=float), problems, None
    if rows["amount"].isna().all():
        tickers = rows["ticker"].unique()
        return pd.Series(1 / len(tickers), index=tickers), problems, None

    for ticker in rows.loc[rows["amount"].isna(), "ticker"]:
        problems.append((ticker, "no amount given"))
    rows = rows.dropna(subset="amount")
    is_percent = rows["unit"].eq("percent")
    if is_percent.any() and not is_percent.all():
        raise ValueError("Some lines are percentages and others are shares or dollars.")

    price = rows["ticker"].map(last_prices).where(rows["unit"].eq("shares"), 1.0)
    for ticker in rows.loc[price.isna(), "ticker"]:
        problems.append((ticker, "no price"))
    values = (rows["amount"] * price).dropna().groupby(rows["ticker"]).sum()
    stated_total = rows["amount"].sum() / 100 if is_percent.all() else None
    return (values / values.sum()).sort_values(ascending=False, kind="stable"), problems, stated_total


# ---------------------------------------------------------------- risk

def aligned_returns(prices, tickers):
    """Daily returns on the days when every usable holding traded.

    Holdings with under MIN_HISTORY returns are left out, because one recent listing would otherwise
    shorten the window for everything else.
    """
    returns = prices[[t for t in tickers if t in prices.columns]].pct_change(fill_method=None)
    returns = returns.loc[:, returns.count() >= MIN_HISTORY]
    return returns.dropna()


def measure_risk(weights, returns):
    """How much the portfolio swings, what causes it, and how many separate bets it amounts to.

    bets is the squared diversification ratio (Choueifaty and Coignard, 2008): the weighted average
    volatility of the holdings over the volatility of the whole, squared. Equal, unrelated holdings
    score their own count, and holdings in lockstep score 1.

    share is each holding's part of the portfolio's variance. It sums to 1 and can be negative for a
    holding that offsets the others.
    """
    w = weights.reindex(returns.columns)
    w = w / w.sum()
    covariance = returns.cov()
    variance = float(w @ covariance @ w)
    volatility = np.sqrt(np.diag(covariance))
    return {
        "volatility": np.sqrt(variance * TRADING_DAYS),
        "bets": float((w @ volatility) ** 2 / variance),
        "share": w * (covariance @ w) / variance,
        "daily": returns @ w,
    }


def find_groups(corr_matrix, threshold):
    """Sets of holdings linked by a correlation above the threshold, directly or through each other."""
    group = {ticker: {ticker} for ticker in corr_matrix.columns}
    for pair in flag_concentration_risk(corr_matrix, threshold).itertuples():
        merged = group[pair.ticker_a] | group[pair.ticker_b]
        for ticker in merged:
            group[ticker] = merged
    unique = {frozenset(members) for members in group.values() if len(members) > 1}
    order = list(corr_matrix.columns)
    return sorted((sorted(g, key=order.index) for g in unique), key=lambda g: order.index(g[0]))


# ---------------------------------------------------------------- exposure

def sector_exposure(weights, stock_sectors, funds):
    """Share of the portfolio in each sector, looking inside funds.

    funds is indexed by ticker, with stockShare and one column per sector.
    """
    sectors = [column for column in funds.columns if column not in ("name", "stockShare")]
    total = pd.Series(0.0, index=[*sectors, OTHER])
    for ticker, weight in weights.items():
        if ticker in funds.index:
            mix = funds.loc[ticker, sectors].astype(float)
            in_stocks = float(funds.at[ticker, "stockShare"]) if mix.sum() > 0 else 0.0
            if in_stocks:
                total[sectors] += weight * in_stocks * mix / mix.sum()
            total[OTHER] += weight * (1 - in_stocks)
        else:
            sector = stock_sectors[ticker]
            total[sector] = total.get(sector, 0.0) + weight
    return total


def company_exposure(weights, fund_holdings, funds):
    """Direct and through-fund weight per company. The fund part is a minimum (top ten holdings only)."""
    inside = fund_holdings[fund_holdings["fund"].isin(weights.index)]
    companies = inside["ticker"].map(lambda ticker: SAME_COMPANY.get(ticker, ticker))
    through = (inside["weight"] * inside["fund"].map(weights).astype(float)).groupby(companies).sum()
    direct = weights[~weights.index.isin(funds.index)]
    out = pd.DataFrame({"direct": direct, "throughFunds": through}).fillna(0.0)
    out["total"] = out["direct"] + out["throughFunds"]
    return out.sort_values("total", ascending=False, kind="stable")


def crowded_sectors(exposure, market):
    """Sectors at least SECTOR_GAP above the market's share, widest gap first."""
    gap = (exposure - market.reindex(exposure.index).fillna(0.0)).drop(OTHER, errors="ignore")
    return gap[gap >= SECTOR_GAP].sort_values(ascending=False)


# ---------------------------------------------------------------- ideas

def find_balancers(risk, prices, candidates, avoid_sectors=(), count=5):
    """Candidates that would have lowered the portfolio's swings the most, at most one per sector.

    Each is tested as a new IDEA_SIZE position paid for by trimming everything else evenly. Stocks
    that barely move are skipped: a price pinned by a buyout offer looks like a perfect diversifier
    and isn't one.
    """
    columns = ["ticker", "company", "sector", "compositeScore", "correlation", "volatility"]
    daily = risk["daily"]
    pool = candidates[candidates["ticker"].isin(prices.columns) & ~candidates["sector"].isin(avoid_sectors)]
    returns = prices[pool["ticker"].tolist()].pct_change(fill_method=None).reindex(daily.index)
    recent = returns.tail(PINNED_DAYS).std() * np.sqrt(TRADING_DAYS)
    returns = returns.loc[:, (returns.count() >= 0.95 * len(daily)) & (recent >= PINNED_VOLATILITY)]
    if returns.empty:
        return pd.DataFrame(columns=columns)

    mixed = returns.mul(IDEA_SIZE).add(daily * (1 - IDEA_SIZE), axis=0)
    result = pool.set_index("ticker").loc[returns.columns].rename_axis("ticker")
    result["correlation"] = returns.corrwith(daily)
    result["volatility"] = mixed.std() * np.sqrt(TRADING_DAYS)
    result = result[result["volatility"] < risk["volatility"]].sort_values("volatility")
    return result.drop_duplicates("sector").head(count).reset_index()[columns]


def correlation_map(corr_matrix):
    """Place each holding on a flat map (columns x and y) so that ones moving together sit close.

    Classical multidimensional scaling on the usual correlation distance, sqrt(2 * (1 - r)). Two
    dimensions can't hold every distance exactly, so read the map as a picture, not a measurement.
    """
    distance = 2 * (1 - corr_matrix.to_numpy(dtype=float))  # already squared
    centered = -0.5 * (
        distance - distance.mean(axis=0) - distance.mean(axis=1, keepdims=True) + distance.mean()
    )
    values, vectors = np.linalg.eigh(centered)
    points = vectors[:, -2:][:, ::-1] * np.sqrt(np.clip(values[-2:][::-1], 0, None))
    # An axis can come out mirrored on another machine. Pin its direction so the picture stays put.
    points *= np.where(points[np.abs(points).argmax(axis=0), [0, 1]] < 0, -1, 1)
    return pd.DataFrame(points, index=corr_matrix.index, columns=["x", "y"])
