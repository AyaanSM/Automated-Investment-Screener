"""The Portfolio page. Only drawing happens here; the math is in portfolio_engine.py."""

import html
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import browser_store
import portfolio_engine as xray
import today_view
import tool_data as data
from funds_engine import FACTS as FUND_FACTS
from market_today import session_date
from screener_engine import flag_concentration_risk

DATA_DIR = Path(__file__).resolve().parent / "data"
FUNDS_FILE = DATA_DIR / "funds.csv"
FUND_HOLDINGS_FILE = DATA_DIR / "fund_holdings.csv"
FUND_PRICES_FILE = DATA_DIR / "fund_prices.csv"

UNITS = {"Shares": "shares", "Dollars": "dollars", "Percent": "percent"}
EXAMPLE = "VOO 30%\nNVDA 15%\nAAPL 12%\nMSFT 10%\nAVGO 8%\nJPM 8%\nBAC 7%\nCOST 5%\nXOM 5%"
MAX_BARS = 12
CLOSEST_PAIRS = 8
DOMINANT_RISK = 0.5  # one holding causing this share of the risk is worth a sentence
FULL_TOTAL = 0.02  # percentages within two points of 100% need no comment


# The files' modified times are part of the cache key, so refreshed data is picked up at once.
@st.cache_data(show_spinner=False)
def load_funds(modified):
    read = {"keep_default_na": False, "na_values": [""]}
    # What is left is the name, the share in stocks and one column per sector, as portfolio_engine.py expects.
    funds = pd.read_csv(FUNDS_FILE, **read).set_index("ticker").drop(columns=list(FUND_FACTS), errors="ignore")
    holdings = pd.read_csv(FUND_HOLDINGS_FILE, **read)
    prices = pd.read_csv(FUND_PRICES_FILE, index_col="date", parse_dates=["date"])
    return funds, holdings, prices


def name_list(names):
    names = [f"<b>{html.escape(name)}</b>" for name in names]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


SAVED = "portfolio"  # its name in the visitor's browser
MOST_TEXT = 20_000


def restore():
    """Bring back the portfolio this browser kept, unless the visitor already typed something. Call it before the form."""
    saved = browser_store.read(SAVED, {})
    if st.session_state.get("portfolio_restored") or not browser_store.is_ready(SAVED):
        return
    st.session_state["portfolio_restored"] = True
    if (st.session_state.get("xray_text") or "").strip() or not isinstance(saved, dict):
        return
    if isinstance(saved.get("text"), str) and saved.get("unit") in UNITS:
        st.session_state["xray_text"], st.session_state["xray_unit"] = saved["text"][:MOST_TEXT], saved["unit"]


def remember():
    """Keep what was typed in the visitor's browser. The example isn't theirs, so it isn't kept."""
    text = (st.session_state.get("xray_text") or "").strip()
    if text != EXAMPLE:
        browser_store.write(SAVED, {"text": text, "unit": st.session_state.get("xray_unit") or "Shares"})


def fund_table():
    """load_funds with the files as they are now."""
    return load_funds(tuple(file.stat().st_mtime_ns for file in (FUNDS_FILE, FUND_HOLDINGS_FILE, FUND_PRICES_FILE)))


def quotes(fund_prices):
    """The newest price and today's change of every stock and fund. A fund whose newest price is older than the
    stocks' has no change, because yesterday's would be passed off as today's."""
    snapshot = today_view.latest()
    table = pd.DataFrame({"price": fund_prices.ffill().iloc[-1], "change": fund_prices.iloc[-1] / fund_prices.iloc[-2] - 1})
    if snapshot is None:
        return table
    if fund_prices.index[-1].date() != pd.Timestamp(session_date(snapshot)).date():
        table["change"] = float("nan")
    live = pd.DataFrame([*snapshot["stocks"], *snapshot.get("funds", [])]).set_index("ticker")[["price", "change"]]
    live = live.dropna(subset="price").astype(float)
    return pd.concat([live, table[~table.index.isin(live.index)]])


def use_example():
    st.session_state["xray_text"] = EXAMPLE
    st.session_state["xray_unit"] = "Percent"


def clear_example():
    """Start with an empty form if it still holds the example."""
    if (st.session_state.get("xray_text") or "").strip() == EXAMPLE:
        st.session_state["xray_text"], st.session_state["xray_unit"] = "", "Shares"


def draw_input(on_run):
    """The form. Returns the pasted text and what its plain numbers mean."""
    # Once there is something to show, the results lead and the form folds away.
    filled = bool((st.session_state.get("xray_text") or "").strip())
    if filled:
        with st.expander("Change your holdings", icon=":material/edit:"):
            return _draw_form(on_run)
    return _draw_form(on_run)


