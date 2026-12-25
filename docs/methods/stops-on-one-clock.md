# All stops and quiet modes on one clock

**What it does.** Puts the stops for wildlife, the calendar of flicker stops, the plan of quiet modes for noise and the operating rules of the restrictions register on one clock, and counts each step of time once. Each of the first three has a tool of its own that counts for itself. Added up, their losses take some hours twice.

> **[COMPLIANCE]** A predicted loss of time and energy from the user's own rules. No statement that a requirement is met, none about any animal, and not for financing decisions.

| | |
|---|---|
| Tool | All stops and quiet modes on one clock (`bohemian-wind tool run stops_one_clock`), module *Environmental and social screening* |
| Label | Experimental |
| Code | `bohemian_wind/environment/one_clock.py` |
| Changes a project's result | No. The three tools keep their own results |

## Method

**The steps.** The farm's output is cut into the finest steps that any of the rules uses: one minute with a flicker calendar, five minutes with a rule for wildlife, otherwise the records as they are.

**The share.** Every rule says for each turbine and each step which share of its output it takes. A stop takes all of it. A quiet mode takes what the plan gives up, divided by the output of the full mode at that wind speed. A step that is half inside a stop counts half.

**Counted once.** Where several rules hold for a turbine in the same step, the one that takes most counts.

**Three figures** for each rule and each kind of rule:

| Figure | Means |
|---|---|
| By itself | What it would take if it were the only one |
| Only this one | What comes back when it alone is taken out |
| All together | Everything, each step of each turbine once |

Where rules overlap, the figures by themselves add up to more than all together, because the shared time is in each of them. The figures of only this one add up to less, because it is in none. A rule that stands twice, once in the register and once in the tool for wildlife, therefore shows nothing under "Only this one".

**Each turbine's output.** A project holds the output of the whole farm for every hour. It is shared out by the energy of each turbine in a year, or by their number when the file says no energy, and the result says which.

**The clocks.**

- Rules for wildlife and of the register: by the clock of the site, sunset and sunrise worked out for the place. A night belongs to the month and the date it begins on.
- Flicker stops: from the times in UTC in the calendar, moved to the year of the output by month, day and time.
- Quiet modes: by time of day and by the nearest wind speed of the plan. The noise tool knows how long day, evening and night last, but not when they begin, so you say when the day begins.

## Inputs

- The hourly output of a layout and its turbines. Without a time series there is no figure, and the tool says what is missing.
- The latest runs of *Stops for wildlife*, *Shadow flicker stops and neighbours* and *Noise limits, neighbours and quiet modes*. In a project they are filled in. A run made for other turbine positions is left out, and the result says so.
- The restrictions register. Its operating rules with months, dates, hours, wind, temperature or rain join in. A stop on something that is detected, such as a bird in the air, is recorded and not counted: enter its hours as a rule of your own.

## What comes out

- `three_figures.csv`: every rule with its hours and its three figures.
- `all_stops_by_record.csv`: every record with the share lost, counted once, and the output left.
- The energy lost by month.

## Starting values

The day begins at 07:00 for the plan of quiet modes. A working figure: a country's own rule on noise says it.

## Limits

- A turbine in a gust, in a wake or in service has another output than its share of the farm's. The wakes of the turbines that run on do not change here.
- One wind speed holds for the whole farm. The speeds in the plan of quiet modes are taken as those at the hub.
- A rule for a part of the turbines is spread over all of them, because nobody has said which ones.
- Stopping and starting take time that is not counted.
- It predicts. A loss that was measured at the turbines belongs in a table of its own and is never added to it.

## How it was tested

`tests/test_counting_once.py`:

- A day of two turbines worked out by hand: a night without turbines, a shadow that begins before it, and a quiet mode that ends after it. 120, 5 and 3.6 MWh by themselves; 114.8, 3 and 0.4 of only this one; 123.4 all together.
- A stop for wildlife and one for flicker in the same ten minutes on one turbine: lost once. A quiet mode and a stop in the same step: the stop counts.
- Windows over midnight, over the new year and by the sun, on the site's clock.
- The three tools give the figures of version 0.7.0-dev, taken with that version's own code on the same inputs. The rules for wildlife give the same energy here as in their own tool, within 0.5 %.

These check the arithmetic. No figure has been compared with the records of a wind farm.
