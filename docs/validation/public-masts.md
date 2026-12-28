# Tests on public masts

Two questions, each asked of public World Bank masts, with the pass mark written down before any result was seen. **The first run of the first test failed.** It is here too, with what it found and what was changed.

> **[COMPLIANCE]** Developer screening tests on public data. Not an accredited or bankable assessment, and not for financing decisions. No independent reviewer has checked them yet.

| Question | Masts | Error | Set against | Pass mark | Result |
|---|---|---|---|---|---|
| Does the measured shear carry the wind from 60 to 80 m? | 47 in five countries | **1.1 %** | 2.4 % with a fixed exponent of 0.14 | within 2 %, and no worse than the fixed exponent | **Failed** on the first run (3.2 %). Passes since a fault in the program was mended |
| Does the default wind map carry the wind from one mast to another? | 5 pairs, 5 to 15 km apart | **2.3 %** | 3.5 % carrying it unchanged | better than carrying it unchanged | Passes narrowly: better on two pairs, worse on three |

Errors are mean absolute errors of the mean wind speed. Figures of version 0.5.1-dev, run on 23 December 2026.

**With the checks of 0.8.0-dev,** which leave out more records of a frozen cup and of a vane that stands still: 37 of the 47 masts were read again on 27 and 28 December 2026. Three errors move by more than 0.05 points: Sitapur -1.5 to -1.3 %, Sure -0.2 to -0.3 %, Saptami -0.3 to -0.4 %. The mean error stays 1.1 %. The ten others, in Pakistan, are kept for a later test of the instrument checks and were not read again.

