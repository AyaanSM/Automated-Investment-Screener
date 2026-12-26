"""The Market Dashboard's views of interest rates and economies: the yield curve, rate gaps, world rates and economies."""

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import macro_engine as macro
import market_board as board
import site_chart
from market_sections import CHART_HEIGHT, draw_heading

REGIONS = (macro.AMERICAS, macro.EUROPE, macro.ASIA, macro.AFRICA)
COMPARED = {  # shown until a visitor picks a country
    macro.AMERICAS: ("USA", "CAN", "MEX", "BRA"), macro.EUROPE: ("DEU", "GBR", "FRA", "ITA"),
    macro.ASIA: ("JPN", "CHN", "IND", "KOR"), macro.AFRICA: ("ISR", "SAU", "ZAF"),
}
HOME = "USA"  # stands beside a picked country, to compare it with
CHARTED_FROM = pd.Timestamp(2015, 1, 1)


@st.cache_data(show_spinner=False)
def _load(name, modified):
    read = macro.read_economy if name == "economy" else macro.read_rates
    return read({"economy": macro.ECONOMY, "rates": macro.US_RATES, "companies": macro.COMPANY_RATES}[name])


def load(name):
    path = {"economy": macro.ECONOMY, "rates": macro.US_RATES, "companies": macro.COMPANY_RATES}[name]
    return _load(name, path.stat().st_mtime_ns if path.exists() else 0)


def missing(title):
    with blocks.block("macro"):
        draw_heading(title, "These figures haven't been collected yet.")


def day_text(day):
    return f"{day:%B} {day.day}, {day.year}"


def points(change):
    """A move of a rate, in percentage points. Neither way is good or bad for everyone, so it has no color."""
    return board.Cell("n/a") if change is None or pd.isna(change) else board.Cell(f"{change:+.2f}" if abs(change) >= .005 else "0.00", float(change))


# ---------------------------------------------------------------- the yield curve

def curve_figure(rates, colors):
    """One line per moment. The steps are evenly spaced, because on a true scale everything under two years would touch."""
    figure, names = go.Figure(), [name for name, _ in macro.MATURITIES.values()]
    looks = {"Now": (colors["accent"], 3, "solid"), "A month ago": ("#2f6fdb" if colors["surface"] == "#ffffff" else "#7ba6f5", 2, "solid"), "A year ago": (colors["muted"], 2, "dot")}
    for label, row in reversed(macro.curves(rates).items()):
        color, width, dash = looks[label]
        figure.add_scatter(
            x=names, y=[row[key] for key in macro.MATURITIES], name=label, mode="lines+markers", line={"color": color, "width": width, "dash": dash}, marker={"size": 7 if label == "Now" else 5},
            hovertemplate="%{y:.2f}%", connectgaps=True,
        )
    text = {"size": 13, "color": colors["muted"]}
    figure.update_layout(
        height=CHART_HEIGHT, margin={"t": 8, "r": 8, "b": 8, "l": 8}, hovermode="x unified", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", dragmode=False,
        legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0, "traceorder": "reversed", "font": text}, font=text,
        hoverlabel={"bgcolor": colors["surface"], "font": {"color": colors["ink"]}},
    )
    figure.update_xaxes(showgrid=False, tickfont=text, fixedrange=True, automargin=True)
    figure.update_yaxes(gridcolor=colors["line"], ticksuffix="%", tickfont=text, fixedrange=True, zeroline=False, automargin=True)
    return figure


def draw_curve(colors):
    rates = load("rates")
    if rates.empty:
        missing("Yield curve")
        return
    now = rates.iloc[-1]
    title, detail = macro.curve_words(now)
    with blocks.block("curve"):
        draw_heading(title, detail)
        st.html(f"<style>{board.styles(colors)}</style>")
        left, right = st.columns([1, 1.4], gap="medium")
        with left:
            chosen = st.session_state.get("curve_line")
            heads = [board.Head("Now"), board.Head("1 month"), board.Head("1 year")]
            rows = [
                board.Row(key, name, "", "", (board.Cell(f"{now[key]:.2f}%", now[key]), *(points(macro.change_since(rates[key], months)) for months in (1, 12))))
                for key, (name, _) in macro.MATURITIES.items()
            ]
            pick = lambda key: st.session_state.update(curve_line=None if key == chosen else key)
            board.draw_rows("curve", heads, rows, {chosen: colors["accent"]} if chosen else {}, pick, ".st-key-chart_curve")
        with right, st.container(key="chart_curve"):
            if chosen:
                st.button("Back to the curve", icon=":material/arrow_back:", type="tertiary", on_click=lambda: st.session_state.update(curve_line=None))
                name = macro.MATURITIES[chosen][0]
                site_chart.lines(rates[[chosen]].set_axis([f"US rate, {name}"], axis=1), colors, f"curve_{chosen}", unit="%", together=False, height=CHART_HEIGHT - 40, candles=True, span="5Y")
            else:
                blocks.draw_figure(curve_figure(rates, colors), key="curve_figure", config={"displayModeBar": False})
        st.caption(f"What the US government pays a year to borrow, by how long it borrows, on {day_text(rates.index[-1])}. Changes are in percentage points. Pick a row to see its past. Source: US Treasury.")


# ---------------------------------------------------------------- gaps between rates

