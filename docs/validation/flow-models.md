# Flow models against measurements

A wind map carries the wind of one mast to every turbine. How well do the program's flow models do it? This page sets them against the turbines of three operating wind farms, five pairs of public met masts and one famous hill.

> **[COMPLIANCE]** Developer screening tests on public data. Not an accredited or bankable assessment, and not for financing decisions. No independent reviewer has checked them yet. Every model keeps the label **Experimental**.

## In short

| Test | Default model | Taking the wind as the same everywhere | Result |
|---|---|---|---|
| Between turbines on a hilly farm, up to 4 km (Hill of Towie, held out) | **3.8 %** | 6.4 % | **41 % smaller error** (mark set before: 10 %) |
| Between turbines, second hilly farm (Penmanshiel, used to set the test up) | 4.4 % | 5.0 % | 13 % smaller |
| Between turbines on gentle ground (Kelmarsh) | 2.7 % | 3.3 % | 18 % smaller |
| Between masts 5 to 14 km apart, mean wind (10 predictions, seen before) | 2.5 % | 3.0 % | better in 6 of 10 |
| The same, for the energy in the wind | 16.8 % | 12.9 % | **better in 4 of 10 only** |

**What to take from it.** Within a few kilometres of the measurement, on hills that are not steep, the default model earns its place. At 5 to 14 km it does not: put a second mast there. In a Himalayan valley it is out of its range.

## 1. Between the turbines of operating wind farms

The turbines of a farm are many anemometers at hub height. Where several stand in free wind at once, the ratios between their winds are what the ground does.

**Written down before any result, 23 December 2026:**

- A turbine's wind is its power put back through one curve, the farm's own median curve, the same for all, between 5 and 85 % of rated power.
- Directions in steps of 10°. A turbine counts when no other stands within 25 rotor diameters upwind, 20° to either side. A step needs three such turbines and 60 records of 6 to 10 m/s.
- Measured: a turbine's mean wind over the mean of all free turbines. Model: the same. Score: root mean square of the difference, every step the same weight.
- Hill of Towie was held out: script and models were frozen before its files were opened. One reading fault (records doubled at month ends) was mended before any result appeared.

| Error, % of wind speed | Hill of Towie 2018 (held out) | Penmanshiel 2018 (set-up) | Kelmarsh 2019 |
|---|---|---|---|
| Turbines, direction steps, values | 21, 13, 104 | 14, 27, 144 | 6, 31, 118 |
| No difference between turbines | 6.43 | 5.04 | 3.28 |
| Linear (the default) | **3.81** | 4.38 | 2.70 |
| Linear, wide terrain | 3.80 | 4.37 | 2.70 |
| Linear with a roughness map | 4.01 | **4.00** | **2.65** |
| The same, with tree heights | 3.97 | 4.13 | **2.65** |
| Global Wind Atlas pattern | 4.91 | 4.09 | 2.75 |
| WindNinja | 4.43 | 4.49 | – |

- At Hill of Towie the default model follows the measured pattern with a correlation of 0.82, and is better in 11 of 13 direction steps.
- The roughness map helps at Penmanshiel and Kelmarsh and hurts a little at Hill of Towie. That is no reason to change the default.
- **Tree heights** were added later the same morning, with a mark written down first: 5 % less error at Hill of Towie than the roughness map without them. The error fell by 1 %: **mark missed**. At Penmanshiel, where most turbines stand among plantations, it rose by 3 %. The terrain there comes from radar, which sees part of the trees already.
- What is left holds the machines too: two turbines of one type differ by a per cent or two in the same wind.

**CFD on the same farms.** It takes a quarter of an hour a direction, so six steps were named beforehand: four at Hill of Towie (the three with most records in the west and south-west, and one from the south) and two at Penmanshiel. Cells of 100 m, one run a direction, all six settled.

| Error, % of wind speed | Towie 240° | 270° | 210° | 170° | Penmanshiel 250° | 200° | All six |
|---|---|---|---|---|---|---|---|
| Turbines | 7 | 8 | 7 | 9 | 4 | 6 | 41 |
| No difference between turbines | 7.10 | 5.22 | 5.43 | 8.96 | 4.86 | 3.36 | 6.09 |
| Linear (the default) | **3.33** | 3.48 | 3.72 | **4.94** | **3.00** | 2.36 | 3.56 |
| CFD, 100 m cells | 3.61 | **2.97** | **2.69** | 5.52 | 3.64 | **2.04** | 3.58 |

CFD is better in three directions and worse in three. Over all six it is no better than the default, which answers in seconds. On hills as gentle as these it is a second opinion and not a gain.

## 2. Between masts, five pairs

