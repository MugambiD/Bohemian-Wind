# Wake models against operating wind farms

Do the wake models say how much power a turbine loses behind another one? Three wind farms publish what each of their turbines recorded, every ten minutes. This page sets five models against two of them, and the program's wind map and wakes together against all three.

> **[COMPLIANCE]** Developer screening test on public data. Not an accredited or bankable assessment, and not for financing decisions. No independent reviewer has checked it yet.

| Farm | Year | Role | Default model better than "no wake" | Pass mark | Result |
|---|---|---|---|---|---|
| Kelmarsh, England: 6 turbines, gentle ground | 2018 | used to set the test up | 21 of 27 sectors (78 %) | – | not scored |
| Kelmarsh | 2019 | held out, run once | **22 of 27 sectors (81 %)** | 80 % | **Pass, narrowly** |
| Penmanshiel, Scotland: 14 turbines, hills | 2018 | held out, run once | **52 of 72 sectors (72 %)** | 80 % | **Fail** |

## What was asked, and when

The question and the pass mark were written down on 20 December 2026, the details on 23 December before any file was opened:

- In a sector where one turbine stands in the wake of another that is itself in free wind, is the model's ratio of their powers closer to the measured one than "no wake" (a ratio of 1)? In at least 80 % of the sectors.
- The wind is what the *upstream* turbine recorded: speed, direction, turbulence. Nothing of the turbine behind it enters.
- Pairs 2 to 12 rotor diameters apart. Sectors of 30°. Wind from 5 to 11 m/s, in steps of 1 m/s, at least 30 records each.
- Power goes through the median power curve of the farm's own turbines in free wind. Thrust comes from the program's generic turbine. No manufacturer curve is used.
- Every turbine is turned to the farm's median direction. The farm is turned by one angle, found from the closest pair, which is then left out.

The script was fixed after the first year and run once on each of the other two.

## Results

Power of the turbine behind over that of the one in front. MAE: mean absolute error of that ratio, over the sectors. Bias: below zero, the model takes too much away.

| | Kelmarsh 2019 | | Penmanshiel 2018 | |
|---|---|---|---|---|
| **Model** | **MAE** | **Bias** | **MAE** | **Bias** |
| No wake | 0.269 | | 0.240 | |
| Niayifar and Porté-Agel (the default) | **0.114** | −0.006 | **0.150** | −0.024 |
| FLORIS Gaussian | 0.113 | −0.025 | 0.148 | −0.030 |
| Jensen, k = 0.075 | 0.121 | −0.048 | 0.151 | −0.064 |
| TurbOPark | 0.134 | −0.085 | 0.166 | −0.106 |
| Bastankhah and Porté-Agel 2014, k = 0.032 | 0.151 | −0.104 | 0.163 | −0.096 |

**The ground is as large as the wake.** Two turbines a few hundred metres apart do not make the same power even without a wake: at Kelmarsh the one on the lowest ground, with the shortest tower, gives a quarter less. Divide that out, with the ratio the same two turbines show when both stand in free wind, and the errors shrink:

| Ground taken out | Kelmarsh 2019 | Penmanshiel 2018 |
|---|---|---|
| No wake, MAE | 0.257 | 0.196 |
| Default model, MAE | **0.061** | **0.094** |
| Default model, bias | −0.004 | −0.043 |
| Better than no wake | 24 of 27 (89 %) | 41 of 58 (71 %) |

## With the wind map

In the program the wakes never work alone: each turbine first gets its own wind from the wind map. So the test was repeated with both, and a third farm was held out for it. The question and the marks were written down on 23 December 2026 before the run; everything else is as above.

- **First mark:** the map with the wakes is closer to the measured ratio than the map alone, in at least 80 % of the sectors.
- **Second mark:** its error is at least 10 % smaller than that of the wakes alone.

| Mean absolute error of the power ratio | Kelmarsh 2019 (seen) | Penmanshiel 2018 (seen) | **Hill of Towie 2018 (held out)** |
|---|---|---|---|
| Neither | 0.269 | 0.240 | 0.281 |
| Wakes alone | 0.114 | 0.150 | 0.235 |
| Wind map alone | 0.255 | 0.150 | 0.170 |
| **Wind map and wakes, the defaults** | **0.068** | **0.093** | **0.134** |
| Bias of both | −0.008 | −0.070 | −0.093 |
| Both closer than the map alone | 24 of 27 (89 %) | 49 of 72 (68 %) | **37 of 58 (64 %)** |

- **First mark: missed.** In hills the wakes improve on the map in two sectors of three, not in four of five.
- **Second mark: met.** On the held-out farm the error of the two together is 43 % smaller than that of the wakes alone, and half of that with neither.
- **In hills both together leave the turbine behind 7 to 9 % too little power.** At Hill of Towie the map is the reason: put the measured free-wind ratio in its place, and 1 % is left. At Penmanshiel 4 % is left, and that is the wakes. Over a year the effect is smaller, because most hours have no wake of this kind. See [farm energy](farm-energy.md).

