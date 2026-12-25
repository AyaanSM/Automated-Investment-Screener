# Rules for the second round: fundamental and technical strategies

Written on 2026-12-25, before any of the tests below were run. Nothing here may change after the results are seen. The first
round is in strategy-test-rules.md. This round keeps its data, periods, costs and four checks, and adds thirteen strategies.

## The two kinds

**Fundamental** strategies choose by a company's figures. **Technical** ones choose by price alone. From the first round, Trend is
technical. Strategies that mix figures and trend stay on the Backtest page as mixed.

## New fundamental strategies

Each ranks the members of the S&P 500, holds the top 20 in equal amounts and starts over every quarter.

| Strategy | Must pass | Ranked by | Idea from |
|---|---|---|---|
| Cash Machines | Positive free cash flow | Free cash flow against market value, highest first | Lakonishok, Shleifer and Vishny, 1994 |
| Low-Debt Quality | Return on equity 15%+, debt up to half of equity, positive free cash flow | Quality score | Graham's tests for a sound company, 1949 |
| Fast Growers | Positive free cash flow | Sales growth, highest first | Growth investing, T. Rowe Price, 1950s |
| Low P/E | Profit above zero | Price against twelve months of profit, lowest first | Basu, 1977 |

## New technical strategies

| Strategy | What it does | How often | Idea from |
|---|---|---|---|
| Near the High | The 20 stocks closest to their highest close in a year | Quarterly | George and Hwang, 2004 |
| Six-Month Trend | The 20 stocks that rose most over six months, leaving out the latest one | Quarterly | Jegadeesh and Titman, 1993 |
| Smooth Trend | The 20 stocks with the highest twelve-month trend for each unit of yearly volatility | Quarterly | Barroso and Santa-Clara, 2015 |
| Calm Stocks | The 20 stocks with the lowest volatility over a year | Quarterly | Blitz and van Vliet, 2007 |
| Golden Cross | Every stock whose 50-day average is above its 200-day average, in equal amounts | Quarterly | Brock, Lakonishok and LeBaron, 1992 |
| Trend with a Brake | The twenty Trend stocks, sold for Treasury bills while SPY is below its ten-month average | Stocks quarterly, brake monthly | Faber, 2007 |
| Market Switch | SPY while it is above its ten-month average, Treasury bills otherwise | Monthly | Faber, 2007 |
| Sector Leaders | The three sector funds with the best twelve-month trend, of the nine that opened in 1998 | Quarterly | Moskowitz and Grinblatt, 1999 |
| Strongest Market | Of SPY and EFA (developed markets abroad), the one that rose more over twelve months. The bond fund AGG when SPY has earned less than Treasury bills | Monthly | Antonacci, 2014 |

The ten-month average uses month-end prices with dividends, the latest included. The nine sector funds are XLB, XLE, XLF, XLI, XLK,
XLP, XLU, XLV and XLY.

## The checks

The four checks are those of the first round, on the same dates. Two details differ where they must:

- Strategies that only own funds are not missing any companies, so they get no allowance for that. Costs are still doubled.
- Strategies that trade every month can't trade a month later. They must stay ahead when trading one week and two weeks (5 and 10
  trading days) later. Trend with a Brake and Strongest Market and Market Switch are tested this way.

## What the app will show

- Only a strategy that passes all four checks may be called one that beat the S&P 500.
- Each kind lists every strategy that passed, then the best of the rest until there are four. Best means most checks passed, then the
  highest yearly return in the third check, which has doubled costs and the allowance taken off. Those are labeled as not
  having beaten it.
- Balanced GARP, Deep Value, Quality Compounder and Defensive / Low Beta stay in the app whatever their rank, because they
  were asked for by name.
- Every result of both rounds is on the Backtest page.

## What this can't rule out

- With thirteen more tries there are now twenty-five. At that number, one or two t-statistics near 2 are expected from luck alone.
- The first round's results were known when this list was written, and so was the general history of these ideas.
- Taxes are left out. They matter most for the strategies that trade monthly.
