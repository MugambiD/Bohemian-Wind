# Measure, correlate, predict

> **[COMPLIANCE]** Screening estimates prepared by a developer. Not an accredited or bankable long-term correction, and not for financing decisions.

A mast measures a year or two. A reference (a reanalysis such as MERRA-2 or ERA5, or a second mast) covers those hours and many years beside them. These methods learn how the mast's wind goes with the reference's, and give the mast's wind for the years only the reference has.

The program's own long-term correction, the monthly index, stays the default. The methods here stand beside it.

## Run it

On the screen: **Measurement analysis**, *Long-term methods and references compared*. On the command line:

```
bohemian-wind tool run mcp_compare --project "FOLDER" --reference_1 era5.zip --download yes --mast_utc_offset_h 3
bohemian-wind tool run mcp_compare --example
```

- **The mast:** the project or run folder, or `timeseries_by_height.csv` from a mast data run. Say how far the logger's clock is ahead of UTC.
- **The references:** one to three files (see [reference data](reference-data.md)), and NASA POWER downloaded when you ask for it. Two references narrow the doubt more than any method does.
- **What comes out:** what each reference is worth and why; every method's error on time it had not seen; the simplest way the evidence supports, with its reasons and its uncertainty; three charts; and the long-term wind hour by hour in `long_term_series.csv`. The other tables are `references.csv`, `methods.csv` and `method_tests.csv` (every part left out).
- **What it changes:** nothing. A project's own correction stays the monthly index. Another method can be chosen for the series that is written; the comparison stays the same.

## The methods

From the simplest to the most flexible. All learn from the hours that mast and reference share, and all give a wind speed and a direction for every hour of the reference.

| Method | What it does | What it assumes |
|---|---|---|
| No correction | The measured year stands for every other year, calendar month by calendar month | The measured year was a usual one |
| Monthly index (used today) | The measured year times one factor: the reference's mean over the long-term years, over its mean in the measured months | Both rise and fall in the same proportion from year to year |
| Variance ratio | A line that gives the reference the mast's mean and the mast's spread | Both distributions have the same shape |
| Linear regression, scatter given back | Least squares on the shared hours, then the residuals drawn again round the line | One line serves every direction and season |
| Total least squares | The line with the least distance square to itself | Both series carry the same noise |
| Quantile mapping | Each percentile of the reference becomes the mast's percentile | A windy hour for the one is as windy, in rank, for the other |
| Weibull scale | A Weibull distribution fitted to both; scale and shape carried in proportion | Both winds follow a Weibull distribution |
| Linear regression by direction | One regression for every 30 degrees of the reference's direction | The reference's direction tells how the wind crosses the site |
| Variance ratio by direction | One variance ratio for every 30 degrees | The same |
| Matrix | For each class of reference speed (1 m/s) and direction (30 degrees), the mast hours that went with it are drawn, speed and direction together | What went together in the campaign goes together in other years |
| Regression on several references | One regression on two or more references | Each adds something the others do not hold |
| Gradient boosting (learned) | Decision trees on speed, direction and hour of the day | Very little, which is its weakness: it follows chance as well |

**Why the scatter is given back.** A regression line gives the mean mast wind for a reference wind. Read as a wind record it is too narrow: the strong hours are missing, and energy follows the cube of the wind speed. The residuals, taken from the same tenth of the line's values, are drawn again round the line. Each is drawn equally often, so chance adds nothing to the comparison between methods.

**Direction.** In each sector of the reference's direction, the turns between reference and mast seen in the campaign are drawn again. The matrix keeps speed and direction of the same hour together. No correction and the monthly index keep the measured directions. With several references, the direction comes from the first.

**The learned method** needs scikit-learn, an optional package the program does not ship (`pip install scikit-learn`). It knows no wind above the strongest it was shown.

## When a method refuses

- Fewer than 90 days shared; 180 for the methods that divide the hours by direction, and for the learned one.
- The reference runs against the mast (correlation of nothing or less).
- No wind direction in the reference, for the methods that need it.
- No sector with 200 shared hours, for the methods by direction. A single thin sector takes the line of all directions and is named.

A refusal is shown with its reason. The matrix falls back too: a class below 20 hours takes its whole speed class, then the regression line.

## Time

Everything is compared in UTC, on the reference's own time step (an hour to a day). A step counts when two thirds of the mast's records in it are valid. The program looks for the time shift at which the two fit best, up to 14 hours either way, and reports it: several hours usually mean a logger on local time. Nothing is moved unless you ask.