**A fourth farm gave no answer.** Sole du Moulin Vieux in France, seven turbines in a row on gentle ground, was held out with the same rules. Its three months hold too few records for them: one sector is left, with 32 records, and nothing can be read from one sector.

## Calm air and turbulent air

In calm air a wake lives longer. Two questions, written down on 23 December 2026 before any run. Kelmarsh 2018 set the script up, the three farms below were judged once each. The turbulence is what the upstream turbine itself recorded.

**Does the default model know how much deeper wakes are in calm air?** In each sector and speed bin the records were split at the median turbulence. *D* is the power ratio in the turbulent half less that in the calm half. The ground and the machines are in both halves, and fall out.

| Calm half against turbulent half | Kelmarsh 2019 | Penmanshiel 2018 | Hill of Towie 2018 |
|---|---|---|---|
| Turbulence, calm and turbulent | 10 and 15 % | 10 and 15 % | 15 and 20 % |
| *D* measured | 0.062 | 0.031 | 0.038 |
| *D* of the default model | 0.060 | 0.035 | 0.031 |
| Mean absolute error of *D* | **0.040** | **0.034** | **0.032** |
| The same with one turbulence for both halves | 0.068 | 0.042 | 0.047 |
| Sectors with *D* above zero | 93 % | 74 % | 70 % |

- **First mark: missed.** Wakes are deeper in calm air in 76 % of the 149 sectors. The mark was 80 %.
- **Second mark: met.** With the turbulence of each half the error of *D* is 29 % smaller. The mark was 20 %.
- On average the model has it right: 0.038, measured 0.039.

**Is the wake loss better when each record has its own turbulence?** The program takes one figure for the year, the mean of the records from 3 m/s.

| All records together | Kelmarsh 2019 | Penmanshiel 2018 | Hill of Towie 2018 |
|---|---|---|---|
| Mean absolute error, one turbulence | 0.118 | 0.142 | 0.217 |
| Mean absolute error, each record its own | 0.110 | 0.143 | 0.209 |
| Bias, one turbulence | −0.025 | −0.013 | −0.062 |
| Bias, each record its own | −0.028 | −0.017 | −0.064 |

- **Both marks missed.** The error is 2 % smaller, and the mark was 5 %. The bias grows a little at all three farms. So the program keeps one turbulence for the year.

**Where nights are calm it may matter more.** On these British farms the two ways differ by 0.3 points, in the waked sectors. The same calculation on 46 public masts in Ethiopia, Nepal, Pakistan, Papua New Guinea and Zambia, for one reference farm of 20 turbines, gives 0.9 points of energy more wake loss with each record's own turbulence, from 0.2 to 2.3. The most is in Zambia, 1.5 on average. That is a calculation and not a measurement: no operating farm in such a climate has open records. Read a wake loss from the program with that in mind. The tool [What the wake loss rests on](../methods/wake-study.md) works out the difference for a project's own mast and layout.

## What it shows

- The default wake model has the smallest bias of the five at both farms, and all but the smallest error. It takes slightly too much power away.
- In hills the test does not reach its mark, with the wind map or without it. The wind map takes away much of the error, and not all of it.
- The default model's dependence on turbulence is right on average.
- TurbOPark and the older Gaussian model take a tenth too much away here. They were made for other conditions: large farms at sea, and one tuned constant.

## What it does not show

- **Yearly wake loss.** These are sectors with a wake. A farm's yearly loss also holds the sectors without one, and the speeds above 11 m/s where wakes cost little.
- **Large farms, turbines side by side in many rows, the sea.** 6 and 14 turbines of 2 MW, 92 and 82 m rotors.
- **Other climates.** Calm nights and hot days as in much of Africa and South Asia are not in these records. The nacelle's own wind speed is used, which stands behind the rotor.
- **An outside eye.** Designed, run and written up by the people who make the program.

The models keep their labels. A label "measurement-validated" would need more farms and an outside review.

## Repeat it

```
python tools/public_benchmarks/wakes.py Kelmarsh_WT_static.csv Kelmarsh_SCADA_2019_3085.zip
python tools/public_benchmarks/wakes.py Hill_of_Towie_turbine_metadata.csv 2018.zip --farm towie --ground linear
python tools/public_benchmarks/wakes_air.py kelmarsh_2019 Kelmarsh_WT_static.csv Kelmarsh_SCADA_2019_3085.zip --farm kelmarsh
python tools/public_mast_tests/wake_turbulence.py FOLDER_WITH_THE_PUBLIC_MASTS
```

The records are open (CC BY 4.0, Cubico Sustainable Investments): [Kelmarsh](https://doi.org/10.5281/zenodo.5841834), [Penmanshiel](https://doi.org/10.5281/zenodo.5946808). Hill of Towie: CC BY 4.0, A. Clerc and E. Lingkan, [Zenodo 14870023](https://doi.org/10.5281/zenodo.14870023). Sole du Moulin Vieux: SMARTEOLE Wind Farm Control open dataset, Etalab open licence 2.0, [Zenodo 7342466](https://doi.org/10.5281/zenodo.7342466). Every sector and speed is in [`tools/public_benchmarks/results/`](../../tools/public_benchmarks/results/).