The pairs are those of [Tests on public masts](public-masts.md#2-from-one-mast-to-another-five-pairs). They had been seen before, so this is a comparison and no blind test. Two things differ from that page: only records that both masts hold are used, and the error of the *cube* of the speed is given beside the mean, because that is what turns into energy.

> **The published wind directions of the Ethiopian masts are turned.** Against a reanalysis (NASA POWER, hourly) they stand off by 68 to 83° at Dire Dawa, Gode and Tulu Guled and by 168 to 173° at Aysha: a steady angle at each mast, and nearly the same at both masts of a pair. Every flow model was therefore given the wrong wind on eight of the ten predictions. Below, each mast's directions are turned back by its own angle. The models' ratios are unchanged.

| Mean absolute error over ten predictions | Mean wind, % | Energy in the wind, % | Better than unchanged: mean, energy |
|---|---|---|---|
| Carried across unchanged | 3.0 | 12.9 | |
| Linear (the default) | 2.5 | 16.8 | 6, 4 of 10 |
| Linear, wide terrain | 2.5 | 14.9 | 6, 5 |
| Linear with a roughness map | **2.1** | 13.2 | **8, 8** |
| Global Wind Atlas pattern | 6.5 | **10.7** | 4, 6 |
| WindNinja | 3.0 | 10.8 | 6, 6 |

With the directions as published, the linear model's mean error on the Ethiopian pairs is 1.6 % and not 1.1 %, and it beats the unchanged wind in 4 of 8 and not 6 of 8.

- **Dire Dawa carries most of the energy error.** The two masts stand 14 km apart at the foot of an escarpment, with means only 4 % apart and energy 30 % apart. The linear model gets the mean nearly right and the energy 31 to 44 % wrong. The atlas has it within 1 %.
- **Gode, flat ground:** the difference is a regional change of the wind. The atlas holds it; terrain does not, and roughness explains part.
- **Kagbeni to Tangbe, Himalayan valley:** the default is 13.5 % low, because its map ends too close. With the terrain far around it is 7 % low, and WindNinja 4 % low.

**CFD in the valley did not settle.** At Kagbeni, with cells of 200 m and 1,200 rounds, the wind from 210° had all but settled (0.2 % in the last 100 rounds) and the wind from 180° had not (1.1 %). By the program's own rule that is no result, so CFD has no figure in this table.

A model that joins the atlas's regional pattern to the linear model with roughness was built and tried. It was no better between turbines and worse on the mean between masts, so it is not in the program.

## 3. Askervein, a hill measured in 1983

Fifty masts on one Scottish hill, wind from 210°, 10 m above ground. Speed-up: how much faster the wind is than at the flat reference.

| | Speed-up on the top | Error in front and on the crest | Error behind the hill |
|---|---|---|---|
| Measured | 0.88 | | |
| Linear (the default) | 0.85 | 0.07 | 0.37 |
| CFD, 40 m cells | 0.66 | 0.12 | 0.08 |
| CFD, 80 m cells | 0.64 | 0.13 | 0.08 |
| WindNinja | 0.49 | 0.24 | 0.30 |

- The linear model is good up to the crest and wrong behind it, where the real wind breaks away from the ground.
- CFD holds the shelter behind the hill and is too weak on the top. Halving the cells moves the top by 0.02 only, so the cells are not the reason.

Height over the hill top:

| Height, m | Measured | Linear | CFD, 40 m cells |
|---|---|---|---|
| 5 | 1.11 | 0.97 | 0.76 |
| 8 | 0.95 | 0.90 | 0.71 |
| 15 | 0.81 | 0.73 | 0.57 |
| 24 | 0.60 | 0.60 | 0.47 |
| 34 | 0.44 | 0.50 | 0.41 |

Turbines stand higher than any of these.

## 4. Does the ground upwind foretell the shear at a mast?

A roughness model also says how fast the wind grows with height. That can be tested at one mast alone, in every direction, and the public masts are many.

**Written down before any result:** records with 7 m/s or more at the top height; sectors of 30° with 150 records or more; masts with four such sectors. The exponent is taken between the lowest cup from 30 m up and the top one. No figure of the models was fitted. The masts were split in two groups by the fingerprint of their files. One choice (which form of the tree heights to take) was made on the first group, and the marks were read on the second.

| Mean absolute error of the exponent, second group | Exponent 0.14 everywhere | Land cover | Land cover and tree heights |
|---|---|---|---|
| Trees on a tenth of the ground or more within 5 km (6 masts) | 0.212 | 0.188 | 0.187 |
| Fewer trees (19 masts) | 0.167 | 0.156 | 0.157 |
| All 25 masts | 0.177 | 0.163 | 0.164 |

| Mark | Asked | Found | |
|---|---|---|---|
| Tree heights better than land cover alone, where trees stand | 10 % | 0.3 % | **missed** |
| Tree heights no worse elsewhere | 2 % | 0.5 % worse | met |
| Land cover better than 0.14 everywhere | 10 % | 8 % | **missed** |

The masts measured an exponent of 0.31 on average, the ground alone would give 0.15. From direction to direction the two hardly go together (correlation 0.1). The hour of the day does far more: in the same fast wind the exponent at a mast runs from 0.09 in its flattest hour to 0.33 in its steepest (mean of 45 masts). That is the air, stirred by day and still at night, and no neutral model knows of it.

**What to take from it.** Never take the shear from the ground. The program uses the shear the mast measured, and this is why.

## 5. Two masts, or three

On a site with several masts, each can carry its wind to the turbines. How should their answers be joined, and what is it worth? Here the turbines of the farms of part 1 play the masts: each one foretells the others with the default model, alone or together with one or two more. Masts and target stand at least 500 m apart.

**Written down before any result:** the way of joining is chosen at Penmanshiel and judged once at Hill of Towie. Two masts joined should be 10 % closer than the nearer one alone, and no more than 2 % worse than their plain mean.

| Error, % of wind speed | Penmanshiel, two masts | three | Hill of Towie, two masts | three |
|---|---|---|---|---|
| Nearer mast alone | 5.25 | 5.98 | 5.88 | 5.75 |
| Plain mean | 4.79 | **5.13** | 5.54 | 5.33 |
| Weights 1/distance (chosen) | **4.78** | 5.28 | **5.44** | **5.16** |
| Weights 1/distance² | 4.84 | 5.45 | 5.49 | 5.23 |

- Two masts joined are 7.5 % closer than the nearer one alone: **first mark missed**. The second is met. Three are 10 % closer.
- **That the masts agree is no proof.** How far their answers lay apart said nothing of the error of the joined one (correlation −0.2 to 0).
- A part of the gain is the machines: averaging evens out turbines that run a per cent better or worse. Real masts have cups that differ in the same way.

The program's model *tied to several masts* joins them in this way and passes through each mast: [how it works](../methods/wind-flow.md#several-masts).

## 6. Where the map ends

The default model knows only the terrain of its map, and its answer changes with where the map ends.

| Site | Default model against one fine grid of 60 by 60 km | Two grids ("wide terrain") |
|---|---|---|
| Mpika, plateau | 1.4 % | 0.02 % |
| Kagbeni, Himalayan valley | 27 % | 0.4 % |

Root mean square within 8 km, at 80 m, wind from 210°. Between turbines on a farm the two models agree to 0.1 %.

## 7. How large is the error, against the program's own rule?

The energy calculation gives the carrying of the wind from the mast to a turbine an uncertainty by rule: 2 %, and more with distance and height. This look was not planned beforehand.

| Between two turbines, averaged over directions | Error of the linear model | The rule |
|---|---|---|
| Kelmarsh, gentle ground | 2.7 % | 2.2 % |
| Penmanshiel, hills | 3.7 % | 2.4 % |
| Hill of Towie, hills | 4.2 % | 2.7 % |

Part of the error is the machines. Even so, in hills the rule looks somewhat low close to the mast, while for masts 5 to 14 km apart it is well above the errors seen in the mean. Nothing was changed because of it.

## What these tests do not show

- **Your site.** Three British farms, four Ethiopian pairs and one Nepalese valley.
- **Hub heights above 80 m.**
- **Trees, stable nights, breezes.** The models hold neutral air. A forest is a rough surface or, with tree heights, one that also lifts the wind. No public mast here stands above a closed forest, so that part is untested.
- **CFD on steep ground between real turbines or masts.** Only six directions on two farms of rounded hills.
- **An outside eye.** Designed, run and written up by the people who make the program.

## Repeat them

```
python tools/public_benchmarks/flow_on_farms.py towie Hill_of_Towie_turbine_metadata.csv 2018.zip
python tools/public_benchmarks/flow_on_farms.py towie Hill_of_Towie_turbine_metadata.csv 2018.zip --cfd 240,270,210,170
python tools/public_benchmarks/flow_on_farms.py penmanshiel Penmanshiel_WT_static.csv Penmanshiel_SCADA_2018_*.zip
python tools/public_benchmarks/flow_on_farms.py towie Hill_of_Towie_turbine_metadata.csv 2018.zip --trees
python tools/public_benchmarks/askervein.py
python tools/public_benchmarks/several_masts.py
python tools/public_mast_tests/shear_from_ground.py FOLDER_WITH_THE_MASTS
bohemian-wind tool run mast_cross_check --masts your_masts.csv
```

Every value: [`tools/public_benchmarks/results`](../../tools/public_benchmarks/results).

Data, all CC BY 4.0: Hill of Towie (A. Clerc and E. Lingkan, Zenodo 14870023), Penmanshiel and Kelmarsh (Zenodo 5946808 and 5841834, Cubico Sustainable Investments), Askervein (Zenodo 4095052), met masts of the World Bank via ENERGYDATA.info under projects funded by ESMAP, Global Wind Atlas (DTU, World Bank Group, Vortex, ESMAP), ESA WorldCover, Canopy Height Maps v2 (Meta and World Resources Institute). Terrain: SRTM, NASA and USGS. Reanalysis: NASA POWER. Methods: [Wind flow](../methods/wind-flow.md).
