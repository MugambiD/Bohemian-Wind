"""The economics' entries in the model catalogue."""
from __future__ import annotations

from .. import models

_MIT = "MIT (part of Bohemian Wind)"
_V1 = lambda: "1"      # noqa: E731

models.register(models.Model(
    "cash_flow", "economics", "Yearly cash flow before tax and debt",
    "Whole years, money at the end of each; present values at the end of construction; the cost of energy as the one price that just earns the return; every rate of return is looked for.",
    "The user's cost table, the net energy of a normal year, a life, a return, and as asked: tariffs, ageing, construction years, inflation, curtailment.",
    "One energy a year; costs and prices as typed, none checked. Tax and a loan only as an illustration. Not a financial model for a lender, and not for financing decisions.",
    "Instant.", _MIT, "bohemian_wind/economics/cashflow.py", label="Calculation-verified", evidence_ref="docs/methods/cash-flow.md",
    evidence="Closed forms; the worked examples of NREL's manual (Short, Packey and Holt, 1995); the six projects of NREL's Cost of Wind Energy Review, 2024 edition; NREL's finance model SAM year by "
             "year on an invented wind farm. The costs and the energy a user types are not part of it.", version=_V1))