It also looks for a clock that was **changed on the way**. For every day, the rise and fall of the mast's thermometer is set against the reference's temperature (or wind against wind, where there is no thermometer). If one clock fits until a certain day and another one after it, two hours or more apart, the result says so and names the day. At nine public masts of Pakistan the thermometer shows such a change, five hours in February 2017, which no header mentions. At the other two, whose thermometers stop earlier, the wind shows it. You can then give the moment and the clock after it. The records themselves stay as they are.

ERA5 gives the wind at the hour itself, the mast's hour is the mean of the sixty minutes from there on. That half hour costs a little correlation. It does not bias the mean.

## What a reference is worth

A reference must see the same wind as the mast, and it must hold still from its first year to its last. Each is judged with one of three words and its reasons.

| Verdict | When |
|---|---|
| Rejected | It runs against the mast: a correlation of nothing or less, month by month or day by day. Or mast and reference share fewer than 90 days |
| Uncertain | One or more doubts, each said in a sentence (below) |
| Usable | None of them |

A rejected reference is tested and shown like the others. It is never recommended, and no long-term series is written from it. "Usable" speaks about this check only.

What raises a doubt:

- daily correlation below 0.6, or monthly r squared below 0.80 (the limit the monthly index uses before it applies its factor);
- fewer than 12 calendar months shared, or fewer than 10 whole years in the reference;
- a trend of 2 % a decade or more, or a step of 3 % or more, in the reference's own yearly means, where shuffled years show as much in fewer than 5 cases of 100;
- a last month that breaks the usual ratio to the mast (NASA POWER ends its series with another model);
- a ratio of mast to reference that swings by 15 % or more round the year, a mean day that runs the other way, or two distributions that share less than 80 % once brought to the same mean;
- a better fit two hours or more away: check the logger's clock;
- ground 300 m or more above or below the mast's, or 100 km or more between them.

The correlation is also given inside each quarter of the year, and day by day with each month's mean taken out: a reference can score well by knowing summer from winter alone. Two references are set against each other as well. A step in their ratio shows a change in one of them long before either shows it alone, though not in which.

A test on twenty years finds large steps only. No trend found is not proof that there is none.

## Tested on time it has not seen

Every method is tested on parts of the campaign that were taken out before it learned: whole weeks or months, with a day on both sides, never single hours. The hour before says almost what the hour says, so a test on hours picked by chance flatters every method, and the most flexible ones most. Lines, percentiles, scatter and, where you ask for it, the time shift come from the hours left in.

| Test | What is left out | What it asks |
|---|---|---|
| Weeks | Every tenth week, ten times over | How well is weather predicted that the method has not seen? Counts when all 12 calendar months were measured |
| Seasons | Two months in a row, one pair after the other | How well does it stand in for a season that was not measured? Counts when calendar months are missing |
| Years | With 22 usable months or more: one year learned, the rest predicted, and the other way round | The real question. It gives two answers only, so it is shown and does not choose |

Measured on the hours left out: the error of the mean wind speed; the error of the mean cube, which energy follows (no power curve is in it); the error of single monthly means; Kolmogorov's distance (the largest gap between the two cumulative distributions); and the earth mover's distance (the mean shift, in m/s, that turns one distribution into the other).

Two simple answers stand beside every method: no correction, and today's monthly index. No correction gets a fair chance. A week taken out is judged against the same calendar month in the rest of the campaign, with the months beside it where little of that month is left.

## Which one is recommended

1. Methods with a rejected reference are set aside. They stay in the table.
2. The method with the smallest error is found, for the mean and for the mean cube.
3. Every method that cannot be told from it stays in: the difference, part by part, is no larger than its standard error, or below 0.5 % of the mean (1.5 % of the mean cube).
4. The simplest of those is taken.
5. With a whole year measured, it must also beat no correction over years: its uncertainty for the long-term mean must come out below that of the measured mean as it stands. If not, no correction is recommended.

The reasons are written out with the figures. The recommendation changes nothing in a project.

## The uncertainty of the long-term mean

One standard deviation, in % of wind speed: the root of the sum of the squares of four parts.

