"""Checks for the finished pages in fast_site/: they get built, lead somewhere and have what the browser needs."""

import gzip
import json
import re
import shutil
import subprocess
import sys
from itertools import accumulate
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "/a-folder"
LEFT_OUT = {"screener", "watchlist", "charts", "compare", "returns", "backtest", "owners", "filings", "listings", "methodology", "privacy"}  # not built here, to save time


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """In a process of its own, as the builder puts a stand-in in place of Streamlit."""
    out = tmp_path_factory.mktemp("site")
    done = subprocess.run([sys.executable, ROOT / "fast_site/build.py", "--out", out, "--base", BASE, "--stocks", "NKE,KO", "--pages", "funds,calculators,strategies,portfolio,markets", "--workers", "2", "--host", "cloudflare", "--accounts"], capture_output=True, text=True)
    assert done.returncode == 0 and "Not built" not in done.stdout, done.stdout + done.stderr[-3000:]
    return out


@pytest.fixture(scope="module", params=["index.html", "stock/NKE.html", "funds.html", "calculators.html", "strategies.html"])
def page(request, site):
    return (site / request.param).read_text(encoding="utf-8")


def test_pages_show_the_companys_own_figures(site):
    nike, coke = ((site / f"stock/{ticker}.html").read_text(encoding="utf-8") for ticker in ("NKE", "KO"))
    assert "<h1>Nike" in nike and "<h1>Coca-Cola" in coke
    assert "Nike, Inc. is an" in nike and "Nike, Inc. is an" not in coke  # nothing is left over from the page before


def test_a_stock_page_can_take_more_numbers(site):
    """site.js needs a box for every number. Past 60 of them the page once got a list to search in, and lost its other buttons too."""
    page = (site / "stock/NKE.html").read_text(encoding="utf-8")
    assert len(re.findall(r'<input type="checkbox" value=', page[page.index('class="choices"'):page.index('id="more-numbers"')])) == page[page.index('id="more-numbers"'):].split("</template>")[0].count("<li>") > 60


def test_every_link_leads_somewhere(page, site):
    links = re.findall(r'<a [^>]*?href="([^"]*)"', page)
    assert len(links) > 12
    for link in links:
        assert link.startswith(("#", "https://", f"{BASE}/")), link
        if link.startswith(f"{BASE}/"):
            name = re.split(r"[#?]", link.removeprefix(f"{BASE}/"))[0] or "index"
            if name in LEFT_OUT:
                continue
            assert (site / name).is_file() or (site / f"{name}.html").is_file(), link


def test_files_that_a_page_asks_for_exist(page, site):
    files = set(re.findall(rf"{BASE}/(assets/[\w.-]+)", page))
    assert len(files) >= 8
    assert not [name for name in files if not (site / name).is_file()]


def test_no_leftovers_of_python_or_of_icon_names(page):
    assert not re.search(r">(nan|None|NaN)<|:material/|object at 0x", page)


def test_colors_follow_the_visitors_screen(page):
    assert "prefers-color-scheme: dark" in page and "var(--c-page)" in page


def test_older_prices_join_the_newer_ones(site):
    recent, older = (json.loads((site / f"prices/NKE{end}.json").read_text()) for end in ("", ".older"))
    if not recent["older"]:
        pytest.skip("only the short starter file is here")
    before, after = (list(accumulate(part["t"])) for part in (older, recent["daily"]))
    assert before == sorted(before) and after == sorted(after) and before[-1] < after[0]
    assert min(accumulate(recent["daily"]["c"])) > 0


def _start(site, name):
    return json.loads(re.search(r"<script>window\.offherdPage = (.*?)</script>", (site / f"{name}.html").read_text(encoding="utf-8"))[1])


@pytest.mark.parametrize("name", ["funds", "calculators", "strategies"])
def test_every_ready_press_has_its_file(site, name):
    ways = _start(site, name)["ways"]
    assert len(ways) > 3
    for way in ways.values():
        if way.startswith("/"):
            continue
        piece = json.loads(gzip.decompress((site / f"pieces/{way}.gz").read_bytes()))
        assert piece["html"] and piece["link"]
        assert not re.search(r">(nan|None|NaN)<|:material/|object at 0x", piece["html"])


def test_the_browser_gets_all_that_python_needs(site):
    settings = json.loads(next((site / "assets").glob("runner*.json")).read_text())
    folder = site / settings["python"]["folder"].removeprefix(f"{BASE}/")
    for name in ("pyodide.mjs", "packages.zip", "plotly.zip"):
        assert (folder / name).is_file()
    for address in (settings["code"], *settings["tables"].values(), *settings["extra"].values()):
        assert (site / address.removeprefix(f"{BASE}/")).is_file()


VISIT = """
import sys
sys.path[:0] = ["fast_site", "."]
import page_writer, visits, writing
writing.Site.stocks = writing.Site.symbols = frozenset({"NKE", "KO"})
writing.save = lambda name, data, shared=False: None
"""


