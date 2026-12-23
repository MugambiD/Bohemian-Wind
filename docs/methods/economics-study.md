# What moves the cost of energy

**What it does.** Takes the lows and highs in your cost table and shows what each input does by itself, what they do together, the energy at P50 and P90, and the value of each input at which the project just breaks even.

> **[COMPLIANCE]** The spread of your own ranges. Not the probability that a project succeeds, not a financial model for a lender, and not for financing decisions.

| | |
|---|---|
| Tool | What moves the cost of energy (`bohemian-wind tool run economics_study`), module *Project economics* |
| Label | Experimental |
| Code | `bohemian_wind/economics/study.py`, on [the yearly cash flow](cash-flow.md) |
| Changes a project's result | No |

## Method

**One at a time.** Each input with a range goes to its low and to its high, with the rest as given. The widest comes first. Cost items and quantities have their ranges in their files. For the others you write a line: `tariff_per_mwh -5% to +5%; years 20 to 30`.

**All at once.** Every input with a range is drawn from it and the whole cash flow is worked out, thousands of times.

| Shape | What low and high mean |
|---|---|
| Triangular (when nothing is written) | The lowest and the highest it can be; your amount is the likeliest |
| Uniform | The same, with everything between them alike |
| Normal | Passed one time in ten each. Your amount is the middle, and each side has its own width |

The life and the return you ask for are choices. They are shown one at a time and never drawn.

**The link.** Steel, freight and wages move many cost items at once. One figure from 0 (each on its own) to 1 (all in step) links them, through a Gaussian copula. Energy, prices and quantities are drawn on their own. The result shows 0, your figure and 1 side by side.

**How many draws.** They start at 8,192 and are doubled until the sampling error of the three figures shown is under 0.2 %, or 131,072 are reached; then the tool says that they have not settled. The seed is fixed, so a run repeats. Each input has a stream of draws of its own: a range added to one item leaves the others' draws as they were.

**Break-even values.** The present value is a straight line in each cost, in the energy and in the price. Two points give the value at which it is zero, and that value is put back and checked.

## The P90

A P90 case is shown, and the energy is drawn, only where the program may give a P90:

- a project's own P90 of the long-term mean is taken, because the cash flow covers the whole life;
- over complex terrain it *needs an independent flow study*, and without a mast the wind was *not measured*: there is no P90 case, a P90 you type is not used, and the energy keeps its value in the draws;
- without a project, you say whether the wind was measured and whether the terrain is complex.

## Starting values

| Value | Default | Where it comes from |
|---|---|---|
| Link between the cost items | 0.5 | A provisional value half way. Nobody has measured it |
| Settled at | 0.2 % | A working value: under the last figure shown |
| Steps of the two tables | 10 and 20 % | A working value |

## Limits

- The spread is that of your ranges. An input without one is taken as exact, and the tool names them.
- "Present value below zero in 40 % of the draws" speaks of your ranges. It is not the chance that a project fails.
- One link for all cost items. A turbine price and a land rent are linked as much as steel and foundations.
- The year-to-year change of the wind is not in it: the energy is a mean over the life.
- Items you have not considered are in no draw.

## How it was tested

`tests/test_economics_study.py`, 17 tests:

| Case | Known answer | Got |
|---|---|---|
| Two costs one at a time, and energy × capital | By hand | the same |
| The three shapes | Exact quantiles (scipy's triangular and uniform), and a normal through 2, 3 and 7 | the same |
| Two normal costs, linked by 0, 0.5 and 1 | The exact normal sum | mean within 0.5 %, spread within 3 % |
| The sampling error | The spread of 200 separate runs | within 20 % |
| Break-even values of the invented example | A present value of zero | under 1 USD of 65 million |
| Complex terrain, no mast, no answer | No P90, energy not drawn, also when one is typed | refused, in the program's words |

## Sources

- Joint Committee for Guides in Metrology, [Propagation of distributions using a Monte Carlo method](https://www.bipm.org/en/committees/jc/jcgm/publications), JCGM 101:2008.
- W. Short, D. J. Packey and T. Holt, [A Manual for the Economic Evaluation of Energy Efficiency and Renewable Energy Technologies](https://www.nrel.gov/docs/legosti/old/5173.pdf), NREL/TP-462-5173, 1995.
