"""Option strategies in plain words, and what each one earns or loses in a small example.

Pure logic: no Streamlit, no network, no file access.

Every example uses the same made-up share: it costs 100, its price swings 30% a year, and the options end in 45 days. The
option prices come from the Black-Scholes formula, so they fit together, but they are nobody's real quotes. Fees, taxes,
dividends and early exercise are left out. For strategies with two end dates, the result is on the day the first option
ends, with the later one priced by the same formula.
"""

import math
from typing import NamedTuple

import numpy as np

PRICE, SWING, RATE = 100.0, 0.30, 0.04
DAYS, LATER = 45, 135  # until the options end, and the later ones in a strategy with two dates
SHARES = 100  # in one contract
SHARE, CALL, PUT = "share", "call", "put"
BUY, SELL = 1, -1
UNLIMITED = math.inf

RISE, FALL, CALM, MOVE, OWN = "It will rise", "It will fall", "It will stay calm", "It will move a lot", "I own the shares"
VIEWS = {
    RISE: "Ways to gain if the price goes up.",
    FALL: "Ways to gain if the price goes down.",
    CALM: "Ways to earn while the price stays about where it is.",
    MOVE: "Ways to gain from a large move, whichever way it goes.",
    OWN: "Ways to earn more from shares you hold, or to protect them.",
}
EASY, MEDIUM, HARD = "Beginner", "Some experience", "Advanced"


class Leg(NamedTuple):
    side: int
    kind: str
    strike: float = 0.0
    count: int = 1
    days: int = DAYS


class Strategy(NamedTuple):
    name: str
    view: str
    level: str
    what: str  # what you do, in one sentence
    when: str  # when people use it
    watch: str  # what goes wrong
    legs: tuple
    also: str = ""  # other names people search for


