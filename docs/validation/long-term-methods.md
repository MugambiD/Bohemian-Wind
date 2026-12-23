# One measured year against the months after it: long-term methods on 20 public masts

> **[COMPLIANCE]** A developer's screening test on public data. Not an accredited or bankable assessment, and not for financing decisions.

A mast measured one year. How well does each long-term method, with MERRA-2 or ERA5, predict the wind of the months that followed? And does any of them beat the two simple answers: leaving the measured year as it is, and the program's monthly index of today?

## In short

- **No method earned the default's place.** On the ten masts kept back, none was better than both no correction and today's index. The pass mark was set before the test.
- **Today's rule held.** The monthly index applies its factor only when the reference explains 80 % of the mast's monthly changes. That limit had been set on the masts of Zambia. On the ten new masts the rule cut the error from 2.99 to 1.82 % with MERRA-2, and from 3.38 to 1.64 % with ERA5.
- **Whether the reference follows the mast matters far more than the method.** Where it met the limit, the plain factor was off by 1.2 % on average (11 cases on the new masts). Where it did not, by 5.6 % (9 cases); leaving the year alone was off by 2.4 % there.
- **The learned method was not better** than a plain regression on the same two references.
- **The clocks of the masts in Pakistan change by five hours in February 2017.** No header says so. The test found it only after its first run, so both runs are shown.
- Ten masts, nine of them in one country and all in the same years, cannot show a difference much smaller than one point.

## How it was done

Written down before any prediction was compared with a mast:

1. **Masts.** Public World Bank masts of 80 m, with a first year and later months that share at least ten calendar months. Twenty qualify. A month counts with 70 % valid hours.
2. **Two groups.** Ten masts for development; an earlier test of the monthly index had used them. Ten kept back, which no long-term test of the program had touched. The program was frozen before those ten were run, and nothing was tuned on them.
3. **Learn and predict.** Each method learns from the hours of the first year that mast and reference share. It then predicts every hour of the later months from the reference alone.
4. **Compare.** On the same hours, over the calendar months both periods have, every calendar month weighing the same. The error is given in % of the measured mean wind speed, and for the mean cube of the wind speed, which energy follows.
5. **Words.** "Better" or "worse" needs a mean difference of half a point or more, and a 90 % range (10,000 draws of the masts) that leaves out zero. All else is "not told apart".
6. **Pass mark for a new default.** On the ten masts kept back: better, in that sense, than no correction and than the index as shipped, and not worse in the mean cube.

The references: MERRA-2 at 50 m from NASA POWER, hourly; ERA5 at 100 m, hourly, at the nearest grid point. ERA5 came from Open-Meteo's open copy, which rounds to 0.1 m/s. Against NCAR's copy of ERA5, over the 672 hours of one month at one point, it never differed by more than that rounding.

## The ten masts kept back, first run

