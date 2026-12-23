# The whole chain on three operating wind farms

The wind map gives each turbine its wind, the wake model takes away what the others use, and a power curve turns the rest into energy. Do the parts, put together, give what each turbine really made in a year?

> **[COMPLIANCE]** Developer screening test on public data. Not an accredited or bankable assessment, and not for financing decisions. No independent reviewer has checked it yet.

## In short

| Farm | Role | Farm's energy with both models | Error by turbine: neither model | with both | Marks |
|---|---|---|---|---|---|
| Penmanshiel, 14 turbines, hills, 2018 | set the test up | −1.5 % | 7.8 % | **3.3 %** | – |
| Hill of Towie, 21 turbines, hills, 2018 | **held out** | **−5.7 %** | 13.5 % | **8.6 %** | total **missed**, turbines met |
| Kelmarsh, 6 turbines, gentle ground, 2019 | control | −0.1 % | 8.4 % | **3.0 %** | – |

**What to take from it.** On all three farms the wind map and the wake model together tell the good places from the poor ones far better than neither. On the held-out farm they still leave a turbine 9 % off on average, and the farm 6 % too low.

## What was asked, and when

Written down on 23 December 2026, before any result:

- **The wind** comes from the turbines that stand in free wind at that moment: their nacelle speed over their ratio in the wind map, the median of at least two. Never anything of the turbine that is scored.
- **The prediction** is that wind times the turbine's own ratio, through the wake model with every turbine running, through the farm's own median power curve.
- **Records:** every ten minutes in which all turbines produce and the one scored runs normally.
- **Marks:** with both models, the farm's energy within 5 % and the mean error of the turbines at least 30 % smaller than with neither model.

The default models were used as they are: the linear wind map, and the wakes of Niayifar and Porté-Agel. The power curve is the farm's own, so this tests the wind and the wakes and not a power curve.

## Results

Farm's energy against what was measured, and in brackets the mean absolute error of the turbines:

| | Penmanshiel | Hill of Towie | Kelmarsh |
|---|---|---|---|
| Records of ten minutes | 31,299 | 21,369 | 41,301 |
| Neither model | +5.2 % (7.8 %) | +1.3 % (13.5 %) | +6.4 % (8.4 %) |
| Wind map alone | +4.4 % (4.7 %) | −0.8 % (7.2 %) | +6.2 % (7.5 %) |
| Wakes alone | −0.8 % (6.8 %) | −3.7 % (14.3 %) | +0.1 % (5.0 %) |
| **Both** | **−1.5 % (3.3 %)** | **−5.7 % (8.6 %)** | **−0.1 % (3.0 %)** |
| Both, with a roughness map | −1.4 % (3.4 %) | −4.5 % (8.4 %) | −0.1 % (2.8 %) |

- **On gentle ground the wakes matter most, in hills the ground does.** At Hill of Towie the wind map alone does best: the wakes take more than the turbines lost.
- **The largest miss** at Hill of Towie is a turbine whose energy comes out 17 % too low. The wind map is too low for it before any wake is taken off.

## The run that is not in the table

The first run at Hill of Towie gave −8.0 % for the farm and 9.4 % for the turbines. It used a turbulence of 10 %, because the script did not read the turbulence the files hold (18 %), as the plan asked. The second run reads it, and nothing else was changed. The mark for the farm's energy is missed in both. The first run is kept beside the others.

## What it does not show

- **A forecast from a met mast.** The wind comes from the farm itself, on the day. A real estimate adds the errors of the mast, the long term, the height and the power curve.
- **Losses.** Only hours in which every turbine ran are used.
- **Large farms, tall turbines, the tropics.** Three British farms of 6 to 21 turbines, with hubs at 59 to 79 m.
- **An outside eye.** Designed, run and written up by the people who make the program.

## Repeat it

```
python tools/public_benchmarks/farm_energy.py towie Hill_of_Towie_turbine_metadata.csv 2018.zip
python tools/public_benchmarks/farm_energy.py penmanshiel Penmanshiel_WT_static.csv Penmanshiel_SCADA_2018_*.zip
```

Every turbine: [`tools/public_benchmarks/results`](../../tools/public_benchmarks/results). Data, CC BY 4.0: Hill of Towie (A. Clerc and E. Lingkan, Zenodo 14870023), Penmanshiel and Kelmarsh (Cubico Sustainable Investments, Zenodo 5946808 and 5841834). See also [flow models](flow-models.md) and [wake models](wakes-operating-farms.md).