STRATEGIES = {
    "long-call": Strategy(
        "Buy a call", RISE, EASY, "Pay a small amount for the right to buy the share at a fixed price.",
        "You expect a clear rise soon and want to risk less than buying the shares.",
        "If the share doesn't rise enough in time, you lose everything you paid.", (Leg(BUY, CALL, 100),), "Long call"),
    "bull-call-spread": Strategy(
        "Bull call spread", RISE, MEDIUM, "Buy a call, and sell another with a higher strike to make it cheaper.",
        "You expect a moderate rise, not a huge one.", "Your gain stops at the higher strike, however far the share climbs.",
        (Leg(BUY, CALL, 100), Leg(SELL, CALL, 110)), "Debit spread, vertical spread"),
    "cash-secured-put": Strategy(
        "Cash-secured put", RISE, EASY, "Get paid for promising to buy the share at a lower price, with the cash set aside.",
        "You would gladly own the share, but only at a lower price.",
        "If the share crashes, you still have to buy it at the price you promised.", (Leg(SELL, PUT, 95),), "Short put, sell a put, wheel strategy"),
    "bull-put-spread": Strategy(
        "Bull put spread", RISE, MEDIUM, "Sell a put, and buy another with a lower strike as insurance.",
        "You think the share will hold steady or rise a little.", "The most you can lose is larger than the most you can earn.",
        (Leg(SELL, PUT, 95), Leg(BUY, PUT, 90)), "Credit spread, put credit spread"),
    "diagonal": Strategy(
        "Poor man's covered call", RISE, HARD, "Buy a long-dated call that acts like the share, and sell short-dated calls against it.",
        "You want the income of a covered call without paying for 100 shares.", "A sharp fall can wipe out most of what the long call cost.",
        (Leg(BUY, CALL, 80, 1, LATER), Leg(SELL, CALL, 110)), "Diagonal spread, LEAPS"),
    "long-put": Strategy(
        "Buy a put", FALL, EASY, "Pay a small amount for the right to sell the share at a fixed price.",
        "You expect a clear fall soon.", "If the share doesn't fall enough in time, you lose everything you paid.", (Leg(BUY, PUT, 100),), "Long put"),
    "bear-put-spread": Strategy(
        "Bear put spread", FALL, MEDIUM, "Buy a put, and sell another with a lower strike to make it cheaper.",
        "You expect a moderate fall, not a crash.", "Your gain stops at the lower strike, however far the share drops.",
        (Leg(BUY, PUT, 100), Leg(SELL, PUT, 90)), "Debit spread, vertical spread"),
    "bear-call-spread": Strategy(
        "Bear call spread", FALL, MEDIUM, "Sell a call, and buy another with a higher strike as insurance.",
        "You think the share will hold steady or slip a little.", "The most you can lose is larger than the most you can earn.",
        (Leg(SELL, CALL, 105), Leg(BUY, CALL, 110)), "Credit spread, call credit spread"),
    "naked-call": Strategy(
        "Sell a call without shares", FALL, HARD, "Get paid for promising to sell shares that you don't own.",
        "Professionals use it when they are sure a share won't rise.", "There is no limit to what you can lose. A bear call spread does the same with a limit.",
        (Leg(SELL, CALL, 110),), "Naked call, uncovered call, short call"),
    "iron-condor": Strategy(
        "Iron condor", CALM, MEDIUM, "Sell a put below and a call above the price, and buy insurance further out on both sides.",
        "You expect the share to stay inside a range.", "One big move either way can cost more than several quiet months earn.",
        (Leg(BUY, PUT, 85), Leg(SELL, PUT, 90), Leg(SELL, CALL, 110), Leg(BUY, CALL, 115))),
    "iron-butterfly": Strategy(
        "Iron butterfly", CALM, HARD, "Sell a call and a put at today's price, and buy insurance on both sides.",
        "You expect the share to end almost exactly where it is now.", "The full gain needs one exact price, so expect less.",
        (Leg(BUY, PUT, 90), Leg(SELL, PUT, 100), Leg(SELL, CALL, 100), Leg(BUY, CALL, 110)), "Iron fly"),
    "butterfly": Strategy(
        "Call butterfly", CALM, MEDIUM, "Buy one lower call and one higher call, and sell two in the middle.",
        "You expect the share to end near one price and want to risk little.", "You lose what you paid if the share ends far from the middle.",
        (Leg(BUY, CALL, 90), Leg(SELL, CALL, 100, 2), Leg(BUY, CALL, 110)), "Long butterfly"),
    "calendar": Strategy(
        "Calendar spread", CALM, HARD, "Sell an option that ends soon, and buy the same one with a later date.",
        "You expect calm now, and perhaps a move later.", "A big move either way hurts, and so does a drop in how much the market expects the price to swing.",
        (Leg(SELL, CALL, 100), Leg(BUY, CALL, 100, 1, LATER)), "Time spread, horizontal spread"),
    "short-strangle": Strategy(
        "Short strangle", CALM, HARD, "Sell a put below and a call above the price, with no insurance.",
        "Professionals use it when they expect a long quiet spell.", "There is no limit to what you can lose. An iron condor does the same with a limit.",
        (Leg(SELL, PUT, 90), Leg(SELL, CALL, 110))),
    "short-straddle": Strategy(
        "Short straddle", CALM, HARD, "Sell a call and a put at today's price, with no insurance.",
        "Professionals use it when they expect the price to barely move.", "There is no limit to what you can lose. An iron butterfly does the same with a limit.",
        (Leg(SELL, PUT, 100), Leg(SELL, CALL, 100))),
    "long-straddle": Strategy(
        "Long straddle", MOVE, MEDIUM, "Buy a call and a put at today's price.",
        "Big news is coming, such as results, and you don't know which way it will go.",
        "Options cost more before big news, so even a fair-sized move can lose money.", (Leg(BUY, PUT, 100), Leg(BUY, CALL, 100))),
    "long-strangle": Strategy(
        "Long strangle", MOVE, MEDIUM, "Buy a put below and a call above the price.",
        "You expect a very large move and want to pay less than for a straddle.", "It needs a bigger move than a straddle, so it loses more often.",
        (Leg(BUY, PUT, 90), Leg(BUY, CALL, 110))),
    "reverse-iron-condor": Strategy(
        "Reverse iron condor", MOVE, HARD, "Buy a put below and a call above the price, and sell others further out to pay for part of it.",
        "You expect a move, and want to pay less for it.", "Your gain is capped, and you lose what you paid if the price stays put.",
        (Leg(SELL, PUT, 85), Leg(BUY, PUT, 95), Leg(BUY, CALL, 105), Leg(SELL, CALL, 115)), "Long iron condor"),
    "covered-call": Strategy(
        "Covered call", OWN, EASY, "Get paid for promising to sell the shares you own at a higher price.",
        "You own at least 100 shares and expect them to stay flat or rise slowly.",
        "If the share jumps, you miss everything above the strike. If it falls, you keep the loss.", (Leg(BUY, SHARE), Leg(SELL, CALL, 105)), "Buy-write, wheel strategy"),
    "protective-put": Strategy(
        "Protective put", OWN, EASY, "Buy a put on shares you own, like insurance.",
        "You want to keep your shares but fear a sharp fall.", "The insurance costs money every time, and usually ends unused.",
        (Leg(BUY, SHARE), Leg(BUY, PUT, 95)), "Married put, hedge"),
    "collar": Strategy(
        "Collar", OWN, MEDIUM, "Buy a put to limit a fall, and pay for it by selling a call.",
        "You have a good gain on your shares and want to protect it cheaply.", "You give up any rise above the higher strike.",
        (Leg(BUY, SHARE), Leg(BUY, PUT, 95), Leg(SELL, CALL, 106)), "Hedge"),
}