| Method | Reference | Mean error, % | Bias, % | Worst, % | Better than no correction at | Against no correction, points (90 % range) | | Mean cube: error, % |
|---|---|---|---|---|---|---|---|---|
| Matrix (speed and direction together) | MERRA-2 | 1.40 | -0.45 | 5.2 | 7 of 10 | -0.57 (-0.91 to -0.19) | better | 5.02 |
| Linear regression, scatter given back | MERRA-2 | 1.49 | -0.24 | 5.4 | 6 of 10 | -0.48 (-1.04 to +0.05) | not told apart | 4.54 |
| **Monthly index as shipped** | the closer of the two | 1.53 | +0.86 | 3.4 | 4 of 10 | -0.44 (-1.22 to +0.27) | not told apart | 5.68 |
| **Monthly index as shipped** | ERA5 | 1.64 | +0.73 | 3.4 | 4 of 10 | -0.33 (-1.07 to +0.32) | not told apart | 6.04 |
| Gradient boosting (learned) | MERRA-2 | 1.76 | -0.64 | 5.2 | 7 of 10 | -0.21 (-0.64 to +0.23) | not told apart | 5.92 |
| **Monthly index as shipped** | MERRA-2 | 1.82 | -0.64 | 4.8 | 3 of 10 | -0.15 (-0.59 to +0.25) | not told apart | 5.38 |
| **What the tool recommends** | its own choice | 1.83 | +0.27 | 3.9 | 4 of 10 | -0.14 (-0.75 to +0.48) | not told apart | 4.89 |
| Regression on several references | MERRA-2 + ERA5 | 1.83 | +0.29 | 4.7 | 5 of 9 | -0.32 (-0.91 to +0.28) | not told apart | 5.55 |
| Gradient boosting (learned) | MERRA-2 + ERA5 | 1.93 | +0.08 | 4.0 | 4 of 9 | -0.23 (-0.68 to +0.18) | not told apart | 7.68 |
| **No correction** | – | 1.97 | -0.79 | 4.8 | – | – |  | 5.88 |
| Linear regression by direction | ERA5 | 1.98 | +0.22 | 4.7 | 4 of 9 | -0.17 (-0.83 to +0.45) | not told apart | 5.69 |
| Linear regression by direction | MERRA-2 | 2.05 | -0.05 | 5.5 | 6 of 10 | +0.08 (-0.47 to +0.66) | not told apart | 5.55 |
| Matrix (speed and direction together) | ERA5 | 2.12 | +0.59 | 4.7 | 4 of 9 | -0.03 (-0.79 to +0.70) | not told apart | 6.20 |
| Linear regression, scatter given back | ERA5 | 2.13 | +0.46 | 5.0 | 5 of 9 | -0.02 (-0.77 to +0.71) | not told apart | 6.11 |
| Gradient boosting (learned) | ERA5 | 2.14 | +0.29 | 4.8 | 4 of 9 | -0.01 (-0.69 to +0.63) | not told apart | 8.21 |
| Variance ratio by direction | MERRA-2 | 2.46 | +0.98 | 9.8 | 6 of 10 | +0.49 (-0.90 to +2.12) | not told apart | 8.95 |
| Weibull scale | MERRA-2 | 2.83 | +0.87 | 7.9 | 5 of 10 | +0.86 (-0.31 to +2.20) | not told apart | 8.83 |
| Variance ratio by direction | ERA5 | 2.93 | +2.19 | 7.9 | 4 of 9 | +0.78 (-0.68 to +2.24) | not told apart | 6.66 |
| Monthly index, factor always applied | MERRA-2 | 2.99 | +0.33 | 7.5 | 5 of 10 | +1.02 (-0.17 to +2.30) | not told apart | 9.57 |
| Variance ratio | MERRA-2 | 3.06 | +0.86 | 8.8 | 5 of 10 | +1.09 (-0.24 to +2.60) | not told apart | 9.01 |
| Quantile mapping | MERRA-2 | 3.07 | +0.79 | 8.8 | 5 of 10 | +1.10 (-0.25 to +2.62) | not told apart | 8.81 |
| Monthly index, factor always applied | ERA5 | 3.38 | +2.48 | 10.6 | 4 of 10 | +1.41 (-0.28 to +3.23) | not told apart | 11.66 |
| Quantile mapping | ERA5 | 3.40 | +2.18 | 12.1 | 4 of 9 | +1.25 (-0.53 to +3.38) | not told apart | 8.49 |
| Variance ratio | ERA5 | 3.46 | +2.33 | 12.4 | 4 of 9 | +1.30 (-0.55 to +3.48) | not told apart | 7.22 |
| Weibull scale | ERA5 | 3.51 | +2.71 | 13.4 | 4 of 9 | +1.36 (-0.70 to +3.77) | not told apart | 6.94 |
| Total least squares | ERA5 | 13.36 | +12.31 | 91.8 | 4 of 9 | +11.20 (+0.10 to +30.33) | worse | 351.28 |
| Total least squares | MERRA-2 | 124.27 | +121.82 | 1,167.3 | 4 of 10 | +122.31 (+0.40 to +350.62) | worse | 188,927.76 |

