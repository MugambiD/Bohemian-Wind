# Access roads over the terrain

Tool: `access_roads` (module Preliminary civil and electrical works). Label: Experimental.

[COMPLIANCE] A first sketch on public terrain for comparing options. It is not a road design: there is no survey, soil,
drainage design, land agreement or transport study in it, and it must not be used for financing decisions.

## What it does

It draws a road from the entrance of the site, or from existing roads, to every turbine. The limit is on the gradient
**along the road**. A road may run along a hillside that is far steeper than the limit, as real roads do. It gives:

- the roads as GeoJSON and KML, with the level of the road at every point;
- a profile every 10 m: ground, road level, gradient, cut or fill at the centre line, slope of the ground across;
- the length in each class of gradient;
- every curve, with its radius, the widening of the running surface and the room a long blade takes;
- every stream crossed;
- the turbines no road reaches, and which limit closes the way.

The older tool `lengths` closes ground steeper than a limit to every road. It is unchanged.

## Method

**Search.** Least effort (Dijkstra) over cells and headings. There are 32 headings, so the road knows where it comes from.

- A step is allowed when the smoothed ground rises no faster than the limit along the step, also between its ends.
- A turn of angle t between two legs is allowed when a curve of the least radius R fits: R tan(t/2) is at most half of each leg.
- A hairpin is a half circle of the least radius or a little more, followed by a straight. The height between its ends may be
  no more than its own gradient limit gives over the arc, plus a cut on one leg and a fill on the other.
- A side road leaves a road already placed at an angle a truck coming from the entrance can take. Where none can, the tool
  says that a turning head is needed.

**Effort.** Metres of road, made dearer by the side cut on sloping ground, by turns, hairpins and stream crossings, and
cheaper on an existing road. The balanced side cut of a formation B wide on ground of slope t across it, with cut slopes of
n to 1, is B² t / (8 (1 − n t)) a metre. A metre with 5 m³ of it counts twice.

**Network.** The turbine that takes the least effort is joined first. The next ones may leave from any road already placed.
This is a good tree, not a proven best one. Round the roads, the ground is searched only as far as the turbine that comes next:
what lies further off changes neither which one that is nor the way to it.

**Line.** The staircase of the cells is pulled straight wherever the same limits allow it. Each corner becomes a curve of the
least radius, or of the largest that fits; a tighter one is reported.

**Level.** A linear programme finds the road level with the least cut and fill. It never breaks the gradient limit, and the
gradient changes no faster than a vertical curve allows. How deep the cut or high the fill must be is the result.

**Streams.** Mapped streams when you give them. Without them, drainage lines from the terrain: hollows are filled from their
lowest way out, each cell drains to its steepest neighbour, and a cell that drains more than the set area is a stream.

**Closed ground.** The areas and places of a site baseline where nothing is built, each with its distance, and the entries of a
[restrictions register](restrictions-register.md) that hold for roads. Round both, the ground within most of a cell is closed
too, except beside a turbine or the entrance: the search knows only the middles of cells, and a small place between two of them
would be missed. Where the line is pulled straight, a leg over closed ground counts by its metres there. The finished road is
then checked against each place itself, by the edge of the road. One it still runs through is named with its metres. Where
closed ground shuts every way, the turbine gets no road and the result says why.

**Long blades.** A rigid load on a circle turns about one point. With the front support on a radius R and the rear axles
L behind it, steering s from 0 (fixed) to 1 (they follow the same circle), the innermost point is a = L (1 − s/2) behind the
front:

    innermost circle   sqrt(R² − a²)
    blade tip          sqrt(R² − a² + (L − a + overhang)²)

The least radius is the one whose sweep fits in the strip kept clear. This is the room of a full circle. A short bend needs
less, and so does a trailer that tilts the blade. With 60 % of the blade between the supports, steered rear axles and 15 m
kept clear, a 60 m blade asks for about 70 m, and an 80 m blade for about 127 m.

