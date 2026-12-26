"""The Funds page: popular ETFs and mutual funds, ready-made searches, and which funds hold a stock."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import blocks
import funds_engine as funds
import tables
import tool_data as data

KINDS = ["ETFs and mutual funds", "ETF", "Mutual fund"]


@st.cache_data(show_spinner=False)
def _measured(modified):
    return funds.measure(data.load("fund_list"), data.load("funds"), data.load("fund_monthly"), data.load("fund_holdings"))


def fund_to_show(shown, table, before):
    """The fund to show below the list: the one whose name was clicked, or the one from before if it was a number."""
    row = tables.opened(table)
    if row is not None and row < len(shown):
        return shown["Ticker"].iloc[row]
    return before if table.selection.cells else None


def fund_table(table, key, extra=None):
    percent = lambda column, digits=1: (table[column] * 100).round(digits)
    number = st.column_config.NumberColumn
    shown = pd.DataFrame({
        "Ticker": table["ticker"], "Fund": table["name"], **(extra or {}),
        "1 year": percent("return1y"), "5 years": percent("return5y"), "10 years": percent("return10y"),
        "Worst fall": percent("worstFall"), "Cost": percent("expenseRatio", 3), "Pays": percent("yield"), "Size": table["assets"] / 1e9,
    })
    event = tables.draw(
        shown, hide_index=True, row_height=36, height=36 * (min(len(shown), 12) + 1) + 3, placeholder="n/a", key=key,
        on_select="rerun", selection_mode="single-cell", column_config={
            "Ticker": st.column_config.TextColumn(width=70), "Fund": st.column_config.TextColumn(width=250),
            "In the fund": number(format="%.1f%%", help="Share of the fund in this stock"),
            "1 year": number(format="%+.1f%%", help="Total return"), "5 years": number(format="%+.1f%%", help="Return per year"),
            "10 years": number(format="%+.1f%%", help="Return per year"),
            "Worst fall": number(format="%.0f%%", help="Largest drop between month-ends in five years"),
            "Cost": number(format="%.2f%%", help="Yearly fee, already taken out of the returns"),
            "Pays": number(format="%.1f%%", help="Payouts over the past year"), "Size": number(format="$%,.0fB"),
        },
    )
    kept = f"{key}_open"
    st.session_state[kept] = fund_to_show(shown, event, st.session_state.get(kept))
    return st.session_state[kept]


def draw_fund(row, holdings, colors):
    """What is inside one fund."""
    facts = [row["ticker"], row["kind"], row["category"]]
    st.caption(", ".join(fact for fact in facts if isinstance(fact, str)))
    inside = holdings[holdings["fund"].eq(row["ticker"])].sort_values("weight", ascending=False)
    sectors = row[[name for name in data.load("stocks")["sector"].dropna().unique() if name in row]].astype(float).sort_values()
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(f"**Largest holdings, {inside['weight'].sum():.0%} of the fund**" if len(inside) else "**Largest holdings**")
        if len(inside):
            tables.draw(
                pd.DataFrame({"Holding": inside["ticker"], "Share": inside["weight"] * 100}), hide_index=True, row_height=36,
                column_config={"Share": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=max(inside["weight"].max() * 100, 1))},
            )
        else:
            st.caption("This fund doesn't list single holdings.")
    with right:
        sectors = sectors[sectors > 0.001]
        st.markdown("**Its stocks by sector**")
        if len(sectors):
            figure = go.Figure(go.Bar(
                x=sectors, y=sectors.index, orientation="h", marker_color=colors["accent"], text=[f"{v:.0%}" for v in sectors],
                textposition="outside", cliponaxis=False, hoverinfo="skip",
            ))
            data.plain_layout(figure, colors, 36 * len(sectors) + 40)
            figure.update_layout(hovermode=False, bargap=0.45, margin={"t": 0, "r": 40})
            figure.update_xaxes(visible=False)
            figure.update_yaxes(showgrid=False, nticks=None)
            blocks.draw_figure(figure, key="fund_sectors")
        else:
            st.caption("This fund holds no stocks.")
    data.link_to("Returns", f"Compare {row['ticker']} with the market", ":material/show_chart:", hold=row["ticker"])


def draw_funds(colors):
    if data.load("fund_list").empty or data.load("fund_monthly").empty or "expenseRatio" not in data.load("fund_list"):
        data.missing("fetch_funds.py")
        return
    table = _measured(tuple(data.modified(name) for name in ("fund_list", "funds", "fund_monthly", "fund_holdings")))
    holdings, stocks = data.load("fund_holdings"), data.load("stocks").set_index("ticker")
    held = stocks.index[stocks.index.isin(holdings["ticker"])].tolist()
    with blocks.block("intro"):
        data.page_title("Funds", "A fund holds many stocks at once, so you buy them all together. See what popular ones cost, return and hold.")
        kind_box, stock_box = st.columns([1.2, 2])
        kind = kind_box.selectbox("Kind", KINDS, key="fund_kind", label_visibility="collapsed")
        ticker = stock_box.selectbox(
            "Funds that hold", held, index=None, key="fund_stock", label_visibility="collapsed",
            placeholder="Find funds that hold a stock", format_func=data.name_of(),
        )
    chosen = table if kind == KINDS[0] else table[table["kind"].eq(kind)]
    with blocks.block("list", "The funds", "Click a ticker or a name to see inside a fund."):
        if ticker:
            found = funds.holders(chosen, holdings, ticker)
            st.markdown(f"**{len(found)} funds have {ticker} among their ten largest holdings.**")
            extra = {"In the fund": found["weight"] * 100}
        else:
            name = st.pills("Search", list(funds.SCANS), default="All", required=True, key="fund_scan", label_visibility="collapsed")
            keep = funds.pick(table, name)
            found, extra = keep[keep.index.isin(chosen.index)], None
            st.markdown(f"**{len(found)} of {len(chosen)} funds.** {funds.SCANS[name]}".replace("$", "\\$"))
        if found.empty:
            st.info("No fund fits that.")
            return
        opened = fund_table(found, f"fund_rows_{ticker or name}_{kind}", extra)
        st.caption(
            "Returns include dividends and are after costs, but before taxes and sales charges. "
            "These are large funds that survived, which flatters them as a group."
        )
        blocks.words([
            ("ETF", "A fund that you can buy and sell all day, like a stock"), ("Mutual fund", "A fund that is bought and sold once a day, at one price"),
            ("Cost", "The yearly fee, as a share of your money"), ("Pays", "Cash paid out over the past year, as a share of the price"),
            ("Worst fall", "The largest drop between two month-ends in five years"),
        ])
    if opened:
        with blocks.block("inside", table.at[opened, "name"]):
            draw_fund(table.loc[opened], holdings, colors)