ERA5 stands at nine masts for the methods that work hour by hour. At Haripur it has no hourly correlation with the mast (r -0.01), and they refuse.

**Read it with care.** Of 26 ways, one reads "better than no correction": the matrix with MERRA-2. Against the index as shipped with the same reference the difference is -0.42 points (90 % range -0.83 to +0.02), which misses the mark. With this many ways compared at 90 %, one or two would look better by luck alone. The second run shows as much: there the matrix falls just short and linear regression with MERRA-2 takes its place, -0.28 points (90 % range -0.76 to +0.10) against the index.

**Total least squares ran away** where mast and reference hardly follow each other: 1,167 % off at Haripur, 92 % at Peshawar. Its line turns steep as the correlation falls. The method stays in the program for close references, and says this.

## The clocks, and the second run

The headers of the masts in Pakistan and Nepal name no time zone. The test had to find it, and took it from the thermometer: UTC or local time, whichever made the mast's temperature rise and fall with NASA POWER's. At four masts neither fitted well. After the first run, a look month by month showed why. **The clocks change from UTC+5 to UTC in February 2017**, between the 7th and the 14th, at every mast of the country whose thermometer was still working: nine masts. At the other two, the wind shows the same.

So in the first run most hours of nine of the ten masts stood five hours off the reference. The fault was in the test, which had assumed one clock for each mast. A second run follows the change, found from the thermometers alone. At the two masts without one, the change of the others was taken and the days from 4 to 14 February were left out. Nothing else was altered. It can no longer be called unseen.