def _draw_form(on_run):
    with st.form("xray", border=False):
        text = st.text_area(
            "Your holdings, one per line", key="xray_text", height=190, max_chars=MOST_TEXT,
            placeholder="AAPL 10 @ 150\nMSFT 5\nVOO 12.5\nEli Lilly 3",
            help="Add @ and the price you paid for each share to see your total gain or loss on the home page.",
        )
        unit = st.segmented_control(
            "The numbers are", list(UNITS), default="Shares", key="xray_unit", required=True,
            help="A $ or % sign on a line wins over this. Leave the numbers out to weigh everything equally.",
        )
        run, example, _ = st.columns([1.3, 1.3, 4])
        run.form_submit_button("X-ray my portfolio", type="primary", width="stretch", on_click=lambda: (remember(), on_run()))
        example.form_submit_button("Try an example", width="stretch", on_click=use_example)
    st.caption("Your holdings stay in this browser, so they're here on your next visit. Offherd doesn't keep a copy or send them to anyone.")
    return text or "", UNITS[unit]


def draw_problems(problems, stated_total, unused):
    """Say what was left out, so that a partial result is never mistaken for the whole portfolio."""
    if problems:
        listed = "; ".join(f"**{_plain(entry)}** ({reason})" for entry, reason in problems)
        st.warning(
            f"Left out: {listed}. The results below cover the rest. The X-ray knows about 1,200 US stocks "
            "and 65 popular funds.", icon=":material/info:",
        )
    if stated_total is not None and abs(stated_total - 1) > FULL_TOTAL:
        st.caption(f"Your percentages add up to {stated_total:.0%}, so they were scaled to 100%.")
    if unused:
        st.caption(
            f"Too little price history to measure risk: {', '.join(unused)}. "
            "They still count in the sector and company shares."
        )


def _plain(text):
    """Keep pasted text from being read as Markdown."""
    return "".join(f"\\{c}" if c in r"\`*_{}[]()#+-.!|~$:<>&" else c for c in text[:60])


def describe(weights, risk, market_volatility, groups, crowded, sectors, market, companies):
    """The headline and the few sentences below it."""
    count, bets = len(weights), risk["bets"]
    if count == 1:
        title = "You own 1 holding."
    else:
        title = f"You own {count} holdings. They act like {bets:.1f}."
    lines = []
    for group in groups:
        # Holdings missing from the risk window can't be in a group, so every weight exists.
        lines.append(
            f"{name_list(group)} rise and fall together. That's {weights[group].sum():.0%} of your money "
            "riding on much the same thing."
        )
    top, top_share = risk["share"].idxmax(), risk["share"].max()
    if count > 1 and top_share >= DOMINANT_RISK:
        lines.append(f"<b>{html.escape(top)}</b> causes {top_share:.0%} of your risk, from {weights[top]:.0%} of your money.")
    elif count > 1 and not groups:
        lines.append("No two of your holdings move in near lockstep.")
    for sector in crowded.index:
        lines.append(
            f"<b>{html.escape(sector)}</b> is {sectors[sector]:.0%} of your portfolio, "
            f"against {market[sector]:.0%} of SPY."
        )
    big = companies[companies["total"] > xray.COMPANY_LIMIT]
    if len(big):
        named = [f"{t} ({row.total:.0%}{' counting your funds' if row.throughFunds > 0.005 else ''})"
                 for t, row in big.iterrows()]
        lines.append(f"Single companies above {xray.COMPANY_LIMIT:.0%}: {name_list(named)}.")
    ratio = risk["volatility"] / market_volatility
    if abs(ratio - 1) < 0.05:
        lines.append("Over the past year this mix would have swung about as much as SPY.")
    else:
        lines.append(
            f"Over the past year this mix would have swung {abs(ratio - 1):.0%} "
            f"{'more' if ratio > 1 else 'less'} than SPY."
        )
    items = "".join(f"<li>{line}</li>" for line in lines)
    return title, f'<ul class="px-points">{items}</ul>'


def draw_risk(weights, risk, colors):
    """Each holding's share of the money next to its share of the swings."""
    share = risk["share"].sort_values(ascending=False)
    shown = share.head(MAX_BARS).iloc[::-1]
    money = weights.reindex(share.index)
    money = (money / money.sum())[shown.index]
    figure = go.Figure()
    for ticker in shown.index:
        figure.add_shape(
            type="line", x0=money[ticker], x1=shown[ticker], y0=ticker, y1=ticker,
            line={"color": colors["line"], "width": 4}, layer="below",
        )
    for name, values, color in (("Share of money", money, colors["muted"]), ("Share of risk", shown, colors["accent"])):
        figure.add_scatter(
            x=values, y=list(values.index), name=name, mode="markers", marker={"size": 12, "color": color},
            hovertemplate=f"%{{y}}: %{{x:.1%}}<extra>{name}</extra>",
        )
    _finish(figure, len(shown))
    st.plotly_chart(figure, key="xray_risk")
    note = "Green to the right of gray means a holding adds more risk than its size suggests."
    if len(share) > MAX_BARS:
        note += f" Showing the {MAX_BARS} biggest sources of risk out of {len(share)}."
    st.caption(note)


