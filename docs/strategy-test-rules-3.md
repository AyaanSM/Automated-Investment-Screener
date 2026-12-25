# Rules for the third round: the best strategy of each kind

Written on 2026-12-25, before any of the tests below were run. Nothing here may change after the results are seen. The first two
rounds are in strategy-test-rules.md and strategy-test-rules-2.md. This round keeps their data, costs and four checks.

## The question

Which one fundamental strategy, which one technical strategy, and which one mix of the two has the best evidence behind it for an
ordinary investor? The answer may be a strategy from an earlier round.

## Years nobody has looked at

The earlier rounds started on March 31, 2017, because before that fewer than 80% of index members have free data. Those rounds were
seen before this list was written, so their years can no longer give a fresh answer. The years from the end of 2011 to March 2017 can:
no strategy has been run on them. They become a **fifth check, for all strategies old and new**.

More companies are missing in those years, and that flatters every strategy. So the check is stricter than beating SPY:

5. From the first quarter end in the data (December 30, 2011) to March 31, 2017, after 0.10% costs, the strategy must beat our own
   equal-weight index, which is missing the same companies, **and** beat SPY after taking off the allowance for missing companies
   measured in those same years. A strategy that only owns funds must beat SPY.

## New strategies

Six, few on purpose, because every try gives luck another chance. "Quality score" and "six-month trend" are as in the earlier rounds.
Each owns stocks in equal amounts and chooses again every quarter.

| Strategy | Kind | What it does | Idea from |
|---|---|---|---|
| Quality for Less | Fundamental | Of the 100 members with the best quality score and positive free cash flow, the 20 with the highest free cash flow against market value | Novy-Marx, 2014: profitable companies at a fair price |
| Balanced Trend | Technical | The 20 with the best average rank on six-month and twelve-month trend, each divided by yearly volatility | MSCI Momentum indexes, 2013 |
| Quality on the Rise | Mixed | Of the 100 members with the best quality score and positive free cash flow, the 20 with the highest six-month trend | Asness, Frazzini and Pedersen, 2013 |
| Cash on the Rise | Mixed | Of the 100 members with the highest free cash flow against market value, the 20 with the highest six-month trend | Asness, Moskowitz and Pedersen, 2013 |
| Half and Half | Mixed | Half the money in Quality Leaders, half in Six-Month Trend, made even again every quarter | Combining the two that passed |
| Three Ways | Mixed | A third each in Quality Leaders, Cash Machines and Six-Month Trend, made even again every quarter | The same, with cash yield added |

A stock chosen by two parts of Half and Half or Three Ways is owned twice over.

## How the best of each kind is chosen

1. Most of the five checks passed.
2. Among those, the highest Sharpe ratio (return above Treasury bills for each unit of swings) over all the years from 2011 to today. Not
   the highest return, because an ordinary investor has to live through the falls.

If the best of a kind fails any check, the app says which one and doesn't say that it beat the S&P 500.

## Looked at, but not part of the choice

For the three chosen strategies, whatever they show, the page or this file reports:

- the result with 10, 30 and 50 stocks in place of 20;
- the longest time it was behind the S&P 500, its worst three years against it, and its worst fall;
- the result without its five best stocks;
- how real funds that follow the same idea did against SPY since they opened, up to today: QUAL and SPHQ (quality), MTUM and SPMO (trend),
  COWZ (cash). These are real money with no missing companies.

## What this can't rule out

- Thirty-one strategies have now been tried. With that many, a t-statistic near 2 is expected from luck alone, so it takes about 3 to be
  convincing.
- The new mixes are made from strategies already known to have done well since 2017. Only the fifth check is fresh for them.
- The general history of these years was known to whoever wrote this list.
- Taxes are left out.
