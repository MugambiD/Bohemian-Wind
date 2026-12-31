# Losses of the wind farm

**What it does.** Puts every loss of a wind farm in one table that says, row by row, what the figure stands on: *calculated*, *measured*, *assumed* or *not considered*. It refuses a loss that would be taken off twice, and works out the losses that follow the hours from the farm's hourly output.

> **[COMPLIANCE]** A developer's table of losses, most of them assumed. Not an accredited or bankable assessment, and not for financing decisions.

| | |
|---|---|
| Tool | Losses of the wind farm (`bohemian-wind tool run loss_budget`), module *Micrositing and energy* |
| Label | Experimental |
| Code | `bohemian_wind/energy/losses.py`, `bohemian_wind/energy/series.py` |
| Changes a project's result | No. The table in Layout and energy stays as it is |

## Method

**The table.** One row a loss: category, name, per cent, basis, where the figure comes from, its uncertainty (1 sigma, in points), what it changes with, and what else the row holds. A calculated or measured figure without its source is refused. A category with no row is listed under *Not considered*, never left out in silence.

**Order.** Losses multiply, each on what the ones before it leave. The order is: wakes inside the farm, wakes of neighbours, blockage, power curve performance, high-wind hysteresis, high-temperature derating, icing, degradation, noise, shadow flicker, wildlife and other curtailment, turbine availability, balance of plant, electrical, grid availability, other, and last the export limit. For fixed percentages the order changes the megawatt hours of a row, not the total.

**Losses that follow the hours.** Each is the energy without it less the energy with it, taken one after the other through every record of the series. The table also shows what each would take if it were the only one.

| Loss | How it is worked out |
|---|---|
| High-wind hysteresis | The turbine stands from the record that reaches cut-out until the wind is under the restart speed. A gap in the record starts afresh, running. On the mast's 10-minute records when they are given, with the farm's own output curve; otherwise on the hours |
| High temperature | The highest power at each air temperature, on straight lines between the rows of a table you give |
| Curtailment orders | Months, hours, wind speed, direction, temperature; the power still allowed; the share of the turbines told |
| Export limit | The lower of the output and the limit, one figure or one an hour |
| Outages that follow the wind (option) | The share of a record lost is the average outage times 1 + b (v / mean v - 1), scaled to a mean of 1. b is yours: 0 is no link, 1 is in proportion to the wind |

**Degradation.** For a rate d a year on the year before, over n years, the mean loss is 1 - (1 - (1 - d)^n) / (n d), the first year whole.

**Counted twice.** *Refused*, because it is certain: wakes in the table when the energy is after wakes already; any loss on a net energy; noise curtailment on a noise mode's power curve; neighbours' wakes when they stood in the wake calculation; grid outages when the hourly export limit holds them as noughts; a row beside a calculation of the same loss; the same row twice. *Questioned*, because it may be: a row that covers several losses, one of which is taken off on its own; a row whose words name another loss; an export limit typed in as a per cent.

## Inputs

- The hourly output of a layout (`hourly_output_typical_year.csv`), or any table with an output in MW. The energy after wakes is used, so that nothing is taken off twice.
- A table of losses: a file this tool wrote and you changed, a project's own table, or the program's starting values.
- Limits, deratings and orders: always yours to give. No manufacturer's table comes with the program.
- The capacity of the farm whose output this is. An output that goes more than 2 % above it is refused, and brought to no other size.

## Starting values

The seven rows of Layout and energy, unchanged: turbine availability 3 %, balance of plant 0.5 %, grid 1 %, electrical 2.5 %, power curve 1 %, degradation and soiling 1 %, other curtailment 0.5 %. Together 9.15 %. All are working assumptions of the program, not measured values. Hysteresis, derating, curtailment, export limit and a yearly degradation are off until you give them.

For setting a degradation rate: 1.6 ± 0.2 % a year was found for farms in the United Kingdom (Staffell and Green, 2014) and 0.17 to 0.53 % a year over the first ten years in the United States (Hamilton and others, 2020). The two differ by a factor of three to nine: neither is a default here.

**The record of a layout.** *Layout and energy* shows its energy from the wind to the grid connection: the gross energy, the wakes, each other loss once, and what is left. Every tool, cost and report takes the energy from there. The electrical loss is the row of the table, or the one that the project's own cables, transformers and line give (`layout.electrical`, `bohemian_wind/energy/record.py`). The record says which.

## Limits

- From hourly means, high-wind hysteresis is a lower limit: short gusts past cut-out are hidden. Give the mast's 10-minute records to see them. Their share is then taken evenly off all hours.
- Every turbine stops, starts and is curtailed on the one wind speed of the series. In a real farm each does so on its own.
- Outages and fixed percentages are spread evenly over the records. Real outages come in blocks, so an export limit after them is met a little too rarely.
- An order by night uses clock hours, not sunset and sunrise, and the clock is the series' own.
- When some turbines are told to stop, the wakes of the others do not change.
- The uncertainty of the losses takes the rows as independent, and counts only the rows that state one.

## How it was tested

`tests/test_losses.py`, 23 tests:

- Today's table gives today's loss, 9.1493 %, to the last bit, forwards and back into Layout and energy.
- Four hours by hand: 22 MWh, less 1.0 for heat, 2.1 for cables and 0.6 for the connection, is 18.3 MWh. The export limit alone would take 3.0, not 0.6.
- Hysteresis, orders (over midnight, over the turn of the year, across north), outages that follow the wind (12.6 % of the energy for 10 % of the time) and degradation (1 % a year over two years is 0.5 %) against hand calculations.
- Every rule on counting twice: a table that breaks it, and one that does not.
- The rows multiply to the total and add to the energy lost. The same inputs give the same files, byte for byte.

These check the arithmetic. No loss has been compared with the records of a working wind farm.

## Sources

- J. C. Y. Lee and M. J. Fields, *An overview of wind-energy-production prediction bias, losses, and uncertainties*, Wind Energy Science 6, 311-365, 2021, [doi 10.5194/wes-6-311-2021](https://doi.org/10.5194/wes-6-311-2021): the usual categories.
- I. Staffell and R. Green, *How does wind farm performance decline with age?*, Renewable Energy 66, 775-786, 2014.
- S. D. Hamilton, D. Millstein, M. Bolinger, R. Wiser and S. Jeong, *How does wind project performance change with age in the United States?*, Joule, 2020.
