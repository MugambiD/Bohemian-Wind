# Where the turbines can be seen

**What it does.** Maps from where a wind farm can be seen: how many hubs and blade tips are in view from every cell round it, how large the largest turbine looks, where your farm adds to what neighbours already show, and what exactly is seen from the viewpoints you name.

> **[COMPLIANCE]** A screening on terrain heights. It says nothing about how a view is valued, and it is no landscape and visual assessment.

| | |
|---|---|
| Tool | Where the turbines can be seen (`bohemian-wind tool run visibility`), module *Environmental and social screening* |
| Label | Experimental |
| Code | `bohemian_wind/environment/visibility.py` |
| Changes a project's result | No |

## Method

**The sweep.** A tip that can be seen from a place is a tip that can see the eye there. So each turbine is taken as the viewpoint. Rays go out from it in all directions, half a cell apart at the edge of the map, and the ground is read every half cell. Along each ray the steepest line up to any ground so far is kept. A cell sees the tip when the line from the tip to the eye there passes above it. That is one pass over the terrain for each height on each turbine, instead of one line for each cell.

**The earth and the air.** The ground drops below a level line by s² (1 − 2k) / 2r, with r = 6,367 km and k = 0.075, as the Scottish guidance has them: 6.7 m at 10 km and 60 m at 30 km.

**How large it looks.** Eight heights on each turbine are tried, from the foot to the blade tip. The angle runs from the lowest one that shows to the tip.

**Neighbours.** The land within your distance of your own turbines is judged. From every place in it, every turbine is looked for, however far it is. The map shows yours only, neighbours only, or both.

**Viewpoints.** Here every line of sight is walked over the terrain on its own, half a cell at a time, and the lowest height that shows is found to about a metre.

## Inputs

- Turbines, neighbours (`farm`, `hub_m`, `rotor_m` if they differ), viewpoints (`eye_m` if it differs).
- Terrain heights (SRTM, downloaded once), or flat ground.
- If you have one, a raster of the heights of trees and buildings above the ground. They hide what is behind them. A person in a wood stands on the ground under it.

## Starting values

| Value | Source |
|---|---|
| Eye 2 m above the ground | Scottish Natural Heritage, 2017, paragraph 45 |
| 20 km, cells of 90 m | this program's choice. The Scottish guidance expects larger distances for tall turbines, and turbines can be seen from much farther than 30 km |

## Limits

- **Bare terrain.** Trees, hedges and buildings are left out unless you give them. The map shows where a turbine cannot be seen, and where it might be.
- Radar terrain (SRTM) partly holds treetops and roofs already.
- The Scottish guidance asks for visibility software without approximations. The sweep is one: it reads the terrain between two rays. The viewpoint lines are not.
- Terrain cells of 90 m smooth away small banks and cuttings that can hide a turbine from a person beside them.
- Clear air is assumed. Haze, light, colour and movement are not in it.

## How it was tested

`tests/test_visibility.py`, 9 tests:

- The drop of the ground against the table printed in the Scottish guidance, 5 to 30 km.
- A level plain: a point 10 m up and an eye 2 m up lose each other at the distance of their two horizons, in every direction, within 150 m on 100 m cells.
- A ridge: what it hides, and where the tip comes back, by geometry.
- Both ways along 300 lines over hills: the same answer.
- How large a turbine looks on level ground and behind a ridge, a wood, and neighbours.

**On real terrain**, the sweep was set against lines walked one by one: 6 turbines, 1,500 random cells within 20 km, cells of 90 m. The marks set beforehand were the same count in 98 % of the cells and a total within 1 %.

| Terrain | Same number of tips | Total of tips | Same number of hubs | Total of hubs |
|---|---|---|---|---|
| Highland plateau, Ethiopia | 99.9 % | −0.4 % | 99.3 % | −1.5 % |
| Flat, Sindh | 98.6 % | −0.1 % | 97.7 % | −0.1 % |
| Deep valleys, Nepal | 98.5 % | −0.1 % | 99.1 % | +0.4 % |

Tips meet both marks everywhere. Hubs miss one mark on two of the terrains, narrowly. Two earlier versions with coarser steps missed the marks and were changed; each version was tried on other turbines and other cells. For a single turbine and cell the two agree in 99.6 to 99.98 of 100.

Twenty turbines over 30 km in 90 m cells took 45 seconds on one shared core.

These check the geometry. No map has been compared with what a person saw.

## Sources

- Scottish Natural Heritage, [*Visual Representation of Wind Farms, Guidance*](https://tethys.pnnl.gov/sites/default/files/publications/SNH-2017-VisualWindfarms.pdf), version 2.2, February 2017.
- W. R. Franklin, C. K. Ray and S. Mehta, *Geometric Algorithms for Siting of Air Defense Missile Batteries*, 1994: sweeps along rays.
- Terrain: SRTM, courtesy of the U.S. Geological Survey.
