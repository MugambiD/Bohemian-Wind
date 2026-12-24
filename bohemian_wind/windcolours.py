"""The colours of a wind map, the same on every map the program draws: on the screen, in print and in Google Earth.

Mean wind speed stands in fixed classes, so that two sites can be laid side by side: light blue for the weakest wind,
through green and yellow to red, then pink and brown for the strongest. The classes are narrow where sites are decided
(0.2 m/s between 6 and 11 m/s). Nothing but numpy is needed here: the page's map is drawn without a plotting library.
"""
from __future__ import annotations

import numpy as np

# Mean wind speed classes, m/s: below 5; 5 to 5.5; quarter steps to 6; 0.2 steps to 11; quarter steps to 12; half
# steps to 13; 13 and above. One colour each.
WIND_EDGES = ([5.0, 5.5, 5.75] + [round(6.0 + 0.2 * i, 2) for i in range(26)] + [11.25, 11.5, 11.75, 12.0, 12.5, 13.0])
WIND_COLOURS = [
    "#E6F4F9", "#CAE8F2", "#92D0E6", "#62BCDC", "#49B2D7", "#449CC4", "#3E8098", "#407C6E", "#499B43", "#5FB850",
    "#8FCD6D", "#AEDD75", "#D6F1A5", "#FFF2A3", "#FFDF69", "#FBD329", "#FCBD3E", "#FD9727", "#F86E06", "#FC5724",
    "#FF3E09", "#EF2A03", "#DA0000", "#CB0C07", "#AC2E49", "#C03250", "#CE4260", "#D8667E", "#E490A2", "#EBB7B8",
    "#E2C3AC", "#D6AB8A", "#C99065", "#BE7845", "#A4673A", "#875530"]
assert len(WIND_COLOURS) == len(WIND_EDGES) + 1


def wind_class(mean_ws) -> np.ndarray:
    """The class (0 to len(WIND_COLOURS) - 1) of each wind speed; a speed on a limit belongs to the class above."""
    return np.digitize(np.asarray(mean_ws, dtype=float), WIND_EDGES)


def wind_class_labels() -> list:
    """One label per class, as the legends print them."""
    e = WIND_EDGES
    return ([f"below {e[0]:.2f}"] + [f"{a:.2f} to {b - 0.01:.2f}" for a, b in zip(e[:-1], e[1:])] + [f"{e[-1]:.2f} and above"])
