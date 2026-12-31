"""An invented long-term method for the tests: the reference, times how much windier the mast was."""
from bohemian_wind.longterm.mcp import Hours
from bohemian_wind.models import Model, add


def by_ratio(c: Hours, seed: int):
    share = c.y.mean() / c.X[:, 0].mean()

    def speeds(hours: Hours, rng):
        return share * hours.X[:, 0]
    return speeds


add(Model("invented_longterm", "longterm", "Invented long-term method (tests)", "The reference's wind, times the mast's mean over the reference's in the hours both have.",
          "The mast's records and one reference.", "Invented for the tests: one ratio for every hour.", "Less than a second.", "MIT (part of the tests)", "tests/invented_models/longterm_by_ratio.py",
          version=lambda: "1", adapter=by_ratio, more={"refuses": "Below 30 shared days, or when the reference runs against the mast.", "needs_days": 30}))
