# Measure, correlate, predict

> **[COMPLIANCE]** Screening estimates prepared by a developer. Not an accredited or bankable long-term correction, and not for financing decisions.

A mast measures a year or two. A reference (a reanalysis such as MERRA-2 or ERA5, or a second mast) covers those hours and many years beside them. These methods learn how the mast's wind goes with the reference's, and give the mast's wind for the years only the reference has.

The program's own long-term correction, the monthly index, stays the default. The methods here stand beside it.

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

**Direction.** In each sector of the reference's direction, the turns between reference and mast seen in the campaign are drawn again. The matrix keeps speed and direction of the same hour together. No correction and the monthly index keep the measured directions.

**The learned method** needs scikit-learn, an optional package the program does not ship (`pip install scikit-learn`). It knows no wind above the strongest it was shown.

## When a method refuses

- Fewer than 90 days shared; 180 for the methods that divide the hours by direction, and for the learned one.
- The reference runs against the mast (correlation of nothing or less).
- No wind direction in the reference, for the methods that need it.
- No sector with 200 shared hours, for the methods by direction. A single thin sector takes the line of all directions and is named.

A refusal is shown with its reason. The matrix falls back too: a class below 20 hours takes its whole speed class, then the regression line.

## Time

Everything is compared in UTC, on the reference's own time step (an hour to a day). A step counts when two thirds of the mast's records in it are valid. The program looks for the time shift at which the two fit best, up to 14 hours either way, and reports it: several hours usually mean a logger on local time. Nothing is moved unless you ask.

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

## Default values

| Value | Setting | Where it comes from |
|---|---|---|
| Days shared, at least | 90; 180 by direction | Working value of the program |
| Hours for a sector of its own | 200 | Working value of the program |
| Hours for a matrix class of its own | 20 | Working value of the program |
| Mast records needed in a step | two thirds | The same as the program's hourly output |
| Trees | 200, at most 15 leaves, 100 hours a leaf, rate 0.05 | Fixed before any test; not tuned |

## How it was tested

- The three regressions against other programs on the same invented series: ordinary least squares and the regression on two references agree with statsmodels 0.15.0 to eight figures or more, total least squares with SciPy's orthogonal distance regression to seven. That is the label `Calculation-verified` in the catalogue: the arithmetic is right. It says nothing about a site.
- The Weibull fits against SciPy to four figures.
- The monthly index here gives the program's own long-term mean within 0.2 %, with a whole year and with seven months.
- Planted relations: two directions with factors 1.4 and 0.8 are found within 0.15 m/s; a rising curve is found by quantile mapping within 1 %; a twenty-year record in which the measured year is over 8 % too windy is put right within 2.5 % by every method but no correction.
- All other methods carry the label `Experimental`.
- The trend and step statistics against pymannkendall 1.4.3 and pyhomogeneity 1.1: the same figures. In 120 invented records with nothing in them, a trend or step was called in fewer than 12 of 100 (5 expected).
- Planted faults in a reference: a 12 % step, a clock four hours off, ground 900 m higher, seasons that run the other way and seven measured months are each found and named. A 3 % step hidden in one reference shows in its ratio to a second.

## Sources

- A. L. Rogers, J. W. Rogers, J. F. Manwell, "Comparison of the performance of four measure-correlate-predict algorithms", Journal of Wind Engineering and Industrial Aerodynamics 93 (2005) 243-264.
- J. A. Carta, S. Velázquez, P. Cabrera, "A review of measure-correlate-predict (MCP) methods used to estimate long-term wind characteristics at a target site", Renewable and Sustainable Energy Reviews 27 (2013) 362-400.
- W. E. Deming, "Statistical Adjustment of Data" (1943).
- H. B. Mann, Econometrica 13 (1945) 245-259; P. K. Sen, Journal of the American Statistical Association 63 (1968) 1379-1389; A. N. Pettitt, Applied Statistics 28 (1979) 126-135.
- C. S. Bretherton et al., "The effective number of spatial degrees of freedom of a time-varying field", Journal of Climate 12 (1999) 1990-2009.
