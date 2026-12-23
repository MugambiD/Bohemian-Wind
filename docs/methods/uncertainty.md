# Uncertainty and exceedance levels

**What it does.** Combines the uncertainties of a wind farm's energy into P50, P75, P90, P95 and P99, for one year, for the mean of 5, 10 and 20 years, and for the long-term mean. It works them out in two ways, shows what each component adds, and shows what the assumptions behind the arithmetic do to the answer.

> **[COMPLIANCE]** Exceedance levels of a developer's screening estimate, most of whose components are assumed. Not an accredited or bankable assessment, and not for financing decisions. Over complex terrain, and at a site without measurements, the tool gives nothing: the first *needs an independent flow study*, the second has a range and no P90.

| | |
|---|---|
| Tool | Uncertainty and exceedance levels (`bohemian-wind tool run uncertainty_budget`), module *Micrositing and energy* |
| Label | Experimental |
| Code | `bohemian_wind/energy/uncertainty.py` |
| Changes a project's result | No. The P75 and P90 of Layout and energy stay as they are |

## Two uncertainties that are not the same

- **How well the long-term mean is known.** Sensors, long-term correction, wind map, wakes, power curve, losses. These errors are the same in every year. Ten years of operation do not make them smaller.
- **How one year differs from the next.** The weather. It averages out: over n independent years it shrinks with the root of n.

A one-year P90 holds both. The P90 of the long-term mean holds only the first.

## Method

**Components.** Each is 1 sigma, in per cent of the wind speed or of the energy, with a basis (calculated, measured, assumed, not considered), a distribution (normal, triangular, uniform, lognormal) and a source in words. The kinds: measurement, data recovery, reference data, long-term correction, year-to-year variability, future climate, vertical extrapolation, horizontal extrapolation and flow, wakes, power curve, losses, model.

**From wind speed to energy.** One per cent of wind speed is s per cent of energy. s comes from the layout, from you, or from the farm's hourly output. With the hourly output the farm's own energy is read at every wind speed from 0.4 to 1.6 times the present one, so the curve near rated power is kept.

**Analytical.** sigma² = Σ sᵢ sⱼ rᵢⱼ, with r the correlation of the errors; P90 = P50 (1 - 1.2816 sigma). With no links it is the root of the sum of squares, the rule of Layout and energy.

**Monte Carlo.** 100,000 farms are drawn (seeded: the same inputs give the same figures), each with its own errors, linked as the matrix says through a Gaussian copula, and its own run of years. The levels are counted. Each comes with its sampling error, from the order statistics of the draw, and a table shows whether the draw has settled.

**Linked years.** With a link rho from one year to the next, the variance of the mean of n years is sigma² / n · (1 + 2 Σ (1 - k/n) rhoᵏ), k from 1 to n - 1.

**Correlations.** Yours to give, by pair or as a whole matrix. It must be symmetric, with ones on the diagonal, and possible (positive semi-definite). One that is not is refused. When asked, it is moved to the nearest one that is (Higham, 2002), and the largest change is said.

**Digits.** A figure is rounded so that its uncertainty keeps two significant digits (JCGM 100:2008, section 7.2.6). The files hold it unrounded.

## Starting values

Those of Layout and energy, unchanged. Of the wind speed: measurement 2.5 %, long-term correction 3 %, reference 3 %, vertical 3 %, horizontal 8 %, year to year 6 %. Of the energy: power curve 6 %, wakes 1 %, losses 2 %. From a project, the layout's own terms are taken. All are working assumptions of the program.

## What the assumptions do

For the starting values, a P50 of 100 and 1.8 % of energy for 1 % of wind speed:

| Errors | P90, one year | P90, long-term mean |
|---|---|---|
| Independent (the program's rule) | 72 | 76 |
| Every pair linked by 0.3 (an example, not a finding) | 61 | 63 |
| All in step (the upper limit) | 42 | 43 |

Independence is the choice that makes the total small when errors go together, and nobody has measured how far they do. The tool shows this table for your own figures each time.

## Limits

- The figures are only as good as the components, and most of them are assumed.
- P95 and P99 lean on the far end of a distribution nobody has measured.
- The link between a year's wind and the lasting errors is taken as nought.
- The farm's own curve is read from the wake-free wind at the mast and averages the wakes over directions.
- With distributions that are not normal, the correlation that results is slightly weaker than the one given (a property of the Gaussian copula).
- A change of climate is not considered unless you give it a row, and the result says so.

## How it was tested

`tests/test_uncertainty.py`, 19 tests:

- Independent, normal errors on a straight line: the analytical way gives the P75 and P90 of the program's present rule to 12 digits; Monte Carlo gives them within its sampling error, for two sets of terms.
- Two linked errors of 3 and 4: 5 with no link, √37 at 0.5, 7 at 1, 1 at -1, both ways.
- The published example of the nearest correlation matrix: 0.7607 and 0.1573.
- The mean of linked years against the sum of the whole covariance matrix, for 5, 10 and 20 years.
- Each distribution against its closed form; an energy that goes with the cube of the wind against the exact P90.
- Complex terrain, no measurements, or no answer to either question: refused, with no file written.

These check the arithmetic. No P90 has been compared with the output of working wind farms.

## Sources

- N. J. Higham, *Computing the nearest correlation matrix: a problem from finance*, IMA Journal of Numerical Analysis 22, 329-343, 2002.
- JCGM 100:2008, *Evaluation of measurement data: Guide to the expression of uncertainty in measurement*.
- J. C. Y. Lee and M. J. Fields, *An overview of wind-energy-production prediction bias, losses, and uncertainties*, Wind Energy Science 6, 311-365, 2021, [doi 10.5194/wes-6-311-2021](https://doi.org/10.5194/wes-6-311-2021): the usual categories, and how far practice differs on combining them.
