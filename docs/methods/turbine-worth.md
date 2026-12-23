# What each turbine brings

| | |
|---|---|
| Tool | What each turbine brings (`bohemian-wind tool run turbine_worth`), module *Turbines, layouts and energy* |
| Status | **Experimental** |
| Question | Which turbines of this layout carry their own weight, and which are dear? |
| Needs | A project with an up-to-date layout. For roads, cables and costs also the folder of a run of [From the layout to its cost in one go](design-chain.md) |

> **[COMPLIANCE]** A developer's comparison of positions on your own costs. Not a design, not a valuation, and not for financing decisions.

## How it works

| Figure | How it is worked out |
|---|---|
| Makes | The turbine's own energy in the whole farm, after wakes and the layout's losses |
| Adds to the farm | The energy of the farm with it less that of the farm without it. Each farm is a run of the layout's own wake model |
| Takes from the others | The difference of the two: what its wake costs the turbines behind it |
| Road only for it | The roads of the design are a tree. Without a turbine, its road is needed only as far as the last road that leaves it for a turbine that stays |
| Cable saved | The cable behind it runs on to the next turbine: along the old way where that is shorter, else straight across and as winding as the cables it replaces |
| Cost of each MWh it adds | Present cost of the farm with it less without it, over the present energy with it less without it. Your cost table and the same cash flow as the design |
| Farm's cost of energy without it | The same cash flow for the smaller farm |

**All the turbines at the end of a road** are also taken out together, up to a third of the farm. Two turbines at the end of a long road each look cheap alone, because the other one keeps the road.

## How to read it

- Above your tariff: the turbine costs more than it brings.
- Between the farm's cost of energy and your tariff: it earns something, and makes the farm's mean a little dearer.
- Costs given in all, such as the substation and the line to the grid, do not fall when one turbine goes. So most turbines come out below the whole farm.
- The rows do not add up. With one turbine gone, the next one is worth more.

## What it assumes

- The other turbines stay where they are. A new [search](layout-search.md) could use the freed place better.
- Foundations and crane pads are the farm's mean per turbine, stone and earth of the roads the mean per kilometre. A single dear foundation does not show.
- Directions in steps of 3° and speeds in steps of 1 m/s, scaled to the energy of the layout.
- Land, homes, noise and visibility are not in it.

## What it was checked against

- A turbine far from any other adds what it makes. In a row, the first adds less than it makes.
- Roads and cables on small trees whose lengths are known beforehand.
- The energies of all turbines add up to that of the layout.
- The farm without two turbines, typed into the cash flow tool by hand, gives the same cost of energy and the same present value to nine figures.

The energies rest on the default wake model, whose test against real farms is on the page [wake models](../validation/wakes-operating-farms.md).
