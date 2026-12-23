# Wake models against two operating wind farms

Do the wake models say how much power a turbine loses behind another one? Two wind farms publish what each of their turbines recorded, every ten minutes. This page sets five models against them.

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

## What it shows

- The default wake model has the smallest bias of the five at both farms, and all but the smallest error. It takes slightly too much power away.
- In hills the test does not reach its mark. There the wind differs between turbines for other reasons, and a wake model alone cannot say how much a turbine behind another will lose.
- TurbOPark and the older Gaussian model take a tenth too much away here. They were made for other conditions: large farms at sea, and one tuned constant.

## What it does not show

- **Yearly wake loss.** These are sectors with a wake. A farm's yearly loss also holds the sectors without one, and the speeds above 11 m/s where wakes cost little.
- **Large farms, turbines side by side in many rows, the sea.** 6 and 14 turbines of 2 MW, 92 and 82 m rotors.
- **Other air.** Stable nights and convective days are averaged together. The nacelle's own wind speed is used, which stands behind the rotor.
- **An outside eye.** Designed, run and written up by the people who make the program.

The models keep their labels. A label "measurement-validated" would need more farms and an outside review.

## Repeat it

```
python tools/public_benchmarks/wakes.py Kelmarsh_WT_static.csv Kelmarsh_SCADA_2019_3085.zip
```

The records are open (CC BY 4.0, Cubico Sustainable Investments): [Kelmarsh](https://doi.org/10.5281/zenodo.5841834), [Penmanshiel](https://doi.org/10.5281/zenodo.5946808). Every sector and speed is in [`tools/public_benchmarks/results/`](../../tools/public_benchmarks/results/).
