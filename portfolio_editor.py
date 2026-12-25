"""The part of the Portfolio page where visitors enter what they own, one by one or from a file.

Changes are made to a draft, which becomes the portfolio when the visitor saves it. The rules for what is allowed
are in portfolio_book.py.
"""

import datetime
import html

import pandas as pd
import streamlit as st

import blocks
import countries
import country_choice
import portfolio_book as book
import picture_reader
import portfolio_engine as xray
import portfolio_picture
import portfolio_store as store
import tables
import ticker_picker

DRAFT, EDITING = "portfolio_draft", "portfolio_editing"
PICKER = "portfolio_picker"
PER_PAGE = 15
IMPORT_HELP = "Add many holdings at once from a screenshot, a CSV file or a pasted list."
SHOWN_PROBLEMS = 8
COLUMNS = [2.6, 1.6, 1.6, 1.6, 1.3]
OLDEST = datetime.date(1950, 1, 1)
TEMPLATES = {
    "us": b"Ticker,Quantity,Cost per share,Purchase date\nAAPL,10,150.25,2024-03-15\nVOO,12.5,410,\nMSFT,5,,\n",
    "in": b"Ticker,Quantity,Cost per share,Purchase date\nTCS,10,3550.25,2024-03-15\nNIFTYBEES,120,245,\nRELIANCE,5,,\n",
}
PASTED = {"us": "AAPL 10 @ 150\nMSFT 5\nVOO $2,000", "in": "TCS 10 @ 3550\nRELIANCE 5\nNIFTYBEES ₹20,000"}
MONEY_ICONS = {"us": ":material/attach_money:", "in": ":material/currency_rupee:"}


# ---------------------------------------------------------------- the draft

def is_open():
    return st.session_state.get(EDITING, False)


def start(lots=None):
    """Open the editor with these lots, or with the saved ones."""
    st.session_state[DRAFT] = []
    _add(store.lots() if lots is None else lots)
    st.session_state[EDITING] = True


def stop():
    for name in (DRAFT, EDITING, "portfolio_error"):
        st.session_state.pop(name, None)


def _draft():
    return st.session_state.setdefault(DRAFT, [])


def _add(lots):
    """Every line gets a number of its own, so that its boxes keep their values when other lines go."""
    for lot in lots:
        number = st.session_state["portfolio_number"] = st.session_state.get("portfolio_number", 0) + 1
        _draft().append({**lot, "id": number})


def _error(text=None):
    st.session_state["portfolio_error"] = text


def _reset(prefix):
    """Empty the boxes of a form by giving them new keys."""
    st.session_state[f"{prefix}_form"] = st.session_state.get(f"{prefix}_form", 0) + 1


def _key(prefix, name):
    return f"{prefix}_{name}_{st.session_state.get(f'{prefix}_form', 0)}"


def _entered(prefix):
    """The amounts and the date in a form, as a lot holds them."""
    values = {name: st.session_state.get(_key(prefix, name)) for name in ("shares", "cost", "date")}
    return {**values, "date": values["date"].isoformat() if values["date"] else None, "cost": values["cost"] or None}


def _add_listed():
    ticker, lot = st.session_state.get("portfolio_pick"), _entered("listed")
    if not ticker:
        return _error("Pick a ticker first.")
    if not lot["shares"]:
        return _error(f"Enter how many shares of {countries.short(ticker)} you own.")
    if len(_draft()) >= book.MOST_LOTS:
        return _error(f"A portfolio can hold {book.MOST_LOTS} lines.")
    _add([{"ticker": ticker, **lot}])
    _error()
    _reset("listed")
    st.session_state["portfolio_pick"] = None


def _add_custom(known):
    entered = {name: st.session_state.get(_key("custom", name)) for name in ("name", "ticker", "price", "kind")}
    ticker, name, lot = book.clean_ticker(entered["ticker"] or ""), book.clean_name(entered["name"] or ""), _entered("custom")
    if not name:
        return _error("Give the holding a name.")
    if not ticker:
        return _error("Give it a short ticker of up to 12 letters and numbers, such as CASH.")
    if ticker in known:
        return _error(f"We have prices for {ticker}, so add it under Stocks and funds.")
    if any(other["ticker"] == ticker for other in _draft()):
        return _error(f"{ticker} is already in your list. Change it there, or use another ticker.")
    if not lot["shares"] or not entered["price"]:
        return _error("Enter a quantity and what one is worth now.")
    if len(_draft()) >= book.MOST_LOTS:
        return _error(f"A portfolio can hold {book.MOST_LOTS} lines.")
    _add([{"ticker": ticker, **lot, "price": entered["price"], "name": name, "kind": entered["kind"]}])
    _error()
    _reset("custom")


