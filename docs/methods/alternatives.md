# Alternatives side by side, with their costs

**What it does.** Puts two to six alternatives in one table, each with its own costs and energy, and says which differences to the first are larger than what your inputs leave open. An alternative can be a turbine, a supplier, a layout, or a plan of roads and cables.

> **[COMPLIANCE]** A comparison of options on your own figures and ranges. Nothing is ranked. Not a financial model for a lender, and not for financing decisions.

| | |
|---|---|
| Tool | Alternatives side by side, with their costs (`bohemian-wind tool run compare_projects`), module *Project economics* |
| Label | Experimental |
| Code | `bohemian_wind/economics/compare.py`, on [the yearly cash flow](cash-flow.md) and [the study](economics-study.md) |
| Changes a project's result | No |

## What you give

**The costs.** One [cost table](cost-table.md) for all. A row with nothing under `alternative` belongs to every alternative. A row with `Layout A` belongs to that one, and `Layout A; Layout B` to both.

**The alternatives.** One of two ways:

- A CSV with `alternative`, `item`, `quantity` and `unit`: `energy` in GWh, `energy P90`, `capacity`, `turbines`, `rotor diameter`, `road`, `cable`, and anything else you price. A row can name another file under `file`, such as a layout's own bill of quantities or its lengths.
- A project folder. The layouts kept in it are compared, with their capacity and P50 energy. A layout that has been through [From the layout to its cost](design-chain.md) stands with the lengths and quantities of that design. One that has not stands on the shortest straight tree between its turbines, and the table says *rough lengths*. The CSV can add quantities to each.

## Method

**Side by side.** Each alternative goes through the yearly cash flow with its own amounts: capital, yearly costs, cost of energy, present value at the return you ask, return, payback. They stay in the order you gave.

**Paired draws.** Alternatives share most of what is uncertain. In each draw a cost row that several alternatives share has one value in all of them, and what is looked at is the difference to the first in that draw. What is common cancels.

**The error of the energy** has three parts:

| Part | Shared by | Size |
|---|---|---|
| Power curve | Alternatives with the same turbine, told by its power and its rotor | 6 % |
| Its own: wakes and losses | Nobody | 2.2 % |
| Wind | All | The rest of the uncertainty between the P50 and the P90 |

Nobody has measured this division. So the answer is worked out twice more, with all of the error in common and with none, and the table says whether the words change.

**The words.** A difference is *outside the spread* when nine draws in ten, from 5 % to 95 %, lie on one side of zero. Otherwise it is *inside the spread*, and your figures cannot tell the two apart.

**Footing.** An item priced for one alternative and not considered for another is named: the two do not stand on the same footing.

## Where there is no P90

Over complex terrain, without a mast, or when you do not say, the energy has no P90. It is then held at its value for every alternative, the spread holds the costs alone, and the result says so in the program's words.

## Starting values

| Value | Default | Where it comes from |
|---|---|---|
| Error that is an energy's own | 2.2 % | The program's uncertainty budget: 1 % for wakes and 2 % for losses, as the root of the sum of squares |
| Error of a power curve | 6 % | The same budget, for a generic curve |
| Link between the cost items | 0.5 | A provisional value half way |

## A change of layout changes the cost: a worked example

Every number is invented. Ten turbines of 4.5 MW stand far apart in layout A and closer together in layout B. B has more wake loss, and shorter roads and cables.

`alternatives.csv`:

```
alternative,item,quantity,unit,file
,capacity,45,MW,
,turbines,10,,
,rotor diameter,163,m,
Layout A,energy,160,GWh,
Layout A,energy P90,139,GWh,
Layout A,,,,bill_a.csv
Layout A,,,,lengths_a.csv
Layout B,energy,156.5,GWh,
Layout B,energy P90,136,GWh,
Layout B,,,,bill_b.csv
Layout B,,,,lengths_b.csv
```

`bill_a.csv` has 11,800 m of road at 180, ten pads at 55,000 and 5,600 m³ of concrete at 400. In `bill_b.csv` the road is 7,100 m. The lengths are 13 km of cable and 14 km of line for A, and 7.9 and 12.5 km for B.

The cost table takes roads, pads and foundations from the bill (`per` is `bill`, with the amount 1), the cables at 95,000 a kilometre, the line at 180,000 a kilometre, turbines at 900,000 a MW, transport at 420,000 a turbine, a substation at 5.2 million and a contingency of 7 %. The running cost is 36,000 a MW and year.

| | Layout A | Layout B |
|---|---|---|
| Energy, GWh a year | 160.0 | 156.5 |
| Roads, million USD | 2.12 | 1.28 |
| Collector network, million USD | 1.24 | 0.75 |
| Export line, million USD | 2.52 | 2.25 |
| Contingency, million USD | 4.10 | 3.99 |
| Capital cost, million USD | 62.67 | 60.96 |
| Cost of energy at 8 %, USD per MWh | 48.8 | 48.8 |

B gives 3.5 GWh a year less and costs 1.7 million less to build. The cost of energy comes out the same. On paired draws the difference lies between −2.8 and +2.6 USD per MWh in nine draws of ten: inside the spread. These figures cannot tell the two layouts apart, so noise, land and the ground decide, or better figures do.

## Limits

- Alternatives differ in more than price and energy: noise, loads, service, warranty and delivery are not here. For the layouts kept in a project the table holds [the ground under the turbines](land-parcels.md#method) as well.
- Two makers' turbines with the same power and rotor count as one turbine in the energy's error.
- Alternatives on different sites do not share the same wind. The tool would take it as common, and make their difference look surer than it is.
- A difference outside the spread is outside *your* ranges. An input without a range is taken as exact, and that makes differences look surer.

## How it was tested

`tests/test_compare_projects.py`, 14 tests:

| Case | Known answer | Got |
|---|---|---|
| Two alternatives with their own turbine and road | By hand | the same |
| One uncertain price for both, 10 more of substation for B | B worth 10 less in every draw. Drawn apart, the difference drowns | the same, and it does |
| Two normal prices of their own, linked by 0 and 0.6 | The exact band of a normal difference | within 3 % of its width |
| The three parts of the energy's error, the same turbine and another | The exact deviation of the difference | within 3 % |
| A difference that turns on how much is common | Outside as set, inside with none in common | said |
| Two layouts with a bill and lengths of their own | By hand | the same |
| One alternative alone in the cash flow tool | The same figures | the same |
| Kept layouts over complex terrain and without a mast | No P90, energy held | refused, in the program's words |