| Method | Reference | Mean error, % | Bias, % | Worst, % | Better than no correction at | Against no correction, points (90 % range) | | Mean cube: error, % |
|---|---|---|---|---|---|---|---|---|
| Linear regression, scatter given back | MERRA-2 | 1.55 | -0.17 | 4.8 | 7 of 10 | -0.53 (-1.04 to -0.08) | better | 4.71 |
| **Monthly index as shipped** | the closer of the two | 1.57 | +0.88 | 3.2 | 4 of 10 | -0.50 (-1.22 to +0.16) | not told apart | 5.94 |
| Matrix (speed and direction together) | MERRA-2 | 1.60 | -0.25 | 4.9 | 6 of 10 | -0.48 (-0.88 to -0.06) | not told apart | 5.16 |
| **What the tool recommends** | its own choice | 1.60 | +0.07 | 3.2 | 5 of 10 | -0.47 (-1.08 to +0.11) | not told apart | 4.23 |
| **Monthly index as shipped** | ERA5 | 1.69 | +0.76 | 3.2 | 4 of 10 | -0.39 (-1.03 to +0.21) | not told apart | 6.29 |
| Gradient boosting (learned) | MERRA-2 | 1.76 | -0.54 | 4.5 | 5 of 10 | -0.32 (-0.76 to +0.11) | not told apart | 7.05 |
| Linear regression by direction | MERRA-2 | 1.81 | -0.16 | 4.9 | 6 of 10 | -0.26 (-0.82 to +0.34) | not told apart | 5.57 |
| **Monthly index as shipped** | MERRA-2 | 1.82 | -0.66 | 4.4 | 3 of 10 | -0.25 (-0.74 to +0.12) | not told apart | 5.33 |
| **No correction** | – | 2.07 | -0.91 | 4.4 | – | – |  | 5.93 |
| Gradient boosting (learned) | MERRA-2 + ERA5 | 2.11 | +0.46 | 4.2 | 5 of 9 | -0.17 (-0.75 to +0.42) | not told apart | 8.52 |
| Regression on several references | MERRA-2 + ERA5 | 2.14 | +0.75 | 5.2 | 6 of 9 | -0.13 (-0.86 to +0.67) | not told apart | 6.19 |
| Gradient boosting (learned) | ERA5 | 2.29 | +0.61 | 5.3 | 5 of 9 | +0.01 (-0.81 to +0.86) | not told apart | 8.84 |
| Linear regression, scatter given back | ERA5 | 2.38 | +0.86 | 6.3 | 5 of 9 | +0.10 (-0.85 to +1.11) | not told apart | 6.77 |
| Matrix (speed and direction together) | ERA5 | 2.40 | +0.95 | 5.5 | 4 of 9 | +0.12 (-0.75 to +1.03) | not told apart | 7.14 |
| Linear regression by direction | ERA5 | 2.42 | +0.73 | 6.0 | 5 of 9 | +0.14 (-0.74 to +1.08) | not told apart | 6.72 |
| Variance ratio by direction | MERRA-2 | 2.56 | +0.70 | 9.6 | 5 of 10 | +0.49 (-0.86 to +2.06) | not told apart | 9.26 |
| Weibull scale | MERRA-2 | 2.70 | +0.93 | 7.8 | 6 of 10 | +0.63 (-0.56 to +1.99) | not told apart | 8.36 |
| Monthly index, factor always applied | MERRA-2 | 2.87 | +0.33 | 7.2 | 5 of 10 | +0.79 (-0.39 to +2.06) | not told apart | 9.22 |
| Quantile mapping | MERRA-2 | 2.95 | +0.86 | 8.6 | 5 of 10 | +0.88 (-0.48 to +2.41) | not told apart | 8.32 |
| Variance ratio | MERRA-2 | 2.95 | +0.93 | 8.7 | 6 of 10 | +0.88 (-0.47 to +2.40) | not told apart | 8.59 |
| Variance ratio by direction | ERA5 | 3.25 | +2.36 | 9.9 | 4 of 9 | +0.97 (-0.59 to +2.69) | not told apart | 7.29 |
| Monthly index, factor always applied | ERA5 | 3.48 | +2.56 | 11.1 | 4 of 10 | +1.41 (-0.29 to +3.27) | not told apart | 12.09 |
| Quantile mapping | ERA5 | 3.52 | +2.27 | 12.8 | 4 of 9 | +1.24 (-0.60 to +3.47) | not told apart | 8.68 |
| Variance ratio | ERA5 | 3.57 | +2.43 | 13.0 | 4 of 9 | +1.29 (-0.59 to +3.55) | not told apart | 7.42 |
| Weibull scale | ERA5 | 3.65 | +2.83 | 14.1 | 4 of 9 | +1.37 (-0.72 to +3.86) | not told apart | 7.18 |
| Total least squares | ERA5 | 5.29 | +4.20 | 23.8 | 4 of 9 | +3.01 (-0.27 to +7.33) | not told apart | 42.89 |
| Total least squares | MERRA-2 | 121.59 | +119.48 | 1,172.0 | 4 of 10 | +119.52 (+0.07 to +351.74) | worse | 190,773.76 |

With the clocks right, the hourly correlation at Sanghar rises from 0.73 to 0.84 with ERA5. The errors of the mean hardly move, and the answer is the same: no method passes.

The program's comparison tool now looks for such a change in every record and names the day.

## All twenty masts, second run

Half of these masts had been used before, so this table is for orientation.

