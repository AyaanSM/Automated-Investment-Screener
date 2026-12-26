"""Option strategies on the Strategies page: what each one does, in a few words, a drawing and a small example.

?kind=options in the address opens the list, and &strategy=covered-call one of them. The math is in option_strategies.py.
"""

import html

import numpy as np
import plotly.graph_objects as go
import streamlit as st

import blocks
import countries
import country_choice
import market_board
import option_strategies as options
import tables
import tool_data as data
from look import svg_image

PARAM = "strategy"
ALL = "All"
WIDTH, HEIGHT = 230, 84  # of the small drawing
SPAN = (75, 125)  # the share prices a drawing covers
SCALE = {"us": 1, "in": 10}  # the example's share costs $100, or ₹1,000


def open_strategy(key=None):
    st.query_params.clear()
    st.query_params["kind"] = "options"
    if key:
        st.query_params[PARAM] = key


def _loss_color(c):
    return market_board.FALLING["light" if c["surface"] == "#ffffff" else "dark"]


def sketch(strategy, c):
    """The gain above the line and the loss below it, from a low share price on the left to a high one on the right."""
    prices = np.linspace(*SPAN, 101)
    results = options.result(strategy, prices)
    top, bottom = max(results.max(), 0), min(results.min(), 0)
    x = (prices - SPAN[0]) / (SPAN[1] - SPAN[0]) * WIDTH
    place = lambda value: 6 + (top - value) / (top - bottom) * (HEIGHT - 12)
    zero = place(0)
    line = " ".join(f"{a:.1f},{place(b):.1f}" for a, b in zip(x, results))
    area = f"M0,{zero:.1f} L{line.replace(' ', ' L')} L{WIDTH},{zero:.1f} Z"
    parts = "".join(
        f'<clipPath id="{name}"><rect x="0" y="{y:.1f}" width="{WIDTH}" height="{tall:.1f}"/></clipPath>'
        for name, y, tall in (("up", 0, zero), ("down", zero, HEIGHT - zero)))
    drawn = "".join(
        f'<g clip-path="url(#{name})"><path d="{area}" fill="{color}" fill-opacity=".16"/>'
        f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round"/></g>'
        for name, color in (("up", c["accent"]), ("down", _loss_color(c))))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}"><defs>{parts}</defs>'
            f'<line x1="0" x2="{WIDTH}" y1="{zero:.1f}" y2="{zero:.1f}" stroke="{c["faded"]}" stroke-width="1"/>{drawn}</svg>')


def _money(per_share, digits=0):
    """An amount for one contract of the example, in the visitor's currency."""
    country = country_choice.current()
    return countries.exact(per_share * SCALE[country.code] * options.SHARES, country, digits)


def _price(value):
    country = country_choice.current()
    value *= SCALE[country.code]
    return countries.exact(value, country, 0 if float(value).is_integer() else 2)


def _limit(value):
    return "No limit" if value == options.UNLIMITED else _money(value)


def draw_style(c):
    st.html(f"""
<style>
.op-card img {{width: 100%; height: auto; margin: 0 0 .7rem;}}
.op-level {{color: {c["muted"]}; font-size: var(--small); margin: -.4rem 0 .7rem;}}
.op-loss {{font-size: var(--table); margin: 0 0 1rem;}}
.op-loss.op-danger {{color: {_loss_color(c)}; font-weight: 500;}}
.op-say {{padding: 0 !important; display: grid; grid-template-columns: 9rem 1fr; gap: .7rem 1.2rem; margin: .2rem 0 0 !important; line-height: 1.55; max-width: 52em;}}
.op-say dt {{font-weight: 600; padding: 0;}}
.op-say dd {{margin: 0;}}
.op-facts {{display: grid; grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr)); gap: .8rem;}}
.op-facts div {{background: {c["stripe"]}; border-radius: 12px; padding: .8rem 1rem;}}
.op-facts b {{display: block; font-size: var(--block-title); font-weight: 600; line-height: 1.35;}}
.op-facts span {{color: {c["muted"]}; font-size: var(--table);}}
.op-steps li {{font-size: var(--text);}}
.op-steps {{margin: 0; padding-left: 1.2rem; line-height: 1.7;}}
@media (max-width: 640px) {{.op-say {{grid-template-columns: 1fr; gap: .1rem;}} .op-say dd {{margin-bottom: .6rem;}} .op-facts {{grid-template-columns: 1fr 1fr; gap: .5rem;}}}}
</style>
""")


def _draw_card(key, c):
    item = options.STRATEGIES[key]
    danger = options.outcome(item).loss == options.UNLIMITED
    with st.container(key=f"sc-card-{key}"):
        st.html(
            f'<div class="sc-card op-card"><b>{html.escape(item.name)}</b><span class="op-level">{item.level}</span>{svg_image(sketch(item, c), "Gain and loss by share price")}'
            f'<p>{html.escape(item.what)}</p>{"<span class=" + chr(34) + "op-loss op-danger" + chr(34) + ">The loss has no limit</span>" if danger else ""}<span class="sc-count">See an example</span></div>')
        st.button(f"Open {item.name}", on_click=open_strategy, args=(key,), key=f"op_open_{key}")


