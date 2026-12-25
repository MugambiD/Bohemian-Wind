# Shadow flicker stops and neighbours

**What it does.** Works out the shadow flicker at every home from your turbines and those of neighbouring farms together, at windows that may face one way, and gives the hours to expect beside the worst case. Then it writes a calendar of stops, by turbine, date and clock time, that keeps every home within the limits you set.

> **[COMPLIANCE]** A screening estimate. The calendar shows what stops would be needed and what they cost. It is not a control setting, and it does not say what an authority asks for.

| | |
|---|---|
| Tool | Shadow flicker stops and neighbours (`bohemian-wind tool run flicker_schedule`), module *Environmental and social screening* |
| Label | Experimental |
| Code | `bohemian_wind/environment/flicker_plan.py`, on `flicker.py` and `solar.py` |
| Changes a project's result | No |

## Method

**Which minutes count.** The same as in *Shadow flicker at homes*: every minute of a year, the sun as a point at least 3 degrees up, the rotor square to the sun, within ten rotor diameters. Hills can hide the sun if you ask for it. New here:

| | |
|---|---|
| Several farms | Every turbine has its own hub height and rotor. A minute counts once, however many turbines shade the home |
| Windows | A home with a direction sees the sun only from in front of the glass. A home without one is taken as a glass house, open to every side |
| Distance by blade width | Option: shadows count as far as the blade covers a fifth of the sun's disc, which is 682 mean blade widths. A strip that covers a fifth of a disc is 0.158 of it wide, and the sun is 0.533 degrees across |

**Hours to expect.** The worst case set against the share of daylight with sun, the rotor standing across the wind of each direction of the wind rose, and the share of time running, as `flicker.py` does. The three are taken as independent.

**The stops.** They go by the worst case. A minute is taken away by stopping every one of your turbines that shades the home in that minute.

1. On days with more minutes than the limit, the first minutes of the day's shadow are cut.
2. If the year is still over, whole shadows are cut, the longest first, so that the stops are few and long.
3. Stops that turn out not to be needed, because a stop for another home did the work, are put back.

It is a good calendar, not a proven smallest one. Where a neighbour alone brings a home over a limit, your turbines are stopped so that they add nothing there, and the home is named.

**The clock.** Give the hours from UTC, or the name of a time zone where the clock changes in summer. Without either, the zone of the site's longitude is used, and the result says so: it may not be the clock of the country.

The energy of these stops is counted here for itself. [All stops and quiet modes on one clock](stops-on-one-clock.md) counts it together with the other stops, each step of time once.

## Inputs

- Turbines, neighbours (`farm`, `hub_m`, `rotor_m` if they differ), homes (`facing` in degrees and `window_m` above the ground, if known).
- For the hours to expect: the share of daylight with sun, one figure or twelve, and a wind rose with `direction_deg`, `frequency` and, if known, `running`.
- For the energy: the mean output of a turbine while it runs. It is your figure.

## Starting values

| Value | Source |
|---|---|
| 30 hours a year, 30 minutes a day, worst case | World Bank Group, EHS Guidelines for Wind Energy, August 2015, paragraph 39. Check the current rule |
| 3 degrees, window 2 m high, ten rotor diameters | as *Shadow flicker at homes* |
| 2 minutes added before and after each shadow | an assumption: the sun is a disc and takes about a minute to pass the blade tip, and a rotor needs time to stop |

## Limits

- Trees, buildings, curtains and clouds are left out of the worst case and of the stops.
- The calendar is for one year. In another year the sun is back at the same place within a day.
- The time stopped counts every minute of the calendar. In service a light sensor lets the turbine run when the sun does not shine: the result gives that figure beside it when you give the share of sun.
- One window for each row. A house with two windows needs two rows, and each is judged on its own.

## How it was tested

`tests/test_flicker_schedule.py`, 9 tests:

- One farm: the hours, the most minutes on a day and the expected hours are those of `flicker.py`, also behind a ridge.
- With the stops, every home is within both limits when all shadows are counted again. No turbine stops without a shadow on a home. A sample of the stops taken out one by one: each time a home goes over.
- One home and one turbine: the minutes stopped are exactly what is over 30 on each day.
- A neighbour's shadow stays when your turbines stand.
- Windows to the east, west and north of a turbine due east.
- The fifth of the sun against the area of a strip through a disc.
- Clock times, summer time, and the calendar file's lines.

These check the arithmetic. No calendar has been compared with shadows seen at a house.

## Sources

- World Bank Group, [*Environmental, Health, and Safety Guidelines: Wind Energy*](https://documents1.worldbank.org/curated/en/498831479463882556/pdf/110346-WP-FINAL-Aug-2015-Wind-Energy-EHS-Guideline-PUBLIC.pdf), 7 August 2015, section 1.1.4.
- LAI, *Hinweise zur Ermittlung und Beurteilung der optischen Immissionen von Windenergieanlagen*: the rule that a shadow counts when the blade covers a fifth of the sun.
- IETF, RFC 5545, *Internet Calendaring and Scheduling*: the calendar file.
