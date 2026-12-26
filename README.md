# BullKnight

Find the stocks that stand apart. A risk-adjusted fundamental and diversification screener.

A quantitative equity screening and portfolio risk-assessment web application built with Python, Streamlit, Pandas, and Plotly.

Instead of relying on surface-level stock filters alone, this tool combines hard fundamental gating, percentile-based composite scoring, and 1-year daily return correlation analysis to help investors and finance clubs identify high-quality candidates while avoiding hidden concentration risk.

Live Demo: https://automated-investment-screener-acksd3ewrcgscdudeffuy9.streamlit.app/

Key Features

Preset Quantitative Strategies: Fundamental strategies (Quality Leaders, Cash Machines, Fast Growers, Balanced GARP, Deep Value, Quality Compounder, Defensive) and technical ones (Six-Month Trend, Trend) and one that combines both (Cash on the Rise). Of 31 tested, Quality Leaders, Cash on the Rise and a mix called Three Ways beat the S&P 500 in every check.

Interactive Hard Filters: Dynamically screen out weak candidates using rules you open and change in place: Forward P/E, Debt-to-Equity, Return on Equity (ROE), Revenue Growth, and Free Cash Flow (FCF).

Weighted Composite Scoring (0–100): Normalizes financial metrics using cross-sectional percentile rankings across Valuation, Quality/Profitability, Growth, and Risk/Balance Sheet weights.

Concentration & Correlation Check: Visualizes pairwise 1-year daily return correlations across the top-ranked shortlist and automatically flags pairs with correlation > 0.75.

Interactive Visualizations: Includes a Valuation vs. Revenue Growth scatter plot (bubble size scaled by Market Cap, with passing stocks highlighted) and a correlation heatmap.

Portfolio: Search for the stocks and funds you own, or import them from a screenshot or a CSV file from your broker, to see their value, gains and record against an index of your choice, what is new in them, their next results dates and their yearly dividends. Tabs show the same holdings by returns, valuation, growth, debt and more, as on the Watchlist. Click any holding to open its page. The risk check shows how many separate bets they really make, which ones move together, where you are overexposed compared with SPY (looking inside funds), and which screened stocks would have steadied the mix.

AI-Analyst Ready Export: One-click Export CSV exports filtered, scored finalists directly for qualitative due diligence (e.g., 10-K footnote audits, moat analysis, and bull/bear thesis checks).

Rate-Limit Resilient Architecture: Reads from cached local CSV data so user interactions stay fast and crash-free without triggering live API throttling.

Project Architecture

The codebase separates data ingestion, quantitative logic, and UI rendering so the core screening engine can scale directly into a production backend (e.g., FastAPI + React/Next.js) in future iterations:

us-fundamental-screener/
├── app.py                  # The app's shell: pages and how visitors move between them
├── top_bar.py              # Logo, search, main pages and the More menu, or one Menu on phones
├── look.py                 # Colors and styles every page shares
├── scans_view.py           # The Screener page: ready-made screens and your own
├── scan_library.py         # The ready-made screens, their kinds and which of them the page lists
├── screener_view.py        # The Strategies page
├── landing_view.py         # Landing page, the first thing visitors see
├── screener_engine.py      # Pure quantitative filtering, scoring & correlation logic
├── settings.py             # Presets and limits used by the app
├── fetch_data.py           # Automated data ingestion pipeline (yfinance)
├── build_universe.py       # Rebuilds tickers.csv from the major indexes and trading volume
├── tickers.csv             # The 5,100 stocks to screen (swap in any custom list)
├── requirements.txt        # Python dependencies
└── data/
    ├── stock_data.csv      # Cached fundamental snapshot
    └── prices.csv          # Cached 1-year daily adjusted closing prices


Local Setup & Usage

Clone the repository

git clone https://github.com/AyaanSM/Automated-Investment-Screener.git
cd Automated-Investment-Screener


Create and activate a virtual environment

python -m venv ../screener-venv

# macOS / Linux
source ../screener-venv/bin/activate

# Windows
..\screener-venv\Scripts\activate


Install dependencies

pip install -r requirements.txt


(Optional) Refresh market data locally

python fetch_data.py


