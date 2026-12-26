"""The How it works page: every formula, and its limits."""

import streamlit as st

import countries
import country_choice
import indian_market_view
import option_activity_view
import smart_money_view
import tool_data
from forensic_view import draw_flag_methodology
from portfolio_view import draw_portfolio_method
from scans_view import draw_scans_method
from settings import CORRELATION_LIMIT, CORRELATION_STOCKS
from today_view import draw_market_method


def _draw_scoring(core):
    with st.expander("1. Score every stock from 0 to 100", expanded=True):
        st.markdown(
            f"""
Each metric becomes a percentile rank against {core}, so 90 means better than
about 90% of them. Ranks keep one extreme number from dominating the result.

| Pillar | Metrics | Better is |
|---|---|---|
| **Value** | Forward P/E, PEG, price/book, free cash flow yield | Low multiples, high yield |
| **Quality** | Return on equity, operating margin | High |
| **Growth** | Revenue growth, latest quarter vs. a year earlier | High |
| **Low risk** | Beta (counts double), debt/equity | Low |

**Composite score** = the weighted average of the four pillars, using the weights of the strategy, or your own, scaled to 100%.
**BullArrow score**, on a stock's page, always gives each pillar 25%. It is the same whichever strategy you use.

- A negative P/E, PEG or price/book ranks as the worst value, not the cheapest.
- A missing metric scores a neutral 50.
- **Some strategies go by one figure instead**, such as cash yield or the six-month trend. Their score is the rank on that figure
  alone, and a stock without it is left out.
- **A trend** is how much the price rose, dividends included, leaving out the latest month because short moves tend to reverse.
- Scores always compare against all of these stocks, so moving a filter never changes a stock's score.
            """
        )
    with st.expander("2. Remove stocks that break a rule"):
        st.markdown(
            """
A stock must pass every hard filter to be ranked. Missing data fails the filter, because it can't be
checked. The exception is Financials with no reported debt/equity or free cash flow, since customer
deposits make those figures meaningless for banks.
            """
        )
    with st.expander("3. Check that the winners are different from each other"):
        st.markdown(
            f"""
The Diversification view of Strategies compares one year of daily returns for the top {CORRELATION_STOCKS} stocks and
flags any pair above {CORRELATION_LIMIT}. Ten stocks that all move together behave like one large bet. The Moves with column applies
the same test to every stock shown in the shortlist.
            """
        )


def _draw_indian():
    """The page for India: the same scores and checks, but other stocks, sources and gaps."""
    with st.expander("Which stocks are covered", expanded=True):
        st.markdown(f"""
The list holds about {len(tool_data.load("stocks")):,} companies on the National Stock Exchange: the 500 of the Nifty 500 index, which make up about
nine tenths of the value of the Indian stock market, and the smaller ones whose shares really change hands, worth at least ₹5 lakh a day.

- **Prices are about 15 minutes late** while the exchange is open. They come from the National Stock Exchange through Yahoo Finance.
- **Small companies are riskier to read.** Few people trade them, so one order can move the price, and more of their figures are missing.
  The Index filter of the Screener keeps only the Nifty 500.
- **Sectors** are Yahoo Finance's, or the index's own where Yahoo has none.
- **Only today's companies are here**, so those that failed or were bought are missing. That is survivorship bias.
- **Amounts are in rupees.** A lakh is 100,000, a crore is 10 million, and a lakh crore is a trillion. A few companies report in
  US dollars, such as Infosys. Their figures are converted at the exchange rate of the day they were collected.
        """)
    with st.expander("What is different from the USA"):
        st.markdown("""
- **Company accounts** come from Yahoo Finance, not from the filings themselves, and go back about four years and six quarters.
  So growth over five or ten years is missing, and so are the screens that need it.
- **There is no free source** for trades by insiders, the largest institutions or short selling, so those columns are left out.
- **The strategies haven't been tested on Indian stocks.** Their past results were measured in the USA and aren't shown here.
- **Size limits are scaled.** Where a screen asks for a company worth $10 billion in the USA, it asks for ₹50,000 crore here, which marks
  about the same place on the list. Limits on growth, debt and price ratios are the same in both countries.
- **The market** is the Nifty 50, measured with the NIFTYBEES fund, dividends included.
- **Financial years** mostly end in March, so 2026 means April 2025 to March 2026.
        """)
    _draw_scoring("every stock on the list")
    with st.expander("4. Look for red flags in the accounts"):
        draw_flag_methodology()
    draw_scans_method()
    draw_portfolio_method()
    with st.expander("How the Market Dashboard is measured"):
        st.markdown(indian_market_view.METHOD)
    with st.expander("Smart Investors and option strategies"):
        st.markdown(smart_money_view.INDIAN_METHOD)
    with st.expander("Limits to know about"):
        st.markdown("""
- **This is a starting list, not advice.** Read the company's annual report before acting on any result.
- **The data can be late or wrong.** Confirm key figures in the company's own reports or on the exchange's website.
- **Sectors aren't adjusted for.** Use the sector filter to compare like with like.
- **Heavy investment can fail the cash flow filter**, even at a profitable company. Turn the toggle off to include them.
- **Red flags are only a first look.** They catch six patterns in reported numbers and never affect the score.
        """)


