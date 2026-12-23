# Fitted wind against the records

**What it does.** Works out the yearly energy of one turbine from a mast's records in nine ways, on the same wind and the same power curve, and says why they differ. The program's own way stays the default.

> **[COMPLIANCE]** A comparison of calculations for one turbine, with no wakes and no losses. Not an accredited or bankable assessment, and not for financing decisions.

| | |
|---|---|
| Tool | Fitted wind against the records (`bohemian-wind tool run energy_methods`), module *Micrositing and energy* |
| Label | Experimental |
| Code | `bohemian_wind/energy/methods.py` |

## Method

| Way | How |
|---|---|
| Record by record (the yardstick) | Every record through the curve. A calendar month weighs its days in a year, however many records it holds |
| Weibull in each sector, scaled (the program's way) | Maximum likelihood in 12 sectors. A sector with under 200 records borrows the shape of all directions. All are scaled to the mean of monthly means when twelve calendar months were measured |
| Weibull in each sector, as fitted | The same without the scaling |
| One Weibull, scaled | One fit for all directions |
| Weibull that keeps the energy, scaled | In each sector, the fit with the records' mean cube and their share above the mean |
| Histogram | Steps of 0.5 m/s, each at its middle |
| Hourly means | The records averaged to hours first; an hour needs two thirds of them |
| Each record's density | Every wind speed times (density / mean density)^(1/3) |
| Every record the same weight | No balance of the months |

The difference of the program's way is taken apart into the fit itself (as fitted, against every record at the same weight) and the balance of the seasons (the rest).

## Inputs

The checked time series of a mast (`timeseries_by_height.csv` of a mast data run), the hub height, and a generic turbine or your own power curve. The wind goes to the hub with the measured shear exponent. Air density comes from the mast's thermometer and barometer when it has them.

## Limits

- The yardstick is not a measured energy. It shows what a fitted distribution adds or takes away.
- One turbine, one place: no wakes, no terrain.
- A calendar month that was never measured is missing from every way alike. One with few records still weighs its full days in the yardstick: the tool says when that is so.

## How it was tested

`tests/test_energy_methods.py`:

- The fitted energy equals the program's own sum, sector by sector, and the fit equals the program's own fit.
- A wind drawn from a Weibull gives the same energy every way, within 0.6 %.
- By hand: hours that swing between 4 and 8 m/s lose 25 % of a cubic energy; density against wind; a January measured twice.
- The planted fault: a wind with two faces. One Weibull is off by more than 3 % and the two peaks are found.
- On 47 public masts the program's way is 2.1 % off on average at 7.5 m/s, and it misses the mark set beforehand: [the results](../validation/energy-methods.md).

## Sources

- I. Troen and E. L. Petersen, *European Wind Atlas*, Risø National Laboratory, 1989: the fit that keeps the energy.
- IEC 61400-12-1: the correction of the wind speed for air density.