| Method | Reference | Mean error, % | Bias, % | Worst, % | Better than no correction at | Against no correction, points (90 % range) | | Mean cube: error, % |
|---|---|---|---|---|---|---|---|---|
| **Monthly index as shipped** | the closer of the two | 1.33 | +0.45 | 3.2 | 12 of 20 | -0.67 (-1.12 to -0.25) | better | 4.68 |
| Matrix (speed and direction together) | MERRA-2 | 1.34 | -0.32 | 4.9 | 14 of 20 | -0.66 (-1.07 to -0.24) | better | 4.14 |
| **What the tool recommends** | its own choice | 1.38 | -0.11 | 3.3 | 13 of 20 | -0.62 (-1.04 to -0.23) | better | 3.68 |
| **Monthly index as shipped** | ERA5 | 1.39 | +0.39 | 3.2 | 12 of 20 | -0.61 (-1.03 to -0.21) | better | 4.85 |
| Gradient boosting (learned) | MERRA-2 + ERA5 | 1.47 | -0.19 | 4.2 | 13 of 19 | -0.63 (-1.08 to -0.16) | better | 5.11 |
| Linear regression, scatter given back | MERRA-2 | 1.47 | -0.19 | 4.8 | 15 of 20 | -0.53 (-0.94 to -0.14) | better | 3.94 |
| Linear regression by direction | ERA5 | 1.50 | +0.20 | 6.0 | 15 of 19 | -0.59 (-1.11 to -0.03) | better | 4.33 |
| Regression on several references | MERRA-2 + ERA5 | 1.52 | +0.35 | 5.2 | 13 of 19 | -0.58 (-1.04 to -0.08) | better | 4.18 |
| Linear regression by direction | MERRA-2 | 1.54 | -0.51 | 4.9 | 14 of 20 | -0.46 (-0.88 to -0.02) | not told apart | 4.53 |
| Matrix (speed and direction together) | ERA5 | 1.57 | +0.35 | 5.5 | 14 of 19 | -0.52 (-1.04 to +0.04) | not told apart | 4.73 |
| Gradient boosting (learned) | ERA5 | 1.58 | -0.11 | 5.3 | 14 of 19 | -0.51 (-0.99 to +0.01) | not told apart | 4.91 |
| Gradient boosting (learned) | MERRA-2 | 1.59 | -0.96 | 4.5 | 13 of 20 | -0.41 (-0.84 to +0.04) | not told apart | 5.01 |
| Linear regression, scatter given back | ERA5 | 1.70 | +0.34 | 6.3 | 14 of 19 | -0.39 (-0.91 to +0.17) | not told apart | 4.91 |
| **Monthly index as shipped** | MERRA-2 | 1.77 | -0.41 | 4.4 | 7 of 20 | -0.23 (-0.65 to +0.16) | not told apart | 5.55 |
| Variance ratio by direction | ERA5 | 1.97 | +1.11 | 9.9 | 13 of 19 | -0.13 (-0.96 to +0.82) | not told apart | 5.09 |
| Variance ratio by direction | MERRA-2 | 2.00 | +0.25 | 9.6 | 11 of 20 | -0.00 (-0.77 to +0.89) | not told apart | 7.17 |
| **No correction** | – | 2.00 | -0.85 | 4.4 | – | – |  | 5.92 |
| Weibull scale | MERRA-2 | 2.10 | +0.84 | 7.8 | 12 of 20 | +0.10 (-0.66 to +0.94) | not told apart | 6.63 |
| Quantile mapping | ERA5 | 2.13 | +1.20 | 12.8 | 13 of 19 | +0.04 (-0.92 to +1.20) | not told apart | 5.62 |
| Variance ratio | ERA5 | 2.16 | +1.28 | 13.0 | 13 of 19 | +0.06 (-0.92 to +1.25) | not told apart | 5.15 |
| Quantile mapping | MERRA-2 | 2.25 | +0.53 | 8.6 | 11 of 20 | +0.25 (-0.57 to +1.16) | not told apart | 6.01 |
| Variance ratio | MERRA-2 | 2.27 | +0.67 | 8.7 | 12 of 20 | +0.27 (-0.56 to +1.18) | not told apart | 6.84 |
| Weibull scale | ERA5 | 2.28 | +1.56 | 14.1 | 13 of 19 | +0.19 (-0.86 to +1.47) | not told apart | 5.30 |
| Monthly index, factor always applied | ERA5 | 2.28 | +1.29 | 11.1 | 12 of 20 | +0.28 (-0.66 to +1.33) | not told apart | 7.76 |
| Monthly index, factor always applied | MERRA-2 | 2.29 | +0.50 | 7.2 | 11 of 20 | +0.29 (-0.48 to +1.11) | not told apart | 7.15 |
| Total least squares | ERA5 | 2.99 | +2.15 | 23.8 | 13 of 19 | +0.89 (-0.75 to +3.05) | not told apart | 23.23 |
| Total least squares | MERRA-2 | 61.74 | +60.10 | 1,172.0 | 10 of 20 | +59.74 (-0.10 to +176.23) | not told apart | 95,393.55 |