def _visit(code):
    done = subprocess.run([sys.executable, "-c", VISIT + code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-3000:]


def test_a_press_changes_the_page():
    _visit("""
visit = visits.open("strategies", {}, {})
name = next(name for name, control in visit.page.controls.items() if "strategy_kind" in name)
after = visits.press(visit, name, 1)
assert after.page.html() != visit.page.html() and "Technical" in after.page.html()
""")


def test_strategies_open_at_options_and_then_change():
    """Pressing another kind after an address with options once failed, as the choices of the other kinds weren't there."""
    _visit("""
visit = visits.open("strategies", {"kind": "options"}, {})
name = next(name for name, control in visit.page.controls.items() if "strategy_kind" in name)
assert "How it would have done" in visits.press(visit, name, 0).page.html()
""")


def test_tables_come_as_streamlit_writes_them():
    _visit("""
import pandas as pd
page = page_writer.new_page()
page_writer.dataframe_call(pd.DataFrame({"Ticker": ["NKE"], "Company": ["<Nike>"], "Sector": ["Clothes"], "Gain": [0.1234], "Empty": [None]}), hide_index=True,
    column_config={"Gain": {"kind": "NumberColumn", "format": "percent"}})
text = page.html()
assert "&lt;Nike&gt;" in text and "12.34%" in text and ">nan<" not in text and ">None<" not in text, text
assert "named-2" in text and "last-3" in text, text
""")


def test_only_tickers_and_names_in_a_table_lead_to_a_stock():
    _visit("""
import re
import pandas as pd, stock_view
page = page_writer.new_page()
stock_view.draw_clickable(pd.DataFrame({"Ticker": ["NKE"], "Price": [70.5], "Company": ["Nike"], "Sector": ["Clothes"]}), "some_stocks")
links = re.findall(r'<a class="row" href="([^"]*)">([^<]*)</a>', page.html())
assert links == [("/stock?stock=NKE", "NKE"), ("/stock?stock=NKE", "Nike")], page.html()
""")


def test_a_table_that_opens_a_part_of_its_own_page_has_buttons_on_the_names_only():
    _visit("""
import re
visit = visits.open("funds", {}, {})
name = next(name for name in visit.page.controls if "fund_rows" in name)
row = visit.page.html().split("<tbody>")[1].split("</tr>")[0]
assert row.count('class="row"') == 2 and re.search(r'<td[^>]*><button[^>]*class="row"', row), row
after = visits.press(visit, name, 0).page.html()
assert "Largest holdings" in after and "Largest holdings" not in visit.page.html()
""")


def test_a_window_stays_open_while_its_own_controls_are_used():
    _visit("""
visit = visits.open("portfolio", {}, {})
opened = next(after for name, control in visit.page.controls.items() if control.kind == "button" for after in [visits.press(visit, name)] if after.page and after.page.windows)
file = {"name": "mine.csv", "bytes": list(b"Symbol,Quantity,Average cost\\nNKE,10,70\\nKO,5,60\\n")}
read = visits.press(opened, "portfolio_file", file)
assert "Use these 2 lines" in read.page.html()
used = visits.press(read, "portfolio_use_file")
assert not used.page.windows and "2 holdings" in used.page.html()
""")


def test_a_color_picked_for_light_screens_is_known_as_one():
    _visit("""
colors = page_writer.shades({"surface": "#ffffff"})
assert colors["surface"] == "#ffffff" and not colors["surface"] != "#ffffff"
""")


# ---------------------------------------------------------------- what changes during the day, and accounts

@pytest.fixture(scope="module")
def live(site, tmp_path_factory):
    """(about, files) of what live.py draws for the site."""
    out = tmp_path_factory.mktemp("live")
    done = subprocess.run([sys.executable, ROOT / "fast_site/live.py", "--site", site, "--out", out, "--once", "--workers", "2"], capture_output=True, text=True)
    assert done.returncode == 0 and "failed" not in done.stdout, done.stdout + done.stderr[-3000:]
    data = (out / "live_us.bin").read_bytes()
    size = int.from_bytes(data[:4], "little")
    about = json.loads(data[4:4 + size])
    return about, {name: gzip.decompress(data[4 + size + at:4 + size + at + length]) for name, (at, length, _) in about["files"].items()}


def test_live_pages_fit_the_site_that_they_are_for(site, live):
    about, files = live
    assert about["built"] == json.loads((site / "live.json").read_text())["built"]
    page = files["index.html"].decode()
    assert "<h1" in page or "page-title" in page
    for name in set(re.findall(rf"{BASE}/((?:live/)?assets/[\w.-]+)", page)):
        assert (site / name).is_file() or name in files, name


def test_the_newest_price_of_a_company(live):
    shard = next(json.loads(data) for name, data in live[1].items() if re.fullmatch(r"live/\d+\.json", name) and b'"NKE"' in data)
    nike = shard["NKE"]
    assert 'class="co-price"' in nike["price"] and len(nike["numbers"]) == 16 and nike["bar"]["low"] <= nike["bar"]["close"] <= nike["bar"]["high"]


def test_an_open_page_can_ask_for_itself_again(live):
    pieces = {name: json.loads(data) for name, data in live[1].items() if name.startswith("pieces/")}
    starts = [piece["start"] for piece in pieces.values() if piece["start"]]
    assert starts and all(f"pieces/{start['own']}.gz" in pieces for start in starts)
    assert all(way.startswith(("/", "http")) or f"pieces/{way}.gz" in pieces for start in starts for way in start["ways"].values())


def test_jobs_wait_for_the_market_and_end_with_it():
    _visit("""
import live, countries, pandas as pd
at = lambda text, country=countries.US: live.phase(pd.Timestamp(text).tz_convert("UTC"), country)
assert [at(f"2026-12-28 {time}-05:00") for time in ("06:00", "08:14", "11:00", "17:00")] == ["closed", "soon", "open", "closed"]
assert at("2026-12-26 11:00-05:00") == "closed" and at("2026-12-28 11:00+05:30", countries.INDIA) == "open"
""")


def test_the_account_page_has_both_of_its_sides(site):
    page = (site / "account.html").read_text(encoding="utf-8")
    out, signed_in = page.split('<template id="signed-in">')
    assert 'data-id="way_google"' in out and 'data-id="way_email"' in out and "sign_out" not in out.split("</head>")[1]
    assert 'data-about="name"' in signed_in and 'data-about="email"' in signed_in and 'data-id="delete_account"' in signed_in


SIGN_IN = """
import { signIn } from "%s";
const env = { AUTH0_DOMAIN: "x.auth0.com", AUTH0_CLIENT_ID: "id", AUTH0_CLIENT_SECRET: "s" }, site = "https://offherd.test";
const call = (path, options = {}) => { const request = new Request(site + path, options); return signIn(request, env, new URL(request.url)); };
const check = (fine, what) => { if (!fine) { console.error(what); process.exit(1); } };
const cookies = (answer) => answer.headers.getSetCookie().map((one) => one.split(";")[0]).join("; ");
let claims = {}; const asked = [];
globalThis.fetch = async (to, { body } = {}) => { asked.push([to, JSON.parse(body ?? "{}")]); return Response.json({ id_token: `x.${Buffer.from(JSON.stringify(claims)).toString("base64url")}.x` }); };
const begin = async (back) => { const answer = await call(`/sign-in/google?back=${encodeURIComponent(back)}`); return { cookie: cookies(answer), sent: new URL(answer.headers.get("location")).searchParams }; };
const end = async ({ cookie, sent }, change = {}, state = sent.get("state")) => { claims = { iss: "https://x.auth0.com/", aud: "id", nonce: sent.get("nonce"), exp: Date.now() / 1000 + 60, sub: "a|1", name: "Ann", email: "a@b.c", ...change }; return call(`/callback?code=c&state=${state}`, { headers: { cookie } }); };

const started = await begin("/portfolio"), done = await end(started);
check(done.headers.get("location") === "/portfolio" && asked[0][1].code_verifier, "comes back to the page");
check((await (await call("/account/me", { headers: { cookie: cookies(done) } })).json()).email === "a@b.c", "knows the visitor");
for (const back of ["//evil.test", "/\\\\evil.test", "https://evil.test"]) check((await end(await begin(back))).headers.get("location") === "/", `stays here: ${back}`);
const stopped = async (answer) => (await answer).headers.get("location") === "/account?sign-in=stopped";
check(await stopped(end(await begin("/"), {}, "other")), "another state");
check(await stopped(end(await begin("/"), { nonce: "other" })), "another nonce");
check(await stopped(end(await begin("/"), { aud: "other" })), "a token for another site");
check(await stopped(end({ ...(await begin("/")), cookie: "" })), "no cookie");
const forged = cookies(done).replace(/(__Host-offherd=)(.)/, (_, name, letter) => name + (letter === "A" ? "B" : "A"));
check((await call("/account/me", { headers: { cookie: forged } })).status === 401, "a changed cookie");
for (const path of ["/sign-out", "/account/delete"]) for (const headers of [{}, { origin: "https://evil.test" }]) check((await call(path, { method: "POST", headers: { cookie: cookies(done), ...headers } })).status === 403, `${path} from elsewhere`);
check((await call("/markets")) === null && (await call("/sign-in/constructor")) === null, "leaves the rest alone");
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_signing_in_takes_only_what_it_started(tmp_path):
    script = tmp_path / "check.mjs"
    copy = tmp_path / "sign_in.mjs"  # Node takes the ending as the sign of a module
    copy.write_text((ROOT / "fast_site/sign_in.js").read_text(encoding="utf-8"), encoding="utf-8")
    script.write_text(SIGN_IN % copy.as_uri(), encoding="utf-8")
    done = subprocess.run(["node", script], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
