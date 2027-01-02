# Worked example: one site from mast data to energy, noise and its reports

This page follows one site, **Demo Ridge**, through the calculations of the workflow *Design a wind farm*, then its reports. It explains what each step does, what it found and how to read the result. Every number and figure on the page comes from the demo project that ships with the application, so you can make the same run yourself and check each value.

It is written for students, NGOs and anyone meeting wind resource assessment for the first time. The methods behind each step, with their defaults and their limits, are in [How each step works](workflow.md).

> **[COMPLIANCE]** Demo Ridge is invented: the mast data, the terrain, the homes and the reference series are made up for teaching. The results are a developer's screening estimate prepared with open-source tools. They are not an accredited or bankable energy yield assessment and must not be used for financing decisions.

Numbers are from **Bohemian Wind 0.3.7-dev**; 0.3.8-dev to 0.3.10-dev, 0.4.0-dev, 0.5.0-dev, 0.5.1-dev, 0.6.0-dev, 0.7.0-dev, 0.8.0-dev and 0.9.0-dev give the same. They belong to the demonstration as it was made in December 2026. Its record ends with the last full month, so one that you make later holds other months and gives somewhat other numbers: made in January 2027, the net energy is 168.0 instead of 167.0 GWh a year. A later version can differ slightly too; the [validation page](validation.md) records every version's results on cases with known answers.

## Make the same run yourself

