"""An invented learned method for the tests: the mean of the thirty most similar rows. It takes part wherever the program learns from a table."""
from scipy.spatial import cKDTree

from bohemian_wind.models import Model, add


def nearest(table, values):
    spread = table.std(axis=0)
    spread[spread == 0] = 1.0
    tree = cKDTree(table / spread)

    def say(other):
        _, near = tree.query(other / spread, k=30)
        return values[near].mean(axis=1)
    return say


add(Model("invented_learned", "ai", "Invented learned method (tests)", "The mean of the thirty most similar rows it was shown.",
          "A table of numbers and a value for every row.", "Invented for the tests: every column counts the same.", "Seconds.", "MIT (part of the tests)", "tests/invented_models/learned_from_the_nearest.py",
          version=lambda: "1", adapter=nearest))
