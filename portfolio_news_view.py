"""Two parts of the Portfolio page: what is new in a visitor's holdings, and how they did against an index. Only drawing
happens here. The rules are in portfolio_news.py and the math in portfolio_book.py."""

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import countries
import country_choice
import indian_markets
import portfolio_book as book
import portfolio_news as news
import pulse_view
import tables
import today_view as today
import tool_data as data

EVENTS = 8  # shown at first
HEADLINES, NEWS_DAYS = 6, 14
MOST_BARS = 12
INDEX, PERIOD = "portfolio_index", "portfolio_period"
BOUGHT = "Since I bought"
PERIODS = {"1 month": pd.DateOffset(months=1), "3 months": pd.DateOffset(months=3), "This year": None, "1 year": pd.DateOffset(years=1), "3 years": pd.DateOffset(years=3), "5 years": pd.DateOffset(years=5)}
# Funds stand for the indexes, because an index leaves out dividends and a visitor's holdings don't.
INDEXES = {
    "SPY": "S&P 500", "QQQ": "Nasdaq 100", "DIA": "Dow 30", "IWM": "Russell 2000, small companies", "IJH": "S&P 400, mid-size companies", "VTI": "Whole US market",
    "VT": "Whole world", "AGG": "US bonds", "XLK": "Technology", "XLF": "Financials", "XLV": "Health care", "XLE": "Energy", "XLI": "Industrials", "XLY": "Consumer discretionary",
    "XLP": "Consumer staples", "XLU": "Utilities", "XLC": "Communications", "XLB": "Materials", "XLRE": "Real estate",
}
# Only two Indian funds have prices here, so the others are the indexes themselves.
INDIAN_INDEXES = {"NIFTYBEES.NS": "Nifty 50", "^BSESN": "Sensex", "^CRSLDX": "Nifty 500", "NIFTYMIDCAP150.NS": "Nifty Midcap 150", **{symbol: name.split(" (")[0] for symbol, name in indian_markets.SECTORS.items()}}


def draw_styles(colors, down):
    pulse_view.draw_styles(colors)
    today.draw_styles(colors)
    st.html(f"""<style>
    .pf-said {{font-size: var(--text); line-height: 1.6; margin: .2rem 0 0; max-width: 52em;}}
    .pf-said b {{font-weight: 600;}} .pf-said .pf-up {{color: {colors['accent']};}} .pf-said .pf-down {{color: {down};}}
    :is(.st-key-block_pf_past, .st-key-block_pf_coming) .mp-list li {{grid-template-columns: minmax(0, 11rem) minmax(0, 1fr) auto;}}
    @media (max-width: 640px) {{:is(.st-key-block_pf_past, .st-key-block_pf_coming) .mp-list li {{grid-template-columns: minmax(0, 1fr) auto;}}}}
    .st-key-portfolio_index_pick {{max-width: 20rem;}}
    </style>""")


# ---------------------------------------------------------------- what is new

def _yearly_rates(stocks, funds):
    """What one share of each stock and fund pays in a year."""
    rates = stocks.set_index("ticker")
    rates = rates["dividendYield"] * rates["price"]
    listed = data.load("fund_list")
    if country_choice.current() is countries.US and len(listed):
        listed = listed.set_index("ticker")
        rates = pd.concat([rates, (listed["yield"] * funds["price"].reindex(listed.index)).rename(None)])
    return rates[~rates.index.duplicated()]


def dividends(positions, stocks, quotes):
    return news.income(positions, _yearly_rates(stocks, quotes))


def _event_list(events, names, key, empty):
    """The nearest events, and a button for the rest."""
    if events.empty:
        st.caption(empty)
        return
    shown = events if st.session_state.get(key) else events.head(EVENTS)
    st.html(pulse_view.events_html(shown, names))
    if len(shown) < len(events):
        st.button(f"Show {len(events) - len(shown)} more", key=f"{key}_more", on_click=lambda: st.session_state.update({key: True}))


def draw_news(positions, names, paid, dollars):
    """What happened at the companies a visitor owns, what comes next, and what they pay."""
    tickers = [ticker for ticker in positions.index if ticker in set(data.load("stocks")["ticker"])]
    in_india = country_choice.current() is countries.INDIA
    found, day = pulse_view.events(news.AHEAD_DAYS), pulse_view.this_day()
    money = lambda value: countries.money(value, country_choice.current())
    events = news.past(found, tickers, day, money)
    headlines = [] if in_india else data.news_about(tickers, today.now(), HEADLINES, days=NEWS_DAYS)

    def draw_past():
        with blocks.block("pf_past", "New in your holdings", "From the past month, newest first."):
            _event_list(events, names, "portfolio_past", "Nothing new from your companies in the past month.")

    def draw_coming():
        with blocks.block("pf_coming", "Coming up", "When your companies report their results" + ("." if in_india else " or pay a dividend.")):
            _event_list(news.coming(found, tickers, day), names, "portfolio_coming", "No date is known for your holdings yet.")
            st.caption("An expected day is a guess from past years.")

    left, right = st.columns(2)
    if in_india:  # little is free there, so what is known stands side by side
        with left:
            draw_coming()
        with right:
            if len(events):
                draw_past()
            with blocks.block("pf_dividends", "Your yearly dividends"):
                _draw_dividends(paid, positions, names, dollars)
        st.caption("Company announcements aren't here, because India's stock exchanges charge for showing them.")
        return
    with left:
        draw_past()
        if headlines:
            with blocks.block("pf_news", "In the news"):
                today.headline_items(headlines)
                today.credit_news()
    with right:
        draw_coming()
        with blocks.block("pf_dividends", "Your yearly dividends"):
            _draw_dividends(paid, positions, names, dollars)