def draw_sectors(sectors, market, colors):
    table = pd.DataFrame({"yours": sectors, "spy": market.reindex(sectors.index).fillna(0.0)})
    table = table[(table >= 0.005).any(axis=1)].sort_values("yours")
    figure = go.Figure()
    figure.add_bar(
        x=table["yours"], y=table.index, name="You", orientation="h", marker={"color": colors["accent"]},
        width=0.55, hovertemplate="%{y}: %{x:.1%}<extra>You</extra>",
    )
    figure.add_scatter(
        x=table["spy"], y=table.index, name="SPY", mode="markers",
        marker={"symbol": "line-ns", "size": 16, "line": {"width": 3, "color": colors["ink"]}},
        hovertemplate="%{y}: %{x:.1%}<extra>SPY</extra>",
    )
    _finish(figure, len(table))
    st.plotly_chart(figure, key="xray_sectors")
    st.caption("Funds are split into the sectors they hold.")


def _finish(figure, rows):
    figure.update_xaxes(tickformat=".0%", zeroline=False, rangemode="tozero")
    figure.update_yaxes(showgrid=False, title=None, type="category")
    figure.update_layout(
        height=110 + 34 * max(rows, 3), margin={"t": 40, "b": 10, "l": 10, "r": 10},
        legend={"orientation": "h", "x": 0, "y": 1.02, "yanchor": "bottom", "traceorder": "normal"},
    )


def draw_pairs(returns, names, limit):
    pairs = flag_concentration_risk(returns.corr(), -1.1).head(CLOSEST_PAIRS)
    st.dataframe(
        pd.DataFrame({
            "First": [f"{t}, {names[t]}" for t in pairs["ticker_a"]],
            "Second": [f"{t}, {names[t]}" for t in pairs["ticker_b"]],
            "Correlation": pairs["correlation"],
        }),
        hide_index=True,
        column_config={"Correlation": st.column_config.ProgressColumn(
            min_value=0, max_value=1, format="%.2f", color="primary", width="small",
        )},
    )
    st.caption(f"1 means lockstep and 0 means unrelated. Above {limit}, two holdings are close to one bet.")


def draw_ideas(risk, prices, candidates, crowded, held):
    candidates = candidates[~candidates["ticker"].isin(held)]
    ideas = xray.find_balancers(risk, prices, candidates, list(crowded.index))
    if ideas.empty:
        st.info(
            "None of the stocks passing your strategy's rules would have steadied this portfolio. "
            "Loosen a filter or pick another strategy to test more."
        )
        return
    st.dataframe(
        pd.DataFrame({
            "Ticker": ideas["ticker"], "Company": ideas["company"], "Sector": ideas["sector"],
            "Score": ideas["compositeScore"], "Moves with yours": ideas["correlation"],
            "Swings after": (ideas["volatility"] / risk["volatility"] - 1) * 100,
        }),
        hide_index=True,
        column_config={
            "Score": st.column_config.NumberColumn(format="%.0f", help="Score under your chosen strategy"),
            "Moves with yours": st.column_config.NumberColumn(
                format="%.2f", help="Correlation with your whole portfolio. Lower balances better.",
            ),
            "Swings after": st.column_config.NumberColumn(
                format="%+.0f%%",
                help=f"Change in your portfolio's volatility with a {xray.IDEA_SIZE:.0%} position added",
            ),
        },
    )
    avoided = f" Sectors you're already heavy in are skipped ({', '.join(crowded.index)})." if len(crowded) else ""
    st.caption(
        "Stocks that pass your strategy's rules and would have steadied this portfolio most over the past "
        f"year, one per sector.{avoided} These are ideas to research, not advice, and some of the effect "
        "is luck that won't repeat."
    )


