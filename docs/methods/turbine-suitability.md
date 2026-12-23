# A site beside a turbine's design class

**What it does.** Sets what is known of a site beside the limits of a turbine's design class, item by item: 50-year wind, gust, mean wind, time in strong wind, turbulence with and without wakes, shear, inflow angle, air density and temperature. At the mast, and at every turbine of a project's layout. Each item is *within*, *outside* or *not known*. The items are never added up to a verdict.

> [!IMPORTANT]
> **[COMPLIANCE]** Only the manufacturer's site suitability assessment settles whether a turbine may stand on a site. This is a developer's screening. It works out no loads, it is not an accredited or bankable assessment, and it is not for financing decisions.

## The limits

| | I | II | III | S |
|---|---|---|---|---|
| Reference wind speed Vref, m/s | 50 | 42.5 | 37.5 | typed |
| Yearly mean wind, 0.2 Vref, m/s | 10 | 8.5 | 7.5 | typed |
| 50-year gust (3 s), 1.4 Vref, m/s | 70 | 59.5 | 52.5 | 1.4 Vref, or typed |

Turbulence classes: Iref 0.18 (A+), 0.16 (A), 0.14 (B), 0.12 (C); the class's representative standard deviation is Iref (0.75 V + 5.6). Shear exponent 0 to 0.2; inflow angle up to 8°; air density up to 1.225 kg/m³; air temperature −10 to 40 °C. For class S the user types the limits from the maker's document. A limit that is not typed stays *not known*.

## Method

**50-year wind (10-minute mean).** Three ways that rest on measured maxima:

1. *Independent storms*, after Cook (1982) and Harris (1999). The strongest storms, at least 48 hours apart, 20 for each year of valid records. Their squared speeds above the next strongest one, u², are taken to fall off exponentially with a mean s. The storms above u come (M + ½)/R times a year for M storms in R years, and the 50-year value is √(u² + s ln(50 (M + ½)/R)) to a close approximation. Its standard error follows from M.
2. *Monthly maxima* with a Gumbel distribution fitted by probability-weighted moments, twelve to a year.
3. *Yearly maxima*, the same way, from five whole years.

The highest of them is set beside the class, with the 90 % ranges of them all. **Within** needs the whole range under the limit. **Outside** needs the value itself over it. In between, the record cannot settle it, and the item is *not known*. Beside them stand two rules that measure no storm: five times the mean wind, and what the Weibull shape alone says (European Wind Turbine Standards II).

**No 50-year wind is given** below one year: 355 days from first to last record, 0.8 years of valid records, and all twelve calendar months. Below seven years a strong caution stands with it.

**Gust.** 1.4 times the 50-year wind, or the measured gust factor of the strongest records where that is higher.

**Turbulence.** In bins of 1 m/s, the mean of the standard deviation plus 1.28 times its own deviation (the 90 % value). Bins with fewer than 20 records are not judged. Judged from 60 % of rated wind speed to cut-out.

**Turbulence with wakes**, after Frandsen (2007): in the wake of a neighbour d rotor diameters away, σ² = (V / (1.5 + 0.8 d/√Ct))² + σ²(ambient), over 21.6° and up to 10 diameters. The directions are averaged as (Σ p σᵐ)^(1/m), with the project's own share of the time by direction at each wind speed. Where two wakes overlap, the stronger counts.

**Shear.** The exponent between the top height and the one nearest to half of it, for wind above 3 m/s: all records, by direction and by hour of the day.

**Inflow angle.** The slope of a plane through the foot of the turbine, fitted to the ground within five hub heights.

**Time in strong wind.** The share of the time above each speed from 0.2 to 0.4 Vref, against the class's Rayleigh distribution. (The standard compares the density of the two distributions; a site calmer than its class has a higher density right at the class's mean wind, so the time above is used here.)

## Assumptions and default values

