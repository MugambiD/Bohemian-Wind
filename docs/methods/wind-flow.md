# Wind flow: carrying the wind from the mast to the turbines

How each flow model works, what it needs, and how far each has been tested. The results against measurements are in [Flow models against measurements](../validation/flow-models.md).

> **[COMPLIANCE]** Developer screening models. None is an accredited or bankable flow model, and none is for financing decisions. Steep ground needs an independent flow study.

## The models

| Model | What it holds | What it leaves out | Time |
|---|---|---|---|
| **Linear** (the default) | Hills on the map: linear theory (Jackson and Hunt 1975; Hunt, Leibovich and Richards 1988) | Terrain beyond the map, roughness changes, stability, separation | seconds |
| **Linear, wide terrain** | The same, with the terrain out to 30 km | Roughness changes, stability, separation | seconds |
| **Linear with a roughness map** | The same, times what the ground cover upwind does to the wind | Stability, separation, the height of trees | a minute |
| **Global Wind Atlas pattern** | The regional pattern of the wind, on cells of about 250 m | Direction: one ratio for all winds | seconds |
| **CFD** (OpenFOAM, steady RANS) | Hills, and the shelter behind them | Stability, Coriolis turning, forest canopy | hours |
| **WindNinja** (an outside program, when installed) | Conservation of mass over the ground | Momentum: no separation, weak speed-up | minutes |

All are labelled **Experimental**. A project keeps the default unless you choose another.

## The linear model needs the terrain far around

The wind over a point is shaped by ground many kilometres away. A map that ends 2 km beyond the last turbine cuts that off, and the answer changes with where the map ends.

*Linear, wide terrain* solves the same equations on two grids: the broad shapes on 100 m cells out to 30 km or more, and the detail left over on the map's own cells. The model is linear, so the two add up exactly.

| Site | Error of the map-only model within 8 km | Error of the two grids |
|---|---|---|
| Mpika, Zambia (plateau) | 1.4 % | 0.02 % |
| Kagbeni, Nepal (Himalayan valley) | 27 % | 0.4 % |

Both are root-mean-square differences of the wind ratio from one 50 m grid of 60 by 60 km, wind from 210°, at 80 m. Within 4 km of the mast on gentle ground the difference stays below 1 %. In the Himalaya the linear model is outside its range either way.

## Roughness from land cover

1. A land-cover map gives each cell a roughness length. The tool **Land cover and roughness** can fetch ESA WorldCover (10 m, free, CC BY 4.0), or it reads your own map and your own table.
2. Upwind of every point, 13 rings from 100 m to 20 km hold their mean roughness (the mean of ln z0).
3. At every change an internal boundary layer grows: (h/z0m)(ln(h/z0m) − 1) = 0.9 x/z0m, with z0m the larger roughness. The wind follows the new ground below 0.09 h, has not heard of it above 0.3 h, and lies between the two in the middle.
4. Far downwind (scale 10 km) the friction velocity follows the geostrophic drag law, taken as z0 to the power 0.07.

Sources: Troen and Petersen (1989), *European Wind Atlas*, chapter 8; Sempreviva and others (1990), *Boundary-Layer Meteorology* 50.

| Land cover | Roughness used, m | What the class can hold, m |
|---|---|---|
| Trees | 1.0 | 0.4 to 1.6 |
| Mangroves | 0.7 | 0.3 to 1.2 |
| Built-up | 0.5 | 0.3 to 1.0 |
| Shrubs, crops, wetland | 0.10 | 0.03 to 0.25 |
| Grass | 0.03 | 0.01 to 0.06 |
| Bare soil, moss | 0.01 | 0.002 to 0.03 |
| Snow and ice | 0.003 | 0.001 to 0.006 |
| Water | 0.0002 | 0.0001 to 0.001 |

**Trees with a height.** The tool can fetch a free world map of tree heights as well (Canopy Height Maps v2, Meta and World Resources Institute, 10 m, CC BY 4.0), or it reads your own. Where trees stand 3 m or higher, their height h speaks in place of the class:

- The roughness length is 0.1 h, and the wind is lifted by 2/3 h (Garratt, 1992, *The Atmospheric Boundary Layer*). The hub of a turbine in a forest is that much closer to the "ground" the wind feels.
- The lift is felt over ten times its own height upwind, most at the point itself (Floors and others, 2021, *Wind Energy Science* 6, 1379).
- A cell the land cover calls trees and the heights call lower than 3 m counts as shrubland.

It is a choice, off at first. On the farms and masts of the [flow tests](../validation/flow-models.md) it changed the error by a few per cent, both ways. Its place is a forest site where the mast stands in the open and the turbines do not. It says nothing of the rolling air close behind a forest edge.

The values follow the Davenport classes as revised by Wieringa (1992). They are provisional: a class is not a measured roughness. The tool shows what the ends of the ranges would give.

## Several masts

*Own linear flow model, tied to several masts* takes a list of masts (name, lat, lon, file), the project's own mast among them.

1. The project's mast gives the climate, the long-term level and the wind directions.
2. For every other mast, the wind it measured over the main mast's wind is taken in each direction, from the records both hold. So the season or the gaps of one mast do not tilt the map. A direction with fewer than 200 shared records takes the model's ratio, corrected by what the other directions show.
3. The masts measured at their height and the map is wanted at hub height. So the model's error is measured at the masts' height, and the model carries it up: the speed-up over a hill fades with height.
4. The linear model carries each mast's wind over the map, and the maps are joined with weights 1/distance. Beside a mast, that mast decides: at the masts' height the map passes through every one of them.

The tool **Several masts** shows first what the masts say of each other: each is foretold by the others, and each turbine's wind with one mast and with all stands side by side.

- A mast more than 10 % off what the model expects is named. Either the ground is too much for the model, or a cup, a height or a place is wrong.
- How the model's error itself changes with height is not known.
- The uncertainty of the energy does not fall by itself: it still counts the distance to the project's own mast. That is the cautious side.