Over all twenty, several ways beat no correction. The best of them differ from each other by a few tenths of a point. With the index as shipped, ERA5 was off by 1.39 % and MERRA-2 by 1.77 %. Carrying the closer of the two, as the program does when it is given a second reference, was off by 1.33 %. The difference to MERRA-2 alone, -0.44 points (90 % range -0.89 to 0.00), is just short of the mark. It is the best reason in this test for giving the program an ERA5 file.

**The other way round.** Learning from the last year and predicting the earlier months was planned as a look, without a pass mark. The index as shipped was off by 1.14 % with ERA5 and 1.84 % with MERRA-2, no correction by 1.89 %.

## What the tool recommends

The tool saw the first year only, tested every method inside it, and named one. On the ten masts kept back its choice was off by 1.83 % in the first run and 1.60 % in the second. No correction was off by 1.97 and 2.07 %, the index as shipped with the closer reference by 1.53 and 1.57 %. **It is not told apart from either.** Weeks left out inside one year say how well a method follows the weather. They say less about how it carries one year to the next. At Khajura the tool chose MERRA-2 where ERA5 did better later.

**Its uncertainty is on the careful side.** Over all twenty masts, 19 of 20 errors lay within one standard deviation and 20 within two, where 14 and 19 would be expected. The errors were a little over half the size it gives. Masts that share the same years cannot settle whether it is too wide.

## Every mast

Second run.

