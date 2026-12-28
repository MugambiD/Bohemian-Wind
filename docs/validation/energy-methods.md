# A fitted wind against the records, in energy

The program's yearly energy rests on a Weibull distribution fitted in each direction sector. How far is that from the same records put through the power curve one by one? Asked of 47 public World Bank masts, with the pass mark written down before any energy was worked out. **The program's way did not pass.**

> **[COMPLIANCE]** Developer screening test on public data. It compares ways to calculate; it says nothing of the energy of any site. Not an accredited or bankable assessment, and not for financing decisions. No independent reviewer has checked it yet.

| Mark, set beforehand, for a wind of 7.5 m/s | Result | |
|---|---|---|
| Mean absolute difference within 2 % | **2.11 %** over 28 masts | missed |
| No mast off by more than 5 % | one is: **+14.7 %** at Birtabesi (Nepal) | missed |

On the two masts with calms for more than a tenth of the time the fit fails outright. On the other 26 it is off by 1.6 % on average and by 3.7 % at most, too high as often as too low. The program's default has not been changed.

**With the checks of 0.8.0-dev,** which leave out more records of a frozen cup and of a vane that stands still, nothing here changes its answer. 37 of the 47 masts were read again. Of the 28 masts counted, two move: Sitapur from +3.2 to +1.8 % as measured, Sure by 0.1 points at 7.5 m/s. Of those not counted, Saptami goes from -8.1 to -8.6 %, and Tangbe from +29 to -7.5 %: a frozen cup was all it had in one month, and the yardstick still gives a month with ten records its full weight.

## The method

Fixed on 23 December 2026, before any result:

1. The program reads and checks the published 10-minute records. The wind speeds at the top height (80 m) are used as they are; none is carried to another height.
2. One generic turbine: 4.2 MW, 150 m rotor, at the mast's mean air density. No wakes, no losses.
3. **The yardstick** is every record through the curve, each calendar month weighing its days in a year.
4. Every other way uses the same records and the same curve.
5. Twice: on the wind as measured, and with every speed multiplied so that the mean is 7.5 m/s. Half of these masts stand in winds nobody would build on, where a per cent of a tiny energy means little.
6. Masts without twelve calendar months, by the program's own rule (a month needs 70 % of its records), are run and shown, and not counted: 19 of the 47.

## Every way, on the 28 masts with twelve months

Mean absolute difference from the yardstick, and the largest, in per cent of the energy:

