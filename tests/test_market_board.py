import re

import pandas as pd

import fetch_market
import market_board as board
import market_explorer as explorer
import market_groups as groups
import market_today as market
from look import LIGHT, colors

ROW = {"price": 100.0, "change": 0.0123, "points": 1.22, "time": 1}


def test_every_market_is_complete():
    symbols = [market.symbol for group in groups.GROUPS.values() for market in group.markets]
    assert len(symbols) == len(set(symbols))
    for market in groups.MARKETS.values():
        assert market.name and market.kind in ("dollars", "number", "rate", "yield")
        if market.icon.startswith("flag:"):
            assert (board.FLAGS / f"{market.icon[5:]}.svg").exists()
    assert len(groups.GROUPS["styles"].markets) == len(board.SIZES) * len(board.STYLES)


def test_direction_matches_what_is_shown():
    assert board.direction(0.00004) == "flat" and board.change_text("dollars", ROW | {"change": -0.00004}) == "0.00%"
    assert board.direction(0.0001) == "up" and board.direction(-0.0001) == "down"


def test_prices_are_written_by_kind():
    assert board.price_text("yield", 5.028) == "5.03%"
    assert board.price_text("rate", 1.07021) == "1.0702" and board.price_text("rate", 161.856) == "161.86"
    assert board.price_text("dollars", 49400.45) == "$49,400" and board.price_text("number", 7430.93) == "7,430.93"
    assert board.points_text("rate", 1.07, 0.000229) == "+0.0002" and board.points_text("dollars", 9, -0.001) == "0.00"


def test_a_yield_moves_in_points():
    row = {"price": 5.03, "change": 0.05, "points": -0.02, "time": 1}
    assert board.change_text("yield", row) == "-0.02" and "mb-down" in board.move_html("yield", row)


def test_table_leaves_out_missing_markets_and_marks_picked_ones():
    html = board.table_html(groups.GROUPS["us"], {"^GSPC": ROW, "^DJI": ROW}, True, {"^DJI": "#123456"})
    assert html.count("<tr") == 2 and html.count('aria-pressed="true"') == 1 and "#123456" in html
    assert board.table_html(groups.GROUPS["us"], {}) == ""
    assert "mb-pick" not in board.table_html(groups.GROUPS["us"], {"^GSPC": ROW})


def test_grid_shows_a_gap_for_a_missing_fund():
    html = board.grid_html(groups.GROUPS["styles"], {"IVV": ROW}, colors(False))
    assert html.count("n/a") == 8 and "+1.23%" in html and LIGHT["accent"] in html
    assert len(re.findall("<tr>", html)) == 4


def test_a_quote_becomes_a_row():
    quote = {"regularMarketPrice": 10, "regularMarketChange": 0.5, "regularMarketChangePercent": 5.0, "regularMarketTime": 7, "regularMarketOpen": 9}
    row = fetch_market.board_row(quote)
    assert (row["price"], row["change"], row["points"], row["time"], row["open"], row["volume"]) == (10, 0.05, 0.5, 7, 9, 0)
    assert fetch_market.usable(quote) and not fetch_market.usable(None) and not fetch_market.usable({"regularMarketPrice": 1})


def test_hero_counts_ten_stocks():
    table = pd.DataFrame({"change": [0.01] * 55 + [-0.01] * 45})
    assert market.out_of_ten(table) in ((6, 0, 4), (5, 0, 5))
    assert market.out_of_ten(pd.DataFrame({"change": [0.0] * 4 + [0.01]})) == (2, 8, 0)
    for up in range(0, 101):
        parts = market.out_of_ten(pd.DataFrame({"change": [0.01] * up + [-0.01] * (100 - up)}))
        assert sum(parts) == 10 and min(parts) >= 0


def test_plain_title_names_the_day():
    snapshot = {"indexes": [{"symbol": "^GSPC", "change": 0.01}], "state": "POST", "marketTime": "2026-12-24T18:00:00+00:00"}
    table = pd.DataFrame({"change": [0.01]})
    assert market.plain_title(snapshot, table, "2026-12-25T01:00:00+00:00") == "The market went up today"
    assert market.plain_title(snapshot, table, "2026-12-27T15:00:00+00:00") == "The market went up on Thursday"
    snapshot |= {"state": "REGULAR", "indexes": [{"symbol": "^GSPC", "change": -0.01}]}
    assert market.plain_title(snapshot, table, "2026-12-24T18:01:00+00:00") == "The market is down today"


def test_every_market_has_one_tab():
    shown = [group for tab in explorer.TABS.values() for group in tab.groups]
    assert sorted(shown) == sorted(groups.GROUPS)
    for key, tab in explorer.TABS.items():
        assert 1 < len(tab.compared) <= 4 and all(explorer.tab_of(symbol) == key for symbol in tab.compared)
        assert not any(groups.MARKETS[symbol].kind == "yield" for symbol in tab.compared)
    assert explorer.tab_of("AAPL") is None


def test_the_chart_offers_every_market_and_comparison():
    offered = [choice for choices in explorer._choices().values() for choice in choices]
    assert sorted(offered) == sorted([*groups.MARKETS, *explorer.TABS])


def test_long_lists_have_a_button_for_phones():
    world = groups.GROUPS["world"]
    everything = {market.symbol: ROW for market in world.markets}
    assert f"Show all {len(world.markets)}" in board.table_html(world, everything, lines={})
    assert "mb-more" not in board.table_html(world, everything)
