# Adding a model

One new file adds a model of wind flow, wakes, long-term correction or noise, or a method that learns from data. Nothing else has to be changed. The model then stands on the screens, on the command line, for the assistant and in the reports, beside the models that come with the program.

> **[COMPLIANCE]** A model that is added is Experimental, whoever wrote it. Its results are screening estimates: no accredited or bankable assessment, and none for financing decisions.

The program comes without any added model today.

## Where the file goes

- **To try a model:** put the file in a folder of your own and name that folder in the environment variable `BOHEMIAN_WIND_MODELS`. Several folders are divided by `;` on Windows and by `:` elsewhere.
- **To add it to the program:** put the file into `bohemian_wind/more_models/`.

A file whose name begins with `_` is passed over. The program runs the files it finds there as part of itself, so put only files there that you have read. After a change to a file, start the program again.

`bohemian-wind models` lists every model. For an added one it names the file. A file that could not be taken in is named with the reason, and the program runs without it.

## What the file holds

A function that does the work, and one call of `add` that says what the model is. This is a whole model of wakes:

```python
"""Wakes that take the same share from every turbine that stands behind another."""
import numpy as np

from bohemian_wind.models import Model, add


def behind_another(c):
    dx, dy = c.x[:, None] - c.x[None, :], c.y[:, None] - c.y[None, :]
    to = np.radians(c.wd + 180.0)                                        # where the wind goes
    along = dx[..., None] * np.sin(to) + dy[..., None] * np.cos(to)      # [turbine, the other, direction]
    aside = np.abs(dx[..., None] * np.cos(to) - dy[..., None] * np.sin(to))
    hit = (along > 0) & (along < 15 * c.rotor_m[None, :, None]) & (aside < c.rotor_m[None, :, None])
    return c.free_ws * (0.95 ** hit.sum(axis=1))[..., None]              # [turbine, direction, speed]


add(Model(
    key="same_share", family="wake", name="The same share behind every turbine",
    method="5 % less wind behind each turbine within fifteen rotor diameters.",
    inputs="Positions, rotor diameter, wind directions.",
    assumptions="An example for this page. It says nothing about a real farm.",
    computing="Less than a second.", licence="MIT", source="docs/methods/adding-a-model.md",
    version=lambda: "1", adapter=behind_another))
```

All of these texts have to be filled. They are what the screens and the reports say about the model, and the licence of what it uses belongs there too.

## The five doors

| `family` | The function gets | It gives back |
|---|---|---|
| `flow` | `FlowContext`: the terrain grid, the wind directions, the height, the roughness, the place of the mast (`flow/fields.py`) | `FlowResult`: for every direction and cell, the wind speed over the speed at the mast; the grid it stands on; notes and cautions |
| `wake` | `WakeCase`: positions, hub heights, rotors, directions, the free wind at each turbine, the turbulence, the thrust of the turbine (`energy/wakes.py`) | The wind that each turbine meets, m/s: turbine, direction, speed |
| `longterm` | `Hours`: the time steps that mast and reference share, with both winds, and a seed for drawing (`longterm/mcp.py`) | A function of other hours and a random generator that gives the mast's wind for each of them, m/s |
| `noise` | `SoundCase`: every way from a turbine to a home, the terrain under it, the ground factor and the weather (`environment/noise_bands.py`) | What the way adds to the sound power, dB (a negative number): home, turbine, the eight octave bands |
| `ai` | A table of numbers and a value for every row | A function that gives the values for another table |

A method of the family `ai` is used in two places. In *Long-term methods and references compared* it learns the mast's wind from the references. In *Gaps in the record* it learns one cup from the others.

A solver that runs for hours, such as another CFD program, belongs to `flow`. Its function reads the files of a finished run, or starts the run and waits for it. While it waits it has to call `bohemian_wind.stopping.check()` now and then, so that *Stop* works.

`Model` has more places, all of them optional:

- `available`: a function that says whether the model can run on this computer, and why not. A model that needs a package or a program of its own says so here.
- `conditions`: what the model is for.
- `more`: what the tools want to know beside. For `longterm` and `ai`: `needs_days`, `needs_direction`, `several` (it takes two or more references), `slow`, `refuses` (in words). For `noise`: `receiver_m`, `ground_factor`, `temperature_c`, `humidity_pct`, `where`.

## What the program does with it

- **It is Experimental and never a default.** A file that claims a higher label or a default is not taken in, and neither is one that takes the key of another model.
- **It is never recommended by itself.** The long-term test and the gap test show it beside the others. It is used when its name is chosen.
- **What it gives is looked at first.** A table of another shape, empty values, or figures that cannot be, such as a wake that adds wind, end the calculation with a sentence that names the model.
- **Every result with it says so:** a caution beside the figure, and a line under *Models used* in the reports.
- **A result knows the file it was made with.** When the file is changed or taken away, the results made with it are out of date, and the reason is given.

## Before it comes into the program for good

A model joins `bohemian_wind/more_models/` after a decision, with its own page here, a test against a known answer and the licence of all it uses. Code under the GPL runs only as a separate, unmodified program that the adapter starts. The label goes up only by a decision on evidence: see the [engineering register](../engineering-register.md).
