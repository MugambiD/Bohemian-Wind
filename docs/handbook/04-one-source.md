# One source for every quantity

A project shows the same figure in many places: on the screen, in a tool, in a report. In Bohemian Wind each figure is worked out once and kept in one place. Everything else reads it there.

## Where each thing is kept

| What | The one place | What it holds |
|---|---|---|
| Energy of a layout | `energy/record.py` | Energy in free wind, the wakes, every other loss once, the energy at the grid |
| Cost of a layout | `economics/record.py` | Your unit costs on the lengths and volumes of this layout, and the cost of energy |
| Return, life, ageing, years of construction | `economics/terms.py` | Settings of the project. Every cost tool reads them |
| The ground under the turbines | `landstates.py` | Six states: signed, in negotiation, unknown, refused, restricted, needs a check |
| All layouts beside each other | `comparison.py` | One table, with what changed and why, and the one you chose |
| What is known about the turbine you clicked | `chosen.py` | Wind, energy, nearest home, land, road, cable |
| What a setting means and where it starts | `definitions.py` | Name, unit, meaning, starting value, source |
| What is out of date | `standing.py` | What each result rests on, and whether it still stands |
| The tasks and the modules | `tasks.py`, `modules.py` | Which tool belongs where, at which level |
| The models | `models.py` | Method, assumptions, evidence, licence and label of each |

## The energy, step by step

`free wind  −  wakes  −  each other loss  −  the electrical loss  =  energy at the grid connection`

The electrical loss is one of two:

- **assumed:** a share from the table of losses. This is how a project starts;
- **calculated:** what your own cables, transformers and line lose over the year.

You choose in *Layout and energy*. The record says which one it holds. The two are never added.

The P50 belongs to an average year of {{energy.wakes.HOURS|thousands}} hours. A table by hour shows a calendar year of 8,760 hours and says so.

## What is out of date

A result remembers what it was made from: the places of the turbines, the wind, the land, a file, a setting. It stands as long as each of these is the same. The clock plays no part. Move a turbine and move it back, and the earlier results stand again.

Results of version 0.8.0-dev and before did not note this. They kept a fingerprint of each input file, and the program compares it with the file of today. A result that an earlier version worked out in another way is named, with what that version did, and is not used. An older result never stands before a later one that says what it rests on. *Bring them up to date* makes each of them anew, and the older one stays in its folder.

| You change | Out of date then |
|---|---|
| One turbine, or the hub height | Energy, noise, flicker, roads, cables, line, costs, cash flow |
| The direction of the vane | The wind map and all that follows |
| The tariff | The cash flow, and what reads it |
| The cost of a metre of road | The costs and the cash flow |
| The state of a parcel | The figures for land, and the decision record |
| The name of the project | Nothing |

![A turbine has moved: two results are out of date, each with its reason, and one button brings them up to date](images/out-of-date.jpg)

`bohemian-wind update FOLDER --list` says the same on the command line. What each tool rests on stands in the list **What rests on what** of the built handbook.

## The comparison of layouts

The table shows energy, losses, lengths, homes over a limit, land by state, capital, cost of energy and return. Under it stands what changed from one layout to the other, and why: fewer turbines, less wind, more wake, a longer road. It gives no overall score. You choose, and your choice is kept with the date.