def _change(number, name):
    value = st.session_state[f"portfolio_{name}_{number}"]
    if isinstance(value, datetime.date):
        value = value.isoformat()
    for lot in _draft():
        if lot["id"] == number:
            lot[name] = value or None
            if name == "price":  # every purchase of one custom holding has the same price today
                for other in _draft():
                    if other["ticker"] == lot["ticker"]:
                        other["price"] = value or None
    _error()


def _remove(number):
    st.session_state[DRAFT] = [lot for lot in _draft() if lot["id"] != number]


def _another(number):
    """A second purchase of the same thing, right below the first."""
    draft = _draft()
    if len(draft) >= book.MOST_LOTS:
        return _error(f"A portfolio can hold {book.MOST_LOTS} lines.")
    at = next(at for at, lot in enumerate(draft) if lot["id"] == number)
    _add([{**draft[at], "shares": None, "cost": None, "date": None}])
    draft.insert(at + 1, draft.pop())


def _save(on_save):
    empty = [lot["ticker"] for lot in _draft() if not lot["shares"] or not lot.get("price", 1)]
    if empty:
        return _error(f"Enter a quantity for {', '.join(dict.fromkeys(map(countries.short, empty)))}, or remove the line.")
    try:
        store.save([{name: value for name, value in lot.items() if name != "id"} for lot in _draft()])
    except ValueError:
        return _error("This portfolio is too large to keep in your browser. Combine some purchases of the same stock.")
    st.session_state.pop("portfolio_example", None)
    stop()
    on_save()


# ---------------------------------------------------------------- drawing

def draw_styles(colors):
    st.html(f"""<style>
.st-key-portfolio_rows {{gap: 0;}}
[class*="st-key-portfolio_row_"], .st-key-portfolio_labels {{border-bottom: 1px solid {colors['line']}; padding: .7rem 0;}}
.st-key-portfolio_labels p {{font-weight: 500; font-size: var(--text);}}
.pe-name b {{display: block; font-weight: 500; font-size: var(--text); line-height: 1.35;}}
.pe-name span {{display: block; color: {colors['muted']}; font-size: var(--table); line-height: 1.35; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
/* Nobody steps a share count up by one, so the boxes are only for typing */
.st-key-block_editor [data-testid^="stNumberInputStep"] {{display: none;}}
.pk-space {{height: .78rem;}}
.pk-label {{font-size: var(--table); line-height: 1.6; margin-bottom: -.62rem;}}
/* The open list has to lie over the lines and blocks below it */
.st-key-portfolio_new:focus-within {{position: relative; z-index: 50;}}
.st-key-portfolio_new > [data-testid="stHorizontalBlock"], .st-key-portfolio_new [data-testid="stColumn"] {{overflow: visible;}}
@media (max-width: 640px) {{
  .st-key-portfolio_labels {{display: none;}}
  [class*="st-key-portfolio_row_"] [data-testid="stHorizontalBlock"] {{flex-direction: row; flex-wrap: wrap; gap: .6rem;}}
  [class*="st-key-portfolio_row_"] [data-testid="stColumn"] {{flex: 1 1 40%; min-width: 40%;}}
  .pk-space {{display: none;}}
  [class*="st-key-portfolio_row_"] [data-testid="stColumn"]:first-child {{flex: 1 1 60%; order: -2;}}
  [class*="st-key-portfolio_row_"] [data-testid="stColumn"]:last-child {{flex: 0 0 auto; min-width: 0; order: -1;}}
  [class*="st-key-portfolio_row_"] [data-testid="stColumn"]:last-child * {{flex-wrap: nowrap;}}
}}
</style>""")


