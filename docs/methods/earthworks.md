# Earthworks of roads and crane pads

Tool: `earthworks` (module Preliminary civil and electrical works). Label: Experimental.

[COMPLIANCE] Quantities for comparing options, on public terrain. There is no survey, soil investigation, drainage or
stability check in them, and they must not be used for financing decisions.

## What it does

It gives the cut, the fill and the topsoil of the access roads and of a level crane pad at every turbine. For each pad it
finds the direction and the level that move the least soil. It then repeats the whole sum on terrain with the published
error of the public heights. The result tells that range first, 8 of 10 redraws, and the volume on the heights as given beside it.

## Method

**Road section.** A formation of a set width at the level of the road, on ground that slopes across it. Cut slopes and fill
slopes run out from the edges until they meet the ground. On a hillside one side can be cut and the other filled.

**Volumes.** The prismoidal rule between stations 10 m apart: length × (A₁ + 4 A_middle + A₂) / 6. It is exact for wedges,
pyramids and cones. The mean of the end areas is not: it gives a pyramid half as much again.

**Level of the road.** The level line of least cut and fill (see [access roads](access-roads.md)). Cut is then made a little
dearer or cheaper than fill until the cut gives the soil the fill needs, always within the gradient limit. A road that ends
on a pad meets the level of the pad.

**Pads.** A rectangle for the crane beside a level circle for the turbine, with side slopes, on a grid of 2 m. Twenty-four
directions are tried. In each one the level is set so that the cut feeds the fill.

**Soil.** One cubic metre in the ground becomes 1 + swell cubic metres on a truck and 1 − shrinkage cubic metres in a
compacted fill. Topsoil is stripped first over the whole ground opened, kept apart, and never used as fill.

**The error of the heights.** The random error of the public heights is 5 m or less for 90 % of points, which is one
deviation of 3 m. It holds together over 45 to 90 m; 60 m is used. Each redraw adds such an error to the terrain and works
out the pads and the level lines again. An error makes ground rougher, so the redraws lie above the first figure. That is
itself a finding: on gentle ground, the volume read from public heights is mostly set by their error.

## Starting values

| Value | Default | Where it comes from |
|---|---|---|
| Crane pad | 68 m by 25 m | Ballycar Wind Farm assessment, 2024 |
| Level circle | 30 m | A little wider than the foundation of about 28 m in the same assessment |
| Cut slope | 1 to 1 | The same: 45° at most in soil |
| Fill slope | 1.5 to 1 | FAO Conservation Guide 13/5, common practice |
| Topsoil | 0.2 m | A working value |
| Swell, shrinkage | 25 %, 10 % | A United States Marine Corps training outline after Army manual FM 5-434: loam goes from 1.00 in the ground to 1.25 loose and 0.90 compacted |
| Error of the heights | 3 m over 60 m | Rodriguez, Morris and Belz, 2006 |

## Limits

- Public heights with cells of 30 m cannot give the volume of one pad or one bend. Use the totals to compare options.
- Banks, gullies, rock and buildings smaller than a cell are not in the volumes, and not in the band either.
- One soil holds for the whole site. Rock, groundwater, drainage, road stone and the pit of the foundation are left out.
- The band holds the error of the heights alone. The soil, the standard of the road and the contractor's method move the
  volumes as well.
- A side slope is cut off after 40 m on steep ground. The tool names the pads and roads where that happens.

## How it was tested

`tests/test_earthworks.py`, 10 tests:

| Case | Known answer | Got |
|---|---|---|
| Road 5 m wide, 2 m in cut, 2 m on fill, level ground | 14 m² and 16 m² by hand | the same |
| Hillside of 20 %, road at the height of the ground | 0.78125 m² of cut by hand | the same |
| Five sections with a slope across | added up in strips of 1 mm | within 0.01 m² |
| Level road over a valley 6 m deep | 3,960 m³ by hand | the same |
| Pad 60 m by 24 m on a slope of 10 %, along and across it | 1,080 and 432 m³ by hand | within 1 % |
| Best direction on that slope | along the contour | found |
| Circle with side slopes on a plane | integral over angle and radius | within 0.5 % |
| Circle on a cone | a cone of two thirds of the radius | within 1 % |
| Square pad across a valley | 1,600 m³ by hand | within 0.5 % |
| Random error | 5 m at 90 %, 1/e at 60 m | 5.0 ± 0.2 m, 0.37 ± 0.06 |

On real public terrain (the Adigala demonstration in Ethiopia, eight invented turbines, 8.3 km of road) the heights as given
ask for 5,200 m³ of cut. Eight of ten redraws lie between 22,700 and 33,200 m³. No built site was compared.

## Sources

- FAO Conservation Guide 13/5, Watershed management field manual: road design and construction in sensitive watersheds.
- Ballycar Wind Farm, Environmental Impact Assessment Report, chapter 3, Civil Engineering, January 2024 (An Bord Pleanála, public file).
- United States Marine Corps, Production estimations, instructor outline, table of soil conversion factors (after Army manual FM 5-434, which was not opened itself).
- Rodriguez, Morris and Belz, A global assessment of the SRTM performance, Photogrammetric Engineering and Remote Sensing 72(3), 2006.
- Terrain of the trial: SRTM, courtesy of the U.S. Geological Survey, through Terrain Tiles on AWS.