def draw_portfolio(stocks, prices, passing, limit, colors, on_run):
    """Draw the page. passing holds the stocks that pass the screener's rules, best score first."""
    restore()
    with blocks.block("intro"):
        data.page_title("Portfolio", "Enter what you own to see which holdings are the same bet, and what could balance them.")
        text, unit = draw_input(on_run)
    try:
        funds, fund_holdings, fund_prices = load_funds(
            tuple(file.stat().st_mtime_ns for file in (FUNDS_FILE, FUND_HOLDINGS_FILE, FUND_PRICES_FILE))
        )
    except FileNotFoundError:
        st.info("**No fund data yet.** Run `python fetch_funds.py` to create it.")
        return
    if not text.strip():
        return

    names = {**stocks.set_index("ticker")["company"].to_dict(), **funds["name"].to_dict()}
    # Only days in both files, in case one refresh ran later than the other.
    prices = prices.join(fund_prices, how="inner")
    rows, problems = xray.parse_holdings(text, names, unit)
    try:
        weights, more, stated_total = xray.compute_weights(rows, prices.ffill().iloc[-1])
    except ValueError as error:
        st.warning(f"{error} Use one or the other.", icon=":material/info:")
        return
    problems += more
    returns = xray.aligned_returns(prices, weights.index)
    unused = [ticker for ticker in weights.index if ticker not in returns.columns]
    draw_problems(problems, stated_total, unused if len(returns.columns) else [])
    if weights.empty:
        return
    if returns.empty:
        st.info("None of these holdings has enough price history to measure yet.")
        return

    risk = xray.measure_risk(weights, returns)
    sectors = xray.sector_exposure(weights, stocks.set_index("ticker")["sector"], funds)
    market = xray.sector_exposure(pd.Series({xray.BENCHMARK: 1.0}), {}, funds)
    crowded = xray.crowded_sectors(sectors, market)
    companies = xray.company_exposure(weights, fund_holdings, funds)
    groups = xray.find_groups(returns.corr(), limit)
    spy = prices[xray.BENCHMARK].pct_change(fill_method=None).reindex(returns.index)
    market_volatility = spy.std() * xray.TRADING_DAYS ** 0.5

    title, points = describe(weights, risk, market_volatility, groups, crowded, sectors, market, companies)
    with blocks.block("summary", title):
        st.html(f"<style>.px-points {{margin: 0; padding-left: 1.2rem; line-height: 1.6;}} .px-points li {{margin: 0 0 .35rem;}}</style>{points}")
        blocks.words([
            ("Holding", "One stock or fund that you own"),
            ("They act like", "How many truly separate bets you have. Holdings that move together count as fewer"),
            ("SPY", "A fund that follows the S&P 500, about 500 of the largest US companies"),
            ("Swing", "How far the value moves up and down over a year"),
        ])
    left, right = st.columns(2)
    with left, blocks.block("risk", "Where your risk comes from", "Each holding's share of your money, and its share of the ups and downs.", fill=True):
        draw_risk(weights, risk, colors)
    with right, blocks.block("sectors", "Your sectors against SPY", "Where your money sits, next to the market as a whole.", fill=True):
        draw_sectors(sectors, market, colors)
    if len(returns.columns) > 1:
        with blocks.block("pairs", "Your closest pairs", "Holdings that tend to rise and fall on the same days."):
            draw_pairs(returns, names, limit)
    with blocks.block("ideas", "What could balance it", "Stocks that moved differently from yours over the past year."):
        draw_ideas(risk, prices, passing, crowded, weights.index)
    st.caption(
        f"Based on {len(returns)} trading days through {returns.index.max():%B %d, %Y}. "
        "The How it works page explains the math and its limits."
    )


def draw_portfolio_method():
    """The X-ray's section of the How it works page."""
    with st.expander("How the Portfolio X-ray works"):
        st.markdown(
            f"""
- **"They act like"** is the number of separate bets: the average volatility of your holdings divided by
  the volatility of the whole portfolio, squared. Ten equal, unrelated stocks score 10. Ten stocks in
  lockstep score 1. Researchers call it the squared diversification ratio.
- **A broad index fund counts as about one bet,** because one thing moves it: the market. A low number in
  a portfolio of index funds isn't a problem in itself.
- **Share of risk** is how much of the portfolio's variance each holding causes. It depends on the
  holding's size, its own swings and how closely it follows the rest.
- **Overexposed** means a sector at least {xray.SECTOR_GAP * 100:.0f} points above SPY's share, or one company
  above {xray.COMPANY_LIMIT:.0%}. These limits are judgment calls.
- **Balancing ideas** come from the stocks passing your strategy's rules. Each is tested as a
  {xray.IDEA_SIZE:.0%} position. Stocks that barely move are skipped, because a pending buyout
  can pin a price.

**Limits**

- **One year of history.** Stocks often move together more in a crash, so real overlap can be higher.
- **Today's weights are applied to the whole year.** This describes the current mix, not your actual returns.
- **Picking the best of many candidates flatters them.** Expect a smaller effect in the future.
- **Funds are only partly visible.** Yahoo lists their ten largest holdings, so company totals are a
  minimum, and its fund sectors can differ slightly from the official ones used for stocks.
- **Coverage is limited** to about 1,200 US stocks and 65 popular funds. Cash, options, crypto coins and
  short positions aren't included.
- **Holdings with under {xray.MIN_HISTORY} days of returns** are left out of the risk figures.
            """
        )