def draw_methodology(counts_visits):
    if country_choice.current() is not countries.US:
        _draw_indian()
        return
    with st.expander("Which stocks are covered"):
        st.markdown(
            """
The list holds about 5,100 companies: nearly every one with shares on the NYSE, Nasdaq or NYSE American.
It has two parts.

- **The core** is every member of the S&P 500, S&P MidCap 400, Nasdaq-100 and Dow 30, topped up to about
  1,200 with the most-traded other US companies. Most traded means average daily volume over three
  months times share price.
- **The other 3,900 or so** are smaller companies, and about 1,400 foreign ones whose shares trade in New York,
  from tiny ones to giants such as Toyota and Shell.

What is different for the companies outside the core:

- **They don't set the scale.** Scores, strength and sector medians compare every stock with the core, so thousands of tiny
  companies don't change what a good score means.
- **They have more gaps.** Many have no analyst estimates, and most foreign ones don't file the reports that the
  yearly figures come from.
- **Their prices are slower**, about every 5 minutes while the market is open.
- **Many are riskier.** About a third lose money, and some trade so little that a small order moves the price.

About the list as a whole:

- **One share class per company**, the most traded one. Alphabet appears as GOOGL, not GOOG.
- **Left out** are funds, preferred shares, warrants, shell companies looking for a business to buy, and shares that
  don't trade on an exchange. They are recognized by name, so a few can slip through.
- **Stocks without usable Yahoo data are skipped**, so the number scanned can be slightly lower.
- **Sectors** are the official GICS ones for the S&P 500 and Yahoo's closest match for the rest.
- **Index lists are free community copies** and can lag an official change by a few days.
- **Only today's companies are here**, so companies that failed or were bought are
  missing. That is survivorship bias.
            """
        )
    _draw_scoring("the core of about 1,200 stocks")
    with st.expander("4. Look for red flags in the filings"):
        draw_flag_methodology()
    with st.expander("How to read a stock's page"):
        st.markdown(
            f"""
Click a ticker or a company's name in a table, or use the search at the top of every page. The page has its own address, so you can share it.

- **About** is shortened from the company's article on Wikipedia, which volunteers write. Sentences with yearly figures or
  rankings are left out, because they go out of date. A company without a matching article gets a few plain facts instead.
- **Latest news** comes from the [GDELT Project](https://www.gdeltproject.org/), a public list of news articles, and is
  updated every hour. A headline is picked when a known news publisher names the company in it. Sites that sell stock research are left out. Some large publishers, such as
  Reuters and Bloomberg, aren't in that list, but BNN Bloomberg, Bloomberg's Canadian channel, is, and some newspapers print stories from both. When there is little news, the company's own announcements to the SEC fill the list.
- **Next 12 months** mixes what analysts expect for this fiscal year and the next, by how much of this year is left. Forecasts
  come from Yahoo Finance, reach two years ahead and are often too hopeful. Analysts leave out one-off costs, so the
  two P/E columns aren't measured in quite the same way. EV / EBITDA has no free forecast.
- **Enterprise value** isn't shown for banks and insurers, because debt and cash are what they trade in.
- **Against its past and its competitors** calls the middle value of the past five years "usual", because one odd year would
  pull an average away. Within 10% (or one point for a percentage) counts as similar. Competitors are the six companies
  of the peer comparison, and a foreign one counts only where its figures are known. A low price often has a reason, and none of this has been
  tested for predicting returns.
- **Peer comparison** picks the companies closest in size from the same industry. A company of another industry in the
  same sector stands in when it is more than 20 times closer in size, because a giant tells little about a tiny company and
  the other way around. Growth compares the latest quarter with the same quarter a year before. For foreign companies it
  comes from Yahoo Finance, where profit growth can be measured per share.
- **ROE** is a year's profit divided by the average of the owners' money at the start and the end of that year.
- **Analyst estimates, price targets and ratings** come from Yahoo Finance and are the analysts' views, not ours.
- **Shareholding pattern** of a US company: institutions come from the reports that investors with $100 million or more send
  the SEC every quarter (Form 13F), divided by the company's number of shares at the time and adjusted for splits. A quarter is
  left out when the number of shares isn't known or the result is impossible. Vanguard's reporting companies are added up. Where
  the reports are more than 15 points away from Yahoo's figure, only Yahoo's figure is shown. The filter "Institutional
  ownership" uses Yahoo's figure, which is about three points higher for most companies. Insiders and funds come from Yahoo,
  which only gives the latest quarter. India's owners come in three groups, with the names that recent filings give for
  about half of the companies.
- **What changed this quarter** compares sales, profit and margin with the same quarter a year before, and debt with the
  balance sheet before it. A change after a loss, or above 1,000%, is shown as the amount before instead.
- **Historical returns** show growth per year. Under "Compare with", they use the same days for the price and dividend rows, so the gap between them is what dividends
  added. The S&P 500 row is the SPY fund with its dividends. Returns of 3 years and longer are averages per year. Year by
  year goes from one December's last close to the next, with dividends, and leaves out the year a stock was first listed.
  The deepest fall is measured between month-ends, so a fall within a month can have been deeper.
- **Quarterly results, Profit & Loss, Balance Sheet and Cash Flows** come from SEC filings, restated where the company
  restated them. Years after a merger or spin-off may not compare with the years before. A figure filed under an
  unusual label is left blank, not guessed. Annual reports leave out the fourth quarter, so it is the year less the
  first nine months.
- **Operating Profit** is before interest, tax and depreciation. US companies report it after depreciation, so
  depreciation is added back and taken out of Expenses. **Other Income** is what is left between the reported lines.
- **EPS** is net profit divided by diluted shares, adjusted for splits. It can differ by a few cents from what the company reports.
- **Pros and cons** follow fixed rules of thumb, such as 15% yearly growth or debt above twice equity. They haven't been
  tested for predicting returns.
- **PE ratio and other multiples over time** use the results that were out by then, taken as 45 days after a period
  ends. Prices there leave dividends out.
- **Ratios by year** use the balance sheet at year end, so they can differ from the current figures. TTM uses the last
  twelve months and the newest balance sheet. Growth is left blank from or to a loss, and days ratios count 365 days.
  Most safety ratios are left out for banks and insurers, because debt is part of their business.
- **Some companies have no statements:** recent listings, and foreign companies that don't file US-style accounts in dollars.
- **BullArrow score** gives value, quality, growth and low risk 25% each and shows the points each one adds.
- **What it moves with** compares one year of daily returns with every other stock covered. Above
  {CORRELATION_LIMIT} counts as close. Among thousands of stocks, a few matches will be coincidence.
            """
        )
    draw_scans_method()
    draw_portfolio_method()
    with st.expander("How the Market Dashboard is measured"):
        draw_market_method()
    with st.expander("Charts, returns, new listings, funds and watchlists"):
        st.markdown("""
- **Charts** use daily prices as far back as Yahoo Finance has them, adjusted for splits and dividends, and 60 days of 15-minute prices adjusted for
  splits only, both from Yahoo Finance and updated after each close. Today's daily bar follows the price during the day, with a delay.
  Indicators use their usual definitions, and averages by Wilder start from a simple average, so they can differ a little from
  the screens. They describe the past and have a weak record as forecasts. Comparisons start at the left edge of the chart.
- **What you draw** on a chart stays in your own browser. The chart is built on KLineChart, copyright lihu, with parts of
  TradingView Lightweight Charts, copyright [TradingView](https://www.tradingview.com). Both are under the Apache License 2.0.
- **Your index** buys on the first day and never trades. Weighing it by company size uses today's sizes, which favors past
  winners. The year-by-year table goes back to the starting weights every January.
- **Interest rates** of the US government and of companies rated A or better come from the US Treasury. The rates, growth, inflation and
  unemployment of other countries come from the [OECD](https://data-explorer.oecd.org), and the size of their economies from the
  [World Bank](https://data.worldbank.org) (CC BY 4.0). Countries publish at different speeds and revise old figures. Free sources have no daily
  rates for other countries, so those are monthly averages.
- **Kinds of stocks and bonds** (factors) are measured with funds, so fees and each fund's own rules are part of the result.
- **New listings** come from Yahoo Finance's calendar. A company counts as new when its first price ever is within a week of
  its calendar date. Returns start at the first day's close, because offer prices aren't in the data.
- **Funds** are about a hundred large ETFs and mutual funds picked by hand, so funds that closed are missing. Returns are after
  costs and before taxes and sales charges. Yahoo lists only the ten largest holdings of each fund.
- **Mutual fund payouts** can take days to reach the data. Until then, that fund's last days are left out, so that a payout
  doesn't look like a loss.
- **Your watchlist and your holdings** stay in your own browser. BullArrow never receives a copy to keep.
""")
    with st.expander("Unusual options"):
        st.markdown(option_activity_view.METHOD.replace("$", "\\$"))
    with st.expander("Smart Investors and option strategies"):
        st.markdown(smart_money_view.METHOD)
    with st.expander("Limits to know about"):
        st.markdown(
            """
- **This is a starting list, not advice.** Read the 10-K before acting on any result.
- **Sectors aren't adjusted for.** Utilities carry more debt and software earns higher margins by
  nature. Use the sector filter to compare like with like.
- **REIT earnings look weak** because depreciation is deducted, so their P/E is less useful.
- **Heavy investment can fail the cash flow filter.** Utilities and companies building data centers
  can show negative free cash flow while still being profitable. Turn the toggle off to include them.
- **The data comes from Yahoo Finance** and can be late or wrong. Confirm key figures in SEC filings.
- **The weights are judgment calls.** The Backtest page shows how each strategy would have done, which one beat
  the S&P 500, and why that is weak evidence.
- **Survivorship bias:** the list holds companies that are large today, so past failures are missing.
- **Correlation is backward-looking.** It covers one year, and stocks often move together more in a crash.
- **Heavy trading isn't quality.** Some of the most-traded stocks are speculative or unprofitable. The
  hard filters are what remove them.
- **Foreign reporters have gaps.** Price/book and free cash flow are left blank for the few companies
  that don't report in US dollars, such as ASML.
- **Red flags are only a first look.** They catch six patterns in reported numbers and never affect the score.
            """
        )
    if counts_visits:
        with st.expander("What this app counts"):
            st.markdown(
                "Visits, preset changes, exports and saved portfolios are counted with GoatCounter, without cookies. "
                "Your tickers, holdings and filter settings are never sent."
            )
    with st.expander("Stage 2 roadmap"):
        st.markdown(
            """
| Layer | Stage 1 (now) | Stage 2 |
|---|---|---|
| Data | `fetch_data.py` writes CSV files | The same script on a schedule, writing to PostgreSQL |
| Logic | `screener_engine.py` | **Unchanged**, imported by FastAPI |
| Interface | `app.py` in Streamlit | Next.js and React calling the API |

The engine has no Streamlit code, no network calls and no file access, so it can move as is.
            """
        )
