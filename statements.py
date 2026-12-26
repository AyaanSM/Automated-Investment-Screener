"""Income statement, balance sheet and cash flow of one company, period by period, from its SEC filings.

Pure logic: no Streamlit, no network, no file access. The input is the tidy table that
point_in_time.tidy_facts() makes from the SEC's companyfacts JSON. statement_tables.py turns the result
into the tables on the stock page.

This is a view of the past as it is known today, so restated periods use the restated number. That is
right for reading a trend and wrong for a backtest, which must use point_in_time.snapshot().

Assumptions and known gaps:
- Companies choose their own tags. Each item tries several common ones and stays blank when none fits.
- Annual reports leave out the fourth quarter, so it is the year less the first nine months.
- Some companies, such as PepsiCo, have three quarters of 12 weeks and one of 16 or 17. They are shown as reported.
- Interest, tax and depreciation can come from another tag in one period than in the next.
- Per-share figures are adjusted for splits by finding share counts that a later filing restated.
"""

import numpy as np
import pandas as pd

import company_history as history
import point_in_time as pit

QUARTERS = 13
MAX_AGE = 550  # days; a last report older than this means the company stopped filing
MILLION = 1e6
LONGEST_QUARTER = 125  # days; 17 weeks and a little room
SAME_SPLIT = 500  # days over which later filings keep restating older periods for one split
SPLIT_MATCH = 0.004  # restated share counts are rounded, so a ratio only comes close to the split
SPLITS = sorted({n for n in range(2, 51)} | {1.5, 2.5, 1.25} | {1 / n for n in range(2, 51)})

# Totals over a period. Tags run from most to least standard.
FLOWS = {
    "operatingIncome": pit.OPERATING_INCOME,
    "costOfSales": ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
                    "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"),
    "research": ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"),
    "selling": ("SellingGeneralAndAdministrativeExpense",),
    "depreciation": ("DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
                     "DepreciationAndAmortization", "DepreciationAmortizationAndOther"),
    "interest": ("InterestExpense", "InterestExpenseNonoperating", "InterestAndDebtExpense", "InterestExpenseDebt",
                 "InterestExpenseOperating"),
    "pretax": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ),
    "tax": ("IncomeTaxExpenseBenefit",),
    "netIncome": pit.NET_INCOME,
    "commonIncome": ("NetIncomeLossAvailableToCommonStockholdersDiluted", "NetIncomeLossAvailableToCommonStockholdersBasic"),
    "netInterestIncome": ("InterestIncomeExpenseNet",),
    "operatingCash": pit.OPERATING_CASH,
    "investingCash": ("NetCashProvidedByUsedInInvestingActivities", "NetCashProvidedByUsedInInvestingActivitiesContinuingOperations"),
    "financingCash": ("NetCashProvidedByUsedInFinancingActivities", "NetCashProvidedByUsedInFinancingActivitiesContinuingOperations"),
    "stockPay": ("ShareBasedCompensation",),
    "capitalSpending": ("pooled",),
    "acquisitions": ("PaymentsToAcquireBusinessesNetOfCashAcquired", "PaymentsToAcquireBusinessesAndInterestInAffiliates",
                     "PaymentsToAcquireBusinessesGross"),
    "dividends": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock", "PaymentsOfOrdinaryDividends",
                  "PaymentsOfDividendsCommonStockAndPreferredStock"),
    "buybacks": ("PaymentsForRepurchaseOfCommonStock", "PaymentsForRepurchaseOfEquity"),
}
# Used when the total has no tag of its own. The first part has to be there, the second is added if it is.
PARTS = {
    "depreciation": ("Depreciation", "AmortizationOfIntangibleAssets"),
    "selling": ("GeneralAndAdministrativeExpense", "SellingAndMarketingExpense"),
}
CASH = ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndDueFromBanks", "Cash")
# Amounts on one day.
BALANCES = {
    "assets": ("Assets",),
    "equity": pit.EQUITY,
    "currentAssets": ("AssetsCurrent",),
    "currentLiabilities": ("LiabilitiesCurrent",),
    "cash": CASH,
    "receivables": ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent", "AccountsAndOtherReceivablesNetCurrent",
                    "AccountsNotesAndLoansReceivableNetCurrent", "AccountsReceivableNet"),
    "inventory": ("InventoryNet", "InventoryNetOfAllowancesCustomerAdvancesAndProgressBillings",
                  "InventoryFinishedGoodsNetOfReserves"),
    "property": ("PropertyPlantAndEquipmentNet",
                 "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
                 "PublicUtilitiesPropertyPlantAndEquipmentNet", "RealEstateInvestmentPropertyNet"),
    "goodwill": ("Goodwill",),
    "intangibles": ("IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet"),
    "leased": ("OperatingLeaseRightOfUseAsset",),
    "construction": ("ConstructionInProgressGross",),
    "shortInvestments": ("MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                         "AvailableForSaleSecuritiesCurrent", "DebtSecuritiesCurrent"),
    "longInvestments": ("MarketableSecuritiesNoncurrent", "LongTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent",
                        "AvailableForSaleSecuritiesNoncurrent", "EquityMethodInvestments"),
    "allInvestments": ("Investments",),
    "loans": ("FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss",
              "LoansAndLeasesReceivableNetReportedAmount", "LoansAndLeasesReceivableNetOfDeferredIncome"),
    "payables": ("AccountsPayableCurrent", "AccountsPayableTradeCurrent", "AccountsPayableAndAccruedLiabilitiesCurrent",
                 "AccountsPayableCurrentAndNoncurrent"),
    "deposits": ("Deposits",),
    "minority": ("MinorityInterest",),
}
# Paid-in capital is one line at some companies and two at others.
PAID_IN = ("CommonStocksIncludingAdditionalPaidInCapital",)
PAID_IN_PARTS = (("CommonStockValue",), ("AdditionalPaidInCapital", "AdditionalPaidInCapitalCommonStock"))
TAGS = (
    history.TAGS | {*PARTS["depreciation"], *PARTS["selling"], *PAID_IN, *PAID_IN_PARTS[0], *PAID_IN_PARTS[1]}
    | set(pit.DEBT_TAGS + pit.INTEREST + pit.BORROWING + pit.DILUTED_SHARES)
).union(*FLOWS.values(), *BALANCES.values()) - {"pooled"}
YEAR, QUARTER, LATEST = "year", "quarter", "ttm"
COLUMNS = ["kind", "periodEnd", "isBank", "revenue", *FLOWS, *BALANCES, "paidIn", "debt", "shares", "eps"]