def _boxes(shares_key, cost_key, date_key, columns, label="collapsed", lot=None, change=None):
    """The three boxes of a purchase. change(name) is called for a line that is already in the list."""
    lot, today = lot or {}, datetime.date.today()
    options = lambda name: {"label_visibility": label, **({"on_change": change, "args": (lot["id"], name)} if change else {})}
    columns[0].number_input(
        "Quantity (required)", min_value=0.0, max_value=book.LARGEST, value=lot.get("shares"), step=None, format="%.10g",
        placeholder="0.00", key=shares_key, **options("shares"),
    )
    columns[1].number_input(
        "Cost per share", min_value=0.0, max_value=book.LARGEST, value=lot.get("cost"), step=None, format="%.10g", icon=MONEY_ICONS[country_choice.current().code],
        placeholder="0.00", key=cost_key, **options("cost"),
    )
    columns[2].date_input(
        "Purchase date", value=datetime.date.fromisoformat(lot["date"]) if lot.get("date") else None, min_value=OLDEST, max_value=today,
        format="MM/DD/YYYY" if country_choice.current() is countries.US else "DD/MM/YYYY", key=date_key, **options("date"),
    )


def _draw_new_listed(options, names):
    def pick():
        st.session_state["portfolio_pick"] = ticker_picker.picked(PICKER, options) or st.session_state.get("portfolio_pick")
        _error()

    chosen = st.session_state.get("portfolio_pick")
    with st.container(key="portfolio_new"):
        columns = st.columns(COLUMNS, vertical_alignment="top")
        with columns[0]:
            st.html('<div class="pk-label">Ticker (required)</div>')
            ticker_picker.draw(options, chosen, PICKER, pick)
            if chosen:
                st.caption(html.escape(names[chosen]))
        _boxes(_key("listed", "shares"), _key("listed", "cost"), _key("listed", "date"), columns[1:4], "visible")
        with columns[4]:
            st.html('<div class="pk-space"></div>')
            st.button("Add", icon=":material/add:", key="portfolio_add", on_click=_add_listed, width="stretch")


def _draw_new_custom(known):
    st.caption("For cash, a house, coins or anything else we have no prices for. It counts in your total at the price you type, and isn't part of the risk check.")
    first = st.columns([2.2, 1.4, 1.4, 1.6])
    first[0].text_input("Name (required)", key=_key("custom", "name"), max_chars=book.MOST_NAME, placeholder="Savings account")
    first[1].text_input("Ticker (required)", key=_key("custom", "ticker"), max_chars=12, placeholder="CASH")
    first[2].selectbox("Type", book.KINDS, index=len(book.KINDS) - 1, key=_key("custom", "kind"))
    first[3].number_input(
        "Price of one now (required)", min_value=0.0, max_value=book.LARGEST, value=None, step=None, format="%.10g", icon=MONEY_ICONS[country_choice.current().code],
        placeholder="1.00", key=_key("custom", "price"), help="For cash, enter 1 here and the amount as the quantity.",
    )
    second = st.columns([1.6, 1.6, 1.6, 1.8], vertical_alignment="bottom")
    _boxes(_key("custom", "shares"), _key("custom", "cost"), _key("custom", "date"), second[:3], "visible")
    second[3].button("Add custom holding", icon=":material/add:", key="portfolio_add_custom", on_click=_add_custom, args=(known,), width="stretch")