def draw_gaps(colors):
    rates = load("rates")
    if rates.empty:
        missing("Rate gaps")
        return
    gaps = macro.gaps(rates, load("companies"))
    with blocks.block("gaps"):
        draw_heading("Rate gaps", "How much more one loan pays than another, in percentage points. Professionals call these yield spreads.")
        st.html(f"<style>{board.styles(colors)}</style>")
        chosen = st.session_state.get("gap", next(iter(gaps)))
        left, right = st.columns([1.15, 1.2], gap="medium")
        with left:
            heads = [board.Head("Now"), board.Head("1 month"), board.Head("1 year")]
            rows = [
                board.Row(key, macro.GAPS[key].name, "", "", (board.Cell(f"{series.iloc[-1]:+.2f}", float(series.iloc[-1])), *(points(macro.change_since(series, months)) for months in (1, 12))))
                for key, series in gaps.items()
            ]
            board.draw_rows("gaps", heads, rows, {chosen: colors["accent"]}, lambda key: st.session_state.update(gap=key), ".st-key-chart_gaps")
            gap, series = macro.GAPS[chosen], gaps[chosen]
            st.markdown(f"**{gap.name}.** {gap.about}.")
        with right, st.container(key="chart_gaps"):
            site_chart.lines(series.to_frame(gap.name), colors, f"gap_{chosen}", unit="%", together=False, height=CHART_HEIGHT)
        until = {key: series.index[-1] for key, series in gaps.items()}
        text = f"Through {day_text(max(until.values()))}."
        if "company10" in until:
            text += f" The companies' rates are monthly averages, through {until['company10']:%B %Y}."
        st.caption(f"{text} Source: US Treasury.")


# ---------------------------------------------------------------- countries

def value_cell(measure, found):
    if found is None:
        return board.Cell("n/a")
    value = found[0]
    return board.Cell(f"${value:.1f}T" if measure == "size" else f"{value:.1f}%", value)


def draw_countries(key, title, about, measures, colors, note):
    """A list of countries by region, and a chart of one measure over time. measures are the columns, and those of the chart."""
    economy = load("economy")
    if economy.empty:
        missing(title)
        return
    now, state, pick_key = macro.latest(economy, pd.Timestamp.now(tz="UTC")), st.session_state, f"{key}_pick"
    with blocks.block(key):
        draw_heading(title, about)
        st.html(f"<style>{board.styles(colors)} .st-key-{key}_region [data-testid=stButtonGroup] > div {{flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none;}} .st-key-{key}_region button {{flex: 0 0 auto;}}</style>")
        region = st.segmented_control("Region", REGIONS, default=REGIONS[0], required=True, label_visibility="collapsed", key=f"{key}_region", on_change=lambda: state.update({pick_key: None}))
        countries = {code: country for code, country in macro.COUNTRIES.items() if country.region == region and any((code, measure) in now for measure in measures)}
        left, right = st.columns([1.15, 1.2], gap="medium")
        pick = state.get(pick_key)
        shown = list(dict.fromkeys([pick, HOME])) if pick else [code for code in COMPARED[region] if code in countries]
        with right, st.container(key=f"chart_{key}"):
            charted = [measure for measure in measures if measure != "size"]
            measure = st.segmented_control("On the chart", charted, default=charted[0], required=True, format_func=lambda name: macro.MEASURES[name].title, label_visibility="collapsed", key=f"{key}_measure")
            table = macro.over_time(economy, measure, shown, CHARTED_FROM)
            names = [macro.COUNTRIES[code].name for code in table]
            lines = dict(zip(table, site_chart.line_colors(len(names), colors)))
            if len(table):
                site_chart.lines(table.set_axis(names, axis=1), colors, f"{key}_{measure}_{'_'.join(table)}", unit="%", together=False, height=CHART_HEIGHT - 60, digits=1)
            st.caption(f"{macro.MEASURES[measure].about}.")
        with left:
            heads = [board.Head(macro.MEASURES[name].title, extra=number >= 3) for number, name in enumerate(measures)]
            rows = [
                board.Row(code, country.name, "", f"flag:{country.flag}", tuple(value_cell(name, now.get((code, name))) for name in measures))
                for code, country in countries.items()
            ]
            board.draw_rows(f"{key}_{region}", heads, rows, lines, lambda code: state.update({pick_key: None if code == pick else code}), f".st-key-chart_{key}")
        months = [now[(code, name)][1] for code in countries for name in measures if name != "size" and (code, name) in now]
        st.caption(f"Each number is the newest one the country has published, from {min(months):%B %Y} to {max(months):%B %Y}. {html.escape(note)}")


def draw_economies(colors):
    draw_countries(
        "economies", "Economies", "Is a country growing, are prices rising fast, and do people have work? Click a country to compare it with the United States.",
        ("growth", "inflation", "unemployment", "size"), colors,
        "n/a means that there is no recent figure. Growth compares three months with the same ones a year before, and is dated by the first of them. Sources: OECD, and World Bank for the size.",
    )


def draw_world_rates(colors):
    draw_countries(
        "world_rates", "World interest rates", "What governments pay a year to borrow for ten years, and what banks pay overnight. Click a country to compare it with the United States.",
        ("long", "short", "inflation"), colors,
        "Monthly averages, as there is no free daily source for all of them. Countries that use the euro share one overnight rate. Source: OECD.",
    )