def _draw_dividends(paid, positions, names, dollars):
    if paid.empty:
        st.caption("None of your holdings pays a dividend that we know of.")
        return
    total = paid["income"].sum()
    st.html(
        f'<p class="pf-said">About <b>{dollars(total)}</b> a year, or {dollars(total / 12)} a month on average. '
        f"That is {total / positions['value'].sum():.1%} of what your portfolio is worth, from {len(paid)} of your {len(positions)} holdings.</p>"
    )
    shown = pd.DataFrame({
        "Ticker": [countries.short(ticker) for ticker in paid.index], "A year": [dollars(value) for value in paid["income"]], "Of the price": paid["share"] * 100,
        "Of your cost": paid["onCost"] * 100, "Name": [names.get(ticker, "") for ticker in paid.index],
    })
    if paid["onCost"].isna().all():
        shown = shown.drop(columns="Of your cost")
    number = st.column_config.NumberColumn
    tables.draw(
        shown, hide_index=True, row_height=36, height=36 * (min(len(shown), 8) + 1) + 3, placeholder="",
        column_config={
            "Ticker": st.column_config.TextColumn(width=countries.ticker_width(paid.index, 70)), "A year": st.column_config.TextColumn(width=95, help="What your shares pay in a year at today's rate"),
            "Of the price": number(format="%.1f%%", width=95, help="The yearly dividend divided by today's price"), "Of your cost": number(format="%.1f%%", width=95, help="The yearly dividend divided by what you paid"),
        },
    )
    st.caption("At today's rates and before tax. Companies can raise, cut or stop a dividend at any time.")


# ---------------------------------------------------------------- against an index

def _choices():
    return INDIAN_INDEXES if country_choice.current() is countries.INDIA else INDEXES


def chosen_index():
    """(ticker, name) of what the portfolio is compared with. The visitor's pick lasts as long as the visit."""
    choices = _choices()
    ticker = st.session_state.get(f"{country_choice.stored(INDEX)}_kept")
    ticker = ticker if ticker in choices else data.benchmark()
    return ticker, choices[ticker]


def draw_index_choice():
    key, kept = country_choice.stored(INDEX), f"{country_choice.stored(INDEX)}_kept"
    choices = _choices()
    st.session_state[key] = chosen_index()[0]
    with st.container(key="portfolio_index_pick"):
        # Kept apart from the box, which Streamlit forgets while another page is open
        st.selectbox("Compare with", list(choices), format_func=choices.get, key=key, on_change=lambda: st.session_state.update({kept: st.session_state[key]}))


def _start(period, last_day):
    return pd.Timestamp(last_day.year, 1, 1) - pd.Timedelta(days=1) if period == "This year" else last_day - PERIODS[period]


def draw_effects(lots, closes, names, colors, down):
    """How much each holding put the portfolio ahead of the index the visitor picks, or behind it."""
    symbol, name = chosen_index()
    bars = data.load_bars(symbol)
    index = bars["close"] if len(bars) else pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    dated = book.against_index(lots, closes, index)
    periods = [*PERIODS, *([BOUGHT] if len(dated) else [])]
    with blocks.block("effects", "What helped and what hurt", f"How each holding did against the {html.escape(name)}, counting how much of your money is in it."):
        draw_index_choice()
        if index.empty:
            st.caption(f"The prices of the {name} can't be loaded right now. Try again in a few minutes.".replace("$", "\\$"))
            return
        st.session_state[PERIOD] = next(period for period in (st.session_state.get(f"{PERIOD}_kept"), "1 year") if period in periods)
        period = st.segmented_control("Period", periods, key=PERIOD, required=True, label_visibility="collapsed", on_change=lambda: st.session_state.update({f"{PERIOD}_kept": st.session_state[PERIOD]}))
        if period == BOUGHT:
            table = dated
        else:
            before = index.index[index.index <= _start(period, index.index[-1])]
            table = book.against_index(lots, closes, index, before[-1]) if len(before) else dated.head(0)
        if table.empty:
            st.caption("There are no prices from that far back for your holdings.")
            return
        money = table["money"].sum()
        yours, theirs = table["gain"].sum() / money, table["indexGain"].sum() / money
        st.html(f'<p class="pf-said">{_sentence(table, yours, theirs, name, period)}</p>')
        _draw_bars(table["effect"] * 100, name, colors, down)
        _notes(lots, table, period)
        with st.expander("Every holding in numbers"):
            _draw_effect_table(table, name, names, colors, down)