| Group | Mast | First month | Months learned, predicted | Clock | r month, MERRA-2 | r month, ERA5 | Measured later, m/s | No correction, % | Index as shipped, closer reference, % | What the tool recommended, % |
|---|---|---|---|---|---|---|---|---|---|---|
| development | Zambia, Chanka | 2016-12 | 12, 13 | UTC+2 h | 0.97 | 0.98 | 6.46 | +0.4 | +1.0 | +0.1 (linear regression by direction, ERA5) |
| development | Zambia, Choma | 2016-11 | 12, 14 | UTC+2 h | 0.60 | 0.97 | 6.42 | -1.8 | -0.5 | -1.0 (linear regression, MERRA-2) |
| development | Zambia, Lusaka | 2016-12 | 12, 13 | UTC+2 h | 0.92 | 0.98 | 6.41 | -3.3 | -0.6 | -1.3 (linear regression, ERA5) |
| development | Zambia, Mansa | 2016-12 | 12, 13 | UTC+2 h | 0.97 | 1.00 | 5.72 | +1.2 | +0.2 | +1.2 (no correction) |
| development | Zambia, Mpika | 2016-12 | 12, 13 | UTC+2 h | 0.97 | 0.99 | 6.08 | +1.1 | +1.1 | +1.0 (variance ratio, ERA5) |
| development | Zambia, Mwinilunga | 2016-12 | 12, 13 | UTC+2 h | 0.96 | 0.98 | 5.89 | +2.9 | +1.8 | +1.9 (variance ratio, ERA5) |
| development | Zambia, Petauke | 2016-12 | 12, 13 | UTC+2 h | 0.97 | 0.98 | 5.70 | -1.1 | +0.3 | -0.1 (variance ratio, ERA5) |
| development | Nepal, Khajura | 2017-11 | 12, 13 | UTC+0 h | 0.83 | 0.92 | 3.59 | -2.2 | -1.7 | -3.3 (linear regression, MERRA-2) |
| development | Nepal, Pidari | 2018-02 | 12, 10 | UTC+0 h | 0.82 | 0.91 | 4.57 | -2.1 | -2.5 | -1.1 (linear regression by direction, ERA5) |
| development | Pakistan, Bahawalpur | 2016-05 | 12, 16 | UTC+5 h until 2017-02-08, UTC+0 h after it | 0.72 | 0.94 | 5.17 | -3.1 | +1.2 | -0.6 (linear regression, ERA5) |
| hold-out | Nepal, Sitapur | 2017-11 | 12, 11 | UTC+0 h | 0.85 | 0.98 | 4.62 | -3.1 | -2.1 | -2.9 (linear regression, ERA5) |
| hold-out | Pakistan, Chakri | 2016-03 | 12, 18 | UTC+5 h until 2017-02-08, UTC+0 h after it | 0.72 | 0.62 | 3.23 | +3.2 | +3.2 | +3.2 (no correction) |
| hold-out | Pakistan, Haripur | 2016-01 | 12, 20 | UTC+5 h until 2017-02-07, UTC+0 h after it | 0.41 | 0.35 | 3.60 | +0.2 | +0.2 | +0.2 (no correction) |
| hold-out | Pakistan, Peshawar | 2016-10 | 12, 11 | UTC+5 h until 2017-02-14, UTC+0 h after it | 0.51 | 0.49 | 3.03 | +2.4 | +2.4 | +2.4 (no correction) |
| hold-out | Pakistan, Quaidabad | 2016-09 | 12, 12 | UTC+5 h until 2017-02-08, UTC+0 h after it | 0.55 | 0.95 | 4.22 | -2.0 | +2.2 | -2.0 (no correction) |
| hold-out | Pakistan, Sadiqabad | 2016-05 | 11, 15 | UTC+5 h until 2017-02-08, UTC+0 h after it | 0.81 | 0.91 | 4.92 | -4.4 | -1.3 | -1.5 (variance ratio, ERA5) |
| hold-out | Pakistan, Sanghar | 2016-08 | 12, 13 | UTC+5 h until 2017-02-13, UTC+0 h after it | 0.99 | 0.99 | 6.63 | -2.5 | -0.0 | -1.3 (regression on several references, MERRA-2 + ERA5) |
| hold-out | Pakistan, Sujawal | 2016-04 | 12, 16 | UTC+5 h until 2017-02-08, UTC+0 h after it | 0.98 | 0.98 | 7.53 | -0.6 | +2.1 | +2.3 (variance ratio, ERA5) |
| hold-out | Pakistan, Tando Ghulam Ali | 2016-04 | 11, 16 | UTC+5 h until 2017-02-08, UTC+0 h after it | 0.98 | 0.99 | 7.17 | -1.0 | +1.7 | +0.2 (regression on several references, MERRA-2 + ERA5) |
| hold-out | Pakistan, Umerkot | 2016-08 | 12, 13 | UTC+5 h until 2017-02-09, UTC+0 h after it | 0.98 | 0.99 | 6.50 | -1.3 | +0.4 | +0.1 (linear regression, ERA5) |

## What this test does not show

- **Twenty years.** The months predicted are about one year. Carrying one year to another is harder than to a long-term mean, and a slow drift of a reference over decades stays unseen.
- **Other places and heights.** Three countries, 80 m, 2016 to 2019. At 3 of the masts neither reference follows the local wind closely enough for the index.
- **Independent cases.** Masts in one region share their windy and calm years. Ten masts are fewer than ten answers.
- **Energy.** The mean cube stands in for it. No turbine is in the test.
- **An outside eye.** The people who make the program designed and ran it. No independent reviewer has checked it.

## Repeat it

[`long_term_methods.py`](../../tools/public_mast_tests/long_term_methods.py) runs the test, and [`long_term_methods.csv`](../../tools/public_mast_tests/long_term_methods.csv) holds every figure of both runs and both directions, refusals included. [How to run it](../../tools/public_mast_tests/README.md), and [how the methods work](../methods/measure-correlate-predict.md).

Data: World Bank via ENERGYDATA.info, under a project funded by ESMAP (CC BY 4.0). NASA Langley Research Center POWER Project. Copernicus Climate Change Service, ERA5 (CC BY 4.0), through Open-Meteo. The wind data of the references are not in this repository.