(Optional) Rebuild the stock list, about once a quarter. This replaces tickers.csv

python build_universe.py


Run the web app

streamlit run app.py


Stock Universe

About 5,100 companies with shares on the NYSE, Nasdaq and NYSE American. The core is 1,200 stocks: every member of the S&P 500, S&P MidCap 400, Nasdaq-100 and Dow 30, topped up with the most-traded other US companies by average daily dollar volume. Scores compare every stock with the core, and the core gets new prices every minute, the others about every 5 minutes. One share class per company. Index lists come from github.com/datasets/s-and-p-500-companies, github.com/benjaminpo/finance-dataset and github.com/unliftedq/index-constitution, and company home countries from github.com/rreichel3/US-Stock-Symbols. A full data refresh takes about four hours, because stocks are fetched one at a time to stay under Yahoo's limits.

Methodology Overview

Hard Filter Gate: Eliminates companies that violate baseline balance-sheet, profitability, cash-generation, or valuation constraints.

Percentile Normalization: Converts metrics with different units and scales into comparable [0, 1] percentile ranks.

Composite Score: Computes a weighted sum scaled from 0 to 100 (auto-normalized to ensure weights always sum to 100%).

Portfolio Risk Audit: Calculates Pearson correlation coefficients on daily returns for the top-ranked candidates to highlight overlapping macro/sector exposures.

Data Refresh & Automation

The live application reads strictly from data/stock_data.csv and data/prices.csv. Data can be refreshed weekly via a scheduled GitHub Actions workflow (fetch_data.py → commit updated CSVs back to main) so end users never experience slow load times or Yahoo Finance rate limits.

Today's Market

The Market Dashboard opens on the latest trading day: US indexes, sectors, bonds, other countries, currencies, raw materials and interest rates, with a chart that compares the ones a visitor clicks. Its other views hold the top gainers and losers, unusual volume, headlines, and the results and economic releases coming up. Visitors never cause a Yahoo request.

- .github/workflows/market-live.yml: while the market is open, takes a snapshot about every minute and attaches it to the "market-data" release, where the app reads it. GitHub can start scheduled jobs late, so a job starts early and waits for the open, and another stands in line to take over.
- .github/workflows/market-today.yml: after the close, takes a last snapshot, refreshes the daily closes behind every other page and commits them
- fetch_market.py: downloads the snapshot (python fetch_market.py), one every minute (--watch) or the daily closes (python fetch_market.py --closes)
- market_feed.py: reads the newest snapshot (no UI, no Yahoo)
- market_live.py: the shared copy inside the running app, which looks for a new snapshot every 20 seconds (no UI, no Yahoo)
- background.py: keeps a download in memory and renews it in the background, so that no visitor waits for it (no UI)
- warm_up.py: gets the slow parts ready as soon as the app starts, so that the first visitors after an update don't wait
- market_today.py: rankings, returns, wording and how old the prices are (no UI, no network)
- market_groups.py: which markets the dashboard lists, with a plain name for each. Add one here, and in chart_symbols.py if it is in GROUPS
- market_explorer.py: the tabs, the list and the chart that follows the pick, for any page
- markets_view.py: the dashboard's two rows of buttons. VIEWS lists every view
- market_pulse.py, pulse_view.py, fetch_pulse.py: Market pulse, the list of what is new: its rows and counts (no UI, no network), the page, and the daily collector of filings, insider trades and foreign money
- market_sections.py, macro_view.py, calendar_view.py: the dashboard's lists of markets, its interest rates and economies, and its calendars
- market_history.py: what a market did over a month and a year, from the price bars
- macro_engine.py: the math on interest rates and economies. fetch_macro.py downloads them (US Treasury, OECD, World Bank; needs `pip install python-calamine`)
- fetch_calendar.py: downloads dividends, splits and economic reports outside the US
- market_board.py: draws one group of markets, for any page
- dashboard_view.py: the dashboard, Big movers, and News and dates
- today_view.py: the shared snapshot, and live prices for other pages
- flags/: country flags from circle-flags (MIT license)

Backtest

