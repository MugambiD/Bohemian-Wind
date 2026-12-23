# Line limit that follows the weather, and wind with sun on one connection

Tools: `line_rating` and `hybrid_connection` (module Grid, storage and offtake). Label of both tools: Experimental. Label of
the rating of the conductor (`electrical:line_rating`): Experimental. The calculation is checked, as below; no higher label has been given.

[COMPLIANCE] First figures for deciding whether a question is worth a study. The owner of a line sets its rating, and the grid
company and the regulator say what may share a connection. Not for operating a line, and not for financing decisions.

## Line limit that follows the weather

The wind that turns the turbines also cools the line. A line can often carry more in the hours that need it, and sometimes less.

**Method**

- The current that holds a bare conductor at 75 °C is found from its heat balance (IEEE Std 738): its own losses and the sun
  against wind, still air and radiation.
- The fixed rating uses one careful weather: 40 °C, 0.6 m/s across the line, full sun.
- The other rating uses the air and the wind of each hour. Wind at the hub is brought down to 10 m with a shear of 0.2.
- The wind is taken to blow at 20° to the line in every hour. A line has bends, and the span the wind runs along decides.
- Each hour, what the farm makes above the limit is held back. A limit of the grid or of the equipment holds on top of both.

**Limits**

- One weather record does not hold along a route. Sheltered spans are warmer.
- Steady state: the conductor is taken to be at the temperature of its hour.
- Sag, joints, breakers, transformers, voltage and stability can bind first. The tool warns of each.
- Without a sun column, 1,000 W/m² is used in every hour, the careful side.

## Wind, sun and a battery on one connection

**Method**

- Your hourly wind and solar files are added hour by hour. What goes above the limit of the connection is held back.
- The battery stores only what would be held back, and sends it when there is room. It uses the rule of the `storage` tool: the
  round-trip loss is split between the way in and the way out.
- What is held back is shared between wind and sun as each made it in that hour.
- Wind alone, sun alone, both, and both with the battery are shown side by side, and then other amounts of sun.

**Limits**

- The solar output is your file, as it is. This program makes no solar yield estimate.
- No price, forecast, ageing or grid service. No losses between the plants and the connection.
- Whole-hour time zones only. The tool warns when the sun shines at midnight on the wind's clock.

## How it was tested

`tests/test_line_rating_and_hybrid.py`, 5 tests, and the conductor in `tests/test_grid_connection.py`.

| Case | Reference | Result |
|---|---|---|
| Heat balance of a Drake conductor | IEEE Std 738 annex B: 83.061 W/m by wind; CIGRE brochure 601: 39.1 W/m by radiation | 83.009 and 39.1 W/m |
| Four kinds of weather | linerate 5.1 | within 0.1 % |
| A year of windy cool and still hot hours in turn | worked by hand | equal, and the weather takes as well as gives |
| Wind of 40 MW, four hours of 30 MW of sun, connection of 50 MW | by hand: 80 MWh a day held back, 64.8 given back by a battery at 81 % | equal |
| Energy made | sent + held back + lost + left in the battery | equal over the year |

No line in service was compared.

## Sources

- IEEE Std 738, calculating the current-temperature relationship of bare overhead conductors.
- CIGRE technical brochure 601, Guide for thermal rating calculations of overhead lines, 2014.
- linerate, Statnett (MIT licence): used for testing, not part of the program.