**Widening.** (R − sqrt(R² − L²)) (1 − exp(0.216 − 0.015 D R / L)), with L the combined wheelbase and D the angle in degrees
(Cain and Langdon, in the FAO guide below).

## Starting values

All are provisional screening values. The transport manual of the turbine chosen replaces them.

| Value | Default | Where it comes from |
|---|---|---|
| Steepest gradient along the road | 12 % | Ballycar Wind Farm assessment, 2024: 12 % or less on most of the site. A wind farm in Maine used 14 % |
| Running width | 5 m | The same assessment |
| Least radius | 50 m | A working value. Give the blade length to work it out |
| Steepest ground across | 50 % | FAO guide: above 50 to 55 % the whole width is cut into the hill |
| Cut slope, fill slope | 1 to 1, 1.5 to 1 | Ballycar: 45° at most in soil. FAO guide: 1.5 to 1 for fill |
| Vertical curve | radius 450 m | Redington: 15 feet a per cent of change is wanted, which is about 460 m |
| Ground smoothed over | two cells (60 m) | The length over which the error of the public heights holds together (45 to 90 m) |
| Hairpin | 8 %, 3 m of cut or fill | A working value |
| Existing road, crossing | 0.35 of a new metre, 200 m | Working values; they steer the route and are not costs |

## Limits

- The public heights have cells of 30 m and an error of several metres. A gully, a bank or a rock face narrower than a cell is
  not seen. A road found here may not be buildable, and a missing road may exist.
- Public roads, bridges, junction shapes, passing places, sight lines and drainage are not looked at.
- An area kept clear is kept to within a cell of the search: a road may cut its edge by up to 30 m.
- One radius and one gradient hold for the whole site. Curves are circles without transition curves.
- A drainage line from the terrain is not a mapped stream, and a dry channel counts as one.
- Where no road is found, the reason is worked out by loosening one limit at a time.

## How it was tested

`tests/test_access_roads.py`, 16 tests:

| Case | Expected | Got |
|---|---|---|
| Climb of 180 m on a plane of 15 %, at 12, 10 and 8 % | at least 1,500, 1,800 and 2,250 m | 1,848, 2,281 and 2,682 m, never over the gradient |
| 1,800 m along the contour of a 40 % hillside | 1,800 m, level | within 0.5 % |
| A lane straight up a 15 % slope | the reason names about 15 % | 14.9 to 16 % |
| Trailer on a 60 m circle, followed in steps of 2 cm | its circle and its tip | within 5 cm of the formulas |
| Widening at R = 50 m, L = 15 m | 2.303 m by hand | 2.303 m |
| FAO rule 37/R for a low-boy | 37/R | within 3 % for R from 30 to 80 m |
| Valley of known area | one crossing, its drained area | one crossing, area within 8 % |
| Round a nest buffer of 500 m | 2,133 m by hand | 2,141 m, and never nearer than 470 m |
| Step of 10 m at a limit of 10 % | a 100 m ramp, 5 m of cut and 5 m of fill | within 0.5 m |

It has not been compared with a built road.

## Sources

- FAO Conservation Guide 13/5, Watershed management field manual: road design and construction in sensitive watersheds,
  chapter 3 (curve widening, slopes, full-bench roads).
- Ballycar Wind Farm, Environmental Impact Assessment Report, chapter 3, Civil Engineering, January 2024 (An Bord Pleanála, public file).
- DeLuca-Hoffman Associates, Basis of Design for the Roadways to Access Wind Turbines, Redington Wind Farm (State of Maine, public file).
- Rodriguez, Morris and Belz, A global assessment of the SRTM performance, Photogrammetric Engineering and Remote Sensing 72(3), 2006.
- Barnes, Lehman and Mulla, Priority-flood: an optimal depression-filling algorithm, Computers and Geosciences 62, 2014.