# ---------------------------------------------------------------- reading one figure


def quarter(facts, end):
    """Total for the three months ending on the day, or NaN.

    Cash flows are reported for the year to date, and the fourth quarter isn't reported at all, so it can
    also be the difference between two totals that start on the same day.
    """
    ending = [f for f in facts if f.start is not None and abs(f.end - end) <= pit.TOLERANCE]
    for fact in ending:
        if 75 <= fact.end - fact.start <= 105:
            return fact.val
    for total in ending:
        for before in facts:
            if before.start is not None and abs(before.start - total.start) <= pit.TOLERANCE and 75 <= total.end - before.end <= 105:
                return total.val - before.val
    # Only when no ordinary quarter fits: the long quarter of a company that divides its year into 12, 12, 12 and 16 weeks.
    # It has whole weeks, unlike the first months of a company that was just formed.
    for total in ending:
        if 105 < total.end - total.start <= LONGEST_QUARTER and (total.end - total.start + 1) % 7 == 0:
            return total.val
        for before in facts:
            long = 105 < total.end - before.end <= LONGEST_QUARTER and (total.end - before.end) % 7 == 0
            if long and before.start is not None and abs(before.start - total.start) <= pit.TOLERANCE:
                return total.val - before.val
    return np.nan


def fix_fourth_quarters(known):
    """Some annual reports label the full year's figure as the last three months. Label it as the year again.

    It shows when a quarter equals the year exactly, or when a quarter's sales are above the nine months before.
    """
    fixed = {}
    for tag, facts in known.items():
        periods = [f for f in facts if f.start is not None]
        annual = {(f.end, f.val) for f in periods if 350 <= f.end - f.start <= 380 and f.val}
        nine = {f.end: f for f in periods if 255 <= f.end - f.start <= 290}
        kept = []
        for fact in facts:
            if fact.start is not None and 75 <= fact.end - fact.start <= 105:
                before = next((nine[day] for day in range(fact.start - 4, fact.start + 3) if day in nine), None)
                if before and (fact.end, fact.val) in annual:
                    continue
                if before and tag in history.REVENUE and fact.val > before.val > 0:
                    fact = fact._replace(start=before.start)
            kept.append(fact)
        fixed[tag] = kept
    return fixed