The Backtest page compares 31 strategies with SPY and with an equal-weight S&P 500 from March 2017, using only numbers already filed with the SEC on each date. The rules and the five checks a strategy must pass were fixed first, in docs/strategy-test-rules.md, -2.md and -3.md. The page reports yearly return, maximum drawdown and whether the gap could be luck, for the strategies that failed too. The page also lists the known limits, including survivorship bias.

- backtest_engine.py: trading simulation and performance metrics (no UI, no network)
- technical_engine.py: the strategies that choose by price alone (no UI, no network)
- point_in_time.py: rebuilds past fundamentals from SEC filings (no UI, no network)
- strategy_test.py: the periods and the five checks (no UI, no network)
- fetch_backtest_data.py: downloads SEC filings, S&P 500 membership history and prices, runs the tests and saves the results (about 15 minutes)
- backtest_view.py: draws the page
- tests/test_backtest.py and tests/test_strategies.py: run with pytest

To update the data, set SEC_USER_AGENT to your name and email, as the SEC asks, then run python fetch_backtest_data.py. Once a quarter is enough, and after any change to a strategy in settings.py. Past membership comes from github.com/fja05680/sp500 (MIT license) and past company details from github.com/datasets/s-and-p-500-companies.

Red Flags

Six checks on each company's own SEC filings: profit that isn't turning into cash, negative free cash flow despite a profit, receivables or inventory growing faster than sales, share dilution, and profit from outside the business. A flag is a question to look into, not proof of anything. The How it works page lists the exact rules and their limits.

- forensic_checks.py: the rules (no UI, no network)
- fetch_forensic_data.py: runs them on every stock and writes data/forensic_flags.csv and data/forensic_summary.csv
- sec_filings.py: downloads SEC filings, shared with any other script that needs them
- sec_reports.py: finds the reports that the SEC's data service leaves out and reads their figures from the filing itself (no UI, no network). It needs SEC_USER_AGENT, because www.sec.gov refuses scripts without contact details
- forensic_view.py: draws the Red flags view
- tests/test_forensic.py and tests/test_sec_reports.py: run with pytest

India is the second country in the dropdown: about 2,300 companies on the National Stock Exchange, kept in data/in/ under the same file names. fetch_india.py collects them from Yahoo Finance, whose Indian prices are 15 minutes late. Three scheduled jobs run it: india-live.yml every minute while the exchange is open, india-prices.yml after each close and india-refresh.yml on Saturdays. countries.py has what differs between the two countries.

The weekly refresh runs python fetch_forensic_data.py after fetch_data.py. The SEC asks automated tools to identify themselves, so set SEC_USER_AGENT to your name and email. On GitHub, add it as a repository secret with that name.

Stock Pages

Click a stock in any table, or search for it, to see its page of framed blocks, in the order Screener.in uses: key ratios, chart, pros and cons, peers, quarterly results, profit and loss, balance sheet, cash flows, ratios, investors, documents, red flags, its score and what it moves with. The bar at the top jumps between blocks. Each page has its own address, such as /stock?stock=AAPL, and a section can be added to it, as in #balance-sheet.

- company_history.py: finds fiscal years and total revenue in SEC filings (no UI, no network)
- statements.py: every line of the statements, by year and by quarter, adjusted for splits (no UI, no network)
- company_ratios.py: the ratios by year on a company's page, with the same definitions as the chart (no UI, no network)
- statement_tables.py: turns them into tables, growth rates, pros and cons, and multiples over time (no UI, no network)
- fetch_statements.py: runs statements.py on every stock and writes data/statements.parquet
- stock_facts.py: valuation, capital, returns and analyst estimates for the key number cards (no UI, no network)
- fetch_estimates.py: analyst forecasts and chief executives from Yahoo, in data/estimates.csv, and how the forecasts moved in 90 days, in data/forecast_changes.csv
- forecast_changes.py: turns those moves into one number about the next twelve months, for the lists of raised and cut forecasts (no UI, no network)
- earnings_calls.py: a company's earnings calls and what can be opened for each (no UI, no network). calls_view.py draws them among the documents.
- company_text.py and fetch_about.py: find each company's Wikipedia article and shorten its opening (CC BY-SA 4.0, credited on the page), in data/about.csv
- company_news.py and fetch_news.py: headlines about each company from the GDELT Project, which has to be credited with a link. .github/workflows/company-news.yml publishes them to the "market-data" release every hour, and data/company_news.json.gz is a starting copy
- stock_detail.py: score breakdown and correlations (no UI, no network)
- company_page.py: draws the page, with stock_view.py for the score and overlap sections
- tests/test_stock_detail.py and tests/test_statements.py: run with pytest

