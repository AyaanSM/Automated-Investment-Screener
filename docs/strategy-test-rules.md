# Rules for testing new strategies

Written on 2026-12-25, before any of the tests below were run. Nothing here may change after the results are seen.

## The question

Which simple strategies would have beaten the S&P 500 (the SPY fund, dividends included) after costs?

## What is tested

Twelve strategies: the app's four, and eight built from ideas published before most of the test period. Each ranks the
members of the S&P 500 as it stood on the day, using only numbers filed by then. "Trend" is the return over the past
twelve months, leaving out the latest month.

| Strategy | Must pass | Ranked by | Idea from |
|---|---|---|---|
| Trend | | Trend | Jegadeesh and Titman, 1993 |
| Quality and trend | Positive free cash flow | Half quality, half trend | Asness, Frazzini and Pedersen, 2013 |
| Value and trend | Positive free cash flow | Half value, half trend | Asness, Moskowitz and Pedersen, 2013 |
| Quality and value | Positive free cash flow | Half quality, half value | Greenblatt, 2005 |
| Steady trend | | Half low risk, half trend | Blitz and van Vliet, 2007 |
| All five | | A fifth each: value, quality, growth, low risk, trend | Combining known factors |
| Growing winners | Return on equity 15%+, sales growth 10%+, positive free cash flow | Trend | O'Neil, 1988 |
| Quality only | Positive free cash flow | Quality | Novy-Marx, 2013 |

Each holds its top 20 in equal amounts and starts over every quarter, trading at the next day's close.

## The two periods

- **First period:** from the first quarter end at which at least 80% of index members have usable data, to the end of 2018.
- **Second period:** from the end of 2018 to today. It decides whether a lead in the first period held up.

## What a strategy must do to be added as having beaten the S&P 500

1. Return more a year than SPY in the first period, after 0.10% of every trade in costs.
2. Do so again in the second period.
3. Stay ahead over both periods together with costs doubled to 0.20%, and after taking off an allowance for missing
   companies. The allowance is how much our equal-weight index beats RSP, a real fund that owns the S&P 500 in equal
   amounts, with its 0.20% yearly fee added back.
4. Stay ahead over both periods together when it trades one month or two months later in each quarter.

All twelve results are published, whether they pass or not. No weights, limits or dates are tuned afterwards.

## What this can't rule out

- Twelve tries give luck twelve chances. The page must say whether each lead is larger than luck usually explains.
- The ideas are old, but whoever picked them in 2026 already knew roughly which styles had done well.
- Taxes are left out, and strategies that trade a lot would owe more of them.

---

## Results

Added after the tests, on 2026-12-25. Nothing above this line was changed. The coverage rule set the first test date to
March 31, 2017. One strategy of twelve passed all four checks: **Quality only**, called Quality Leaders in the app, with
15.6% a year against 14.3% for SPY. Its t-statistic is 0.6, so luck could explain the lead. Trend was ahead in both
periods and failed the third check. Every number is in data/strategy_results.csv and on the Backtest page.