def _draw_lines(names):
    draft = _draft()
    pages = -(-len(draft) // PER_PAGE)
    page = 1
    with st.container(key="portfolio_rows"):
        with st.container(key="portfolio_labels"):
            for column, label in zip(st.columns(COLUMNS), ("Your list", "Quantity", "Cost per share", "Purchase date", "")):
                column.markdown(label)
        if pages > 1:
            page = min(st.session_state.get("portfolio_page", 1), pages)
        for lot in draft[(page - 1) * PER_PAGE:page * PER_PAGE]:
            number, custom = lot["id"], book.is_custom(lot)
            with st.container(key=f"portfolio_row_{number}"):
                columns = st.columns(COLUMNS, vertical_alignment="center")
                name = f"{lot['name']} ({lot['kind'].lower()})" if custom else names.get(lot["ticker"], "No longer in our data")
                columns[0].html(f'<div class="pe-name"><b>{html.escape(countries.short(lot["ticker"]))}</b><span>{html.escape(str(name))}</span></div>')
                _boxes(f"portfolio_shares_{number}", f"portfolio_cost_{number}", f"portfolio_date_{number}", columns[1:4], lot=lot, change=_change)
                with columns[4].container(horizontal=True, gap="small", horizontal_alignment="right"):
                    if custom:
                        with st.popover("", icon=":material/edit:", help="Change its price"):
                            st.number_input(
                                f"Price of one {lot['ticker']} now", min_value=0.0, max_value=book.LARGEST, value=lot["price"], step=None, format="%.10g",
                                key=f"portfolio_price_{number}", on_change=_change, args=(number, "price"),
                            )
                    st.button("", icon=":material/add:", key=f"portfolio_more_{number}", on_click=_another, args=(number,), help=f"Add another purchase of {countries.short(lot['ticker'])}", type="tertiary")
                    st.button("", icon=":material/delete:", key=f"portfolio_remove_{number}", on_click=_remove, args=(number,), help=f"Remove {countries.short(lot['ticker'])}", type="tertiary")
    if pages > 1:
        st.segmented_control("Page", range(1, pages + 1), default=1, required=True, key="portfolio_page")


def _exact(amount):
    return countries.exact(amount, country_choice.current(), 0).replace("$", "\\$")


def total_of(lots, quotes):
    """What the filled lines are worth together."""
    return sum(
        lot["shares"] * (lot["price"] if book.is_custom(lot) else quotes["price"].get(lot["ticker"], 0)) for lot in lots if lot["shares"] and lot.get("price", 1)
    )


def draw_editor(options, names, quotes, on_save):
    """The whole editor. on_save is called once the portfolio has been kept."""
    draft, first_time = _draft(), not store.lots()
    with blocks.block("editor"):
        title, upload = st.columns([3, 1], vertical_alignment="center")
        title.html(f'<h1 class="page-title">{"Create your portfolio" if first_time else "Edit your holdings"}</h1>')
        with upload:
            upload_button(names, quotes, "editor")
        listed, custom = st.tabs(["Stocks and funds", "Custom holdings"])
        with listed:
            _draw_new_listed(options, names)
        with custom:
            _draw_new_custom(set(quotes.index))
        if error := st.session_state.get("portfolio_error"):
            st.warning(error, icon=":material/info:")
        if draft:
            _draw_lines(names)
        else:
            st.caption("Nothing added yet. Cost and date are optional, and they let us show your total gain and compare it with the market.")
        words, cancel, save = st.columns([3, 1, 1.5], vertical_alignment="center")
        if draft:
            words.markdown(f"**{len({lot['ticker'] for lot in draft})} holdings, about {_exact(total_of(draft, quotes))}** at the latest prices".replace("**1 holdings", "**1 holding"))
        cancel.button("Cancel", key="portfolio_cancel", on_click=stop, width="stretch")
        save.button(
            "Create portfolio" if first_time else "Save changes", type="primary", key="portfolio_save", on_click=_save, args=(on_save,),
            disabled=first_time and not draft, width="stretch",
        )
        st.caption("Your holdings stay in this browser. We don't keep a copy.")


# ---------------------------------------------------------------- files

def upload_button(names, quotes, place, **options):
    options = {"help": IMPORT_HELP, **options}
    if st.button("Import", icon=":material/upload:", key=f"portfolio_upload_{place}", width="stretch", **options):
        open_upload(names, quotes)


def _use(lots, replace):
    if not is_open():
        start()
    if replace:
        st.session_state[DRAFT] = []
    _add(lots[:book.MOST_LOTS - len(_draft())])
    _error()


def _plain(text):
    """Keep what came from a file from being read as Markdown."""
    return "".join(f"\\{c}" if c in r"\`*_{}[]()#+-.!|~$:<>&" else c for c in str(text)[:60])


def _preview(lots, problems, notes, names, place):
    if problems:
        listed = "; ".join(f"**{_plain(what)}** ({reason})" for what, reason in problems[:SHOWN_PROBLEMS])
        more = f"; and {len(problems) - SHOWN_PROBLEMS} more" if len(problems) > SHOWN_PROBLEMS else ""
        st.warning(f"Left out: {listed}{more}.", icon=":material/info:")
    for note in notes:
        st.caption(note)
    if not lots:
        st.markdown("None of these lines could be used.")
        return
    dated = any(lot["date"] for lot in lots)
    tables.draw(
        pd.DataFrame({
            "Ticker": [countries.short(lot["ticker"]) for lot in lots], "Name": [lot.get("name") or names.get(lot["ticker"], "") for lot in lots],
            "Quantity": pd.Series([lot["shares"] for lot in lots], dtype=float), "Cost per share": pd.Series([lot["cost"] for lot in lots], dtype=float),
            **({"Purchase date": [lot["date"] for lot in lots]} if dated else {}),
        }),
        hide_index=True, height=36 * min(len(lots) + 1, 8) + 3, row_height=36, placeholder="",
        column_config={"Quantity": st.column_config.NumberColumn(format="%,.10g"), "Cost per share": st.column_config.NumberColumn(format=f"{country_choice.current().sign}%,.2f")},
    )
    replace = True
    if _draft() if is_open() else store.lots():
        choice = st.segmented_control(
            "You already have holdings", ["Replace them", "Add to them"], default="Replace them", required=True, key=f"portfolio_mode_{place}",
        )
        replace = choice == "Replace them"
    if st.button(f"Use {'this line' if len(lots) == 1 else f'these {len(lots)} lines'}", type="primary", key=f"portfolio_use_{place}", width="stretch"):
        _use(lots, replace)
        st.rerun()


@st.dialog("Add your holdings", width="medium")
def open_upload(names, quotes):
    """The window for a screenshot, a file or a pasted list. What it finds goes to the editor, to be checked and saved."""
    picture_tab, file_tab, list_tab = st.tabs(["Screenshot", "CSV file", "Paste a list"])
    with picture_tab:
        st.markdown("Take a screenshot of the list of holdings in your broker's app or website. We read the stocks, quantities and costs from it.")
        if pictures := picture_reader.draw("portfolio_picture"):
            try:
                lots, problems, notes = portfolio_picture.read_pictures(pictures, names, quotes["price"].to_dict(), country_choice.current().suffix)
            except portfolio_picture.NothingFound as error:
                st.warning(str(error), icon=":material/info:")
            else:
                if lots:
                    st.markdown("**Compare this with your picture.** Reading isn't perfect. You can correct every number in the next step, before anything is saved.")
                _preview(lots, problems, notes, names, "picture")
    with file_tab:
        st.markdown("Download your positions as a CSV from your broker, then choose that file here. You can check everything before it's saved.")
        file = st.file_uploader("CSV file", type=["csv", "txt"], max_upload_size=1, key="portfolio_file", label_visibility="collapsed")
        if file is None:
            st.markdown("It needs a **ticker** or **symbol** column and a **quantity** or **shares** column. Cost and purchase date are used if they're there.")
            st.download_button("Download a template", TEMPLATES[country_choice.current().code], "portfolio-template.csv", "text/csv", icon=":material/download:", type="tertiary", on_click="ignore")
        else:
            try:
                lots, problems, notes = book.read_csv(file.getvalue(), set(quotes.index), country_choice.current() is countries.INDIA)
            except book.UnreadableFile as error:
                st.warning(str(error), icon=":material/info:")
            else:
                _preview(lots, problems, notes, names, "file")
    with list_tab:
        text = st.text_area(
            "One holding per line", key="portfolio_paste", height=150, max_chars=20_000, placeholder=PASTED[country_choice.current().code],
            help="Add @ and the price you paid for one share to see your total gain or loss.",
        )
        unit, total = st.columns(2)
        meaning = unit.segmented_control("The numbers are", list(store.UNITS), default="Shares", format_func=lambda unit: "Rupees" if unit == "Dollars" and country_choice.current().sign == "₹" else unit, required=True, key="portfolio_paste_unit")
        worth = store.NOTIONAL
        if meaning == "Percent" or "%" in text:
            worth = total.number_input("Portfolio's total value", min_value=1.0, max_value=book.LARGEST, value=float(store.NOTIONAL), step=None, format="%.10g", icon=MONEY_ICONS[country_choice.current().code], key="portfolio_paste_total")
        st.button("Check my list", key="portfolio_check")  # leaving the box is enough, but not everyone knows that
        if text.strip():
            rows, problems = xray.parse_holdings(text, names, store.UNITS[meaning])
            lots, more = book.lots_from_rows(rows, quotes["price"].to_dict(), worth)
            _preview(lots, problems + more, [], names, "list")