def twelve_months(facts, end):
    return pit.twelve_months_to([fact for fact in facts if fact.start is not None], end)


def _first(known, tags, end, measure):
    return next((value for tag in tags if np.isfinite(value := measure(known.get(tag, []), end))), np.nan)


def _on_day(facts, end):
    """The balance on the day itself, or on the closest day to it.

    New accounting rules are often applied to the balances of January 1, which aren't those of December 31.
    """
    match = [f for f in facts if f.start is None and abs(f.end - end) <= pit.TOLERANCE]
    return min(reversed(match), key=lambda f: abs(f.end - end)).val if match else np.nan


def _flows(known, end, measure):
    row = {name: _first(known, tags, end, measure) for name, tags in FLOWS.items()}
    for name, tags in PARTS.items():
        if np.isnan(row[name]):
            parts = [measure(known.get(tag, []), end) for tag in tags]
            row[name] = np.nansum(parts) if np.isfinite(parts[0]) else np.nan
    if np.isnan(row["pretax"]):
        # The tag for all owners' profit is the right partner for tax, so it is tried first here.
        profit = _first(known, ("ProfitLoss", "NetIncomeLoss"), end, measure)
        row["pretax"] = profit + row["tax"]
    # Some companies report spending as a negative number. As a cost it is always positive.
    for name in ("capitalSpending", "dividends", "buybacks", "interest", "depreciation"):
        row[name] = abs(row[name])
    return row


def _balances(known, end):
    row = {name: _first(known, tags, end, _on_day) for name, tags in BALANCES.items()}
    # Leases joined the balance sheet on the first day of a year, so the day before must stay blank.
    row["leased"] = next((f.val for f in known.get("OperatingLeaseRightOfUseAsset", []) if f.start is None and f.end == end), np.nan)
    row["paidIn"] = _first(known, PAID_IN, end, _on_day)
    if np.isnan(row["paidIn"]):
        parts = [_first(known, tags, end, _on_day) for tags in PAID_IN_PARTS]
        row["paidIn"] = np.nansum(parts) if np.isfinite(parts).any() else np.nan
    # Only this day's balance sheet may be used, because debt from another date wouldn't add up.
    sheet = {
        tag: [f for f in known.get(tag, []) if f.end <= end + pit.TOLERANCE and (f.start is not None or f.end >= end - pit.TOLERANCE)]
        for tag in pit.DEBT_TAGS + pit.INTEREST + pit.BORROWING
    }
    row["debt"] = pit.total_debt(sheet, pd.Timestamp.fromordinal(end), row["equity"])
    return row


# ---------------------------------------------------------------- shares and splits


def closest_split(ratio):
    """The common split that a ratio stands for, such as 4 for 4:1, or None."""
    if not np.isfinite(ratio) or ratio <= 0:
        return None
    best = min(SPLITS, key=lambda split: abs(ratio / split - 1))
    return best if abs(ratio / best - 1) <= SPLIT_MATCH else None


def find_splits(facts):
    """[(day of the first filing on the new basis, ratio)], found from restated share counts.

    After a split, filings restate the share counts of earlier periods, so the same period then appears
    with two counts. One such pair can be a correction, so at least two periods must agree.
    """
    shares = facts[facts["tag"].isin(pit.DILUTED_SHARES) & (facts["val"] > 0)].sort_values("filed", kind="stable")
    seen = {}
    for key, period in shares.groupby(["tag", "start", "end"]):
        values, filed = period["val"].to_numpy(), [day.toordinal() for day in period["filed"]]
        for i in range(1, len(values)):
            split = closest_split(values[i] / values[i - 1])
            if split:
                seen.setdefault(split, []).append((filed[i], filed[i] - filed[i - 1], key))
    found = []
    for ratio, pairs in seen.items():
        group = []
        for pair in [*sorted(pairs), (10 ** 9, 0, None)]:
            # A period restated a second time shows a second split of the same size.
            if group and (pair[0] - group[0][0] > SAME_SPLIT or pair[2] in {key for *_, key in group}):
                if len({key[1:] for *_, key in group}) >= 2:
                    found.append((group[0][1], group[0][0], ratio))
                group = []
            group.append(pair)
    # Two splits between a pair of filings show up as their product, so the closest pairs are read first.
    splits = []
    for gap, day, ratio in sorted(found):
        explained = np.prod([known for when, known in splits if day - gap < when <= day])
        if abs(ratio / explained - 1) > SPLIT_MATCH:
            splits.append((day, float(ratio / explained)))
    return sorted(splits + _split_within_year(shares, splits))


