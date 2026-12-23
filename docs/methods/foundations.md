# Foundation size and hard positions

Tool: `foundations` (module Preliminary civil and electrical works). Label of the tool: Experimental. Label of the checks
(`civil:gravity_base`): Experimental. The calculation is checked, as below; no higher label has been given. The rough rule that gives the loads is not part of that check.

[COMPLIANCE] A screening of size and quantity, not a foundation design. It must not be used for construction or for
financing decisions. The turbine maker's loads, a soil investigation and a foundation engineer decide.

## What it does

- It finds the least diameter of a round gravity foundation that passes five checks, and gives its concrete, steel, pit and backfill.
- With turbine positions, it classes each one by the slope of the ground, the distance to a road and the gradient of that
  road. The classes stand side by side. There is no overall score.

## Method

The foundation is a round slab that thickens towards a pedestal, buried under backfill. It stands by its weight W: turbine,
concrete and soil, less the lift of water when the ground is wet. The moment at the underside is M + H × arm.

| Check | Rule |
|---|---|
| Overturning | W R / M at least 1.5 |
| Contact under the extreme load | eccentricity e = M / W at most 0.59 R: half the base stays pressed |
| Contact in normal operation | e at most R / 4: no edge lifts |
| Pressure on the soil | W / A at most what the soil may carry |
| Sliding | W tan(two thirds of the friction angle) / H at least 1.5. With a friction angle of 0, clay that has no time to drain: effective area × cohesion / H (EN 1997-1, 6.5.3) |

A is Meyerhof's effective area, the part of the disc centred on the load: A = 2 (R² arccos(e/R) − e √(R² − e²)).

What the soil may carry is typed, or comes from Meyerhof's bearing capacity formula with his factors of shape, depth and
inclination, over a safety factor of 3.

**Loads.** Type the maker's extreme loads at the foot of the tower. Without them a rough rule is used:

- steady thrust at rated wind, ½ ρ A V² × 0.80, with the rated wind from the rated power at a power coefficient of 0.45 after losses;
- times 2.0 for gusts and dynamics, at hub height;
- rotor and nacelle of 28 kg for each m² swept, from the public 5 MW and 10 MW reference turbines;
- tower of 0.3973 × swept area × hub height − 1,414 kg, from the cost and scaling model of the United States National Renewable Energy Laboratory.

For the 2 MW case below, with an assumed rotor of 80 m at 80 m, the rule gives 50 MNm. The published extreme moment, which
includes load factors, is 64 MNm. One case is no verification.

## Starting values

| Value | Default | Where it comes from |
|---|---|---|
| Depth | 3 m | Ballycar Wind Farm assessment, 2024 |
| Steel | 110 kg for each m³ | The same: about 100 t for 900 m³ |
| Slab | a twelfth of the diameter thick at the pedestal, a forty-fifth at the rim | A working value |
| Soil | 30° friction, 18 kN/m³, no cohesion, dry | A medium sand; a working value, not your ground |
| Classes | slope 10 and 20 %, gradient 8 and 12 %, road 500 m and 2 km | Working values |

## Limits

- No fatigue, reinforcement, punching, settlement, rotational stiffness or earthquake. Any of these can set the size.
- One level soil layer. No weak layer below, no slope beside the foundation, no rock, no piles.
- The assessment used for the depth names foundations of about 28 m and 900 m³. This screening gives less for a turbine of
  6 MW on dry sand (about 23 m and 500 m³) and comes near it with water at the surface. Read the figure as a lower one.
- The gradient class reads the ground under the road, not a designed road level.

## How it was tested

`tests/test_foundations.py`, 9 tests. The main one is a published worked example: a 2 MW turbine on a base of 19 m, in sand
of 33° with water at the surface.

| Figure | Published | Here |
|---|---|---|
| Moment at the underside | 66,694.2 kNm | 66,694.2 kNm |
| Stabilising moment | 126,427 kNm | 126,667 kNm |
| Safety against overturning | 1.9 | 1.90 |
| Eccentricity | 5.01 m | 5.00 m |
| Effective area, width, length | 102.33 m², 7.54 m, 13.56 m | the same, from the published moments |
| Sliding resistance | 5,407 kN | 5,387 kN |
| Bearing capacity | 1,513 kPa | 1,587 kPa (+5 %) |

The paper does not print every factor of its bearing capacity, so the last difference is not explained. The paper also checks
sliding with a torsion moment (1,642 kNm), which this tool leaves out.

Meyerhof's factors match his published table at 0, 20, 30, 35 and 40 degrees. Volumes, the effective area and the rough
rule are checked by hand.

## Sources

- H. E. Demirci, 2023, sizing of a circular gravity foundation for a 2 MW wind turbine, open access through DergiPark
  (article file 3176073).
- G. G. Meyerhof, The bearing capacity of foundations under eccentric and inclined loads, 1953; Some recent research on the
  bearing capacity of foundations, Canadian Geotechnical Journal 1(1), 1963.
- L. Fingersh, M. Hand and A. Laxson, Wind turbine design cost and scaling model, NREL/TP-500-40566, 2006.
- J. Jonkman and others, Definition of a 5-MW reference wind turbine, NREL/TP-500-38060, 2009; C. Bak and others, The DTU 10-MW reference wind turbine, 2013.
- Ballycar Wind Farm, Environmental Impact Assessment Report, chapter 3, Civil Engineering, January 2024 (An Bord Pleanála, public file).
