# Sensor health

> **[COMPLIANCE]** Screening of instruments for the user's own look. Not a calibration, not an accredited or bankable assessment, and not for financing decisions. The method is **Experimental**.

A cup that was knocked, a bearing that wears, a vane that slipped: each leaves numbers that look like wind. The record checks pass them. Another instrument on the same mast gives them away. This tool compares every cup and vane with its companions and says what to look at.

It changes nothing. It can write a draft of [exclusions](exclusions.md). The draft is refused until a person puts a name to each line.

```
bohemian-wind tool run sensor_health --data "my mast" --booms "V1=0, V2=180"
```

## What it looks for

| Question | How | What comes out |
|---|---|---|
| Where does the mast shade a cup? | Ratio of two cups at one height, every 5 degrees of wind direction | Sector, width and depth for each cup; which cup to use by sector; whether it fits the boom |
| Did a cup change? | The same ratio, week by week, clear of the mast | A step with its day and size, or a slide with its start and its slope, 95 % interval included |
| Which of the two? | What the cups at other heights say the pair should read | A name, when the odds are 20 to 1 or better. Otherwise "cannot be told" |
| Does a bearing drag? | The two cups between 1 and 3 m/s | Difference in light wind, and how often one stands still while the other turns |
| Did a vane turn? | Difference of two vanes, week by week. The mast's shadow in each vane's readings | The step in degrees; the vane whose shadow moved, since the mast does not turn |
| Does a vane skip a sector? | Records every 4 degrees against the sectors beside it | A dead band, or a direction that comes up far too often |
| Is the record itself sound? | Dropouts of one sensor, records that repeat, stretches that stand twice, stamps off the grid | Counts, dates, the longest spells |
| Is the clock right? | The twice-daily wave of air pressure; without a barometer the warmest hour | The UTC offset of the clock, and the day it was changed |

## Method

**Shadow.** Both cups at 4 m/s or more, median ratio in each 5 degree bin with 30 records or more. Outside the shadow the ratio of two cups on a lattice mast is not constant: the cup with the mast behind it is slowed by one to three per cent. A smooth curve (a level and one or two waves round the compass, fitted to least absolute distances) takes that part. A shadow is a dip of 2 % or more below the curve. Two dips within 25 degrees are the two legs of one mast. A cup is shaded when the wind blows from the side opposite its boom.

**Change with time.** Only directions clear of the mast. Each value is split into the level of its week and the level of its direction, solved together, so that a season with other winds moves nothing. The weekly levels are described in four ways: no change, a step, a slope, a slope from some date. The lowest Bayesian information criterion wins. The step test is the standard normal homogeneity test of Alexandersson (1986). Weekly values of a real mast wander, so its significance is worked out for each series: the step must be larger than the largest in 99 % of 500 invented series that wander as much. The parts before and after a step are searched again. A week that stands alone far from its neighbours is set aside and named by itself. The slope is the median of all pairwise slopes (Sen 1968).

**Which cup.** One lower cup is a poor judge, because the shear comes and goes. Two are better: their own ratio carries the shear. The speed of the pair is predicted from all lower cups by least squares, with a level for each 10 degrees. If cup A changed, B still reads what the others predict. The two moves are weighed against how much such a move varies where nothing happened.

**Clock.** The sun drives a wave of air pressure through the whole atmosphere. It peaks near 10 and 22 h local solar time in low and middle latitudes (Dai and Wang 1999), whatever the weather. A barometer therefore tells the time zone of a logger to about an hour. The warmest hour of the day settles morning from evening. It serves alone where there is no barometer, and is then good to about two and a half hours.

## Settings and where they come from

| Setting | Value | Why |
|---|---|---|
| Lowest speed | 4 m/s | Below it a cup's start and friction show, not its slope |
| Smallest step in a pair of cups | 0.5 % | Half the 1 % standard uncertainty of a good calibration (IEA Recommended Practice 11, section 7.3) |
| Smallest turn of a vane | 3 degrees | Working value |
| Chance of a false step | 1 % | Working value |
| Odds before a cup is named | 20 to 1 | Working value |
| Shadow against boom | 20 degrees | As the program's own wake check |
| Peak of the pressure wave | 10 h local solar time, 1.1 h either way | Dai and Wang 1999; the tolerance is a working value |

## How it was tested

**Against known answers** (`tests/test_sensors.py`). Invented masts with a planted shadow, step, slide, friction, dead band, copied records, turned vane and shifted clock. Each is found, dated and sized, and named when a third sensor can tell. A mast without faults raises nothing. With two cups only, nobody is blamed. The step statistic agrees with a hand calculation and with the published 5 % and 1 % points for 50 and 100 values (Wijngaard and others 2003, Table III). The slope agrees with an independent implementation.