| Part | How it is found |
|---|---|
| Learning | The campaign's weeks are drawn again with replacement, month by month, 60 times; how much the long-term mean moves |
| Years | How far a stretch as long as the campaign lies from a usual one, read off the reference's whole record, times the share the method left unexplained in the test by weeks. For no correction, all of it |
| Seasons | With calendar months missing: how far the measured months lie from the whole year in the reference, times the share left unexplained in the test by seasons |
| Reference | One reference is one view of the past: 3 %. With two, half the distance between their answers, 1 % at least. The same figures as the program's uncertainty budget |

It rests on one assumption that no single campaign can test: what holds from week to week holds from year to year. Not in it: the instruments, the height, a change of climate, and a drift that both references share. It is not a P90, and none is given.

## Default values

| Value | Setting | Where it comes from |
|---|---|---|
| Days shared, at least | 90; 180 by direction | Working value of the program |
| Hours for a sector of its own | 200 | Working value of the program |
| Hours for a matrix class of its own | 20 | Working value of the program |
| Mast records needed in a step | two thirds | The same as the program's hourly output |
| Parts in the test by weeks | 10 | Working value of the program |
| Difference that counts as none | 0.5 % of the mean, 1.5 % of the mean cube | Below what a mast can show |
| One reference; two references | 3 %; half their distance, 1 % at least | The program's uncertainty budget (`bohemian_wind/energy/budget.py`) |
| Trees | 200, at most 15 leaves, 100 hours a leaf, rate 0.05 | Fixed before any test; not tuned |

## How it was tested

- The three regressions against other programs on the same invented series: ordinary least squares and the regression on two references agree with statsmodels 0.15.0 to eight figures or more, total least squares with SciPy's orthogonal distance regression to seven. The arithmetic is right; that says nothing about a site, and no label above `Experimental` has been given.
- The Weibull fits against SciPy to four figures.
- The monthly index here gives the program's own long-term mean within 0.2 %, with a whole year and with seven months.
- Planted relations: two directions with factors 1.4 and 0.8 are found within 0.15 m/s; a rising curve is found by quantile mapping within 1 %; a twenty-year record in which the measured year is over 8 % too windy is put right within 2.5 % by every method but no correction.
- Every method carries the label `Experimental`, but for the monthly index, the program's own.
- The trend and step statistics against pymannkendall 1.4.3 and pyhomogeneity 1.1: the same figures. In 120 invented records with nothing in them, a trend or step was called in fewer than 12 of 100 (5 expected).
- Planted faults in a reference: a 12 % step, a clock four hours off, ground 900 m higher, seasons that run the other way and seven measured months are each found and named. A 3 % step hidden in one reference shows in its ratio to a second.
- Clocks: a clock five hours off, and one changed in the middle of a year, are found in invented records from the thermometer and from the wind, the day of the change within five days. A steady clock raises nothing.
- Leakage: the mast's wind in the part left out was replaced by nonsense. No prediction for that part moved by the last digit, with the time shift searched for or not.
- Errors against hand calculations and SciPy. The bootstrap gives the spread of 52 independent weeks (1.7 %) within a quarter.
- A reference of noise leaves no correction as the answer. A relation that hangs on direction is answered by the method that sees direction. A method that is good for the mean and bad for the mean cube does not pass.
- In invented worlds of twenty years with one year measured, the errors of the long-term mean had the size the uncertainty says.
- **On public masts:** [one year learned, the months after it predicted, at 20 masts](../validation/long-term-methods.md). No method did better than both no correction and the monthly index as the program ships it, so the default stays. The tool's own recommendation was not told apart from either.

## Sources

- A. L. Rogers, J. W. Rogers, J. F. Manwell, "Comparison of the performance of four measure-correlate-predict algorithms", Journal of Wind Engineering and Industrial Aerodynamics 93 (2005) 243-264.
- J. A. Carta, S. Velázquez, P. Cabrera, "A review of measure-correlate-predict (MCP) methods used to estimate long-term wind characteristics at a target site", Renewable and Sustainable Energy Reviews 27 (2013) 362-400.
- W. E. Deming, "Statistical Adjustment of Data" (1943).
- H. B. Mann, Econometrica 13 (1945) 245-259; P. K. Sen, Journal of the American Statistical Association 63 (1968) 1379-1389; A. N. Pettitt, Applied Statistics 28 (1979) 126-135.
- L. Breiman, J. Friedman, R. Olshen, C. Stone, "Classification and Regression Trees" (1984), section 3.4, for the rule of one standard error.
- C. S. Bretherton et al., "The effective number of spatial degrees of freedom of a time-varying field", Journal of Climate 12 (1999) 1990-2009.
