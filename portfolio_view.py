"""The Portfolio page. Only drawing happens here; the math is in portfolio_engine.py."""

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import countries
import country_choice
import indian_markets
import market_board
import portfolio_book as book
import portfolio_editor as editor
import portfolio_engine as xray
import portfolio_news_view as own_news
import portfolio_store as store
import scans_view
import site_chart
import stock_view
import tables
import tool_data as data
from screener_engine import flag_concentration_risk
from today_view import REDRAW_EVERY

MAX_BARS = 12
CLOSEST_PAIRS = 8
DOMINANT_RISK = 0.5  # one holding causing this share of the risk is worth a sentence
CHART_HEIGHT = 380
MOST_NAMED = 3  # holdings named beside a sector
NEWS, GROWTH, RISK = "What's new", "Against an index", "Risk check"
# On a phone, what people open the page for comes first, and the rest is a swipe away
PHONE_ORDER = ("Ticker", "Today", "Gain %", "Gain or loss", "Value", "Share of money", "Price", "Shares", "Cost", "Name")


def name_list(names):
    names = [f"<b>{html.escape(countries.short(name))}</b>" for name in names]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _sector_mix():
    """What a portfolio's sectors are compared with. Nobody says freely what the Nifty 50 holds, so in India it is every company here."""
    return "SPY" if country_choice.current() is countries.US else "India's 500 largest companies"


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
        lines.append(f"<b>{html.escape(countries.short(top))}</b> causes {top_share:.0%} of your risk, from {weights[top]:.0%} of your money.")
    elif count > 1 and not groups:
        lines.append("No two of your holdings move in near lockstep.")
    for sector in crowded.index:
        lines.append(
            f"<b>{html.escape(sector)}</b> is {sectors[sector]:.0%} of your portfolio, "
            f"against {market[sector]:.0%} of {_sector_mix()}."
        )
    big = companies[companies["total"] > xray.COMPANY_LIMIT]
    if len(big):
        named = [f"{countries.short(t)} ({row.total:.0%}{' counting your funds' if row.throughFunds > 0.005 else ''})"
                 for t, row in big.iterrows()]
        lines.append(f"Single companies above {xray.COMPANY_LIMIT:.0%}: {name_list(named)}.")
    ratio = risk["volatility"] / market_volatility
    if abs(ratio - 1) < 0.05:
        lines.append(data.words("Over the past year this mix would have swung about as much as SPY."))
    else:
        lines.append(data.words(
            f"Over the past year this mix would have swung {abs(ratio - 1):.0%} "
            f"{'more' if ratio > 1 else 'less'} than SPY."
        ))
    items = "".join(f"<li>{line}</li>" for line in lines)
    return title, f'<ul class="px-points">{items}</ul>'


