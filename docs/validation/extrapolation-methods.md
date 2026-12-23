# Which way of carrying the wind upwards does best?

> **[COMPLIANCE]** Developer screening tests on public data. Not an accredited or bankable assessment, and not for financing decisions. No independent reviewer has checked them.

The program carries the wind above the mast with one shear exponent, from the two highest heights. Engineers use many other ways: an exponent for each direction, each hour, each record, a log law. **None of the 12 others tried here was shown to be better.** The program's way stays as it is.

| Question | Data | Result |
|---|---|---|
| Does the best of the other ways beat the present one from 60 to 80 m? | 47 masts, 26 of them held out | **No.** The candidate, one exponent fitted to all heights, was 0.10 points worse on the masts held out (1.33 against 1.23 %) |
| How fast does the error grow above 80 m? | 3 LiDARs | About 0.8 % at 100 m, 1.6 % at 120 m, 2.9 % at 160 m. The worst site: 7.8 % low at 160 m |

[Method](#method) · [Result on the masts](#result-on-47-masts) · [LiDARs](#above-80-m-three-lidars) · [Why some masts miss](#why-some-masts-miss) · [Every mast](#every-mast) · [Limits](#what-this-does-not-show)

## Method

Written down on 23 December 2026, before any figure of any way but the present one was seen.

1. The data are the 47 masts of [the earlier test](public-masts.md), as published by the World Bank (ESMAP, CC BY 4.0).
2. Every cup at 80 m is taken out right after reading, before any check. What is left, normally 20, 40 and 60 m, goes through the program's own reading and checks.
3. Thirteen ways carry the 60 m wind to 80 m. All use only what is left. Their code is [`bohemian_wind/profiles.py`](../../bohemian_wind/profiles.py), their formulas are in [the method page](../methods/wind-profiles.md).
4. Score: the error of the mean over the records both heights have. Second score: the error of the mean cube of the speed, which energy follows.
5. The masts are split by a rule that knows nothing of the wind: the last digit of each file's SHA-256. 21 masts are for development, 26 are held out.
6. The way with the lowest mean absolute error on the first group is the candidate. It meets the present way on the second group once.
7. "Better" is said only if its error is lower and the 95 % interval of the difference (bootstrap over masts) lies wholly below zero.

The present way gives the published figure at all 47 masts, to the last digit.

## Result on 47 masts

Mean absolute error of the mean wind speed at 80 m, per cent.

| Way | Development, 21 | Held out, 26 | All 47 | Bias, all | Root mean square, all | Within 2 %, all | Largest, all | Mean cube, held out |
|---|---|---|---|---|---|---|---|---|
| **Present: one exponent, two highest heights** | 0.98 | **1.23** | 1.12 | -0.48 | 1.46 | 41 | 4.6 | 3.5 |
| Fixed exponent 0.14 | 1.77 | 2.88 | 2.38 | -1.47 | 2.96 | 21 | 7.0 | 8.9 |
| One exponent, all heights (**the candidate**) | **0.89** | **1.33** | 1.13 | +0.01 | 1.61 | 41 | 6.2 | 3.3 |
| By 12 directions | 0.95 | 1.04 | 1.00 | -0.34 | 1.28 | 44 | 4.4 | 2.9 |
| By hour of day | 0.97 | 1.16 | 1.08 | -0.18 | 1.41 | 42 | 4.6 | 2.9 |
| By calendar month | 1.00 | 1.18 | 1.10 | -0.44 | 1.41 | 42 | 4.3 | 3.4 |
| By month and hour | 1.03 | 1.24 | 1.15 | -0.37 | 1.51 | 41 | 4.9 | 3.4 |
| By 1 m/s of wind | 1.00 | 1.30 | 1.17 | -0.63 | 1.58 | 42 | 5.8 | 4.0 |
| Each record's own exponent, two heights | 0.97 | 1.20 | 1.10 | +0.28 | 1.39 | 39 | 3.8 | 3.8 |
| Each record's own exponent, all heights | 1.02 | 1.33 | 1.19 | +0.10 | 1.62 | 40 | 5.3 | 4.1 |
| Log law | 1.08 | 1.39 | 1.25 | -0.83 | 1.57 | 42 | 4.8 | 4.4 |
| Log law by 12 directions | 1.03 | 1.28 | 1.17 | -0.73 | 1.42 | 43 | 4.6 | 4.0 |
| Exponent goes on changing with height | 1.18 | 1.35 | 1.27 | -0.92 | 1.82 | 40 | 7.0 | 4.4 |

- **The candidate fails.** Held out, its error is 0.10 points higher than the present way's (interval -0.29 to +0.52). It is better at 10 of 26 masts.
- **One measured exponent is worth far more than the choice between ways.** A fixed exponent doubles the error. The other ways lie within 0.2 points of each other.
- **An exponent for each direction is the one to test next.** Held out, its error is 0.19 points lower (interval -0.48 to -0.02), at 19 of 26 masts. That is **not a finding**. It was not the candidate, it is one of twelve looked at, and one mast, Koilabas, makes most of it: without that mast the gain is 0.07 (interval -0.13 to 0.00). New masts would have to show it.
- Following the hours or single records does little for the mean. The ways that do take away its bias.

| Country | Masts | Present | All heights | By direction | By hour | Each record | Log law |
|---|---|---|---|---|---|---|---|
| Ethiopia | 17 | 1.12 | 0.96 | 1.10 | 1.06 | 0.92 | 1.26 |
| Nepal | 9 | 1.66 | 1.38 | 1.18 | 1.33 | 1.05 | 1.86 |
| Pakistan | 11 | 1.01 | 1.22 | 0.99 | 1.00 | 1.31 | 1.04 |
| Papua New Guinea | 3 | 0.84 | 0.85 | 0.67 | 0.54 | 0.59 | 0.91 |
| Zambia | 7 | 0.71 | 1.20 | 0.68 | 1.13 | 1.48 | 0.90 |

## Above 80 m: three LiDARs

Aysha, Debre Birhan and Sela Dingay in Ethiopia, five to eight months each. The LiDAR's heights from 40 to 80 m go in, the heights above are predicted. The method is the same. Nothing was chosen on them.

Mean absolute error over the three sites, per cent.

| Way | 100 m | 120 m | 140 m | 160 m |
|---|---|---|---|---|
| **Present** | 0.8 | 1.6 | 2.3 | 2.9 |
| By hour of day | 0.7 | 1.5 | 2.1 | 2.7 |
| Each record's own exponent, two heights | 0.7 | 1.5 | 2.3 | 2.7 |
| By 12 directions | 0.8 | 1.6 | 2.3 | 2.9 |
| Log law | 0.8 | 1.7 | 2.3 | 3.0 |
| One exponent, all heights | 1.2 | 2.4 | 3.5 | 4.2 |
| Fixed exponent 0.14 | 1.6 | 3.1 | 4.5 | 5.4 |
| Exponent goes on changing with height | 1.5 | 3.5 | 5.3 | 7.4 |

The present way, site by site:

| Site | 100 m | 120 m | 140 m | 160 m |
|---|---|---|---|---|
| Aysha | +0.2 | +0.4 | +0.6 | +0.6 |
| Debre Birhan | -2.1 | -4.4 | -6.2 | -7.8 |
| Sela Dingay | -0.1 | -0.1 | +0.1 | -0.3 |

- At two sites one exponent holds to 160 m within 0.6 %.
- **At Debre Birhan it does not.** Above 80 m the wind grows faster than below it, and every way misses by 6 to 10 % at 160 m. Nothing below 80 m gives it away. Only a taller measurement does.
- Carrying on the change of the exponent looks clever and does worst.

## Why some masts miss

Worked out after the choice was made. It changed nothing in it. The present way misses by more than 2 % at six masts. Dangibada is added because it failed the first test.

| Mast | Error, % | Error, m/s | What the records show |
|---|---|---|---|
| Koilabas, Nepal | -4.6 | -0.18 | **Two winds.** From 0 to 30 degrees the air drains down the valley and blows faster at 60 m than at 80 m (14 % at most). From 90 to 120 degrees, in the monsoon, the shear is steep. One exponent sits between. By month the error runs from +3 to -12 % |
| Asosa Bambasi, Ethiopia | -4.4 | -0.12 | **Light wind at night.** The mean is 2.8 m/s and 79 % of the records have a height under 3 m/s. By day the error is under 1 %, at night 6 to 10 %. A third of the miss comes from the north, where all the lower cups read low together: most likely the shadow of the mast |
| Haripur, Pakistan | +2.4 | +0.09 | **A wind that stops growing.** At night, from 60 degrees, the speed peaks near 60 m. The exponent is 0.21, then 0.06, then -0.03 from layer to layer |
| Pidari, Nepal | -2.4 | -0.11 | Light wind, and steeper shear in the evening than the mean exponent gives. One of its two vanes is loose |
| Birtabesi, Nepal | -2.4 | -0.04 | The mean is 1.6 m/s. The miss is 0.04 m/s, less than a cup can tell |
| Mpika, Zambia | +2.0 | +0.12 | By day, 9 to 15 h, the prediction is 7 % high: the layer from 60 to 80 m is better mixed than the one below |
| Dangibada, Nepal | +1.0 | +0.04 | Its old fault, a cup reading ten times too high, is caught by the checks since. What is left is ordinary |

**Two causes run through all 47.**

- **The exponent never sees light wind.** It comes from records with 3 m/s or more at every height, and is then used for all of them. Records below that add -0.7 points to the error on average; the stronger ones add none of the bias (+0.3 % among themselves). Such records hold little energy. We tried the obvious cure afterwards, an exponent from all records: 1.26 against 0.98 % on the development masts, 0.99 against 1.23 % on the others. It helps the calm masts and harms the rest. It is no cure, and it is not a test, because it was thought of after seeing every mast.
- **The mast's own shadow.** At 60 m most masts have one cup, and nothing stands in for it when the mast shades it. At the 35 masts whose shadow can be found, the error is 0.7 % in the clear directions and 3.0 % in the shaded ones (records of 3 m/s or more). At Aysha 1 and 2 the prediction for the shaded sector is about 11 % low. Shaded records are few, so the mean moves by a few tenths.

**No sign of drifting cups.** The [sensor health](../methods/sensor-health.md) check finds one step of 1.4 % at Koilabas and none at the other masts above, Haripur's 0.5 % apart.

## What this does not show

- **A fault in the published data is in both sides.** Wind directions at the Ethiopian masts are not referred to north, and the clock of all Pakistani masts changes from UTC+5 to UTC in February 2017 ([details](../methods/sensor-health.md#how-it-was-tested)). A constant turn does not matter for a way that goes by direction. The clock does matter for the ways that go by the hour in Pakistan: they were run on the hours as published.
- **Few masts, not independent.** Several stand near each other, and countries share a climate and a contractor.
- **From 60 to 80 m only**, on the masts. The LiDARs go further, but they are three sites of one country with less than a year each.
- **Differences are small.** With 26 masts, a true gain of less than 0.2 to 0.4 points could not have been told from chance.
- **No forest, no offshore site, no tall mast.**

## Every mast

Error of the mean wind speed at 80 m, per cent.

<details><summary>All 47 masts, six of the ways</summary>

| Country | Mast | Group | Present | All heights | By direction | By hour | Each record | Log law |
|---|---|---|---|---|---|---|---|---|
| Ethiopia | Adigala | held out | -1.0 | -1.0 | -0.9 | -0.8 | -0.7 | -1.1 |
| Ethiopia | Asosa Bambasi | development | -4.4 | -4.0 | -4.4 | -4.6 | -3.8 | -4.5 |
| Ethiopia | Aysha 1 | held out | -1.2 | -1.2 | -1.2 | -1.1 | -1.0 | -1.3 |
| Ethiopia | Aysha 2 | development | -0.5 | -0.3 | -0.5 | -0.5 | -0.3 | -0.7 |
| Ethiopia | Deday | development | -0.8 | -0.5 | -0.7 | -0.7 | -0.6 | -0.8 |
| Ethiopia | Dire Dawa 1 | development | -1.3 | -0.6 | -1.4 | -1.3 | -1.1 | -1.4 |
| Ethiopia | Dire Dawa 2 | held out | -1.2 | -0.7 | -1.3 | -1.2 | -1.1 | -1.3 |
| Ethiopia | Gode 1 | development | -1.0 | -1.0 | -0.9 | -0.8 | -0.5 | -1.2 |
| Ethiopia | Gode 2 | held out | -1.2 | -1.4 | -1.1 | -1.1 | -0.8 | -1.5 |
| Ethiopia | Kebri Beyah | development | -0.1 | -0.1 | -0.1 | -0.0 | +0.1 | -0.3 |
| Ethiopia | May Mekden | held out | -1.4 | -1.4 | -1.5 | -1.3 | -1.1 | -1.6 |
| Ethiopia | Mega | development | +0.2 | +0.1 | +0.2 | +0.3 | +0.4 | -0.2 |
| Ethiopia | Sela Dingay | development | +1.7 | +1.3 | +1.6 | +1.7 | +1.9 | +1.2 |
| Ethiopia | Sure | development | -0.2 | +0.2 | -0.3 | -0.2 | +0.1 | -0.3 |
| Ethiopia | Tulu Guled 1 | held out | -0.9 | -0.3 | -0.9 | -0.9 | -0.6 | -1.2 |
| Ethiopia | Tulu Guled 2 | development | -1.6 | -1.4 | -1.6 | -1.5 | -1.2 | -1.9 |
| Ethiopia | Ziway | held out | -0.4 | -0.8 | -0.2 | -0.1 | +0.4 | -0.9 |
| Nepal | Birtabesi | development | -2.4 | -0.1 | -1.9 | -2.4 | -2.1 | -2.4 |
| Nepal | Dangibada | development | +1.0 | +2.0 | +1.2 | +1.4 | +1.3 | +0.9 |
| Nepal | Kagbeni | development | +0.9 | +1.3 | +0.9 | +0.9 | +1.0 | +0.9 |
| Nepal | Khajura | held out | -1.1 | +0.4 | -1.0 | +0.6 | +1.7 | -1.7 |
| Nepal | Koilabas | held out | -4.6 | -1.9 | -1.3 | -3.8 | -1.8 | -4.8 |
| Nepal | Pidari | held out | -2.4 | -3.2 | -2.1 | -1.4 | -0.2 | -2.8 |
| Nepal | Saptami | development | -0.3 | +0.5 | -0.4 | -0.2 | +0.4 | -0.4 |
| Nepal | Sitapur | held out | -1.5 | -1.7 | -1.2 | -0.5 | +0.3 | -2.0 |
| Nepal | Tangbe | held out | +0.7 | +1.2 | +0.7 | +0.7 | +0.7 | +0.7 |
| Pakistan | Bahawalpur | development | +0.1 | +0.4 | +0.2 | +0.3 | +1.5 | -0.4 |
| Pakistan | Chakri | development | -1.1 | -0.8 | -1.1 | -0.8 | -0.2 | -1.4 |
| Pakistan | Gwadar | held out | -1.5 | -0.7 | -1.2 | -1.0 | -0.6 | -1.6 |
| Pakistan | Haripur | held out | +2.4 | +6.2 | +2.9 | +2.7 | +3.3 | +2.4 |
| Pakistan | Peshawar | held out | -1.4 | -0.3 | -1.3 | -1.4 | -0.9 | -1.4 |
| Pakistan | Quaidabad | held out | +1.0 | +1.9 | +0.9 | +1.1 | +2.1 | +0.5 |
| Pakistan | Sadiqabad | held out | +0.6 | +0.9 | +0.5 | +0.8 | +1.9 | +0.0 |
| Pakistan | Sanghar | held out | +1.6 | +0.9 | +1.6 | +1.6 | +2.4 | +1.0 |
| Pakistan | Sujawal | development | +0.1 | -0.1 | +0.2 | +0.2 | +0.7 | -0.4 |
| Pakistan | Tando Ghulam Ali | held out | -0.8 | -0.5 | -0.5 | -0.7 | +0.2 | -1.3 |
| Pakistan | Umerkot | held out | -0.6 | -0.7 | -0.3 | -0.5 | +0.6 | -1.1 |
| Papua New Guinea | Launakalana | development | -1.3 | -1.4 | -1.1 | -0.6 | -0.6 | -1.7 |
| Papua New Guinea | LNG Plant Central | development | -0.4 | +0.0 | +0.1 | +0.1 | +0.1 | -0.5 |
| Papua New Guinea | UMI Station | held out | +0.8 | +1.2 | +0.8 | +1.0 | +1.0 | +0.6 |
| Zambia | Chanka | development | +0.1 | -0.0 | +0.0 | +0.2 | +0.4 | -0.3 |
| Zambia | Choma | development | +1.3 | +2.4 | +1.3 | +1.6 | +2.0 | +0.5 |
| Zambia | Lusaka | held out | -0.5 | +0.8 | -0.6 | +0.8 | +1.2 | -1.8 |
| Zambia | Mansa | held out | +0.1 | +0.4 | -0.0 | +0.9 | +1.4 | -0.8 |
| Zambia | Mpika | held out | +2.0 | +2.9 | +1.9 | +2.3 | +2.6 | +1.2 |
| Zambia | Mwinilunga | held out | +0.6 | +1.8 | +0.5 | +1.9 | +2.2 | -0.8 |
| Zambia | Petauke | held out | -0.3 | -0.0 | -0.4 | -0.2 | +0.4 | -0.9 |

</details>

All 13 ways, with the error of the mean cube: [`extrapolation_methods.csv`](../../tools/public_mast_tests/extrapolation_methods.csv). The LiDARs: [`extrapolation_methods_lidar.csv`](../../tools/public_mast_tests/extrapolation_methods_lidar.csv).

## Repeat it

```
python tools/public_mast_tests/extrapolation_methods.py FOLDER
```

FOLDER holds the World Bank's files, taken from ENERGYDATA.info in a browser. About ten minutes.

*Data: World Bank via ENERGYDATA.info, under a project funded by the Energy Sector Management Assistance Program (ESMAP), CC BY 4.0.*
