"""An invented wake model for the tests: a turbine that stands behind another gets 6 % less wind. It says nothing about any real farm."""
import numpy as np

from bohemian_wind.energy.wakes import WakeCase
from bohemian_wind.models import Model, add


def in_line(c: WakeCase) -> np.ndarray:
    dx, dy = c.x[:, None] - c.x[None, :], c.y[:, None] - c.y[None, :]                       # [turbine, the other]: from the other to the turbine
    to = np.radians(c.wd + 180.0)                                                           # where the wind goes
    along = dx[..., None] * np.sin(to) + dy[..., None] * np.cos(to)                         # [turbine, the other, direction]
    aside = np.abs(dx[..., None] * np.cos(to) - dy[..., None] * np.sin(to))
    behind = (along > 0) & (along < 20 * c.rotor_m[None, :, None]) & (aside < c.rotor_m[None, :, None])
    return c.free_ws * (0.94 ** behind.sum(axis=1))[..., None]


add(Model("invented_wake", "wake", "Invented wake model (tests)", "6 % less wind behind every turbine within twenty rotor diameters, over a strip two rotors wide.",
          "Positions, rotor diameter, wind directions.", "Invented for the tests.", "Less than a second.", "MIT (part of the tests)", "tests/invented_models/wake_in_line.py", version=lambda: "1",
          adapter=in_line))
