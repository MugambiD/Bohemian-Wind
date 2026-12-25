# Noise limits, neighbours and quiet modes

**What it does.** Sets the sound of one wind farm, or of several together, against limits that follow the wind speed and the time of day. For every home it finds the moment with the least margin, says what each turbine adds, and looks for the quieter modes or stops that keep every home within its limit at the least loss.

> **[COMPLIANCE]** A screening estimate, not an accredited noise study. The program holds no limit of its own. Limits that a document prints can be tried as examples: check the current rule.

| | |
|---|---|
| Tool | Noise limits, neighbours and quiet modes (`bohemian-wind tool run noise_receptors`), module *Environmental and social screening* |
| Label | Experimental |
| Code | `bohemian_wind/environment/receptors.py`, on the levels of [`noise_bands.py`](noise-bands.md) |
| Changes a project's result | No |

## Method

**Levels.** The way from every turbine to every home is worked out once, band by band, by the [method you choose](noise-bands.md). The sound of each turbine at each wind speed is put on it and added up over all farms, downwind of all of them at once.

**Limits.** The higher of two figures: a fixed one, and the background noise at that wind speed plus an allowance. Either can be left out. Between two wind speeds the straight line is taken. Where the background is not known, a limit that rests on it alone is not made up: the case is listed as not judged. A class of homes (for example landowners) can have limits of its own.

**Quieter modes.** For each time of day and wind speed, one mode for each of your turbines, or a stop, such that every home is within its limit. Sound energies simply add, so this is an integer programme with straight constraints. SciPy's HiGHS solver finds the proven best. If its time runs out, the result says so.

| What is made least | When |
|---|---|
| Output given up, kW | the table of modes has `power_kw` |
| Turbines told, then decibels given up | it has not |

Neighbours are never told anything. A home that the neighbours alone bring over its limit is named and left out of the search.

**Energy.** With a Weibull wind, each wind speed of the table stands for the time half way to its neighbours, and the last one for all wind up to 25 m/s. The same wind is taken by day and by night.

The energy of this plan is counted here for itself. [All stops and quiet modes on one clock](stops-on-one-clock.md) counts it together with the other stops, each step of time once.

## Inputs

| Table | Columns |
|---|---|
| Turbines, neighbours | position, and if wanted `farm`, `type`, `hub_m`, `rotor_m`, `sound_power_dba` |
| Homes | position, and if wanted `class` |
| Modes | `mode`, `wind_speed`, `sound_power_dba` or a column for each band, `power_kw`, `type` |
| Limits | `period` (day, evening, night, all), `limit_dba`, `background_plus_db`, `wind_speed`, `class`, `source`. A row without a source is refused |
| Background | `wind_speed`, `background_dba`, `period` |

**Limits printed as examples**

| Key | By day | At night | Document |
|---|---|---|---|
| `kenya_2009` | 50 | 35 | Noise and Excessive Vibration Pollution (Control) Regulations, 2009 (Legal Notice 61), first schedule, residential, outdoors. A draft to replace them was published in 2023 |
| `world_bank_2007` | 55 | 45 | World Bank Group, General EHS Guidelines, 30 April 2007, table 1.7.1, residential |
| `etsu_1996` | 35, or background + 5 | 43, or background + 5 | ETSU-R-97, United Kingdom, as printed in the Institute of Acoustics' guide of May 2013. The day figure lies between 35 and 40 |
| `nz_6808_2010` | 40, or background + 5 | the same | NZS 6808:2010, section 5.2 |
| `denmark_2011` | 42 at 6 m/s, 44 at 8 m/s | the same | Statutory order 1284 of 15 December 2011, homes in open country |

## Starting values

45 dB(A) by day and by night, 2 dB of uncertainty for the second verdict, 12, 4 and 8 hours of day, evening and night. All are working figures of this program. None is a rule.

## Limits

- Every wind speed in all tables must be meant at the same height. The program does not convert between hub height and 10 m.
- All turbines are taken to feel the same wind, and every home to be downwind of all of them. A plan by wind direction would cost less energy.
- The energy leaves out wakes and losses, and any link between the hour and the wind.
- Tones, thumping and low-frequency noise indoors are left out.
- Some limits are meant for LA90, others for LAeq over an hour or a whole night. The 2 dB step from LAeq to LA90 is off until you ask for it.

## How it was tested

`tests/test_noise_receptors.py`, 11 tests:

- The plan against every combination of five turbines and four modes (1,024 of them), six invented farms: the same least loss, and without output the same least number of turbines.
- One turbine and limits 1, 2.5 and 6 dB under its level: the mode that is just quiet enough, then a stop, with the energy worked out by hand.
- Two farms at one home: the energy sum by hand, and shares that add to 100 %.
- Limits by period, class, wind speed and background, and what is not judged.
- Cases with no way out: neighbours alone over the limit, and modes that are not quiet enough. Both are said.
- Tables with faults are refused, with the row named.

These check the arithmetic. No plan has been compared with a wind farm that runs one.

## Sources

- The documents in the table above: [Kenya](https://nema.go.ke/wp-content/uploads/2024/10/Noise-Regulations.pdf), [World Bank Group](https://documents1.worldbank.org/curated/en/157871484635724258/pdf/112110-WP-Final-General-EHS-Guidelines.pdf), [Institute of Acoustics](https://www.ioa.org.uk/sites/default/files/IOA%20Good%20Practice%20Guide%20on%20Wind%20Turbine%20Noise%20-%20May%202013.pdf), [NZS 6808 as a public assessment prints it](https://mtfyanswindfarm.com.au/wp-content/uploads/2022/11/MFWF-App-L-Environmental-noise-assessment-August-2022.pdf), [Denmark](https://docs.wind-watch.org/DK-statute-wind-turbine-noise.pdf).
- Q. Huangfu and J. A. J. Hall, *Parallelizing the dual revised simplex method*, Mathematical Programming Computation 10, 119-142, 2018: the HiGHS solver.
