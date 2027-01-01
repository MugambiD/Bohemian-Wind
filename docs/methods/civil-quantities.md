# Civil works: quantities and your rates

Tool: `civil_quantities` (module Preliminary civil and electrical works). Label: Experimental.

[COMPLIANCE] Quantities from a first look at public terrain, times the rates you type. No tender, survey or design stands
behind them, and they must not be used for financing decisions.

## What it does

It lists what has to be built for the roads, the crane pads, the foundations and the stream crossings, with a quantity for
each item. Type your rate for a unit and it gives the amount, the sum and the sum with your contingency. **The program holds
no price list.** An item without a rate is listed with its quantity, left out of the sum, and named.

The bill is written as `bill_of_quantities.csv`. The tool `project_economics` can read it and add its total to the capital
cost (input "Bill of the civil works").

## Method

| Item | Quantity |
|---|---|
| Road formation and drainage | length of the roads, less the stretch that lies on a pad |
| Road stone | length × running width × thickness |
| Pad stone | level area of the crane pad and the circle round the turbine × thickness |
| Cut, fill, topsoil | from the [earthworks](earthworks.md) calculation, with the inputs given. Right after *Earthworks of roads and crane pads* with the same inputs, its volumes are taken and not worked out again |
| Foundation: pit, concrete, steel, backfill | from the [foundation](foundations.md) calculation, or the concrete and steel you type |
| Soil taken away or brought in | all cut and pits, less what fill and backfill need after shrinkage |
| Crossings | those marked in the roads file, or the number you type |

The total is the sum of the items with a rate × (1 + contingency). When earthwork rates are typed, the earthworks are
repeated on redraws of the terrain with the error of the public heights, and the total is told as that range first. The
bill gives the range beside every quantity of soil. Its quantities and amounts stand on the heights as given.

## Starting values

Stone 0.30 m thick on roads and 0.50 m on pads: a published assessment names 0.3 to 0.9 m for hardstands (Ballycar, 2024). Contingency
20 %. All are provisional. The rates in the built-in example are invented.

## Limits

- Left out: land, public roads and bridges, fences, buildings, cable trenches, the substation, design, supervision and tax.
- Rock costs far more to dig than soil. One rate for cut hides that.
- A crossing is counted, not sized. A culvert and a bridge are not the same item.
- When the bill goes into the cost of energy, the capital cost per MW typed there must leave these works out. Otherwise they
  are counted twice. The tool says so beside the result.

## How it was tested

`tests/test_civil_quantities.py`, 4 tests: a bill worked by hand (334,669.50 with 10 % contingency), a site on flat ground
against hand figures (within 0.1 %), a run without rates (no sum, no price), the soil balance of the example, and the cost of
energy with the bill against the same total typed by hand (equal).

## Sources

- Ballycar Wind Farm, Environmental Impact Assessment Report, chapter 3, Civil Engineering, January 2024 (An Bord Pleanála, public file).