def _split_within_year(shares, found):
    """A split seen only in quarters that were restated after the annual report, or nothing.

    The year's own count is restated a year later. Until then it is compared with the first six and nine
    months of the same year, using basic shares, which hardly differ between those periods.
    """
    basic = shares[shares["tag"].eq("WeightedAverageNumberOfSharesOutstandingBasic")]
    days = (basic["end"] - basic["start"]).dt.days
    annual = basic[days.between(350, 380)].tail(1)
    if annual.empty:
        return []
    year = annual.iloc[0]
    later = basic[days.between(170, 290) & basic["start"].eq(year["start"]) & (basic["filed"] > year["filed"])]
    ratios = later["val"] / year["val"]
    split = min(SPLITS, key=lambda ratio: abs(ratios.median() / ratio - 1)) if len(later) >= 2 else 1
    close = len(later) >= 2 and (ratios / split - 1).abs().max() <= 0.04 and not 0.6 < split < 1.9
    day = later["filed"].min().toordinal() if close else None
    return [(day, float(split))] if close and all(when <= year["filed"].toordinal() for when, _ in found) else []


def _shares(known, end, measure, splits):
    """Diluted shares for the period on today's split basis."""
    for tag in pit.DILUTED_SHARES:
        for fact in reversed(known.get(tag, [])):
            days = fact.end - fact.start if fact.start is not None else 0
            right = days >= 350 if measure is history.yearly else 75 <= days <= LONGEST_QUARTER
            if abs(fact.end - end) <= pit.TOLERANCE and right and 0 < fact.val <= pit.MOST_SHARES:
                return fact.val * float(np.prod([ratio for day, ratio in splits if day > fact.filed]))
    return np.nan


# ---------------------------------------------------------------- all periods


def quarter_ends(known, fiscal_ends):
    """Day counts of the latest quarter ends, oldest first, without gaps.

    They are about 91 days apart, or 12 to 17 weeks at companies with uneven quarters.
    """
    facts = [f for tag in history.TAGS for f in known.get(tag, []) if f.start is not None and f.end - f.start <= 380]
    every = sorted({f.end for f in facts}, reverse=True)
    if not every:
        return []
    # A quarter ends a whole number of quarters away from the fiscal year end.
    def fits(end):
        away = abs(end - fiscal_ends[-1]) % (pit.YEAR / 4)
        return min(away, pit.YEAR / 4 - away) <= pit.TOLERANCE

    # With quarters of 12 and 16 weeks it doesn't. Then it shows by a year to date of whole weeks, as long as the one the
    # year before. Whole weeks tell it from a company that moved its fiscal year, as FedEx did in 2026.
    lengths = {(f.end, f.end - f.start) for f in facts if 75 <= f.end - f.start <= 290 and (f.end - f.start + 1) % 7 == 0}

    def uneven(end):
        to_date = [days for day, days in lengths if day == end and abs(end - days - fiscal_ends[-1]) <= 3]
        return any(
            abs(days - other) <= 3 and abs(end - before - pit.YEAR) <= pit.TOLERANCE for days in to_date for before, other in lengths
        )

    ends = [end for end in every if fits(end) or uneven(end)][:1]
    while ends and len(ends) < QUARTERS:
        before = [end for end in every if 80 <= ends[-1] - end <= 102] or [end for end in every if 102 < ends[-1] - end <= LONGEST_QUARTER]
        if not before:
            break
        ends.append(min(before, key=lambda end: abs(ends[-1] - end - 91)))
    return ends[::-1]


def free_cash_flow(periods):
    """Cash from operations less spending on equipment, in dollars by ticker, for the newest twelve months that have both.

    A company that doesn't report one of the two is left out.
    """
    yearly = periods[periods["kind"].isin([YEAR, LATEST])].dropna(subset=["operatingCash", "capitalSpending"])
    newest = yearly.sort_values("periodEnd", kind="stable").drop_duplicates("ticker", keep="last").set_index("ticker")
    return (newest["operatingCash"] - newest["capitalSpending"]) * MILLION


def _right_units(shares, quoted):
    """Counts filed in thousands or millions as single shares. Odd ones that remain are left blank.

    A count 100 times below today's is such a mistake if scaling it up lands near today's count.
    """
    for size in (1e3, 1e6):
        shares = shares.where(~((shares < quoted / 100) & (shares * size).between(quoted / 5, quoted * 5)), shares * size)
    middle = shares.median()
    return shares.where(shares.between(middle / 20, middle * 20))