**On public masts.** 47 World Bank masts, ten-minute records, CC BY 4.0. The questions and pass marks were written down first. The masts were split by a rule fixed beforehand: 21 to develop on, 26 held out.

| Question | Pass mark | Development, 21 | Held out, 26 | |
|---|---|---|---|---|
| A step of -2 % planted in one cup: found within 21 days, size within 0.7 % | 80 % | 10 of 10 | 16 of 20, then 17 | passes |
| ... the right cup named, when one is named | 90 % | 10 of 10 | 13 of 13 | passes |
| ... a cup named at all | 50 % | 10 of 10 | 13 of 20 | passes |
| A slide of 0 to -3 % planted: seen | 70 % | 10 of 10 | 19 of 20, then 20 | passes |
| The top vane turned by 15 degrees: found | 80 % | 12 of 12 | 14 of 20 | **fails** |
| ... the right vane named, when one is named | 90 % | 8 of 8 | 9 of 9 | passes |
| Shadow in the same place in both halves of the record | 80 % | 16 of 19 | 26 of 31 | passes |
| Shadows of two opposed cups 140 degrees or more apart | 90 % | 10 of 11 | 14 of 15 | passes |
| Shadow within 20 degrees of where the published boom puts it | 80 % | 6 of 24 | 11 of 22 | **fails** |
| Clock agrees with the zone in the header | 90 % | 18 of 18 | 18 of 18 | passes |
| ... and is refused when that zone is put 5 h wrong | 90 % | 18 of 18 | 18 of 18 | passes |

- The median date error of a step is 0 days.
- "Then": after the first run on the held-out masts two faults of the module were mended: a single wild week hid a step, and a barometer that stopped early ended the clock check with it. The second figures are not an untouched test.
- **Why the vane test fails.** At five of the six masts missed, the two vanes already wander against each other by 40 to 150 degrees in the published files. A turn of 15 degrees is lost in that.
- **Why the boom test fails.** Mostly the data. The published wind direction was set against the MERRA-2 reanalysis (50 m, daily, 4 m/s or more), at every mast with 15 such days. At the 16 Ethiopian masts it lies 35 to 173 degrees off, 94 in the middle. At the 24 masts of the other countries it lies 10 degrees off in the middle, and at 23 of them under 50. In Zambia, where the directions agree with the reanalysis, 12 of the 14 cups fit their boom and the other two show no shadow.

Every result: [`sensor_faults.csv`](../../tools/public_mast_tests/sensor_faults.csv), made by [`sensor_faults.py`](../../tools/public_mast_tests/sensor_faults.py).

**What it found in the published files.** They are quality-checked, and still:

- All eleven Pakistani masts run on UTC+5 until February 2017 and on UTC after that (the day is known to about two weeks). The headers give no time zone. Eight show it in the pressure wave and the temperature; at the other three the barometer had stopped, and the temperature shows it. The 36 masts of the other countries keep one clock, the one in their header.
- At two masts a cup replacement listed in the header is found to the day: Gode 2, 12 July 2019, and Saptami, 12 March 2019. Two other replacements left no step, as a good new cup should.
- At Pidari, Haripur, Sitapur, Sadiqabad and Gwadar one of the two vanes is not held.

## Limits

- A fault both cups share shows in no ratio: a wrong certificate, two bearings that wear alike.
- With one cup at a height, only large steps against the next height are reported (2 % or more).
- Which cup changed can be told only if the cups at other heights are good.
- A slide cannot be told from a season in less than a year of records.
- The shadow needs wind from that side. A site with one wind may never show it.
- The clock check needs low or middle latitudes. The pressure wave fades towards the poles.
- Ice is not looked for by name. It shows as weeks that stand alone.
- Everything here is a reason to look at the site log and the certificates, never a proof.

## Sources

- H. Alexandersson, *A homogeneity test applied to precipitation data*, Journal of Climatology 6 (1986), 661-675.
- J. B. Wijngaard, A. M. G. Klein Tank, G. P. Können, *Homogeneity of 20th century European daily temperature and precipitation series*, International Journal of Climatology 23 (2003), 679-692. Critical values in Table III.
- P. K. Sen, *Estimates of the regression coefficient based on Kendall's tau*, Journal of the American Statistical Association 63 (1968), 1379-1389.
- A. Dai, J. Wang, *Diurnal and semidiurnal tides in global surface pressure fields*, Journal of the Atmospheric Sciences 56 (1999), 3874-3891.
- IEA Wind, *Recommended Practice 11: Wind Speed Measurement and Use of Cup Anemometry*, second print (2003), on mast and boom effects and on friction.
- Mast data: World Bank via ENERGYDATA.info, under a project funded by ESMAP, CC BY 4.0. Reanalysis for the vane comparison: NASA POWER (MERRA-2).
