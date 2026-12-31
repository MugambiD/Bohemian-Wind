# Output by month, hour and direction

**What it does.** Cuts a wind farm's hourly output into tables: mean output for 12 months by 24 hours, energy and capacity factor month by month with its range, and energy by wind direction, for the farm and for every turbine. Every table adds up to the energy of the file.

> **[COMPLIANCE]** Tables of a developer's estimate for a generic turbine. Not an accredited or bankable assessment, and not for financing decisions.

| | |
|---|---|
| Tool | Output by month, hour and direction (`bohemian-wind tool run production_tables`), module *Micrositing and energy* |
| Label | Experimental |
| Code | `bohemian_wind/energy/production.py`, `bohemian_wind/energy/series.py` |

## Method

- **Month by hour.** The mean of the records in each of the 288 cells. A cell with no record stays empty.
- **Month by month.** The energy of its records and its capacity factor. *Poor day* and *good day* are the daily capacity factors passed on nine days of ten and on one day of ten.
- **From year to year.** With the measured hours as well, the lowest and the highest capacity factor of the same calendar month in different years. A month counts with 70 % of its hours.
- **By direction.** Sectors of 30, 22.5 or 10 degrees, the first round north. A record with no direction has a row of its own and is not spread over the others.
- **By turbine and direction** (from a project). The layout's own wake model runs again on the project's own wind, and its energy is summed by direction.

## Limits

- Hours are on the clock of the file, which is the logger's: often UTC, not local time.
- The typical year is put together from measured months. Its hours are one possible year, not a forecast.
- The table by turbine comes from the fitted wind climate, the farm's table from the hours. Their split over the directions can differ a little.
- A project whose wind or settings changed since the layout ran gives other sums: the tool says so.
- Another capacity than the layout's own is refused for the layout's own hours. The capacity factors would be those of no wind farm.

## How it was tested

`tests/test_energy_methods.py` and `tests/test_energy_tools_in_a_project.py`: every table adds to the energy of the file within 0.000001 GWh; a series of five records by hand, with a gap, a missing direction and a direction on the edge of a sector; the same month in different years; and, on the invented demonstration project, the turbines by direction against the layout's own P50, turbine by turbine.
