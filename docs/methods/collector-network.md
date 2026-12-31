# Cables from the turbines to the substation

Tool: `collector_network` (module Preliminary civil and electrical works). Label of the tool and of its layouts: Experimental.
Label of the load flow (`electrical:radial_flow`): Experimental. The calculation is checked, as below; no higher label has been given.

[COMPLIANCE] A comparison of cable layouts, not a design. Short circuit, protection, switching, earthing, joints, soil and
land are left out. It must not be used for financing decisions.

## What it does

It lays the cables that gather the power of the turbines in three ways, puts a cable on every stretch, and sets the results
side by side: length of cable and of trench, losses at full load and over the year, voltage change, reactive power. It ranks nothing.

## Method

**Layouts**

- *Shortest tree* (Prim): the least trench that joins every turbine. It has no limit on what one cable carries, so cables
  often lie side by side near the substation. Read it as a lower bound for the trench.
- *Branches*: a tree in which no cable has more turbines behind it than the largest cable can carry. It starts from the rule
  of Esau and Williams (1966) and from the strings below. Turbines are then hung on a nearer one while that shortens the whole.
- *Strings*: no branches. The savings rule of Clarke and Wright (1964) and a sweep round the substation are both tried. Each
  is improved by moving single turbines and by reversing stretches, on farms of up to 60 turbines. The better one is kept.

A link that crosses a cable already laid is not made where another exists. Crossings that are left are counted.

**Lengths** are straight lines, or run along the roads you give. Along roads the tool counts the cable and the trench apart,
as several cables can share one trench. An extra length is added to the cable, 5 % at first.

**Closed ground.** With a [restrictions register](restrictions-register.md) and no roads to follow, a cable goes round the areas
that hold for cables, on the shortest way over cells of 10 to 60 m. Each finished cable is checked against the entry itself.
One that still runs through it is named with its metres. Crossings are then not counted.

**Load flow.** Every stretch is a pi circuit with resistance, reactance and capacitance. Turbines feed fixed power, and the
substation holds the voltage. Currents are added up from the far ends and voltages worked out back again until nothing moves.

**Size of each cable.** The smallest that carries its current. With a price in the cable table and the value of a lost MWh,
it is the one with the least price plus lost energy over the life. The program has no price of its own.

**Losses over the year.** The load flow is solved at 101 levels of load. The hours at each level come from an hourly output
of the layout, or from a wind climate and a plain power curve that rises with the cube of the wind.

In a project the output is the layout's own, as it enters the cables: after the wakes and every other loss, and before the
electrical loss that the layout assumes. That loss is what this tool works out, so it is not taken off first. The year has
8,766 hours, as the yearly energy of the layout has. With another power for the farm than the layout's, the tool stops and
asks: *Bring the project's output to this power* scales it, and the result says so.

No hour can pass the rated power. Where the hours of the typical year would, on the way to the energy of the layout, those
of high output count a little more instead. Hours that never come up to that energy are passed over for the next source:
the measured hours, then the wind climate. When none of them reaches it, the first caution says what the hours give and
what the layout asks for, both as a share of the full output. A file of your own that never comes up to 60 % of the power
of these turbines in the whole year is questioned: it may belong to a smaller wind farm.

**Example cables.** Without a table of your own the program works out invented cables from the size of the conductor:
aluminium, plastic insulation (XLPE), three single cores touching in the ground.

- Resistance 30.5 Ω mm²/km at 20 °C, warmed to 90 °C, with skin effect.
- Reactance and capacitance from the geometry.
- Current from the heat that insulation, sheath and soil let through (the thermal ladder of IEC 60287).

## Starting values

All are provisional working values: 33 kV; 90 % of the cable rating kept; 5 % extra length; soil of 25 °C and 1.2 K m/W with
0.8 m of cover for the example cables; power factor 1 at the turbines; a warning at 5 % of voltage change.

## Limits

- All three layouts are good answers found by rule, not proven best ones.
- Only cables lose energy here. Turbine transformers, the substation and the line to the grid are not in the figures.
- One rating holds for a cable wherever it lies. Cables side by side in one trench warm each other more than the 90 % allows.
- Resistance is that of a warm cable at every load, which puts the yearly loss a little high.
- Except for a restrictions register, streams, land boundaries and rock on the way are not looked at when lengths are straight.

## How it was tested

`tests/test_collector.py`, 14 tests. Four of them need pandapower, an optional install for testing only.

| Case | Reference | Result |
|---|---|---|
| One line, voltage and loss | closed solution of the quadratic | equal to 1 part in 10⁹ |
| Four farms of 18 turbines at 0, 5, 60 and 100 % load | pandapower 3.5.6 | voltages within 10⁻⁹, losses within 10⁻⁷ MW, currents within 10⁻⁴ A |
| Strings on eight farms of 7 turbines, 3 to a string | every possible way tried | never shorter; the best on seven, 2.6 % longer on one |
| Branches on four farms of 5 turbines, 2 to a cable | every possible tree tried | never shorter; the best on all four |
| Shortest tree of 10 and 40 turbines | SciPy's own | equal |
| Choice between two cables | break-even value worked by hand | changes over within 5 % of it |
| Roads that share a trench | 3,000 m of cable in 2,000 m of trench | the same |
| Yearly loss | loss at full load × loss factor × 8,760 h | within 0.5 % |

The example cables were set against the standard cable types of pandapower (12/20 kV, 95 to 240 mm²): resistance within 5 %,
reactance 7 %, capacitance 3 %, current 8 % (the example carries more). Against a maker's public data sheet for 19/33 kV
cables of 95 to 630 mm² (Prysmian, aluminium, light duty screen) they were within 3 % for resistance, 7 % for reactance,
8 % for capacitance and 4 % for current, taking the soil values above for the sheet's.

## Sources

- L. R. Esau and K. C. Williams, On teleprocessing system design, part II, IBM Systems Journal 5(3), 1966.
- G. Clarke and J. W. Wright, Scheduling of vehicles from a central depot to a number of delivery points, Operations Research 12(4), 1964.
- L. Thurner and others, pandapower, IEEE Transactions on Power Systems 33(6), 2018 (BSD licence; used for testing, not part of the program).
- IEC 60287, calculation of the current rating of electric cables; IEC 60502-2, nominal insulation thickness.