def build(facts, today, quoted_eps=np.nan, quoted_shares=np.nan):
    """Every period of one company, oldest first, in millions of dollars. Empty without recent annual figures.

    There is a row for each fiscal year, each quarter and the latest twelve months. Balances are on the
    fiscal year rows and on the latest quarter. quoted_eps and quoted_shares are today's figures from the
    price provider, which show a split that came after the last filing.
    """
    facts = history.drop_mislabeled(facts)
    known = pit.known_on(facts, pd.Timestamp(today) + pd.Timedelta(days=1))
    known = fix_fourth_quarters(known | pit.pooled(known, pit.CAPEX))
    years = history.fiscal_year_ends(known)[::-1]
    if not years or years[-1] < pit.day(today) - MAX_AGE:
        return pd.DataFrame(columns=COLUMNS)
    splits = find_splits(facts)
    quarters = quarter_ends(known, years)
    latest = quarters[-1:] if quarters and quarters[-1] > years[-1] + pit.TOLERANCE else []

    frames = []
    for kind, ends, measure in ((YEAR, years, history.yearly), (QUARTER, quarters, quarter), (LATEST, latest, twelve_months)):
        if not ends:
            continue
        rows = []
        # One period is too little to tell total sales from a part of them, so the latest twelve months are
        # read together with the fiscal years.
        read = (lambda f, end: (history.yearly if end in years else twelve_months)(f, end)) if kind == LATEST else measure
        sales = history.revenue_series(known, years + ends if kind == LATEST else ends, read)[-len(ends):]
        for end, revenue in zip(ends, sales):
            row = {"kind": kind, "periodEnd": end, "revenue": revenue, **_flows(known, end, measure)}
            if kind == YEAR or end in latest and kind == QUARTER:
                row |= _balances(known, end)
            row["shares"] = _shares(known, end, history.yearly if kind == YEAR else quarter, splits)
            rows.append(row)
        table = pd.DataFrame(rows)
        table["shares"] = _right_units(table["shares"].astype(float), quoted_shares)
        # Banks report what they earn on loans and what they pay on deposits as one net figure.
        table["isBank"] = table["netInterestIncome"].notna() & table["revenue"].notna() & bool(
            known.get("NoninterestIncome") and known["NoninterestIncome"][-1].end >= years[-1] - pit.TOLERANCE
        )
        frames.append(table)
    out = pd.concat(frames, ignore_index=True).reindex(columns=COLUMNS)

    is_quarter = out["kind"].eq(QUARTER)
    # The fourth quarter has no share count of its own. The year's average is the closest there is.
    by_end = out[out["kind"].eq(YEAR)].set_index("periodEnd")["shares"]
    out["shares"] = out["shares"].where(out["shares"].notna() | ~is_quarter, out["periodEnd"].map(by_end))
    common = out["commonIncome"].where(out["commonIncome"].notna(), out["netIncome"])
    out["eps"] = common / out["shares"]
    late = _late_split(out, quoted_eps, quoted_shares)
    out["shares"] *= late
    out["eps"] /= late

    amounts = [column for column in COLUMNS if column not in ("kind", "periodEnd", "isBank", "eps")]
    out[amounts] = (out[amounts].astype(float) / MILLION).round(3)
    out["eps"] = out["eps"].round(4)
    out["periodEnd"] = [f"{pd.Timestamp.fromordinal(int(end)):%Y-%m-%d}" for end in out["periodEnd"]]
    return out[out[["revenue", "netIncome"]].notna().any(axis=1)].reset_index(drop=True)


def _late_split(periods, quoted_eps, quoted_shares):
    """The ratio of a split since the last filing, or 1. Both earnings and shares have to show it."""
    newest = periods[periods["kind"].eq(LATEST)]
    newest = (newest if len(newest) else periods[periods["kind"].eq(YEAR)]).iloc[-1]
    shares, earnings = quoted_shares / newest["shares"], newest["eps"] / quoted_eps if quoted_eps else np.nan
    if not (np.isfinite([shares, earnings]).all() and earnings > 0) or 0.75 < shares < 1.3:
        return 1.0
    split = min(SPLITS, key=lambda ratio: abs(shares / ratio - 1) + abs(earnings / ratio - 1))
    return split if max(abs(shares / split - 1), abs(earnings / split - 1)) <= 0.12 else 1.0