TERMS = [
    ("Call", "The right to buy a share at a fixed price until a set date"),
    ("Put", "The right to sell a share at a fixed price until a set date"),
    ("Strike", "That fixed price"),
    ("Premium", "What the option costs. The buyer pays it and the seller keeps it, whatever happens"),
    ("Expiry", "The last day of the option. After it, the option is worth nothing"),
    ("Break-even", "The share price at which you neither gain nor lose"),
]


def _odds(x):
    return 0.5 * (1 + np.vectorize(math.erf)(np.asarray(x, dtype=float) / math.sqrt(2)))


def option_value(kind, price, strike, days):
    """What an option is worth, by the Black-Scholes formula. price can be an array."""
    price = np.asarray(price, dtype=float)
    if days <= 0:
        return np.maximum(price - strike, 0) if kind == CALL else np.maximum(strike - price, 0)
    years = days / 365
    spread = SWING * math.sqrt(years)
    with np.errstate(divide="ignore"):
        first = (np.log(price / strike) + (RATE + SWING ** 2 / 2) * years) / spread
    call = price * _odds(first) - strike * math.exp(-RATE * years) * _odds(first - spread)
    return call if kind == CALL else call - price + strike * math.exp(-RATE * years)


def cost(leg):
    """What one share's worth of a leg costs today, to the nearest ten cents."""
    return PRICE if leg.kind == SHARE else round(float(option_value(leg.kind, PRICE, leg.strike, leg.days)), 1)


def premium(strategy):
    """Per share: what is paid for the options (below zero) or received for them (above)."""
    return round(-sum(leg.side * leg.count * cost(leg) for leg in strategy.legs if leg.kind != SHARE), 2)


def result(strategy, price):
    """The gain or loss per share on the day the first options end, for one or many share prices."""
    price = np.asarray(price, dtype=float)
    total = np.zeros_like(price)
    for leg in strategy.legs:
        worth = price if leg.kind == SHARE else option_value(leg.kind, price, leg.strike, leg.days - DAYS)
        total = total + leg.side * leg.count * (worth - cost(leg))
    return total


class Outcome(NamedTuple):
    gain: float  # the most per share, or UNLIMITED
    loss: float  # the most, as a positive number, or UNLIMITED
    even: tuple  # the share prices where it turns


def outcome(strategy):
    prices = np.round(np.arange(0.01, 4 * PRICE, 0.01), 2)
    results = result(strategy, prices)
    calls = sum(leg.side * leg.count for leg in strategy.legs if leg.kind in (CALL, SHARE))
    turns = np.flatnonzero(np.diff(np.sign(np.round(results, 6))) != 0)
    even = []
    for i in turns:
        point = round(float(prices[i] if abs(results[i]) < abs(results[i + 1]) else prices[i + 1]), 1)
        if point not in even:
            even.append(point)
    return Outcome(UNLIMITED if calls > 0 else round(float(results.max()), 1), UNLIMITED if calls < 0 else round(float(-results.min()), 1), tuple(even))


def describe(leg):
    """A leg in words, such as Buy 1 call, strike 100."""
    verb = "Buy" if leg.side == BUY else "Sell"
    return f"{verb} or hold {SHARES} shares" if leg.kind == SHARE else f"{verb} {leg.count} {leg.kind}{'s' if leg.count > 1 else ''}"


def by_view(view=None):
    order = [EASY, MEDIUM, HARD]
    return sorted((key for key, item in STRATEGIES.items() if view in (None, item.view)), key=lambda key: order.index(STRATEGIES[key].level))