def _points(value):
    return f"{'+' if value >= 0 else chr(0x2212)}{abs(value) * 100:.1f}"


def _signed(value):
    return f'<b class="pf-{"up" if value > 0 else "down"}">{_points(value)}</b>'


def _sentence(table, yours, theirs, name, period):
    when = "Since you bought them" if period == BOUGHT else "So far this year" if period == "This year" else f"Over the past {period.removeprefix('1 ')}"
    gap = yours - theirs
    if abs(gap) < 0.0005:
        lead = f"{when}, your holdings returned <b>{_points(yours)}%</b>, the same as the {html.escape(name)}."
    else:
        lead = f"{when}, your holdings returned <b>{_points(yours)}%</b> and the {html.escape(name)} <b>{_points(theirs)}%</b>. You are <b>{abs(gap) * 100:.1f} points {'ahead' if gap > 0 else 'behind'}</b>."
    best, worst = table.index[0], table.index[-1]
    if len(table) > 1 and table["effect"].iloc[0] > 0:
        lead += f" {html.escape(countries.short(best))} helped most, with {_signed(table['effect'].iloc[0])} points"
        lead += f", and {html.escape(countries.short(worst))} hurt most, with {_signed(table['effect'].iloc[-1])}." if table["effect"].iloc[-1] < 0 else "."
    elif len(table) > 1:
        lead += f" {html.escape(countries.short(worst))} hurt most, with {_signed(table['effect'].iloc[-1])} points."
    return lead


def _draw_bars(effect, name, colors, down):
    if len(effect) > MOST_BARS:  # the rest go into one bar, so that the bars still add up
        kept = effect.abs().nlargest(MOST_BARS - 1).index
        rest = effect[~effect.index.isin(kept)]
        effect = pd.concat([effect[effect.index.isin(kept)], pd.Series({f"{len(rest)} others": rest.sum()})])
    effect = effect.rename(countries.short).iloc[::-1]
    figure = go.Figure(go.Bar(
        x=effect, y=list(effect.index), orientation="h", width=0.6, marker={"color": [colors["accent"] if value > 0 else down for value in effect]},
        text=[_points(value / 100) for value in effect], textposition="outside", cliponaxis=False, textfont={"color": colors["ink"]},
        hovertemplate="%{y}: %{text} points<extra></extra>",
    ))
    room = 0.18 * max(effect.max() - effect.min(), abs(effect).max(), 0.1)
    figure.update_xaxes(showgrid=False, showticklabels=False, zeroline=True, zerolinecolor=colors["muted"], range=[min(effect.min(), 0) - room, max(effect.max(), 0) + room], fixedrange=True)
    figure.update_yaxes(showgrid=False, title=None, type="category", fixedrange=True)
    figure.update_layout(height=40 + 32 * max(len(effect), 3), margin={"t": 10, "b": 10, "l": 10, "r": 10}, showlegend=False)
    blocks.draw_figure(figure, key="portfolio_effects", config={"displayModeBar": False})


def _notes(lots, table, period):
    notes = ["Points add up to the difference between you and the index. Dividends are included" + (", but the index leaves its own out" if chosen_index()[0].startswith("^") or chosen_index()[0] == "NIFTYMIDCAP150.NS" else "") + "."]
    if period != BOUGHT:
        notes.append("Shares count from the start of the period, or from the day you bought them if you entered a later date.")
        if late := list(table.index[table["late"]]):
            notes.append(f"{', '.join(map(countries.short, late))} {'has' if len(late) == 1 else 'have'} a shorter price history, so {'it counts' if len(late) == 1 else 'they count'} from the first price.")
    counted = int(table["lots"].sum())
    if counted < len(lots):
        notes.append(f"{counted} of your {len(lots)} purchases are counted. " + ("The others have no date or cost." if period == BOUGHT else "The others have no past prices."))
    st.caption(" ".join(notes).replace("$", "\\$"))


def _draw_effect_table(table, name, names, colors, down):
    shown = pd.DataFrame({
        "Ticker": [countries.short(ticker) for ticker in table.index], "Points": table["effect"].to_numpy() * 100, "Return": table["change"].to_numpy() * 100,
        "Index": table["indexChange"].to_numpy() * 100, "Share of money": table["money"].to_numpy() / table["money"].sum() * 100, "Name": [names.get(ticker, "") for ticker in table.index],
    })
    tone = lambda value: f"color: {colors['accent']}" if value > 0 else f"color: {down}" if value < 0 else ""
    number = st.column_config.NumberColumn
    tables.draw(
        shown.style.map(tone, subset=["Points"]), hide_index=True, row_height=36, height=36 * (min(len(shown), 15) + 1) + 3,
        column_config={
            "Ticker": st.column_config.TextColumn(width=countries.ticker_width(table.index, 70)), "Points": number(format="%+.2f", help="How far it put your whole portfolio ahead of the index or behind it"),
            "Return": number(format="%+.1f%%", help="What the holding returned, with dividends"), "Index": number(format="%+.1f%%", help=f"What the {name} returned over the same days"),
            "Share of money": number(format="%.1f%%", help="Of the money at the start"),
        },
    )
