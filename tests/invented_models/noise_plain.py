"""An invented noise method for the tests: the sound spreads, and loses 3 dB with every kilometre in every band."""
import numpy as np

from bohemian_wind.environment.noise_bands import SoundCase
from bohemian_wind.models import Model, add


def plain(c: SoundCase) -> np.ndarray:
    way = -(20.0 * np.log10(c.distance_m) + 11.0) - 3.0 * c.distance_m / 1000.0
    return np.repeat(way[..., None], len(c.bands_hz), axis=-1)


add(Model("invented_noise", "noise", "Invented noise method (tests)", "Spreading over a sphere and 3 dB a kilometre, the same in every octave band.",
          "Distance from the hub to the home.", "Invented for the tests: no ground, no hills, no weather.", "Less than a second.", "MIT (part of the tests)", "tests/invented_models/noise_plain.py",
          version=lambda: "1", adapter=plain, more={"receiver_m": 4.0, "where": "tests"}))
