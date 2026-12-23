# A fitted wind against the records, in energy

The program's yearly energy rests on a Weibull distribution fitted in each direction sector. How far is that from the same records put through the power curve one by one? Asked of 47 public World Bank masts, with the pass mark written down before any energy was worked out. **The program's way did not pass.**

> **[COMPLIANCE]** Developer screening test on public data. It compares ways to calculate; it says nothing of the energy of any site. Not an accredited or bankable assessment, and not for financing decisions. No independent reviewer has checked it yet.

| Mark, set beforehand, for a wind of 7.5 m/s | Result | |
|---|---|---|
| Mean absolute difference within 2 % | **2.11 %** over 28 masts | missed |
| No mast off by more than 5 % | one is: **+14.7 %** at Birtabesi (Nepal) | missed |

On the two masts with calms for more than a tenth of the time the fit fails outright. On the other 26 it is off by 1.6 % on average and by 3.7 % at most, too high as often as too low. The program's default has not been changed.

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

FOLDER holds the public files. [`energy_methods.csv`](../../tools/public_mast_tests/energy_methods.csv) holds every figure of every mast, both ways, with the SHA-256 of its file. This page reports the first run, unchanged.
