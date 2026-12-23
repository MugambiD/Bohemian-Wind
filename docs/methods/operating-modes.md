# Operating modes, storm stops and hot air

**What it does.** Works out, record by record from a time series of the wind at hub height, what one turbine gives in each of its modes, what a schedule of modes costs (quiet nights, stops for bats and birds), what is lost while it waits after a storm stop, and what hot air takes. Each loss comes back as a row with its basis, in the layout of the energy step's table of losses, marked "calculated".

> [!IMPORTANT]
> **[COMPLIANCE]** Calculated on one measured period and on the curves given. A turbine's real control uses shorter means, gusts and the temperatures of its own components. For a permit or a contract the maker's own figures are needed. Not an accredited or bankable assessment, and not for financing decisions.

## Method

1. **Normal mode.** The curve of the normal mode in the site's air ([power curve in the site's air](air-density-power-curve.md)), from cut-in to cut-out. This is the starting figure.
2. **Storm stops.** Above the cut-out (10-minute mean) the turbine stops. It starts again only when the wind has fallen to the re-cut-in. The energy between the two is the loss. After a gap of more than an hour in the record the turbine is taken to run again.
3. **Schedule.** Rules are read from the first to the last, and the first that fits a record decides. A rule names a mode of the turbine, or `stop`, and when it holds: hours, months, wind directions, wind speeds, air temperatures. Hours may run over midnight and directions over north.
4. **Hot air.** The power is held below the highest power the maker allows at each air temperature, on straight lines between the rows of the maker's table. Outside the temperature limits the turbine stands still.

Each loss is worked out on what the one before it left: (1 − a)(1 − b)(1 − c) times the starting figure is the final one. Every calendar month counts by its length, so a month with many missing records does not weigh less.

## Inputs and assumptions

| Item | Value | Source |
|---|---|---|
| Schedule file | CSV with `name, mode, from_hour, to_hour, months, from_deg, to_deg, ws_min, ws_max, temp_min, temp_max, reason`; only name and mode are needed | the user |
| Re-cut-in | from the turbine's definition; when it is not given the loss after a storm is left out and the result says so | the maker |
| Gap after which the turbine is taken to run | 1 hour | the program's choice |
| Air temperature at the hub | thermometer less 6.5 °C a kilometre of height | standard atmosphere |
| Air density | one value for the whole year | |
| Year | 8,766 hours | as in the energy step |

A calculated loss takes the place of an assumed one, it does not come on top. The result names the row of the table of losses it stands for: "Operational curtailment", or the temperature part of "Degradation, soiling, temperature and altitude derating".

## Limits

- Hourly records average short storms away, so the loss after a storm stop comes out too small. The result says when the records are longer than ten minutes.
- Turbines also stop on gusts and on means shorter than ten minutes. That is left out.
- No start-up time after a stop, no extra wear, no availability.
- Missing temperatures or a missing derating table give no loss, and the result says that this is not known, which does not mean it is nil.
- One turbine alone: a quiet mode also weakens its wake on the others, which is left out.

## How it was tested

`tests/test_turbine_operation.py`, on invented curves:

- eight records by hand: cut-out 25, re-cut-in 22 m/s, two of seven running records lost after the storm (28.6 %);
- the storm rule against a plain loop written apart, on six random series of 4,000 records with gaps: every record the same;
- a quiet mode from 22:00 to 06:00 at a constant 12 m/s, and hot air at 20, 35, 40 and 46 °C, against the sum by hand (one part in a million);
- a stop for bats by hour, month, wind speed and temperature: the hours by hand; the first rule wins;
- the losses multiply to the total, and the energy step's own table reads the rows;
- the starting figure on 52,560 Weibull records against the integral of the curve (within 1 %).

**Label:** Experimental. The arithmetic is checked; no record of a real turbine's stops was available to test it on.

## Sources

- The storm control and re-cut-in values come from the maker's document. None is assumed.
- ICAO standard atmosphere, for the change of temperature with height.
