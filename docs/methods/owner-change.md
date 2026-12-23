# An owner leaves or joins, and layouts on signed land

**What it does.** Takes one or more landowners out of a project's layout, or adds them, and answers at once: which turbines go,
which can be placed again, what a new layout would give, and what each owner is worth to the project. A second tool lays the
project out on the signed land alone, on signed land and land in negotiation, and on every parcel, side by side.

Tools: `owner_change`, `signed_land` (Design, Micrositing and energy). Module: `bohemian_wind/optimise/owners.py`. Label:
Experimental.

    bohemian-wind tool run owner_change --project "Projects/My site" --parcels farms.geojson --out "Mwangi, J." --keep_drafts true
    bohemian-wind tool run signed_land --project "Projects/My site" --parcels farms.geojson

> **[COMPLIANCE]** Screening estimates for talks and for comparing layouts. Not a valuation of any land, not legal advice, and
> not for financing decisions.

## What is needed

A project whose Layout and energy has run and is up to date (its wind map, buildable area, turbine, wake model, losses, homes
and limits are used as they are), and a parcel file ([Land parcels and owners](land-parcels.md)). Costs are taken from the
project or typed in; without them no cost of energy is given.

## The three answers

| Answer | Turbines that stay | Turbines that move |
|---|---|---|
| Those turbines lost | every turbine not on the land that left, nor inside the setback to it | none |
| Placed again on the land left | the same | the lost ones, on the best places the [layout search](layout-search.md) finds |
| A new layout | none has to | all |

- A turbine that stood too near an edge, or on no parcel, **before** the change is not taken away by it. It is listed.
- The second and third answers keep the project's spacing, link distance and buildable area, and never use land that does not
  take part or the setback to it.
- Noise and flicker: by default neither the number of homes over a limit nor the amount over it, all homes added up, may grow (*no
  worse than today*). Single homes can still get more or less than before: the tables of the full run show each home. *Within the
  limits* asks more, *report only* asks nothing.
- When an owner joins and more turbines are wanted, they are placed on the land added while today's stay.

## The figures

| Figure | How |
|---|---|
| Energy, wake loss | the program's full wake model, the same call as Layout and energy |
| Road and cable | the tree of least effort over the ground; steep ground costs more; parcels that do not take part are closed to it, except those a turbine stands on |
| Homes over a limit | the program's own noise and shadow flicker methods, with the project's settings |
| Rent | your figures, parcel by parcel |
| Cost of energy | (capital x recovery factor + running cost + rent) / net energy, with the road length above |
| Net present value | (tariff x energy - running cost - rent) / recovery factor - capital; only with a tariff |
| Pieces | how many groups the turbines form if a road may only cross land taking part |

## What each owner is worth

One line for each owner, as if that owner alone left and all the others stayed: turbines lost, energy, how many find a new place
(best place first, no search), buildable land lost, cost of energy, and whether the project **splits** or turbines are **cut off
from the road** (give the place where the road reaches the site).

This table uses the search's fast wake model, brought to the level of today's full figure, and straight roads. It shows whom to
talk to first. It is not what the land is worth: an owner with no turbine can still hold the only way through.

## Signed land

Each state of the agreements gets its own search with up to the number of turbines asked for. A layout found on less land is a
starting point on more land, so more signatures never give a worse answer. *What the next signature would bring* adds one
unsigned owner at a time to the signed land, with the fast model.

## Keeping an answer

`keep_drafts` puts the answers among the project's scenarios as drafts. Use one, run Layout and energy, then Noise and shadow
flicker, and keep it: it then has its uncertainty, the other wake models and the hourly output, and can be compared with the
others. Positions from any file go the same way: `bohemian-wind layout add FOLDER NAME FILE`.

## Limits

- The agreements, rents and boundaries are only as good as the file.
- Roads are a first sketch on cells of 100 m. The access road and cable tools go further.
- One year of rent at today's figures. No signing fees, no compensation, no legal costs.
- Whether an energy difference between two answers is real rests on the wind map. Compare it with the spread between the
  starts of the search, which is given.

## How it was tested

`tests/test_owner_change.py`, on invented land:

| Check | Result |
|---|---|
| Six turbines on three farms, the eastern one leaves with 80 m asked: two lost, one of them only 50 m from the edge | as by hand |
| Energy of the four left | equal to the full wake model run on those four |
| Tree of roads, rent and cost of energy | 4.0 km, 23,000 a year and the formula, by hand |
| Today's figures against the project's own layout run | equal to 9 digits |
| The answers kept as drafts and run by the program from its files | net energy within 0.02 % |
| Worth of an owner by the fast model against the full one | within 0.6 % of the farm's energy |
| The middle farm leaves: split and cut off; with a strip of land round it: not split | as by hand |
| A planted home over the limit | no answer makes it worse; *within the limits* clears it |
| The same seed twice | the same positions |
| More signatures | never fewer turbines, never less energy for the same number |