def draw_risk(weights, risk, colors):
    """Each holding's share of the money next to its share of the swings."""
    share = risk["share"].sort_values(ascending=False)
    share, weights = share.rename(countries.short), weights.rename(countries.short)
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
    blocks.draw_figure(figure, key="xray_risk")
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
        x=table["spy"], y=table.index, name=_sector_mix(), mode="markers",
        marker={"symbol": "line-ns", "size": 16, "line": {"width": 3, "color": colors["ink"]}},
        hovertemplate="%{y}: %{x:.1%}<extra></extra>",
    )
    _finish(figure, len(table))
    blocks.draw_figure(figure, key="xray_sectors")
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
    tables.draw(
        pd.DataFrame({
            "First": [f"{countries.short(t)}, {names[t]}" for t in pairs["ticker_a"]],
            "Second": [f"{countries.short(t)}, {names[t]}" for t in pairs["ticker_b"]],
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
    stock_view.draw_clickable(
        pd.DataFrame({
            "Ticker": ideas["ticker"], "Company": ideas["company"], "Sector": ideas["sector"],
            "BullArrow score": ideas["compositeScore"], "Moves with yours": ideas["correlation"],
            "Swings after": (ideas["volatility"] / risk["volatility"] - 1) * 100,
        }),
        "portfolio_ideas", row_height=40,
        column_config={
            "BullArrow score": st.column_config.NumberColumn(format="%.0f", help="Value, quality, growth and low risk together, from 0 to 100"),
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


def draw_risk_check(lots, stocks, prices, passing, limit, colors):
    """What the holdings have in common. Custom holdings have no past prices, so they aren't part of it."""
    funds, fund_holdings, fund_prices = store.fund_table()
    names = {**stocks.set_index("ticker")["company"].to_dict(), **funds["name"].to_dict()}
    # Only days in both files, in case one refresh ran later than the other.
    prices = prices.join(fund_prices, how="inner")
    listed = [lot for lot in lots if not book.is_custom(lot) and lot["ticker"] in names]
    weights, _, _ = xray.compute_weights(book.as_rows(listed), prices.ffill().iloc[-1])
    returns = xray.aligned_returns(prices, weights.index)
    if returns.empty:
        with blocks.block("summary", "Nothing to check yet"):
            st.markdown("The risk check needs at least one stock or fund with six months of prices.")
        return

    risk = xray.measure_risk(weights, returns)
    sectors = xray.sector_exposure(weights, stocks.set_index("ticker")["sector"], funds)
    market = xray.sector_exposure(pd.Series({data.benchmark(): 1.0}), {}, funds)
    crowded = xray.crowded_sectors(sectors, market)
    companies = xray.company_exposure(weights, fund_holdings, funds)
    groups = xray.find_groups(returns.corr(), limit)
    spy = prices[data.benchmark()].pct_change(fill_method=None).reindex(returns.index)
    market_volatility = spy.std() * xray.TRADING_DAYS ** 0.5

    title, points = describe(weights, risk, market_volatility, groups, crowded, sectors, market, companies)
    with blocks.block("summary", title):
        st.html(f"<style>.px-points {{margin: 0; padding-left: 1.2rem; line-height: 1.6;}} .px-points li {{margin: 0 0 .35rem;}}</style>{points}")
        if unused := [ticker for ticker in weights.index if ticker not in returns.columns]:
            st.caption(f"Too little price history to measure risk: {', '.join(map(countries.short, unused))}. They still count in the sector and company shares.")
        if any(book.is_custom(lot) for lot in lots):
            st.caption("Custom holdings aren't part of this check, because we have no past prices for them.")
        blocks.words([
            ("Holding", "One stock or fund that you own"),
            ("They act like", "How many truly separate bets you have. Holdings that move together count as fewer"),
            ("SPY", "A fund that follows the S&P 500, about 500 of the largest US companies") if country_choice.current() is countries.US
            else ("Nifty 50", "India's 50 largest listed companies. Its numbers here are those of a fund that follows it"),
            ("Swing", "How far the value moves up and down over a year"),
        ])
    left, right = st.columns(2)
    with left, blocks.block("risk", "Where your risk comes from", "Each holding's share of your money, and its share of the ups and downs.", fill=True):
        draw_risk(weights, risk, colors)
    with right, blocks.block("sectors", "Your sectors against SPY" if country_choice.current() is countries.US else "Your sectors against the market", "Where your money sits, next to the market as a whole.", fill=True):
        draw_sectors(sectors, market, colors)
    if len(returns.columns) > 1:
        with blocks.block("pairs", "Your closest pairs", "Holdings that tend to rise and fall on the same days."):
            draw_pairs(returns, names, limit)
    with blocks.block("ideas", "What could balance it", "Stocks that moved differently from yours over the past year. Click a ticker or a name to open its page."):
        draw_ideas(risk, prices, passing, crowded, weights.index)
    st.caption(
        f"Based on {len(returns)} trading days through {returns.index.max():%B %d, %Y}. "
        "The How it works page explains the math and its limits."
    )


# ---------------------------------------------------------------- the overview

def draw_styles(colors):
    down = market_board.FALLING["light" if colors["surface"] == "#ffffff" else "dark"]
    st.html(f"""<style>
[data-testid="stMain"] > * > [data-testid="stVerticalBlock"] > :has(> .st-key-browser-store-portfolio) {{position: absolute;}}
.pf-tag {{display: inline-block; background: {colors['panel']}; color: {colors['muted']}; border-radius: 999px; font-family: Inter, sans-serif;
  font-size: var(--text); font-weight: 500; letter-spacing: 0; padding: .2rem .75rem; margin-left: .7rem; vertical-align: middle;}}
.pf-facts {{display: grid; grid-template-columns: repeat(auto-fit, minmax(10.5rem, 1fr)); gap: 1.2rem 1rem; margin-top: .4rem; font-variant-numeric: tabular-nums;}}
.pf-facts span {{display: block; color: {colors['muted']}; font-size: var(--table);}}
.pf-facts b {{display: block; font-size: var(--block-title); font-weight: 600; letter-spacing: -.01em; line-height: 1.5; white-space: nowrap;}}
.pf-facts div:first-child b {{font-size: var(--number); font-weight: 700; line-height: 1.2; letter-spacing: -.02em;}}
.pf-facts small {{display: block; color: {colors['muted']}; font-size: var(--small);}}
.pf-sectors {{margin-top: .3rem; font-size: var(--table); font-variant-numeric: tabular-nums;}}
.pf-sector {{display: grid; grid-template-columns: 12rem minmax(6rem, 1fr) 7.5rem 3.6rem minmax(0, 17rem); column-gap: 1rem; align-items: center; padding: .5rem 0;}}
.pf-sector + .pf-sector {{border-top: 1px solid {colors['line']};}}
.pf-sectors span {{text-align: right;}}
.pf-sectors b {{text-align: right; font-weight: 500;}}
.pf-sectors small {{color: {colors['muted']}; font-size: var(--small); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
.pf-bar {{height: 14px;}}
.pf-bar i {{display: block; background: {colors['accent']}; border-radius: 0 4px 4px 0; height: 100%; min-width: 2px;}}
.pf-bar.pf-outside i {{background: {colors['edge']};}}
@media (max-width: 640px) {{
  .pf-sector {{grid-template-columns: minmax(0, 1fr) auto 3.4rem; column-gap: .6rem; row-gap: .35rem; padding: .7rem 0;}}
  .pf-bar {{grid-row: 2; grid-column: 1 / -1; height: 10px;}}
  .pf-sectors small {{grid-column: 1 / -1; white-space: normal;}}
  .pf-facts {{grid-template-columns: 1fr 1fr;}}
  .pf-facts div:first-child {{grid-column: 1 / -1;}}
  .st-key-portfolio_head [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap;}}
  .st-key-portfolio_head [data-testid="stColumn"] {{flex: 1 1 40%; min-width: 40%;}}
  .st-key-portfolio_head [data-testid="stColumn"]:first-child {{flex: 0 0 100%;}}
}}
.pf-up {{color: {colors['accent']};}}
.pf-down {{color: {down};}}
.pf-empty {{text-align: center; padding: 3.5rem 1rem .6rem;}}
.pf-empty h1 {{font-size: var(--page-title); font-weight: 700; letter-spacing: -.02em; padding: 0; margin: 0 0 .3rem;}}
.pf-empty p {{color: {colors['muted']}; font-size: var(--text); margin: 0;}}
.st-key-portfolio_start {{max-width: 27rem; margin: 0 auto; padding-bottom: 3rem;}}
</style>""")
    return down


def dollars(value, sign=False):
    """An amount in the visitor's currency."""
    lead = ("+" if value >= 0 else "\u2212") if sign else ""
    return lead + countries.exact(abs(value), country_choice.current(), 0 if abs(value) >= 100_000 else 2)


def percent(change):
    return f"{'+' if change >= 0 else chr(0x2212)}{abs(change):.2%}"


def _fact(label, value, move=None, note=""):
    tone = "" if move is None or abs(move) < 0.00005 else ' class="pf-up"' if move > 0 else ' class="pf-down"'
    return f"<div><span>{label}</span><b{tone}>{value}</b>{f'<small>{note}</small>' if note else ''}</div>"


def _closes(lots):
    """Every daily close on file for each holding, adjusted for splits and dividends."""
    found = {lot["ticker"]: data.load_bars(lot["ticker"]) for lot in lots if not book.is_custom(lot)}
    return {ticker: bars["close"] for ticker, bars in found.items() if len(bars)}


def draw_facts(lots, table, totals, closes, paid):
    facts = [_fact("Total value", dollars(totals["value"]))]
    if totals["change"] is not None:
        facts.append(_fact("Today", dollars(totals["gain"], sign=True), totals["change"], percent(totals["change"])))
    if totals["paid_gain"] is not None:
        part = f", on {totals['paid_count']} of {len(table)} holdings" if totals["paid_count"] < len(table) else ""
        facts.append(_fact("Total gain or loss", dollars(totals["paid_gain"], sign=True), totals["paid_change"], percent(totals["paid_change"]) + part))
    index, index_name = own_news.chosen_index()
    market = data.load_bars(index)
    if len(market) and (against := book.against_market(lots, closes, market["close"])):
        yours, theirs, counted = against
        gap = (yours - theirs) * 100
        part = f", on {counted} of {len(lots)} purchases" if counted < len(lots) else ""
        facts.append(_fact(
            f"Against the {html.escape(index_name)}", f"{'+' if gap >= 0 else chr(0x2212)}{abs(gap):.1f} points", gap / 100,
            f"{yours:+.1%} against {theirs:+.1%}{part}".replace("-", "\u2212"),
        ))
    if len(paid):
        total = paid["income"].sum()
        facts.append(_fact("Yearly dividends", dollars(total), note=f"{total / totals['value']:.1%} of the total value"))
    st.html(f'<div class="pf-facts">{"".join(facts)}</div>')


def _open_holding(key, tickers, known):
    row = tables.opened(st.session_state[key])
    if row is not None and tickers[row] in known:
        stock_view.open_stock(tickers[row])


def draw_holdings(table, names, known, colors, down):
    """Every holding in one table. known holds the tickers that have a page of their own."""
    shown = pd.DataFrame({
        "Ticker": table.index, "Name": [names.get(ticker, "") for ticker in table.index], "Shares": table["shares"].to_numpy(),
        "Cost": table["cost"].to_numpy(), "Price": table["price"].to_numpy(), "Today": table["change"].to_numpy() * 100,
        "Value": table["value"].to_numpy(), "Gain or loss": table["gain"].to_numpy(), "Gain %": table["gainShare"].to_numpy() * 100,
        "Share of money": table["weight"].to_numpy() * 100,
    })
    if table["cost"].isna().all():
        shown = shown.drop(columns=["Cost", "Gain or loss", "Gain %"])
    if table["change"].isna().all():
        shown = shown.drop(columns="Today")
    tone = lambda value: f"color: {colors['accent']}" if value > 0 else f"color: {down}" if value < 0 else ""
    signed = [name for name in ("Today", "Gain or loss", "Gain %") if name in shown]
    # Written out here, because a column format can't put the sign before the dollar
    styled = shown.style.map(tone, subset=signed).map(lambda _: f"color: {colors['link']}; font-weight: 500", subset=["Ticker"])
    written = {"Gain or loss": lambda gain: "" if pd.isna(gain) else dollars(gain, sign=True), "Ticker": countries.short}
    if country_choice.current() is countries.INDIA:  # nor group digits as 1,23,456
        written |= dict.fromkeys(("Cost", "Price", "Value"), lambda value: "" if pd.isna(value) else dollars(value))
    styled = styled.format({name: write for name, write in written.items() if name in shown})
    plain = "$%,.2f" if country_choice.current() is countries.US else None
    number, text, key = st.column_config.NumberColumn, st.column_config.TextColumn, "portfolio_table"
    tables.draw(
        styled, hide_index=True, key=key, on_select=lambda: _open_holding(key, list(table.index), known), selection_mode="single-cell",
        row_height=42, height=42 * min(len(shown), 20) + 38, placeholder="", column_order=[name for name in PHONE_ORDER if name in shown] if tables.on_phone() else None,
        column_config={
            "Ticker": text(width=countries.ticker_width(table.index, 80)), "Name": text(width=190), "Shares": number(format="%,.6g"),
            "Cost": number(format=plain, help="What you paid for one share, on average"), "Price": number(format=plain),
            "Today": number(format="%+.2f%%"), "Value": number(format=plain), "Gain or loss": number(help="Since you bought, without dividends"),
            "Gain %": number(format="%+.1f%%"),
            "Share of money": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=float(max(shown["Share of money"].max(), 1)), color="primary"),
        },
    )


def _biggest(parts):
    """The holdings behind a sector's amount, such as "NVDA, AAPL, VOO and 2 more"."""
    parts = parts[parts > 0].sort_values(ascending=False, kind="stable")
    rest = f" and {len(parts) - MOST_NAMED} more" if len(parts) > MOST_NAMED else ""
    return ", ".join(map(countries.short, parts.index[:MOST_NAMED])) + rest


def draw_allocation(lots, table, stocks, funds):
    """How much money is in each sector, and its share of the whole portfolio."""
    custom = {lot["ticker"]: lot["kind"] for lot in lots if book.is_custom(lot)}
    amounts = xray.sector_amounts(table["value"], stocks.set_index("ticker")["sector"].to_dict(), funds, custom)
    total = amounts.sum()
    share = total / total.sum()
    write = lambda value: countries.exact(value, country_choice.current(), 0)
    inside = share[[name for name in share.index if name not in xray.OUTSIDE_SECTORS]]
    note = f"<b>{html.escape(inside.index[0])}</b> is your largest sector, with {write(total[inside.index[0]])} or {inside.iloc[0]:.1%} of your money." if len(inside) else ""
    rows = "".join(
        f'<div class="pf-sector" role="listitem">{html.escape(name)}<div class="pf-bar{" pf-outside" if name in xray.OUTSIDE_SECTORS else ""}" aria-hidden="true"><i style="width: {share[name] / share.max():.1%}"></i></div>'
        f"<span>{write(total[name])}</span><b>{share[name]:.1%}</b><small>{html.escape(_biggest(amounts[name]))}</small></div>"
        for name in share.index
    )
    with blocks.block("allocation", "Sector allocation", note):
        st.html(f'<div class="pf-sectors" role="list">{rows}</div>')
        held = [ticker for ticker in table.index if ticker in funds.index and ticker not in custom]
        if country_choice.current() is countries.INDIA:
            if any(funds.at[ticker, "stockShare"] for ticker in held):
                st.caption("The Nifty 50 fund is split like all Indian companies together, because we have no free list of what it holds.")
        elif held:
            st.caption("Funds are split into the sectors they hold.")


@st.fragment(run_every=REDRAW_EVERY)
def draw_worth(lots, stocks, example, colors, down):
    """The top of the page and the table, which follow the market while it is open."""
    if "open_stock" in st.session_state:  # a click only redraws this part, and only the whole page can go elsewhere
        st.rerun()
    names, quotes = store.market_data(stocks)
    quotes, names = book.with_custom(lots, quotes, names)
    table = book.positions(lots, quotes)
    with blocks.block("worth"):
        with st.container(key="portfolio_head"):
            title, change, upload = st.columns([2.6, 1.1, 1.1], vertical_alignment="center")
        tag = '<span class="pf-tag">Example</span>' if example else ""
        title.html(f'<h1 class="page-title">My portfolio{tag}</h1>')
        if change.button("Create my own" if example else "Edit holdings", icon=":material/edit:", type="primary" if example else "secondary", key="portfolio_edit", width="stretch"):
            editor.start([] if example else None)
            st.rerun()
        if upload.button("Import", icon=":material/upload:", key="portfolio_upload_page", width="stretch", help=editor.IMPORT_HELP):
            st.session_state["portfolio_open_upload"] = True
            st.rerun()
        if note := st.session_state.get(store.NOTE):
            st.info(note.replace("$", "\\$"), icon=":material/info:")
        if missing := sorted({lot["ticker"] for lot in lots} - set(table.index)):
            st.caption(f"Not counted, because we have no price: {', '.join(map(countries.short, missing))}. You can edit your holdings and add your own price under Custom holdings.")
        if table.empty:
            return
        _, totals = xray.measure_value(book.as_rows(lots), quotes)
        draw_facts(lots, table, totals, _closes(lots), own_news.dividends(table, stocks, quotes))
    with blocks.block("holdings", "Your holdings", "Click a ticker or a name to open its page."):
        funds = store.fund_table()[0]

        def draw_overview(left):
            draw_holdings(table.loc[left], names, {*stocks["ticker"], *funds.index}, colors, down)
            if table.loc[left, "partlyPaid"].any():
                st.caption("Where only some purchases have a cost, the gain covers only those.")

        rows = data.rows_of(list(table.index))
        # The same change as in the overview, which follows the market during the day
        rows["return1d"] = table["change"].fillna(rows["return1d"])
        scans_view.draw_own(rows, "portfolio", draw_overview, data.load("prices").join(data.load("funds"), suffixes=("", "_fund")))
        st.download_button(
            "Download as CSV", book.write_csv(lots, names, quotes["price"].to_dict()), "my-portfolio.csv", "text/csv", icon=":material/download:",
            type="tertiary", on_click="ignore", help="Upload this file on another device to open the same portfolio there.",
        )
    draw_allocation(lots, table, stocks, funds)


def draw_history(lots, colors):
    """The value of today's shares on every past day, next to the market."""
    closes = _closes(lots)
    index, index_name = own_news.chosen_index()
    worth, market = book.value_over_time(lots, closes), data.load_bars(index)
    if len(worth) < 20 or market.empty:
        return
    youngest = max(closes, key=lambda ticker: closes[ticker].index[0])
    with blocks.block("history", f"Your mix against the {index_name}", "How the shares you own today would have grown, with dividends."):
        lines = pd.DataFrame({"Your holdings": worth, index_name: market["close"]}).dropna()
        site_chart.lines(lines, colors, "portfolio_history", height=CHART_HEIGHT, candles=True, span="5Y")
        note = f"The longest view starts on {worth.index[0]:%B} {worth.index[0].day}, {worth.index[0].year}, when {countries.short(youngest)} has its first price. " if len(closes) > 1 else ""
        custom = "Custom holdings aren't in it. " if any(book.is_custom(lot) for lot in lots) else ""
        st.caption(
            f"{note}{custom}This isn't your own record: it assumes you held today's shares all along. "
            f"People tend to own what has already done well, which makes the result look better than the choices were. {site_chart.CANDLES_NOTE}"
        )


def draw_index(lots, names, colors, down):
    """The portfolio next to an index the visitor picks: which holdings made the difference, and the value over time."""
    own_news.draw_effects(lots, _closes(lots), names, colors, down)
    draw_history(lots, colors)


def _options(stocks):
    """What the ticker box offers, the largest companies first and then the largest funds."""
    if country_choice.current() is countries.INDIA:
        ranked = stocks.sort_values("marketCap", ascending=False)
        return [*((row.ticker, row.company, "stock") for row in ranked.itertuples()), *((ticker, name, "etf") for ticker, name in indian_markets.FUNDS.items())]
    funds = data.load("fund_list").sort_values("assets", ascending=False)
    return [
        *((row.ticker, row.company, "stock") for row in stocks.sort_values("marketCap", ascending=False).itertuples()),
        *((ticker, name, "fund" if kind == "Mutual fund" else "etf") for ticker, name, kind in zip(funds["ticker"], funds["name"], funds["kind"])),
    ]


def draw_start(names, quotes):
    with blocks.block("start"):
        st.html('<div class="pf-empty"><h1>Add positions to get started</h1><p>Add tickers one by one, or import them all from a screenshot, a CSV file or a pasted list.</p></div>')
        with st.container(key="portfolio_start"):
            upload, add = st.columns(2)
            with upload:
                editor.upload_button(names, quotes, "start")
            add.button("Add ticker", icon=":material/add:", type="primary", key="portfolio_first", on_click=editor.start, width="stretch")
            with st.container(horizontal=True, horizontal_alignment="center"):
                st.button("See an example first", type="tertiary", key="portfolio_see_example", on_click=lambda: st.session_state.update(portfolio_example=True))


def draw_portfolio(stocks, prices, passing, limit, colors, on_save):
    """Draw the page. passing holds the stocks that pass the screener's rules, best score first."""
    down = draw_styles(colors)
    own_news.draw_styles(colors, down)
    editor.draw_styles(colors)
    scans_view.draw_style(colors)
    store.restore(stocks)
    if not store.is_ready():  # the browser answers within a moment, and the page runs again
        with blocks.block("start"):
            data.page_title("My portfolio", "Opening your portfolio.")
        return
    try:
        names, quotes = store.market_data(stocks)
    except FileNotFoundError:
        data.missing("fetch_funds.py")
        return
    if st.session_state.pop("portfolio_open_upload", False):
        editor.open_upload(names, quotes)
    if editor.is_open():
        editor.draw_editor(_options(stocks), names, quotes, on_save)
        return
    lots = store.lots()
    example = not lots and st.session_state.get("portfolio_example", False)
    if example:
        lots = store.example()
    if not lots:
        draw_start(names, quotes)
        return
    draw_worth(lots, stocks, example, colors, down)
    if not any(book.is_custom(lot) or lot["ticker"] in quotes.index for lot in lots):
        return
    view = st.segmented_control("Show", [NEWS, GROWTH, RISK], default=NEWS, required=True, key="portfolio_view", label_visibility="collapsed")
    if view == NEWS:
        quotes, names = book.with_custom(lots, quotes, names)
        table = book.positions(lots, quotes)
        own_news.draw_news(table, names, own_news.dividends(table, stocks, quotes), dollars)
    elif view == GROWTH:
        draw_index(lots, names, colors, down)
    else:
        draw_risk_check(lots, stocks, prices, passing, limit, colors)


def draw_portfolio_method():
    """The Portfolio page's section of the How it works page."""
    covered = "about 1,200 US stocks and 105 popular funds" if country_choice.current() is countries.US else f"{len(data.load("stocks")):,} Indian stocks and two funds"
    with st.expander("How the Portfolio risk check works"):
        st.markdown(data.words(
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
- **Coverage is limited** to {covered}. Custom holdings count in the total
  value but not in the risk check. Options and short positions aren't supported.
- **Holdings with under {xray.MIN_HISTORY} days of returns** are left out of the risk figures.

**Value and gains**

- **Total gain or loss** is the price now against the cost you entered, without dividends.
- **Against an index** covers purchases with both a cost and a date. It takes each stock's return since that day, dividends
  included, and compares it with the index you pick over the same days for the same money. It assumes the day's closing price. For the USA
  each index is a fund that follows it, so its dividends count too.
- **What helped and what hurt** takes the money in each holding at the start of the period and compares what it became with what the
  index would have made of it over the same days. Each result is divided by all the money, so the points add up to the whole difference.
- **Yearly dividends** are today's rates times your shares, before tax.
- **Your mix against an index** applies today's shares to past prices. It isn't what you earned.
            """
        ))