| Way | As measured | Largest | At 7.5 m/s | Largest |
|---|---|---|---|---|
| **Weibull in each sector, scaled (the program's way)** | **2.39** | -16.5 | **2.11** | +14.7 |
| Weibull in each sector, as fitted | 3.19 | -14.0 | 2.56 | +15.6 |
| One Weibull for all directions, scaled | 3.57 | -28.2 | 3.24 | +19.2 |
| Weibull in each sector that keeps the mean cube, scaled | 3.84 | +18.7 | 1.76 | +7.7 |
| Histogram in steps of 0.5 m/s | 0.17 | +0.7 | 0.03 | +0.2 |
| Hourly means, one by one | 2.93 | -17.2 | 0.36 | +1.5 |
| Each record with its own air density | 0.42 | -2.9 | 0.08 | +0.4 |
| Every record the same weight, whatever the month | 2.38 | +6.9 | 1.63 | +5.4 |

## Where the fit misleads

The difference has two parts: the shape of the fit, and how it balances the seasons.

| Masts (classes set beforehand) | Masts | Program's way at 7.5 m/s: mean | Mean absolute | Largest |
|---|---|---|---|---|
| Under 1 m/s for more than 10 % of the time | 2 | +6.2 | 8.6 | +14.7 |
| For 10 % or less | 26 | 0.0 | 1.6 | +3.7 |
| Mean wind as measured under 5 m/s | 15 | +1.6 | 3.0 | +14.7 |
| 5 to 7 m/s | 11 | -1.0 | 1.1 | -2.5 |
| Over 7 m/s | 2 | -0.9 | 1.2 | -2.1 |

- **Calms.** A fit by maximum likelihood gives every record the same say. Many calms bend the whole curve, and calms hold no energy. Birtabesi (44 % of the time under 1 m/s) and Dangibada (19 %) are valley masts in Nepal.
- **Steady winds.** At the windier masts the fit comes out about 1 % low (Zambia: -0.9 % on average over seven masts).
- **One Weibull is worse than one a sector.** 3.2 against 2.1 %: winds from different directions are different winds.
- **Two peaks.** Only Kagbeni and Tangbe show two peaks in the wind speed, and neither has twelve calendar months. So this test says nothing certain about such winds.
- **Seasons.** The scaling moves every wind alike. It puts the mean right and not the mix of seasons: 0.5 % on average with twelve months, 2.1 % at most.

**The 19 masts not counted.** Without twelve calendar months the program scales nothing, unless there is a long-term correction. Six of the 19 are off by more than 2 % at 7.5 m/s.

- Saptami (Nepal): fourteen months, but June has 69 % of its records where the rule asks for 70 %. So nothing is balanced, October and November weigh double, and the seasons alone take 5.3 % off.
- Tangbe (Nepal): +29 %. Four whole calendar months, four more with 1 to 42 % of their records, four with none. Here the yardstick is no better: it lets a month with a handful of records weigh its full days. Neither figure is a year.

<details><summary>All 47 masts</summary>

Per cent of the energy of the yardstick. *Fit* and *seasons* are the two parts of the difference at 7.5 m/s. Masts with fewer than 12 months are not counted.

| Country | Mast | Months | Mean, m/s | Under 1 m/s, % | k | As measured | At 7.5 m/s | Fit | Seasons |
|---|---|---|---|---|---|---|---|---|---|
| Ethiopia | Adigala | 11 | 6.70 | 0.8 | 2.16 | -1.01 | -0.23 | +0.74 | -0.98 |
| Ethiopia | Asosa Bambasi | 5 | 2.83 | 9.3 | 1.75 | -5.17 | +4.78 | +5.28 | -0.50 |
| Ethiopia | Aysha 1 | 6 | 7.47 | 0.6 | 2.36 | -0.02 | -0.02 | -0.48 | +0.46 |
| Ethiopia | Aysha 2 | 6 | 7.82 | 0.3 | 2.54 | +3.46 | +3.73 | -0.02 | +3.75 |
| Ethiopia | Deday | 7 | 5.07 | 2.1 | 2.06 | +0.14 | +0.17 | +0.47 | -0.30 |
| Ethiopia | Dire Dawa 1 | 12 | 5.13 | 4.2 | 1.48 | -4.81 | -0.81 | -0.84 | +0.03 |
| Ethiopia | Dire Dawa 2 | 11 | 5.40 | 1.9 | 1.95 | -0.43 | +1.58 | +0.38 | +1.21 |
| Ethiopia | Gode 1 | 8 | 7.80 | 0.8 | 2.41 | -0.68 | -1.04 | -2.16 | +1.11 |
| Ethiopia | Gode 2 | 7 | 8.15 | 0.8 | 2.48 | +3.14 | +2.87 | -2.56 | +5.43 |
| Ethiopia | Kebri Beyah | 7 | 7.85 | 0.3 | 3.02 | -0.08 | -0.15 | -3.36 | +3.21 |
| Ethiopia | May Mekden | 5 | 5.98 | 0.5 | 2.25 | +3.59 | +1.57 | -0.87 | +2.43 |
| Ethiopia | Mega | 5 | 7.60 | 1.3 | 2.39 | -4.41 | -4.49 | -3.25 | -1.24 |
| Ethiopia | Sela Dingay | 7 | 5.95 | 1.2 | 2.22 | -1.74 | -1.93 | -0.87 | -1.06 |
| Ethiopia | Sure | 12 | 4.30 | 3.1 | 1.88 | -0.13 | +2.30 | +2.59 | -0.29 |
| Ethiopia | Tulu Guled 1 | 7 | 7.66 | 0.5 | 2.55 | +0.93 | +0.94 | -1.16 | +2.10 |
| Ethiopia | Tulu Guled 2 | 10 | 7.38 | 0.5 | 2.64 | +1.24 | +1.27 | -1.37 | +2.64 |
| Ethiopia | Ziway | 6 | 6.33 | 1.1 | 2.84 | +1.09 | +0.65 | -2.03 | +2.68 |
| Nepal | Birtabesi | 12 | 1.57 | 44.3 | 1.29 | -16.50 | +14.72 | +15.08 | -0.36 |
| Nepal | Dangibada | 12 | 3.49 | 18.5 | 1.27 | -9.01 | -2.38 | -3.67 | +1.29 |
| Nepal | Kagbeni | 8 | 7.42 | 7.6 | 1.24 | +0.25 | +0.29 | -2.25 | +2.54 |
| Nepal | Khajura | 12 | 3.53 | 5.8 | 1.86 | -0.06 | +2.67 | +2.96 | -0.29 |
| Nepal | Koilabas | 12 | 3.98 | 2.2 | 2.27 | +0.54 | +1.25 | +1.17 | +0.08 |
| Nepal | Pidari | 12 | 4.44 | 3.2 | 2.15 | -1.00 | -1.65 | -1.79 | +0.15 |
| Nepal | Saptami | 11 | 4.64 | 4.1 | 1.67 | -8.12 | -2.94 | +2.32 | -5.26 |
| Nepal | Sitapur | 12 | 4.46 | 3.9 | 1.92 | +3.22 | -0.15 | -1.09 | +0.94 |
| Nepal | Tangbe | 4 | 7.53 | 13.6 | 1.10 | +28.61 | +28.70 | -13.28 | +41.98 |
| Pakistan | Bahawalpur | 12 | 5.20 | 1.6 | 2.20 | -0.48 | +0.50 | +0.24 | +0.26 |
| Pakistan | Chakri | 12 | 3.37 | 9.1 | 1.61 | +2.09 | +2.79 | +2.93 | -0.14 |
| Pakistan | Gwadar | 12 | 4.72 | 3.3 | 1.93 | -3.85 | -2.07 | -0.54 | -1.53 |
| Pakistan | Haripur | 12 | 3.59 | 7.1 | 1.83 | +5.01 | -0.94 | -1.10 | +0.16 |
| Pakistan | Peshawar | 12 | 3.09 | 7.0 | 1.80 | +1.02 | +3.72 | +4.25 | -0.53 |
| Pakistan | Quaidabad | 12 | 4.18 | 4.6 | 1.71 | -0.42 | +3.08 | +3.41 | -0.33 |
| Pakistan | Sadiqabad | 12 | 4.97 | 1.8 | 2.13 | -1.43 | +1.23 | +1.02 | +0.21 |
| Pakistan | Sanghar | 12 | 6.64 | 1.2 | 2.22 | -2.80 | -2.53 | -2.68 | +0.15 |
| Pakistan | Sujawal | 12 | 7.64 | 0.3 | 3.04 | +0.20 | +0.29 | -0.55 | +0.84 |
| Pakistan | Tando Ghulam Ali | 12 | 7.27 | 0.6 | 2.67 | -2.06 | -2.05 | -2.00 | -0.06 |
| Pakistan | Umerkot | 12 | 6.52 | 1.0 | 2.44 | -1.33 | -1.90 | -1.90 | +0.00 |
| Papua New Guinea | Launakalana | 12 | 4.80 | 2.4 | 2.08 | +4.59 | +2.58 | +0.44 | +2.14 |
| Papua New Guinea | LNG Plant Central | 9 | 5.39 | 2.2 | 2.01 | +3.62 | +1.70 | -0.96 | +2.67 |
| Papua New Guinea | UMI Station | 12 | 4.70 | 5.3 | 1.67 | -1.84 | -3.06 | -1.21 | -1.84 |
| Zambia | Chanka | 12 | 6.43 | 0.9 | 2.65 | -0.56 | -1.06 | -0.86 | -0.21 |
| Zambia | Choma | 12 | 6.34 | 0.4 | 3.15 | +0.12 | +0.12 | +0.65 | -0.53 |
| Zambia | Lusaka | 12 | 6.25 | 0.6 | 2.98 | -0.50 | -0.71 | -0.15 | -0.56 |
| Zambia | Mansa | 12 | 5.71 | 1.1 | 2.69 | +0.06 | -1.15 | -1.06 | -0.09 |
| Zambia | Mpika | 12 | 6.06 | 1.2 | 2.67 | +0.09 | -1.22 | -1.37 | +0.15 |
| Zambia | Mwinilunga | 12 | 5.94 | 0.7 | 2.69 | -2.87 | -1.59 | -1.12 | -0.46 |
| Zambia | Petauke | 12 | 5.66 | 0.9 | 2.66 | +0.20 | -0.60 | -0.57 | -0.03 |

</details>

**Air density.** Thin air and strong wind go together at some masts and apart at others (r from -0.41 to +0.36). In energy it is 0.4 % on average, and 0.1 % at 7.5 m/s. A mean density is enough for a first look.

**Hourly means.** In weak winds they lose energy: 2.9 % on average. At 7.5 m/s they are within 0.4 % on average. The program's hourly file is set to the P50, so its total does not carry this.

## What follows

- The fit that keeps the mean cube, the rule WAsP describes, is better at 7.5 m/s and worse in the winds as measured. The condition set beforehand, better in both, is not met.
- The evidence speaks against relying on a sector Weibull at a mast with many calms or a very low shape factor. There, the energy record by record is the figure to look at: the tool *Fitted wind against the records* (`bohemian-wind tool run energy_methods`) gives it for any mast.
- A fitted distribution is still what the wind map and the wake model work on. The mean difference of 2.1 % is a part of the energy's uncertainty that the program's table does not name.

## What this does not show

- Which way is right about the energy a turbine makes. Every way uses the same generic curve.
- Anything about hub heights above 80 m, or wakes.
- A year where months are thin: the yardstick needs every calendar month well measured.
- Winds with two peaks over a whole year. No mast here is a case.
- Masts scaled to 7.5 m/s are the shapes of these climates, not sites: Birtabesi's wind was multiplied by 4.8.

## Data

The World Bank's quality-controlled files of the 47 masts of [the tests on public masts](public-masts.md), licence CC BY 4.0. *World Bank via ENERGYDATA.info, under a project funded by the Energy Sector Management Assistance Program (ESMAP).* No mast was used to choose a setting of any method, and none was left out.

## Repeat it

```
python tools/public_mast_tests/energy_methods.py FOLDER
```

FOLDER holds the public files. The script writes a table with every way at every mast. The files are those of [`extrapolation.csv`](../../tools/public_mast_tests/extrapolation.csv), which gives the SHA-256 of each. This page reports the first run, unchanged.