The test, with a mark that was missed: [flow models against measurements](../validation/flow-models.md#5-two-masts-or-three).

## Has the CFD map settled, and does it depend on its cells?

- Every direction is watched until the wind round hub height stops moving. A direction that has not settled counts with the share of the wind's energy it brings: above 20 % the map says that its figures are not a result.
- The tool **CFD: does the size of the cells matter?** solves one direction on two or three cell sizes and gives the grid convergence index (Roache's method, in the form of Celik and others, 2008, *Journal of Fluids Engineering* 130). It repeats that paper's worked example: order 1.53, 2.2 %.
- Over flat ground the CFD keeps the wind profile it is given: within 1.3 % at 10 m and 1.1 % at 80 m over 6 km.

## How many CFD solvers at a time

Each wind direction is one solver, a program of its own. Several side by side share the computer's memory traffic and its power budget, so more of them are faster only up to a point that differs from one computer to the next. Ten at once on a 16-thread laptop moved less air in an hour than one alone on a small server, and the laptop could not be worked on (23 December 2026).

- **Not measured:** one solver for every four processors, four at most, never more than the free memory allows. Half of that when Windows says that the computer runs on its battery or has its battery saver on.
- **Measured:** the tool **CFD: solvers on this computer** meshes one standard case (a gentle hill, 100,920 cells) and runs it with 1, 2, 4 and 8 solvers side by side, 40 iterations each, at the priority of a real run. For each count it gives the microseconds the whole computer needs for one cell and one iteration, how many times longer a small sum in the program itself takes meanwhile, the memory left free, and the megabytes a run writes to the disk in a minute at that pace (results every 100 iterations, and the log). A count is left out when the small sum takes more than three times as long. Of the rest the fastest is found, and the smallest count within 10 % of it is kept, in your own user folder: it is this computer's, not a project's.
- **Chosen:** you can set the count yourself in the same tool. It stands until you change it.
- **During a run:** two minutes after the first solver starts, the run works out its own pace from the iterations the solvers have reached. It says the time left at that pace. When the solvers are more than twice slower than the estimate, it says so and from there on starts half as many at a time; a count you chose yourself is kept.
- **The next run starts from that pace.** A run writes its pace down for this computer, in your own user folder and not in a project, for each count of solvers, and apart for mains power and for the battery. The first line of the next run gives its hours from the run with the nearest count and names its day: "at the pace of this computer's last CFD run". A whole run counts for more than the short measurement of the tool, unless the measurement tried a nearer count or was made later. What a run is judged against when it says "held back" does not move: the measurement, or other computers. A computer that has made no CFD run is told that its hours come from other computers.
- **A processor below its rated clock:** the system tells the clock of each processor and which of them are at work. When those at work stay below their rated clock for a minute and no battery explains it, the log says that the computer is held back and names what you can check: the power mode of Windows, the performance or cooling setting of the computer's maker, and heat. The run looks for it from the second minute to its end, because heat comes late. The number of solvers stays as it is then: fewer would only make the run longer. The measurement of the tool looks for it too, and says when its figures are those of a computer that is held back.
- **What the computer goes through:** `computer.csv` beside the run holds a line every quarter of a minute: solvers at work, memory free, megabytes written to the disk in a minute (all programs, and the solvers alone), megabytes moved between memory and disk for want of memory, the clock of all processors and of those at work, and the power supply. The log repeats the main ones with every time it gives. When a run makes a computer unusable, that table shows what it was short of.
- `bohemian-wind cfd trial` runs a real quick case on an invented hill for two minutes and stops it the way the Start menu does. It reports how long the program itself needed to answer meanwhile and how long the stop took.

These are measurements of speed. They say nothing about the accuracy of a CFD wind map. The two thresholds (three times, 10 %) are working values of the program, not taken from a standard.

## How a CFD run is stopped, and what is left of it

- **On the page:** "Stop" stands beside the work on every page and in the foot line. One click ends every solver at once.
- **When the page does not answer:** "Bohemian Wind - stop the CFD run" in the Start menu, or `bohemian-wind cfd stop`. After ten seconds without an answer the page itself says so. The program is asked first; when it does not answer within ten seconds, its solvers are ended directly.
- **Closing the window during a run** asks: stop the run and close, or keep it running. A run that is kept goes on without a window, and the program closes by itself when it has ended. No answer means keep.
- **The solvers never outlive the program.** Windows ends them with it (a job object), Linux does so too (a parent-death signal), and a small guard process waits beside the program for the day it crashes or is ended in Task Manager. The next start looks once more and says on the page what it found and took away.
- **Only the program's own solvers are ever ended.** Each is written down with its process number and the moment it started. A number that belongs to another process by now is left alone, and so is your own OpenFOAM.
- **Nothing of a stopped run is kept,** and the last completed result is as it was: a stored CFD run that was being replaced is put back, also after a crash.
- Every other calculation can be stopped in the same places: see [Results that belong to the settings](../workflow.md#results-that-belong-to-the-settings).

Tested with the real solver on Windows and Linux: every solver gone within 10 seconds of a click, within 20 seconds of a stop from outside while the program is held, and within 5 seconds of the program's own end; no case folder left; a program of the same name that is not ours untouched.

## Where the wind map can be trusted

The tool of that name draws the uncertainty of carrying the wind sideways, by the rule the energy calculation already uses for each turbine, over the whole map. It names the class of the terrain and the place where one more mast would help most. The rule is a developer assumption; a second mast shows the real error.

## Test them on your own masts

With two masts or more, **Test the flow models on your masts** lets each predict the others, on the records they share. It gives the error in the mean wind, in the mean of the cube (which is what turns into energy) and by direction, beside the simplest guess: the first mast's wind carried across unchanged. It also says when a model's mean is right only because two errors cancel.

**Which model do these masts speak for?** The tool answers in one line, by one rule for every model. It takes the simplest model that no finer one beats by a point in the mean cube, so nothing is preferred for being advanced. Then it tests that rule: each pair of masts is left out, the model is chosen on the other pairs, and the choice is judged on the pair left out, beside the program's own model. The answer is a model only where that choice gains a point and holds at two thirds of the pairs. It takes six pairs from four masts at least; both ways round of one pair count once. Everything else is **"Evidence insufficient"**, and the program's own model stays.