[The data](#the-data) · [From 60 to 80 m](#1-from-60-to-80-m-47-masts) · [The run that failed](#the-run-that-failed) · [From one mast to another](#2-from-one-mast-to-another-five-pairs) · [What these tests do not show](#what-these-tests-do-not-show) · [Repeat them](#repeat-them)

## The data

Ten-minute records of the World Bank's measurement campaigns, as published. Every file is public, licence CC BY 4.0. *World Bank via ENERGYDATA.info, under a project funded by the Energy Sector Management Assistance Program (ESMAP).*

| Country | Source | Masts used |
|---|---|---|
| Ethiopia | [Wind measurement data](https://energydata.info/dataset/ethiopia-wind-measurement-data) | 17 of 17 |
| Nepal | [Wind measurement data](https://energydata.info/dataset/nepal-wind-measurement-data) | 9 of 10: Purungchheda did not pass the reading check |
| Pakistan | [Wind measurement data](https://energydata.info/dataset/pakistan-wind-measurement-data) | 11 of 12: at Quetta the cups were moved, so no records exist at both heights together |
| Papua New Guinea | [Wind measurement data](https://energydata.info/en/dataset/dashboard/png-wind-measurement-data) | 3 of 3 |
| Zambia | [Wind measurement data](https://energydata.info/dataset/zambia-wind-measurement-data) | 7 of 8: the file published for the mast Malawi is a copy of Mansa's, byte for byte |

The publisher's quality-controlled files (`..._qc.csv`) are used, each with its header sheet. [`extrapolation.csv`](../../tools/public_mast_tests/extrapolation.csv) gives the SHA-256 of every file, so anyone can tell whether they hold the same one.  The campaigns' LiDARs are left out: a LiDAR is not a mast with cups, and needs a test of its own.

## 1. From 60 to 80 m, 47 masts

**Method.** Written on 21 December 2026, before any figure was seen, and unchanged since:

1. Every cup at the top height is taken out of the file right after reading, before any check. Nothing in the prediction has seen it.
2. The program's own steps run on what is left: reading, quality checks, shear. The exponent is the one the program would use, from the two highest heights left.
3. Predicted mean at the top = mean at the highest height left x (top / that height) ^ exponent.
4. The prediction is set against what the top cups measured, over the records both have. The same is done with a fixed exponent of 0.14.
5. Pass: a mean absolute error within 2 %, and no worse than the fixed exponent.

**Result.**

- 41 of 47 masts within 2 %. The fixed exponent: 21 of 47.
- Largest miss: -4.6 %, at Koilabas (Nepal). On average the prediction is 0.5 % low.

| Country | Masts | Error, % | With 0.14, % | Within 2 % |
|---|---|---|---|---|
| Ethiopia | 17 | 1.1 | 1.3 | 16 |
| Nepal | 9 | 1.7 | 3.4 | 6 |
| Pakistan | 11 | 1.0 | 2.4 | 10 |
| Papua New Guinea | 3 | 0.8 | 1.3 | 3 |
| Zambia | 7 | 0.7 | 4.3 | 6 |

<details><summary>All 47 masts</summary>

| Country | Mast | Records | Measured, m/s | Predicted, m/s | Exponent | Error, % | With 0.14, % |
|---|---|---|---|---|---|---|---|
| Ethiopia | Adigala | 48,897 | 6.70 | 6.64 | 0.12 | -1.0 | -0.4 |
| Ethiopia | Asosa Bambasi | 24,912 | 2.83 | 2.71 | 0.14 | -4.4 | -4.3 |
| Ethiopia | Aysha 1 | 26,063 | 7.47 | 7.38 | 0.11 | -1.2 | -0.3 |
| Ethiopia | Aysha 2 | 26,596 | 7.82 | 7.78 | 0.11 | -0.5 | +0.3 |
| Ethiopia | Deday | 30,194 | 5.06 | 5.03 | 0.09 | -0.8 | +0.7 |
| Ethiopia | Dire Dawa 1 | 52,119 | 5.13 | 5.07 | 0.10 | -1.3 | -0.2 |
| Ethiopia | Dire Dawa 2 | 50,919 | 5.40 | 5.34 | 0.09 | -1.2 | +0.1 |
| Ethiopia | Gode 1 | 34,514 | 7.80 | 7.73 | 0.17 | -1.0 | -1.7 |
| Ethiopia | Gode 2 | 32,340 | 8.15 | 8.05 | 0.17 | -1.2 | -2.1 |
| Ethiopia | Kebri Beyah | 32,925 | 7.85 | 7.84 | 0.15 | -0.1 | -0.3 |
| Ethiopia | May Mekden | 22,701 | 5.98 | 5.89 | 0.15 | -1.4 | -1.7 |
| Ethiopia | Mega | 23,998 | 7.60 | 7.61 | 0.21 | +0.2 | -1.8 |
| Ethiopia | Sela Dingay | 31,494 | 5.95 | 6.04 | 0.22 | +1.7 | -0.7 |
| Ethiopia | Sure | 51,561 | 4.30 | 4.29 | 0.12 | -0.2 | +0.4 |
| Ethiopia | Tulu Guled 1 | 32,636 | 7.66 | 7.58 | 0.16 | -0.9 | -1.4 |
| Ethiopia | Tulu Guled 2 | 45,645 | 7.38 | 7.26 | 0.16 | -1.6 | -2.2 |
| Ethiopia | Ziway | 28,336 | 6.33 | 6.30 | 0.22 | -0.4 | -2.7 |
| Nepal | Birtabesi | 51,836 | 1.57 | 1.53 | -0.02 | -2.4 | +2.2 |
| Nepal | Dangibada | 62,463 | 3.50 | 3.54 | 0.10 | +1.0 | +2.2 |
| Nepal | Kagbeni | 40,428 | 7.42 | 7.49 | 0.02 | +0.9 | +4.4 |
| Nepal | Khajura | 109,648 | 3.53 | 3.49 | 0.26 | -1.1 | -4.5 |
| Nepal | Koilabas | 83,948 | 3.98 | 3.80 | 0.17 | -4.6 | -5.4 |
| Nepal | Pidari | 97,302 | 4.44 | 4.33 | 0.21 | -2.4 | -4.4 |
| Nepal | Saptami | 58,599 | 4.65 | 4.63 | 0.12 | -0.3 | +0.2 |
| Nepal | Sitapur | 102,245 | 4.46 | 4.39 | 0.23 | -1.5 | -3.9 |
| Nepal | Tangbe | 3,372 | 6.91 | 6.95 | 0.04 | +0.7 | +3.6 |
| Pakistan | Bahawalpur | 124,354 | 5.20 | 5.20 | 0.23 | +0.1 | -2.5 |
| Pakistan | Chakri | 133,059 | 3.37 | 3.33 | 0.19 | -1.1 | -2.4 |
| Pakistan | Gwadar | 94,368 | 4.72 | 4.65 | 0.07 | -1.5 | +0.4 |
| Pakistan | Haripur | 138,092 | 3.60 | 3.68 | 0.06 | +2.4 | +4.9 |
| Pakistan | Peshawar | 103,582 | 3.09 | 3.04 | 0.06 | -1.4 | +0.9 |
| Pakistan | Quaidabad | 103,367 | 4.18 | 4.22 | 0.24 | +1.0 | -1.8 |
| Pakistan | Sadiqabad | 122,231 | 4.97 | 5.00 | 0.24 | +0.6 | -2.4 |
| Pakistan | Sanghar | 109,700 | 6.64 | 6.75 | 0.25 | +1.6 | -1.7 |
| Pakistan | Sujawal | 125,439 | 7.64 | 7.65 | 0.23 | +0.1 | -2.4 |
| Pakistan | Tando Ghulam Ali | 129,287 | 7.27 | 7.21 | 0.24 | -0.8 | -3.5 |
| Pakistan | Umerkot | 108,644 | 6.52 | 6.48 | 0.23 | -0.6 | -3.1 |
| Papua New Guinea | Launakalana | 54,526 | 4.80 | 4.74 | 0.19 | -1.3 | -2.6 |
| Papua New Guinea | LNG Plant Central | 42,894 | 5.39 | 5.37 | 0.10 | -0.4 | +0.6 |
| Papua New Guinea | UMI Station | 55,544 | 4.70 | 4.73 | 0.14 | +0.8 | +0.7 |
| Zambia | Chanka | 108,714 | 6.43 | 6.43 | 0.21 | +0.1 | -1.8 |
| Zambia | Choma | 112,408 | 6.34 | 6.42 | 0.29 | +1.3 | -3.1 |
| Zambia | Lusaka | 109,323 | 6.25 | 6.22 | 0.37 | -0.5 | -7.0 |
| Zambia | Mansa | 108,917 | 5.71 | 5.71 | 0.32 | +0.1 | -4.9 |
| Zambia | Mpika | 109,755 | 6.06 | 6.18 | 0.30 | +2.0 | -2.7 |
| Zambia | Mwinilunga | 107,893 | 5.94 | 5.97 | 0.40 | +0.6 | -6.6 |
| Zambia | Petauke | 107,042 | 5.66 | 5.64 | 0.26 | -0.3 | -3.8 |

</details>

### The run that failed

On 21 December 2026 the test ran on the 37 masts then at hand. The mean absolute error was **3.2 %**, against 4.4 % for the fixed exponent. It missed the mark of 2 %.

One mast decided it: Dangibada in Nepal, -77 %. Its second 80 m cup reads ten times its twin for ten months. The program prefers, of two cups at one height, the one that reads higher, because the other usually stands in the mast's shadow. So it took the faulty cup, and gave 15.3 m/s where the good one reads 3.5. The fault was in the program, not in the shear. On the other 36 masts the error was 1.1 %.

| When | What changed in the program | Masts | Error, % | With 0.14, % | Within 2 % |
|---|---|---|---|---|---|
| 21 December, first run | as it was | 37 | **3.18** (fails) | 4.41 | 31 |
| 21 December, second run | every cup is set against the cups at other heights; one that gives a profile no wind has is left out | 37 | 1.10 | 2.36 | 32 |
| 22 December | nothing; ten more Pakistani masts | 47 | 1.10 | 2.36 | 41 |
| 23 December, version 0.5.1-dev | the same check also covers the first days of a faulty cup | 47 | 1.12 | 2.38 | 41 |

- The check changed two masts. Dangibada: -76.9 to -0.3 %. Sitapur (Nepal), where one 80 m cup read 7.6 m/s for two days while the others read about 3: -1.8 to -1.5 %.
- The last change made Dangibada worse, from -0.3 to +1.0 %. Three days of the faulty cup had still passed, and happened to help.
- The check was written because of Dangibada, so that mast is no longer a fair test of it. The ten masts added later had no part in it: their error is **1.1 %**, against 2.4 % for the fixed exponent, 9 of 10 within 2 %.

Every mast in every run: [`runs.csv`](../../tools/public_mast_tests/runs.csv).

## 2. From one mast to another, five pairs

**Method.** Also written before any figure was seen, on 21 December 2026:

1. Every pair of masts within 30 km that share at least six months. There are five.
2. Both are cut to the months they share. One mast's records make the wind map with the program's defaults (linear flow model, one roughness of 0.05 m, 50 m cells). Nothing of the other mast enters.
3. The map is read where the other mast stands, at 80 m, and set against what that mast measured. Then the other way round.
4. Beside it stands the simplest guess: the first mast's own mean, carried across unchanged.
5. Pass: a lower mean absolute error than that guess, over all pairs.

| Country | Pair | Distance, km | Months | Complex terrain | Measured, m/s | Predicted, m/s | Error, % | Unchanged, % |
|---|---|---|---|---|---|---|---|---|
| Ethiopia | Aysha 1 to Aysha 2 | 9.9 | 6 | no | 7.86 | 7.82 | -0.5 | -5.0 |
| Ethiopia | Aysha 2 to Aysha 1 | 9.9 | 6 | no | 7.47 | 7.50 | +0.4 | +5.2 |
| Ethiopia | Dire Dawa 1 to Dire Dawa 2 | 14.3 | 12 | no | 5.40 | 5.45 | +0.9 | -4.1 |
| Ethiopia | Dire Dawa 2 to Dire Dawa 1 | 14.3 | 12 | no | 5.18 | 5.13 | -1.0 | +4.2 |
| Ethiopia | Gode 1 to Gode 2 | 7.8 | 8 | no | 8.14 | 7.89 | -3.1 | -2.2 |
| Ethiopia | Gode 2 to Gode 1 | 7.8 | 8 | no | 7.96 | 8.21 | +3.2 | +2.3 |
| Ethiopia | Tulu Guled 1 to Tulu Guled 2 | 6.7 | 8 | no | 7.51 | 7.68 | +2.3 | +1.9 |
| Ethiopia | Tulu Guled 2 to Tulu Guled 1 | 6.7 | 8 | no | 7.65 | 7.49 | -2.0 | -1.8 |
| Nepal | Kagbeni to Tangbe | 5.5 | 8 | yes | 7.10 | 6.50 | -8.4 | +4.4 |
| Nepal | Tangbe to Kagbeni | 5.5 | 8 | yes | 7.41 | 7.34 | -0.9 | -4.2 |

- **Where the masts stand at different heights** (Aysha, Dire Dawa) the map does its work: about 1 % or less against 4 to 5 %.
- **Where the ground is flat** (Gode, Tulu Guled) it does slightly worse than no model. What differs there is a slow change of the wind across the region, which it does not hold. Until 23 December this page supposed the roughness of the ground; a roughness map explained only part of it.
- **In a Himalayan valley** (Kagbeni, Tangbe) it misses by 8 % one way. The program warns there: this model is not for steep ground.

> **Found on 23 December 2026: the published wind directions of the Ethiopian masts are turned** by a steady 68 to 173° against a reanalysis. The flow model was given the wrong wind on the four Ethiopian pairs. The figures above stay as they were run. With each mast's directions turned back, the model beats the unchanged wind in 6 of the 8 Ethiopian predictions and not in 4: see [Flow models against measurements](flow-models.md#2-between-masts-five-pairs). The step from 60 to 80 m does not use directions.

It was better on two pairs and worse on three. Five pairs, four of them in one country, are narrow evidence, so the model keeps its **Experimental** label.

The first run, on 21 December, gave 2.2 % against 3.6 %. Version 0.5.1-dev counts a calendar month only when 70 % of it was measured. That moved the two Dire Dawa figures by 0.2 points, for the worse.

## What these tests do not show

- **A longer step up.** They go from 60 to 80 m. A modern hub often stands half as high again as the mast, or more, and the error grows with the step.
- **Faults the campaign left in.** The measurements are taken as published. A fault in the published file is in both sides of the comparison, as Dangibada showed.
- **Energy.** Nothing here is set against an operating wind farm, and no wake model has been.
- **Steep ground, CFD, taller masts.** One pair stands in complex terrain. The CFD map is not tested here.
- **An outside eye.** The tests were designed, run and written up by the people who make the program. No independent reviewer has checked them. The files and scripts are here so that one can.

## Repeat them

[`tools/public_mast_tests/`](../../tools/public_mast_tests/) holds the two scripts and every figure above. Found a different figure? [Tell us](https://github.com/MugambiD/bohemian-wind/issues).