| Item | Value | Source |
|---|---|---|
| Storms a year; hours apart | 20; 48 | the settings another wind analysis program, Windographer, recommends in its help pages |
| 50-year wind to the hub | exponent 0.11 | extreme wind profile of IEC 61400-1 |
| Mean wind to the hub | the project's or the record's own exponent | |
| Standard deviation of the wind | the same at mast and hub height | the program's choice |
| Wöhler exponent m | 10 | about 4 for welded steel, 10 or more for blades: ask the maker |
| Factor for the turbulence components | 1; 1.15 where the ground round the mast is complex | IEC 61400-1, where components are not measured |

## Tested on public masts, and what failed

The World Bank's 47 public masts (ESMAP, CC BY 4.0). The method and two pass marks were fixed before any result was seen. 18 masts hold less than a year of valid records, and no 50-year wind was given. 19 masts hold two whole years, and were cut in two.

| Question | Mark | Independent storms | Monthly maxima (no mark set) |
|---|---|---|---|
| The two years' values agree within 90 % of their joint error | 80 % | 14 of 19 (74 %): **missed** | 17 of 19 (89 %) |
| The first year's value lies above the second year's highest 10-minute mean | 95 % | 15 of 19 (79 %): **missed** | 19 of 19 |

Where ordinary winds are steady and the strongest come from thunderstorms, 20 storms a year are mostly ordinary weather and say little about the rare ones. At 3 of 29 masts the record itself holds a higher wind than the storm method gives for 50 years; the program now says so when it happens.

No setting of the method was changed after this. The rule that the *highest* of the ways counts, with the range of them all, was made because of it. **These masts were seen when that rule was made, so they are no test of it.**

Five times the mean wind lay between 0.46 and 1.77 times the storm value on the 29 masts: too low by half in some places and far too high in others.

Every figure: [`extreme_wind.csv`](../../tools/public_mast_tests/extreme_wind.csv), made by [`extreme_wind.py`](../../tools/public_mast_tests/extreme_wind.py). Credit: World Bank ESMAP, energydata.info.

Three masts through the whole tool, beside the IEA 3.4 MW reference turbine (class IIIA, hub 110 m):

| Mast | 50-year wind at the hub | Other items |
|---|---|---|
| Mpika, Zambia, 2.1 years | 24.8 m/s (19.2 to 28.3): within 37.5 | shear 0.29: outside; turbulence, mean wind, temperature: within |
| Bahawalpur, Pakistan, 2.4 years | 36.9 m/s (27.3 to 43.5): not known, the limit lies inside the range | shear 0.27, turbulence at 18 m/s and temperature (up to 45.9 °C): outside |
| Aysha 1, Ethiopia, half a year | not given | shear and turbulence: within |

## The formulas, checked

`tests/test_turbine_suitability.py`: the Gumbel fit and its value against scipy; its error against 1,500 simulated records; the storm method on 60 simulated records of two years whose exact answer is 30.75 m/s (mean within 1.5 %, scatter within 25 % of the stated error) and on ten storms by hand; turbulence in a wake against PyWake's Frandsen model (one part in a million) and by hand (19.5 % five diameters behind a turbine with Ct 0.8 in 10 % ambient); effective turbulence against the closed sum; shear, inflow angle and limits by hand.

**Label:** Experimental. No 50-year wind was ever measured at these masts, so that figure cannot be validated here.

## What it leaves out

Loads; the differences between years; tropical cyclones and thunderstorm outflow as populations of their own; the raised turbulence deep inside a large wind farm; extreme wind shear and direction change; icing, lightning, earthquakes, corrosion and dust; the maker's own conditions. Ground speed-up of storms is taken as that of the mean wind.

## Sources

- IEC 61400-1, *Wind energy generation systems, design requirements* (described in the program's own words).
- N. J. Cook (1982), *Towards better estimation of extreme winds*. R. I. Harris (1999), *Improvements to the method of independent storms*. J. P. Palutikof and others (1999), *A review of methods to calculate extreme wind speeds*.
- H. N. Phien (1987), for the error of a Gumbel fit by probability-weighted moments.
- S. T. Frandsen (2007), *Turbulence and turbulence-generated structural loading in wind turbine clusters*, Risø-R-1188.
- *European Wind Turbine Standards II* (1998), for the value that follows from the Weibull shape.
