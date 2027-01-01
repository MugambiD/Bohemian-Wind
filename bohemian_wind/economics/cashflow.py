"""The yearly cash flow of a wind farm before tax and debt: what comes in, what goes out, and what follows from it.

Time runs in whole years. Year 0 is the last year of construction and years 1 to N are the years of operation; money
moves at the end of its year. Present values stand at the end of year 0, when operation starts. Earlier spending is
carried forward to it.

  energy         normal year x (1 - ageing)^(year - 1) x the share reached in the first years x (1 - curtailment)
  real terms     every amount in money of the price year, with a return above inflation (how the program starts)
  nominal terms  every amount in money of its own year, with a return that holds inflation. The same project gives the
                 same answer both ways when 1 + nominal = (1 + real) (1 + inflation)
  cost of energy the one price for every MWh of the whole life, rising with inflation, at which the present value of
                 the project is zero. With no ageing, replacements or end it is the formula of energy/cost.py
  break-even     the contract's tariff at which it is zero, given its own rise and what the energy earns after it
  return (IRR)   the rate at which the present value is zero. Flows that change sign more than once can have several
                 such rates or none: all are looked for, and no single one is made up

The effect of tax and a loan can be shown, when asked for: an illustration with one tax rate, one loan and one way of
writing off the capital. It is not a financing model.

Sources: W. Short, D. J. Packey and T. Holt, A Manual for the Economic Evaluation of Energy Efficiency and Renewable
Energy Technologies, NREL/TP-462-5173, 1995.

[COMPLIANCE] A developer's comparison of options from the user's own figures. Not a financial model for a lender, and not
for financing decisions.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .costs import Bill

REAL, NOMINAL = "real", "nominal"
LOW_RATE, HIGH_RATE = -0.90, 10.0          # where a return is looked for: -90 % to 1,000 % a year


class CashflowError(ValueError):
    """A problem in the inputs that the user can put right."""


@dataclass
class Case:
    """Everything beside the costs. Money in money of the price year. Energy, prices, ageing and curtailment may be arrays,
    one value a draw."""
    energy_mwh: object                     # a normal year, after every loss
    life: int = 25
    rate_pct: float = 8.0                  # the return asked for: above inflation in real terms, with it in nominal terms
    terms: str = REAL
    inflation_pct: float | None = None
    tariff: object = None
    tariff_years: int | None = None        # how long the tariff is paid; None: the whole life
    after: object = None                   # the price of the energy after that; it rises with inflation
    schedule: dict | None = None           # {year of operation: tariff}, in place of one tariff
    tariff_rise_pct: float | None = None   # the tariff's own yearly rise from the price year on; None: with inflation
    ageing_pct: float = 0.0
    first_years: tuple = ()                # the share of a normal year's energy reached in years 1, 2, ...
    curtailment_pct: float = 0.0
    build: tuple = (1.0,)                  # the share of the capital spent in each year of construction; the last is year 0
    running_rise_pct: float = 0.0          # yearly rise of the running costs above inflation, from year 1 on
    price_year: int | None = None
    start_year: int | None = None          # the calendar year of year 1; with the price year it dates the inflation

    def check(self) -> None:
        if self.terms not in (REAL, NOMINAL):
            raise CashflowError("The terms are 'real' or 'nominal'.")
        if self.terms == NOMINAL and self.inflation_pct is None:
            raise CashflowError("Nominal terms need a yearly inflation: type one. The program assumes none.")
        if int(self.life) != self.life or not 1 <= self.life <= 60:
            raise CashflowError("The life must be a whole number of years, from 1 to 60.")
        if not self.build or min(self.build) < 0 or abs(sum(self.build) - 1.0) > 1e-6:
            raise CashflowError("The shares of the capital spent in each year of construction must add up to 100 %.")
        if len(self.first_years) > self.life or any(not 0 <= f <= 1.5 for f in self.first_years):
            raise CashflowError("The energy of the first years is given in per cent of a normal year, one figure a year.")
        if self.schedule is not None and self.tariff is not None:
            raise CashflowError("Give one tariff or a table of tariffs, not both.")
        if self.schedule:
            gap = [y for y in range(1, min(max(self.schedule), int(self.life)) + 1) if y not in self.schedule]
            if gap or min(self.schedule) < 1:
                raise CashflowError(f"The table of tariffs has no price for year {gap[0] if gap else 1} of operation, or starts before year 1.")
        if (self.tariff is not None or self.schedule) and self.contract < self.life and self.after is None:
            raise CashflowError(f"The tariff ends after {self.contract} of {self.life} years. Give the price of the energy after it, or 0 when it earns nothing.")
        if (self.start_year is None) != (self.price_year is None) and self.start_year is not None and self.inflation_pct:
            raise CashflowError("With a first year of operation and an inflation, the cost table must say its price year.")

    @property
    def contract(self) -> int:
        n = max(self.schedule) if self.schedule else self.tariff_years
        return int(self.life if n is None else min(n, self.life))

    @property
    def paid(self) -> bool:
        return self.tariff is not None or bool(self.schedule)

    @property
    def lag(self) -> int:
        """Years from the price year to year 0."""
        return self.start_year - 1 - self.price_year if self.start_year is not None and self.price_year is not None else 0


@dataclass
class Flow:
    """Every year of the project in the terms chosen. Arrays end with the years."""
    year: np.ndarray
    energy: np.ndarray
    capital: np.ndarray
    fixed: np.ndarray
    variable: np.ndarray
    shared: np.ndarray                     # the running costs that are a share of the revenue
    replacement: np.ndarray
    end: np.ndarray
    residual: np.ndarray
    revenue: np.ndarray
    share: np.ndarray                      # that share itself, by year
    discount: np.ndarray                   # what one unit in that year is worth at the end of year 0
    price_money: np.ndarray                # one unit of price-year money, in the terms chosen
    level_money: np.ndarray                # one unit of the day's money, in the terms chosen
    tariff_money: np.ndarray               # one unit of the tariff as typed, with its rise, in the terms chosen
    contract: np.ndarray                   # 1 while the tariff is paid

    @property
    def cost(self) -> np.ndarray:
        """Every cost but the share of the revenue, less what is sold at the end."""
        return self.capital + self.fixed + self.variable + self.replacement + self.end - self.residual

    @property
    def net(self) -> np.ndarray:
        return self.revenue - self.shared - self.cost


def _by_year(v, row: np.ndarray) -> np.ndarray:
    """A figure (or one for each draw) times a value a year."""
    v = np.asarray(v, dtype=float)
    return v[..., None] * row if v.ndim else float(v) * row


def flows(bill: Bill, c: Case) -> Flow:
    c.check()
    n = int(c.life)
    late = [y for y in bill.replacements if y > n]
    if late:
        raise CashflowError(f"A replacement falls in year {min(late)}, after the {n} years of the life. Change its year or the life.")
    first = min([1 - len(c.build)] + list(bill.spent))
    t = np.arange(first, n + 1)
    on = (t >= 1).astype(float)
    i = (c.inflation_pct or 0.0) / 100.0
    inflation = (1.0 + i) ** (t + c.lag)
    rise = inflation if c.tariff_rise_pct is None else (1.0 + c.tariff_rise_pct / 100.0) ** (t + c.lag)
    unit = inflation if c.terms == REAL else np.ones(t.size)                 # what the flows of the day are divided by
    price_money = inflation / unit
    op = np.maximum(t, 1)
    each = lambda v: np.asarray(v, dtype=float)[..., None] / 100.0      # noqa: E731  (a per cent, or one for each draw)
    made = on * (1.0 - each(c.ageing_pct)) ** (op - 1) * (1.0 - each(c.curtailment_pct))
    for k, f in enumerate(c.first_years, 1):
        made[..., t == k] *= f
    energy = _by_year(c.energy_mwh, made)
    cap = _by_year(bill.phased, np.array([c.build[int(y) - 1 + len(c.build)] if 1 - len(c.build) <= y <= 0 else 0.0 for y in t]) * price_money)
    for y, v in bill.spent.items():
        cap = cap + _by_year(v, (t == y) * price_money)
    grow = on * (1.0 + c.running_rise_pct / 100.0) ** (op - 1) * price_money
    span = lambda a, b: ((t >= a) & (t <= (b or n))).astype(float)      # noqa: E731
    fixed, var, share, repl = (np.zeros(t.size) for _ in range(4))
    for a, b, v in bill.yearly:
        fixed = fixed + _by_year(v, span(a, b) * grow)
    for a, b, v in bill.per_mwh:
        var = var + _by_year(v, span(a, b) * grow) * energy
    for a, b, v in bill.share:
        share = share + _by_year(v, span(a, b))
    if np.any(share >= 1.0):
        raise CashflowError("The costs given as a share of the revenue come to the whole of it or more.")
    for y, v in bill.replacements.items():
        repl = repl + _by_year(v, (t == y) * price_money)
    last = (t == n) * price_money
    contract = ((t >= 1) & (t <= c.contract)).astype(float)
    tariff_money = rise / unit
    if c.schedule:
        paid = np.array([c.schedule.get(int(y), 0.0) for y in t]) * contract * tariff_money
    else:
        paid = _by_year(c.tariff if c.tariff is not None else 0.0, contract * tariff_money)
    if c.after is not None:
        paid = paid + _by_year(c.after, (t > c.contract) * price_money)
    revenue = energy * paid
    return Flow(t, energy, cap, fixed, var, revenue * share, repl, _by_year(bill.end, last), _by_year(bill.residual, last), revenue, share,
                (1.0 + c.rate_pct / 100.0) ** (-t.astype(float)), price_money, 1.0 / unit, tariff_money, contract)


def split(f: Flow) -> list:
    """What the cost of energy is made of, per MWh: [(name, money)]. The parts add up to it."""
    pv = lambda x: float(np.sum(x * f.discount))      # noqa: E731
    whole, kept = pv(f.energy * f.price_money), pv(f.energy * (1.0 - f.share) * f.price_money)
    price = pv(f.cost) / kept
    return [("Capital cost", pv(f.capital) / whole), ("Yearly cost, fixed", pv(f.fixed) / whole), ("Yearly cost, per MWh", pv(f.variable) / whole),
            ("Costs that are a share of the revenue", price * (1.0 - kept / whole)), ("Replacements", pv(f.replacement) / whole), ("The end, less what is sold", pv(f.end - f.residual) / whole)]


def measures(f: Flow, c: Case) -> dict:
    """Present values and the prices that follow. Works on one case and on many draws alike."""
    d = f.discount
    pv = lambda x: np.sum(np.asarray(x) * d, axis=-1)      # noqa: E731
    cost = pv(f.cost)
    kept = f.energy * (1.0 - f.share)                                       # the energy whose price stays with the project
    if np.any(pv(kept) <= 0):
        raise CashflowError("There is no energy to sell.")
    out = {"pv_cost": cost, "cost_of_energy": cost / pv(kept * f.price_money), "cost_of_energy_level": cost / pv(kept * f.level_money),
           "pv_capital": pv(f.capital), "pv_running": pv(f.fixed + f.variable), "pv_replacement": pv(f.replacement), "pv_end": pv(f.end - f.residual),
           "npv": None, "break_even_tariff": None}
    after = pv(np.where(f.contract > 0, 0.0, f.revenue - f.shared))
    out["break_even_tariff"] = (cost - after) / pv(kept * f.contract * f.tariff_money)
    if c.paid:
        out["npv"] = pv(f.net)
        if c.schedule:
            out["break_even_tariff"], out["schedule_times"] = None, (cost - after) / pv((f.revenue - f.shared) * f.contract)
    return out


# ---------- rates of return and paybacks ----------

def _nothing(f, a: float, b: float) -> float:
    """Where f goes through nothing between a and b, halved until no number lies between: the first page shows a return, and a library that is
    loaded for one root would make every start of the program slower."""
    up = f(b) > 0
    while a < (m := (a + b) / 2) < b:
        a, b = (a, m) if (f(m) > 0) == up else (m, b)
    return a if abs(f(a)) < abs(f(b)) else b


def rates(cash) -> list:
    """Every yearly rate between -90 % and 1,000 % at which the flows are worth nothing, in per cent."""
    cash = np.trim_zeros(np.asarray(cash, dtype=float))
    if cash.size < 2 or not (cash.min() < 0 < cash.max()):
        return []
    k = np.arange(cash.size) - cash.size / 2.0                              # centred, so that no power runs away
    worth = lambda g: float(np.sum(cash * np.exp(-g * k)))      # noqa: E731
    g = np.linspace(np.log1p(LOW_RATE), np.log1p(HIGH_RATE), 4001)
    v = np.exp(-np.outer(g, k)) @ cash
    found = [float(x) for x in g[v == 0.0]]
    for j in np.nonzero(v[:-1] * v[1:] < 0)[0]:
        found.append(_nothing(worth, float(g[j]), float(g[j + 1])))
    for j in range(1, g.size - 1):                                          # two rates closer together than the grid
        if v[j - 1] * v[j] > 0 and v[j] * v[j + 1] > 0 and abs(v[j]) < abs(v[j - 1]) and abs(v[j]) < abs(v[j + 1]):
            from scipy.optimize import minimize_scalar  # noqa: PLC0415
            s = np.sign(v[j])
            low = minimize_scalar(lambda x: s * worth(x), bounds=(g[j - 1], g[j + 1]), method="bounded", options={"xatol": 1e-12})      # noqa: B023
            if s * worth(low.x) < 0:
                found += [_nothing(worth, float(g[j - 1]), float(low.x)), _nothing(worth, float(low.x), float(g[j + 1]))]
    return sorted(100.0 * float(np.expm1(x)) for x in found)


def irr(cash) -> dict:
    """The return of yearly flows: {"irr_pct": the one rate or None, "rates": every rate found, "why": words when there is none or a choice}."""
    cash = np.asarray(cash, dtype=float)
    r = rates(cash)
    total = float(cash.sum())
    if not r:
        return {"irr_pct": None, "rates": r, "why": "no rate brings the flows to nothing: " + ("they never come back above what was spent" if total < 0 else "nothing is spent before the income starts")}
    if len(r) == 1:
        return {"irr_pct": r[0], "rates": r, "why": "" if r[0] >= 0 else "the project gives back less than it costs"}
    above = [x for x in r if x > 0]
    if len(above) == 1 and total > 0:
        return {"irr_pct": above[0], "rates": r, "why": f"a second rate, {min(r):.1f} %, solves the same sum because money is spent at the end as well: it says nothing about the return"}
    return {"irr_pct": None, "rates": r, "why": f"{len(r)} rates bring the flows to nothing ({', '.join(f'{x:.1f} %' for x in r)}), so there is no single return: use the present value or the modified return"}


def mirr(cash, finance_pct: float, reinvest_pct: float) -> float | None:
    """The modified return, in per cent: what is spent is brought back to the first year at one rate, what comes in is
    carried to the last year at another, and one rate joins the two."""
    cash = np.trim_zeros(np.asarray(cash, dtype=float))
    n = cash.size - 1
    k = np.arange(n + 1)
    out = -float(np.sum(np.minimum(cash, 0.0) * (1.0 + finance_pct / 100.0) ** (-k)))
    back = float(np.sum(np.maximum(cash, 0.0) * (1.0 + reinvest_pct / 100.0) ** (n - k)))
    return 100.0 * ((back / out) ** (1.0 / n) - 1.0) if out > 0 and back > 0 else None


def payback(year, cash, discount=None) -> dict:
    """Years of operation until everything spent has come back, with the last year in part; whether the sum falls below
    zero again later (a replacement, the end)."""
    cash = np.asarray(cash, dtype=float) * (1.0 if discount is None else discount)
    total = np.cumsum(cash)
    at = [j for j in range(1, cash.size) if total[j] >= -1e-9 * np.abs(cash).max() and total[j - 1] < 0]
    if not at:
        return {"years": None, "below_again": False}
    j = at[0]
    return {"years": float(year[j - 1] + min(1.0, -total[j - 1] / cash[j])), "below_again": bool(np.any(total[j:] < -1e-9 * np.abs(cash).max()))}


# ---------- an illustration of tax and a loan ----------

ILLUSTRATION = "An illustration of the effect of tax and a loan, not a financing model."
STRAIGHT, DECLINING = "straight line", "declining"


@dataclass
class Finance:
    tax_pct: float = 0.0
    writing_off: str = STRAIGHT
    writing_off_years: int = 20
    loan_share_pct: float = 0.0
    loan_rate_pct: float = 0.0
    loan_years: int = 12


def written_off(base: float, years: int, method: str, life: int) -> np.ndarray:
    """What is written off in each year of operation. Declining: twice the straight line's share of what is left, and the
    straight line over the years left once that is more. What is left at the end of the life goes in its last year."""
    out, left = np.zeros(life), float(base)
    for y in range(min(years, life)):
        d = base / years if method == STRAIGHT else max(2.0 / years * left, left / (years - y))
        out[y] = min(d, left)
        left -= out[y]
    out[-1] += left
    return out


def illustrate(f: Flow, c: Case, x: Finance) -> dict:
    """The same project after one tax and with one loan. Tax and loans live in money of the day, so the sums are made in
    it and brought back to the terms chosen. Losses are carried forward without limit; interest during construction is
    added to the loan; the loan is paid back in equal yearly sums."""
    if not c.paid:
        raise CashflowError("The effect of tax and a loan needs a tariff.")
    if x.writing_off not in (STRAIGHT, DECLINING) or not 0 <= x.tax_pct < 100 or not 0 <= x.loan_share_pct < 100 or x.loan_rate_pct < 0 or (x.loan_share_pct > 0 and not 1 <= x.loan_years <= c.life) or not 1 <= x.writing_off_years <= 60:
        raise CashflowError("Check the tax and the loan: rates below 100 %, a loan no longer than the life, a writing-off from 1 to 60 years.")
    day = lambda v: np.asarray(v, dtype=float) / f.level_money      # noqa: E731  (to money of the day)
    t, n, op = f.year, int(c.life), f.year >= 1
    net, cap = day(f.net), day(f.capital)
    before = net[op]                                                        # the years of operation, before tax and debt
    off = written_off(float(cap.sum()), int(x.writing_off_years), x.writing_off, n)
    q = x.loan_rate_pct / 100.0
    drawn = x.loan_share_pct / 100.0 * cap
    owed = float(np.sum(drawn * (1.0 + q) ** (-t.astype(float))))
    m = min(int(x.loan_years), n)
    due = owed * (q / (1.0 - (1.0 + q) ** -m) if q > 0 else 1.0 / m)
    interest, service, left = np.zeros(n), np.zeros(n), owed
    for y in range(m):
        interest[y], service[y] = left * q, due
        left -= due - interest[y]

    def taxes(costs_of_debt) -> np.ndarray:
        out, lost = np.zeros(n), 0.0
        for y in range(n):
            gain = before[y] - off[y] - costs_of_debt[y]
            used = min(max(gain, 0.0), lost)
            lost = lost - used + max(-gain, 0.0)
            out[y] = x.tax_pct / 100.0 * max(gain - used, 0.0)
        return out
    tax_alone, tax = taxes(np.zeros(n)), taxes(interest)
    alone, own = net.copy(), net + drawn
    alone[op] -= tax_alone
    own[op] -= tax + service
    alone, own = alone * f.level_money, own * f.level_money
    cover, cover_before = ((before[:m] - w) / due if due > 0 else np.array([]) for w in (tax[:m], 0.0))
    return {"words": ILLUSTRATION, "after_tax": alone, "after_tax_npv": float(np.sum(alone * f.discount)), "after_tax_irr": irr(alone), "own_money": own, "own_money_irr": irr(own),
            "tax": tax, "written_off": off, "interest": interest, "service": service, "loan": owed, "loan_left": left, "cover": cover,
            "least_cover_before_tax": float(cover_before.min()) if cover.size else None,
            "least_cover": float(cover.min()) if cover.size else None, "mean_cover": float(cover.mean()) if cover.size else None}
