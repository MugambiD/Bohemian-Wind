# Substation and line to the grid

Tool: `grid_connection` (module Grid, storage and offtake). Label of the tool: Experimental. Label of the calculation
(`electrical:grid_connection`): Experimental. The calculation is checked, as below; no higher label has been given.

[COMPLIANCE] A comparison of connections, not a grid study, and not for financing decisions. The capacity of the grid, short
circuit, protection, stability, harmonics and the grid code are left out. Any of them can rule a connection out.

## What it does

It takes one or more ways to connect a wind farm: a voltage, a length, a line and its transformers. It gives for each, side
by side and in your order:

- what the line and the transformers can carry, and what would be held back;
- losses at full load and over the year, and the energy that reaches the grid;
- the voltage at the substation, and the reactive power to add for a power factor at the point of connection;
- your own costs, if you type them, and the value of the energy lost.

It ranks nothing. A table lists what only a grid study can say.

## Method

**Chain.** Collector busbar, transformers side by side, line, point of connection. The grid holds the voltage there. The load
flow is the one of the [collector network](collector-network.md).

**Line.** Resistance at 75 °C. Reactance 2πf × 2·10⁻⁷ ln(GMD / GMR) and capacitance 2πε₀ / ln(GMD / r) for each metre. The
line is a pi circuit corrected for its length with hyperbolic functions, so long lines are right too.

**Rating of the line.** The current at which a conductor of 75 °C gives off as much heat as it takes up, from its own losses
and the sun (the steady heat balance of IEEE Std 738), in air of 40 °C with a wind of 0.6 m/s and full sun.

**Transformers.** Series impedance from the short-circuit voltage and the load losses, iron losses all year. The rating falls
by 1 % for each degree of the yearly mean air above 20 °C. Without a typed size, the smallest common size is taken that
carries the farm at the power factor wanted.

**What caps a line**

- Heat: the rating above.
- Natural load: V² / Zc, at which a line neither makes nor takes reactive power.
- Voltage: the power that moves the voltage at the far end by 5 %.
- Angle: V² sin 30° / (Zc sin βl). It stands in for stability, which this tool cannot judge.

**Reactive power.** The load flow is solved for the Mvar at the busbar that gives the wanted power factor at the point of
connection, giving and taking. What the turbines can do themselves is taken off if you type their power factor.

**Year.** 101 levels of load, with hours from an hourly output or from a wind climate and a plain power curve. In a project
the output is the layout's own, as it comes out of the [cables](collector-network.md): before the electrical loss that the
layout assumes, and after the *Energy lost in the cables before the substation*, which the newest run of that tool gives. So each loss is taken off once,
and the energy given here is the one at the grid connection.

## Starting values

| Value | Default | Where it comes from |
|---|---|---|
| Conductor | aluminium on steel, 28.9 Ω mm²/km at 20 °C | Fits the open 110 kV types of pandapower within 1 % |
| Phase spacing | 1.2 m plus 3.1 m for each 100 kV | A working rule |
| Transformer losses | 14 kW iron and 102 kW load loss at 25 MVA, growing with the size | Fits the open 25, 40 and 63 MVA types of pandapower within 7 % |
| Short-circuit voltage | 12 % | A working value |
| Weather for the line | 40 °C, 0.6 m/s, 1,000 W/m² | Common in line ratings; provisional |
| Power factor | 0.95 both ways | Common in grid codes; the one of your country decides |

## Limits

- Nothing is known of the grid behind the point of connection. A short distance is not a sign of capacity.
- One rating for the whole line. Sag, joints, crossings and breakers can bind first.
- The tap changer of the transformers is not modelled: the voltage of the collector busbar moves with the load.
- Losses in the turbine transformers come before this tool, and so do those in the cables where no loss is given for them.
- With a cable instead of a line, type its four values. The program has no example for high-voltage cables.

## How it was tested

`tests/test_grid_connection.py`, 16 tests. Four need pandapower and four need linerate, optional installs for testing only.

| Case | Reference | Result |
|---|---|---|
| Drake conductor, 24.8 feet, 60 Hz | Grainger and Stevenson: 0.788 Ω a mile, 8.85·10⁻¹² F/m | 0.789 and 8.851 |
| Example conductors of 149, 243 and 490 mm² | open table of pandapower | resistance 0.1 %, reactance 1 %, capacitance 2.2 %, rating 2.7 % |
| Heat taken by the wind, Drake at 100.7 °C | IEEE Std 738, annex B: 83.061 W/m | 83.009 W/m |
| Heat radiated at 100 °C | CIGRE brochure 601: 39.1 W/m | 39.1 W/m |
| Rating in four kinds of weather | linerate 5.1 | within 0.1 % |
| Line and transformers at 66, 132 and 220 kV | pandapower 3.5.6 | power within 10⁻⁶ MW, voltage within 10⁻⁸ |
| Open line of 400 km | 1 / cos(βl) | within 10⁻⁶ |
| Line at its natural load | level voltage, no reactive power | the same |
| Power over 300 miles against the natural load | St. Clair's curve: about 1.0 | 0.99 |
| Losses of 80 MW over 10 km | by hand | within 2 % |
| Energy made | delivered + lost + held back | equal |

## Sources

- J. J. Grainger and W. D. Stevenson, Power System Analysis, 1994, chapters 4 to 6.
- IEEE Std 738, calculating the current-temperature relationship of bare overhead conductors. CIGRE technical brochure 601, 2014.
  Both published examples were read through the test files of linerate.
- H. P. St. Clair, Practical concepts in capability and performance of transmission lines, 1953; R. D. Dunlop, R. Gutman and
  P. P. Marchenko, Analytical development of loadability characteristics for EHV and UHV transmission lines, 1979.
- linerate, Statnett (MIT licence), and pandapower (BSD licence): used for testing, not part of the program.