The weekly refresh also runs python fetch_statements.py. Links to annual and quarterly reports come from fetch_sec_scans.py.

Portfolio

- portfolio_book.py: purchases, CSV files, gains and value over time (no UI, no network)
- portfolio_engine.py: measures overlap, risk and exposure (no UI, no network)
- portfolio_store.py: the one saved portfolio that Home and the Portfolio page share
- portfolio_editor.py: the screen for adding, uploading and changing holdings
- picture_reader.py and picture_reader/: reads the words in a screenshot, inside the visitor's own browser. The picture is never sent anywhere. static/picture_reader/ holds the free reader it uses: Tesseract.js 7.0.0, its core 7.0.0 and English data (Apache License 2.0, see LICENSE-tesseract there; the data package is MIT)
- portfolio_picture.py: turns those words into holdings (no UI, no network)
- ticker_picker.py and ticker_picker/: the search box for tickers
- portfolio_view.py: draws the page
- portfolio_news.py: what is new and coming up for the holdings, and their dividends (no UI, no network). portfolio_news_view.py draws it, and the comparison with an index
- fetch_funds.py: downloads sector weights, top holdings and prices for about 65 popular funds (the weekly refresh runs it)
- tests/test_portfolio.py, tests/test_portfolio_book.py tests/test_portfolio_news.py and tests/test_portfolio_picture.py: run with pytest

Holdings are saved only in the visitor's own browser. The server uses them to draw the page and keeps no copy.

Scans, Markets, Compare, Owners, Filings and Calculators

Pages beside the screener, reached from the bar at the top.

- Screener: 22 ready-made screens (17 for India) in three kinds (fundamental, technical and warnings), beside well-known investors and unusual options. How they were chosen from 90 is in docs/screen-tests.md. It has search, filters and sets of columns, and shows the stocks beating SPY over nine periods from a week to ten years, measured between the same two dates. You can also write your own screen ("Return on equity > 15 AND Forward P/E < 20") or see the stocks found by the most screens. A screen's address holds its rules, so a bookmark saves it.
- Markets: how many stocks take part in the market's moves, which sectors and industries lead, and prices of raw materials.
- Compare: up to ten stocks side by side.
- Charts: a full charting tool. Bars from 15 minutes to a month, six chart types, 21 indicators with your own settings, 12 drawing tools, comparison with up to four other stocks, dollar, percent and log scales, and saving as a picture. Drawings and settings stay in the visitor's browser. New bars are published to the "market-data" release after every close (.github/workflows/price-bars.yml), so they don't fill the repository's history.
- Returns: stocks and funds against a benchmark you pick, and your own index with your own weights. The address holds the list.
- New listings: companies that began trading in the past year, how they have done since, and ones expected soon.
- Funds: what about a hundred ETFs and mutual funds cost, return and hold, with ready-made searches.
- Watchlist: your stocks and what is new about them, kept in your browser by browser_store.py.
- Accounts: account.py draws the Sign in button, the Account page and the invitation to sign up. Off until the app's secret settings have the keys, see docs/accounts-setup.md. settings.OPEN_PAGES lists the pages that never need an account.
- Owners: open-market trades by insiders, and a search by investor name.
- Smart Investors, a tab of the Screener: what well-known investors own, what they bought and sold in each quarter of the past year, and where they agree. The USA's figures come from Form 13F reports to the SEC. They have no short positions, cash or bonds and arrive up to 45 days late. India has no such reports, so data/in/smart_money.csv holds stakes copied by hand from dated news reports. It is incomplete and has to be updated by hand.
- Option strategies, under Strategies: what each one does, with an example whose prices come from the Black-Scholes formula, not from real quotes.
- Unusual options, a tab of the Screener: contracts that traded more in one day than were open before it, for the last ten trading days. GitHub reads each day from Yahoo in the evening and publishes it once the next trading day has opened (.github/workflows/options.yml), because the exchanges charge for showing it sooner. Nobody can see from it whether a trade was bought or sold.
- Results and filings: who reports next, the latest results, and SEC filings by topic.
- Calculators: the growth a price assumes, value from earnings or margins, and a money-weighted yearly return.