def draw_list(c):
    """The list, below the choice of kind, which screener_view.py draws."""
    with blocks.block("options_basics", "Options in one minute", "An option is a paid promise about a share: the right to buy or sell it at a fixed price until a set date."):
        lot = "One contract usually covers 100 shares." if country_choice.current() is countries.US else "One contract covers a lot, whose size differs by share. Our examples use 100 shares."
        st.markdown(f"**Buyers** pay a small amount and can lose no more than that. **Sellers** get paid at once and carry the risk. {lot}")
        blocks.words(options.TERMS)
    with blocks.block("options_list", "What do you expect?", "Pick what you think the share will do, then a strategy. In the drawings, green is a gain and red is a loss, from a low share price on the left to a high one on the right."):
        view = st.segmented_control("What do you expect?", [ALL, *options.VIEWS], default=next(iter(options.VIEWS)) if tables.on_phone() else ALL, required=True, key="op_view", label_visibility="collapsed")
        for name, about in options.VIEWS.items():
            if view not in (ALL, name):
                continue
            st.html(f'<h3 class="sc-group">{html.escape(name)}<span>{html.escape(about)}</span></h3>')
            with st.container(key=f"sc-grid-op-{name.replace(' ', '-').lower()}"):
                for key in options.by_view(name):
                    _draw_card(key, c)
    st.caption("Options are risky, and most need approval from your broker. This page explains how they work. It is not advice to use them.")


def _chart(item, result, c):
    prices = np.linspace(*SPAN, 401)
    scale = SCALE[country_choice.current().code]
    gains = options.result(item, prices) * scale * options.SHARES
    sign = country_choice.current().sign
    figure = go.Figure()
    for values, color in ((np.maximum(gains, 0), c["accent"]), (np.minimum(gains, 0), _loss_color(c))):
        figure.add_scatter(x=prices * scale, y=values, fill="tozeroy", mode="none", fillcolor=f"rgba({int(color[1:3], 16)},{int(color[3:5], 16)},{int(color[5:7], 16)},.18)", hoverinfo="skip", showlegend=False)
    figure.add_scatter(x=prices * scale, y=gains, mode="lines", line={"color": c["ink"], "width": 2.5}, showlegend=False,
                       hovertemplate="%{y:+,.0f}<extra></extra>")
    figure.add_hline(y=0, line={"color": c["faded"], "width": 1})
    figure.add_vline(x=options.PRICE * scale, line={"color": c["faded"], "width": 1, "dash": "dot"}, annotation_text="Price today", annotation_position="top", annotation_font_color=c["muted"])
    for even in result.even:
        if SPAN[0] < even < SPAN[1]:
            figure.add_scatter(x=[even * scale], y=[0], mode="markers", marker={"size": 10, "color": c["surface"], "line": {"color": c["ink"], "width": 2}}, hoverinfo="skip", showlegend=False)
    data.plain_layout(figure, c, 330, top=30)
    figure.update_xaxes(title="Share price when the option ends", tickprefix=sign, hoverformat=",.0f")
    figure.update_yaxes(title="Gain or loss", tickformat=",.0f")
    blocks.draw_figure(figure, key="op_chart", config={"displayModeBar": False})


def draw_strategy(key, c):
    item = options.STRATEGIES[key]
    result, premium = options.outcome(item), options.premium(item)
    own = any(leg.kind == options.SHARE for leg in item.legs)
    dates = len({leg.days for leg in item.legs if leg.kind != options.SHARE}) > 1
    with blocks.block("option_story"):
        st.button("All option strategies", icon=":material/arrow_back:", type="tertiary", on_click=open_strategy, key="op_back")
        data.page_title(item.name, item.what)
        st.html(f'<dl class="op-say"><dt>Use it when</dt><dd>{html.escape(item.when)}</dd><dt>Watch out</dt><dd>{html.escape(item.watch)}</dd>'
                f'<dt>How hard</dt><dd>{item.level}</dd></dl>')
    with blocks.block("option_example", "An example", f"A made-up share that costs {_price(options.PRICE)} today, and options that end in {options.DAYS} days."):
        steps = []
        for leg in item.legs:
            if leg.kind == options.SHARE:
                steps.append(f"Own {options.SHARES} shares, worth {_money(options.PRICE)}")
                continue
            later = f", ending in {leg.days} days" if dates else ""
            steps.append(f"{options.describe(leg)} with a strike of {_price(leg.strike)}{later}, for {_money(options.cost(leg) * leg.count)}")
        paid = f"You pay {_money(-premium)} for the options." if premium < 0 else f"You receive {_money(premium)} for the options."
        st.html('<ol class="op-steps">' + "".join(f"<li>{html.escape(step)}</li>" for step in steps) + "</ol>")
        st.markdown(f"**{paid.replace('$', chr(92) + '$')}**")
        even = " and ".join(_price(value) for value in result.even)
        st.html('<div class="op-facts">' + "".join(f"<div><b>{value}</b><span>{name}</span></div>" for name, value in (
            ("Most you can gain" + (" (about)" if dates else ""), _limit(result.gain)), ("Most you can lose", _limit(result.loss)),
            ("Break-even share price" + ("s" if len(result.even) > 1 else ""), even))) + "</div>")
        _chart(item, result, c)
        note = "The option prices are worked out with a standard formula, not real quotes. Fees, taxes and dividends are left out."
        if own:
            note += " Gains and losses include those on the shares."
        if dates:
            note += " The result is on the day the first option ends, with the later one still worth something."
        st.caption(note)
        blocks.words(options.TERMS)
    others = [other for other in options.by_view(item.view) if other != key][:4]
    with blocks.block("option_others", "More like this", "Other strategies for shares you own." if item.view == options.OWN else f"Other strategies for when you think: {item.view[0].lower()}{item.view[1:]}."):
        with st.container(key="sc-grid-op-others"):
            for other in others:
                _draw_card(other, c)
