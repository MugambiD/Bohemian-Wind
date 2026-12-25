# Stops for wildlife: time and energy

**What it does.** Turns rules such as "April to October, from half an hour before sunset to sunrise, when the wind is low and the air is warm" into a timetable, and works out from the farm's hourly output how much time and energy they take.

> **[COMPLIANCE]** A timetable and its cost, from figures you type. The program suggests no rule and makes no statement about what one does for any animal: that is for an ecologist. Not an environmental assessment, and not for financing decisions.

| | |
|---|---|
| Tool | Stops for wildlife: time and energy (`bohemian-wind tool run wildlife_stops`), module *Environmental and social screening* |
| Label | Experimental |
| Code | `bohemian_wind/environment/wildlife.py` |
| Changes a project's result | No |

## Method

**The sun.** Sunset and sunrise are when the top of the sun touches a level horizon, its middle 0.833 degrees below it, for the place and every day.

**A rule** holds when all its conditions do: months, a window from one moment to another, wind at the hub below, air warmer than, rain below. A moment is a clock time, or hours before or after sunset or sunrise. A window that crosses midnight is one night, and belongs to the month it begins in.

**Shares of an hour.** Each record is cut into pieces of five minutes. An hour in which the sun sets counts for the part after sunset.

**What it takes.** Energy lost = output × share stopped × share of the turbines told. Where two rules hold at once, the one that stops more counts, so nothing is taken twice. Each rule has two figures: by itself, and only this one, which is what comes back when it alone is taken out. [All stops and quiet modes on one clock](stops-on-one-clock.md) counts these stops together with those for shadow flicker and the quiet modes for noise.

**What is not known** counts against the output. A missing wind speed or temperature is taken as meeting the condition, and the number of such records is given. A condition on rain is left out when the file has no rain.

## Inputs

- The hourly output of a layout (`hourly_output_typical_year.csv`), or any table with an output in MW, and the wind speed and temperature the rules need. Ten-minute records work too.
- Latitude, longitude, and the clock of the file in hours from UTC.
- One rule typed in, or a CSV of rules: `name, months, from, to, wind_below, temp_above, rain_below, turbines_pct`.

## What comes out

- Hours and energy by rule and by month, and the clock times through the year.
- `stops_by_record.csv`: every record with the share stopped and the output left.
- `curtailment_orders_by_clock_hour.csv`: the same rules by month and whole clock hours, for a table of losses that knows no sunset. The hours are widened to hold every minute of the window, so it takes a little more.

## Starting values

From sunset to sunrise, all turbines. No wind speed, temperature or rain is suggested.

## Limits

- One wind speed for the whole farm. In service each turbine goes by its own.
- Stopping and starting take time that is not counted, and the wakes of the turbines that run on do not change.
- Hills on the horizon are left out: in a valley the sun is gone earlier.
- An hourly mean hides the minutes in which the wind crosses the limit.

## How it was tested

`tests/test_wildlife_stops.py`, 6 tests:

- Sunrise and sunset at six places and days against the NREL Solar Position Algorithm, worked out with pvlib: within 45 seconds. A place where the sun does not set.
- Nights over midnight and over the end of a month, by the clock and by the sun, in hourly and ten-minute records.
- Each condition, a missing value, and a file without rain.
- Ten nights with low wind every second hour: 40 of 240 hours, by hand.
- The orders by clock hour hold every minute of the rule.
- Rules that make no sense are refused.

These check the arithmetic. No timetable has been compared with the records of a turbine.

## Sources

- Sun position: NOAA's solar calculator, after J. Meeus, *Astronomical Algorithms* (`solar.py`). Reference times: I. Reda and A. Andreas, *Solar Position Algorithm for Solar Radiation Applications*, NREL/TP-560-34302, 2008.
