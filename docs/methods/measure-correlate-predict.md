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

## Sources

- A. L. Rogers, J. W. Rogers, J. F. Manwell, "Comparison of the performance of four measure-correlate-predict algorithms", Journal of Wind Engineering and Industrial Aerodynamics 93 (2005) 243-264.
- J. A. Carta, S. Velázquez, P. Cabrera, "A review of measure-correlate-predict (MCP) methods used to estimate long-term wind characteristics at a target site", Renewable and Sustainable Energy Reviews 27 (2013) 362-400.
- W. E. Deming, "Statistical Adjustment of Data" (1943).