- **Windows:** install Bohemian Wind ([download](https://github.com/MugambiD/bohemian-wind/releases)), select **Try a demonstration**, then **Demo Ridge** at the foot of the list, then **Run workflow**; the permitting evidence is written from **Reports**. It takes a few minutes. (The five demonstrations above it use real public measurements.)
- **Python:** from a copy of this repository, `python main.py demo demo-project --invented` builds Demo Ridge in the folder `demo-project` and runs every step.

The demo needs no internet connection: its reference series and terrain come with it.

## The site

| Item | Demo Ridge |
|---|---|
| Location | 5.0° S, 35.0° E, 1,640 m above sea level (invented) |
| Mast | Cups at 80 m (two), 60 m and 40 m; vanes at 78 m and 58 m; temperature, humidity and pressure at 5 m |
| Logger files | Campbell Scientific TOA5 (`.dat`), one file a month |
| Record | 1 October 2025 to 30 November 2026: 14 months of ten-minute data |
| Plan | Ten turbines of 4.5 MW, a 163 m rotor and a 120 m hub |

## Mast data

**What it does.** It reads the logger files, joins them in time order, and flags every record that should not be used: missing, out of range, stuck, a spike, or a cup that disagrees with its twin. Flagged records are left out of everything that follows. Then it describes the wind at the mast.

**What it found.**

- 60,912 ten-minute records. 432 of the 61,344 expected time stamps are missing (0.7 %): one gap of three days in December 2025.
- The 40 m cup read a fixed 0.30 m/s for 0.8 days in April 2026, and the 58 m vane read a fixed 217.4° for 1.2 days in February 2026. Both spells are flagged as *stuck*.
- Two records lie outside the physical limits and are flagged *range*.

Those are the five faults planted in the demo's data: one gap, two stuck sensors and two impossible readings. Valid data at the top height: **99.3 %**.

![Valid data by sensor and month: every month above 90 %, the December gap shows as the lighter column](images/worked-example/1-data-recovery.png)

**The wind at the mast.**

| Height | Mean of monthly means | Weibull A | Weibull k |
|---|---|---|---|
| 80 m | **7.49 m/s** | 8.43 m/s | 2.23 |
| 60 m | 7.18 m/s | 8.08 m/s | 2.22 |
| 40 m | 6.77 m/s | 7.62 m/s | 2.20 |

- **Shear exponent 0.147**, from the 60 and 80 m cups. It carries the wind up to the 120 m hub in Layout and energy.
- **Turbulence intensity 12.3 %** at 15 m/s (the representative value).
- **Air density 0.986 kg/m³**, from the measured temperature and pressure. That is about 20 % below the sea-level value, as expected at 1,640 m. The energy calculation carries it up to hub height (0.975 kg/m³).

The *mean of monthly means* gives each calendar month equal weight, so a month with more data does not pull the average towards its own season.

![Wind speed distribution at 80 m with its Weibull fit](images/worked-example/1-weibull-80m.png)

The wind comes mostly from the east. The four sectors from east-north-east to south-east bring about three quarters of the wind energy, which matters in Layout and energy: turbines are spaced more widely along that direction than across it.

<img src="images/worked-example/1-wind-rose-80m.png" alt="Share of the time by direction at 80 m: mostly east, north-east and south-east" width="420">

**Try this.** Open **Findings** on the Mast data screen and match each finding to the flags in the recovery chart.

## Long-term correction

**Why.** Fourteen months is a short sample of the wind. One year can be windier or calmer than usual by several per cent, and energy changes faster than wind speed. A long reference series, here 20 years of monthly means from a reanalysis, shows whether the measured months were typical.

**What it does.** It compares the mast with the reference month by month. If they move together, it scales the measured mean by how the reference's long-term mean compares with the reference over the same months.

**What it found.**

- Monthly correlation **r = 0.97** over 14 months: the reference follows the mast well.
- Reference mean over the 14 measured months: 6.06 m/s. Reference mean 2006 to 2025: 5.82 m/s.
- Long-term factor 5.82 ÷ 6.06 = **0.960**. The measured months were about 4 % windier than usual.
- **Long-term mean at 80 m: 7.494 × 0.9602 = 7.20 m/s.**

![Mast against reference, monthly means: the points lie close to one line, r = 0.97](images/worked-example/2-mast-vs-reference.png)

The demo's reference is invented too: it stands in for the NASA POWER monthly series (MERRA-2 at 50 m) that a real project downloads in this step. Its own height does not matter, because only its ratios are used.

![Vertical profile: the measured means, the power law fitted to them, and the same law moved to the long-term mean](images/worked-example/2-vertical-profile.png)

**Try this.** Read the long-term factor as a statement about the measured year. A factor below 1 says the campaign was windier than usual, so the long-term estimate is lower than the raw measurement.

## Wind map

**What it does.** It carries the long-term wind from the mast to every point of a 16 × 16 km square, in 100 m cells, at the 120 m hub height. The flow model is a linear one that follows the terrain: hills speed the wind up, valleys slow it down.

**What it found.**

- Long-term mean at the mast, at 120 m: **7.64 m/s**.
- Across the square: from 6.2 m/s in the valleys to 7.67 m/s on the ridge line that runs north to south through the mast.
- The ground is gentle everywhere: no cell is steep enough to call the terrain complex for a linear model.

![Mean wind speed at 120 m: the brightest band is the north-south ridge through the mast](images/worked-example/3-wind-map-120m.png)

**The limit.** A linear model sees only the shape of the ground, with one roughness everywhere (0.05 m). It knows nothing of forests, buildings, stability or flow separation behind steep slopes. On complex terrain, the application offers a CFD map (OpenFOAM) as a second opinion, still a screening.

## Layout and energy

**Where turbines may stand.** Each siting rule removes ground, in this order:

| Rule | Removes | Left |
|---|---|---|
| Within 7 km of the mast | | 153.7 km² |
| Outside the site boundary | 64.6 km² | 89.1 km² |
| Slope above 15 % | 0.1 km² | 89.0 km² |
| Exclusion zones (3), with a 100 m buffer | 6.0 km² | 83.1 km² |
| Within 250 m of roads and lines (2) | 9.6 km² | 73.5 km² |
| Within 500 m of homes (40) | 12.3 km² | **61.2 km²** |

**Placing the turbines.** Ten turbines go on the windiest buildable ground, at least 3 rotor diameters apart across the main wind direction (east) and 7 along it. Here that is a single north-south row along the ridge, square to the wind, so the turbines barely shade each other.

![The layout over the wind map: ten turbines in a row along the ridge, the buildable area shaded](images/worked-example/4-layout.png)

**From wind to energy.**

| Item | Result |
|---|---|
| Turbine | Generic 4.5 MW, 163 m rotor (216 W/m²), hub 120 m. Its curve is a generic one, not a manufacturer's. |
| Gross energy | 184.8 GWh a year |
| Wake loss | 0.6 % (Gaussian wake model, Niayifar and Porté-Agel, 2016) |
| Other losses | 9.1 %: availability, electrical, power curve, environment and curtailment, each listed on the screen |
| **Net energy, P50** | **167.0 GWh a year**: capacity factor 42.3 %, 3,711 full-load hours |
| P90, ten-year average | 142.2 GWh a year |
| P90, any one year | 136.4 GWh a year |

**How sure is it.** The P90 values come from a list of uncertainties, each written as a share of the energy:

- the measurement (3.7 %)
- the long-term correction (4.4 %)
- the reference itself (4.4 %)
- the step from the 80 m mast top to the 120 m hub (4.4 %)
- the step from the mast to each turbine (3.6 %)
- the generic power curve (6.0 %)
- the wake model (1.0 %)
- the other losses (2.0 %)

On this ridge no turbine stands in complex terrain. Where one does, the program gives no P75, no P90 and no uncertainty on the energy, and says they need an independent flow study: over steep ground its way of carrying the wind's uncertainty into the energy is not reliable. Combined, they give 11.2 %. The wind also swings from year to year, by about 6 % in speed: averaged over ten years that brings the total to 11.6 %, and for any single year to 14.3 %. P90 is the value the energy should exceed in nine years out of ten, if these uncertainties are right.

**Try this.**

- Set the hub height to 100 m and run the step again. The shear exponent of 0.147 says how much wind you lose.
- Change the setback from homes from 500 to 700 m and watch the buildable area.
- Under **Alternative layouts**, keep this layout, try a change, and compare the two side by side.

## Noise and shadow flicker

**Noise.** Each turbine is taken as a 105 dB(A) source, and the sound is carried to each of the 40 homes with a screening method after ISO 9613-2. The limit at a home is 45 dB(A).

- Loudest home: **42.9 dB(A)**, 550 m from the nearest turbine. With a 2 dB allowance for uncertainty it is 44.9 dB(A), still under the limit.
- Homes over the limit: **0 of 40**.

![Noise contours round the row of turbines, with the 45 dB(A) line and the homes](images/worked-example/5-noise.png)

**Shadow flicker.** When the sun is low behind a turning rotor, the blades cast a flickering shadow. The worst case assumes the sun always shines, the rotor always faces the sun and always turns. The usual limits are 30 hours a year and 30 minutes a day.

- **5 homes** are over a limit in the worst case. The worst gets 72 hours a year and 66 minutes on its worst day.
- The expected case turns the rotor across the measured wind and lets it stop below cut-in. That brings the worst home down to 53 hours a year. It is still over the limit, because the demo assumes the sun shines all day.
- Stopping the turbines whenever they would shade a home over its limit costs at most 0.36 % of the operating time.

![Shadow flicker: the five homes over a limit are marked with their hours a year](images/worked-example/5-shadow-flicker.png)

**Try this.** In the settings of Noise and shadow flicker, enter the share of sunshine for each month and see how far the expected hours fall.

## The permitting evidence (a report)

Written from **Reports** (*Environmental and permitting evidence*): one folder that a permitting authority, a land agent or a consultant can open without the application. Its summary page starts with the points still open and the site topics nobody has checked yet. It holds:

- turbine coordinates in latitude and longitude and in UTM, with ground elevation, hub and tip heights
- the layout, the mast and the homes for GIS software (GeoJSON) and for Google Earth (KML and KMZ)
- each siting rule and the area it removed
- the maps: wind, layout, noise and shadow flicker
- noise and shadow flicker at each home, against the limits
- the Word and PDF reports, and a summary page to print

## What a real assessment adds

The demo shows the whole chain on clean, invented data. On a real project:

- Measure for at least a full year, with good sensors and good mounting, and check the flags against the mast's maintenance log.
- Use a second long-term reference, and a longer record where you can.
- Use the manufacturer's power curve and noise data for the turbine you mean to buy, under its confidentiality terms.
- Check the noise and flicker results with the method and limits that apply in your country.
- For financing, have the energy yield assessed by an accredited independent assessor. This application is a screening and development tool.

Questions or a mistake on this page: [open an issue](https://github.com/MugambiD/bohemian-wind/issues).