Files

- scan_library.py: the ready-made screens. Add one by adding an entry, and list it by adding its key to KINDS
- volume_signals.py: volume records, opening gaps and breakouts, from data saved by fetch_volume.py
- relative_returns.py: returns against SPY, how stocks behave when it falls, and how often a lead repeats
- scan_engine.py, price_signals.py, long_term.py, ownership_engine.py, filings_engine.py, valuation.py: the math (no UI, no network)
- fetch_sec_scans.py: long-run numbers and filings from the SEC
- fetch_ownership.py: insider trades and large owners from Yahoo Finance
- fetch_smart_money.py, investor_list.py, smart_money.py: the investors, their SEC reports, and the math on them (smart_money.py has no UI and no network)
- option_strategies.py: the option strategies and their results (no UI, no network). options_view.py and smart_money_view.py draw the pages
- fetch_options.py, option_activity.py, option_activity_view.py: unusual options: the collector, the rules (no UI, no network) and the page
- rebuild_options.py: fills in finished days of option activity that weren't collected, with a stricter rule. Run by hand
- fetch_institutions.py: what large investors owned at the end of each quarter, from Form 13F reports. Needs SEC_USER_AGENT with a real contact
- tool_data.py: loads and joins the saved files
- scans_view.py, markets_view.py, compare_view.py, owners_view.py, filings_view.py, calculators_view.py, charts_view.py, returns_view.py, listings_view.py, funds_view.py, watchlist_view.py: draw the pages
- search_box.py and search_box/: the search in the top bar. It opens on what the visitor picked before, which is kept only in their own browser
- chart_tool.py and chart_tool/: the chart itself, a Streamlit component. indicators.js holds the math, chart.js the toolbar and drawing, and klinecharts.min.js is KLineChart 10.1.1 (Apache License 2.0, see LICENSE-klinecharts)
- chart_engine.py, listings_engine.py, funds_engine.py: the math behind them. price_bars.py reads and writes the bars
- fast_site/: the US pages as finished files for any plain web host, a test of a site without Streamlit. build.py runs app.py with page_writer.py in place of Streamlit, so words and figures match. pages.py finds every address and saves what each button, tab and list on it leads to (visits.py presses them), and page.js shows those. What a visitor makes up (own rules, holdings, a list of stocks) runs the same page files in their browser: browser_python.py gets Pyodide 0.27.8 (MPL 2.0) with pandas, engine.py packs the code and tables, and runner.js and runner.py run them. site.js and site.css serve all pages. The colors and addresses are in writing.py. "Publish the fast pages" puts it all on GitHub Pages. Run make_icons.py after using a new icon. After changing pandas or plotly in requirements.txt, change their versions in browser_python.py too
- fetch_bars.py, fetch_listings.py: collect the price bars and the new listings
- tests/test_fast_site.py: builds two companies and four other pages, checks them and presses some buttons (about a minute). It needs Python 3.12 and downloads 400 MB the first time
- tests/test_chart_tool.py: checks the indicators against pandas. It needs Node
- tests/test_scans.py, tests/test_relative_returns.py, tests/test_volume_signals.py, tests/test_tools.py: run with pytest

The weekly refresh runs every fetch script. If a source can't be reached, the last good file is kept.

Roadmap (Stage 2)

[x] Forensic Earnings-Quality Flags: see Red Flags above.

[ ] Expanded Universe & Production API: Migrate screener_engine.py behind a FastAPI backend with a dedicated market-data API and full S&P 500 / Russell 2000 coverage.

[ ] User Accounts & Watchlists: Save custom strategy weights and receive automated weekly screening digests.

Disclaimer

This application is for educational, research, and informational purposes only. Nothing displayed constitutes personalized financial, investment, or legal advice. Financial data sourced via yfinance may contain delays or reporting discrepancies—always verify key metrics against official SEC filings (10-K / 10-Q) before making investment decisions.

License

MIT License — feel free to fork, explore, and adapt for educational or research use.
