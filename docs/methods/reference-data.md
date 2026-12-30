# Long-term reference data

> **[COMPLIANCE]** References are model data or another mast's data, used for a developer's screening estimates. Not an accredited or bankable long-term correction, and not for financing decisions.

A long-term reference is the wind at one point, hour by hour, over many years. The program reads these files as they come. It looks at what is in a file, not at its name.

| Source | File | Wind | Licence |
|---|---|---|---|
| NASA POWER (MERRA-2) | Fetched when you ask, or JSON and CSV, hourly or daily | 50 m, since 2001 | Public domain (NASA) |
| ERA5, Copernicus | Point time series as CSV or netCDF, in its zip or out of it; the older netCDF files of "single levels" | 100 m, else 10 m, since 1940 | CC BY 4.0 |
| ERA5-Land, Copernicus | Point time series as CSV or netCDF | 10 m, since 1950 | CC BY 4.0 |
| Open-Meteo | The CSV for one place, or for several, as the site gives it | 100 m or 10 m, by the model you chose there | CC BY 4.0 |
| A second mast | `timeseries_by_height.csv` of a mast data run | Any height measured | Yours to check |
| A table of your own | A time column with a wind speed, or with u and v; a direction where there is one | Any | Yours to check |

## NASA POWER

No account, no key. The program asks for one year at a time, about 0.3 MB and a second each, and keeps every year on your computer. A download that broke off goes on where it stopped. Nothing is fetched unless you ask.

NASA POWER writes *local solar time* unless it is asked for UTC. That is UTC plus the longitude divided by 15, rounded to whole hours. The program reads which one a file holds and puts it back to UTC.

## ERA5, step by step at Copernicus

ERA5 needs a free account, so the program does not fetch it.

1. Open [cds.climate.copernicus.eu](https://cds.climate.copernicus.eu) and register.
2. Find the dataset [ERA5 hourly time-series data on single levels from 1940 to present](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels-timeseries).
3. Under *Download*, choose *100m u-component of wind* and *100m v-component of wind*. Temperature at 2 m and surface pressure are read too when they are there.
4. Give the position of the mast. Copernicus takes the nearest point of its 0.25 degree grid.
5. Choose the last twenty years or more, up to the end of the campaign at least.
6. Choose CSV, accept the licence and submit. Give the program the zip as it comes.

Credit it: *Copernicus Climate Change Service (2025): ERA5 hourly time-series data on single levels from 1940 to present. Climate Data Store. DOI 10.24381/1cf1ad76*, with the day you downloaded it. The licence is CC BY 4.0, which replaced the earlier Copernicus licence on 2 July 2025.

**Why not without an account?** NSF NCAR keeps an open copy of ERA5 on Amazon that free tools can read. It stores the whole map of every hour together. One month of the 100 m wind at a single point took 117 MB and 23 seconds when it was tried on 23 December 2026. Twenty years would take about 28 GB. That is no reasonable download for one point.

## Open-Meteo, without an account

The *Historical Weather API* page of [open-meteo.com](https://open-meteo.com) gives the hourly wind at 100 m for a place as CSV, with no account. The program reads that file as it comes: the lines about the place, the units behind the column names (m/s, km/h, mph or knots) and the offset to UTC.

**Choose ERA5 as the model there, not *Best match*.** The file does not say which model its wind comes from, and *Best match* can change the model within the series. A step in the reference would then pass for a change of the wind. The result names the source and repeats this. Compared for one place with the same ERA5 point converted by hand: hourly speeds the same to 0.001 m/s over 26 years.

## What the reader does

- **Several points.** With the mast's position the nearest point is used and named. Without it, the file is refused.
- **Direction.** From u and v, as the direction the wind comes from.
- **Final and preliminary data.** Older ERA5 files hold both side by side. The final value counts where there is one. The last two to three months of ERA5 are preliminary and may still change; the result says so.
- **ERA5 or ERA5-Land?** A CSV does not name its dataset. Wind at 100 m is ERA5. For wind at 10 m the grid tells them apart, except at points that both grids share; the result then says that the file cannot tell.
- **A second mast** is averaged to hours from two thirds of the records. Give the clock of its logger.
- **Refused, with the reason:** negative speeds, speeds above 75 m/s, one time with two different winds, a time column that does not read, monthly values, GRIB files.

## How it was tested

On files written by the test in the shape of each source: components, direction by a second formula, packed numbers, both kinds of ERA5 data in one file, zips with wind and waves apart, both clocks of NASA POWER, and a download that breaks off and goes on. Local solar time was checked against UTC in NASA POWER's own files at two places, 69 degrees east and 70 degrees west: the same values, 5 hours apart each way.

ERA5 was read from files in Copernicus' column layout filled from another open copy of ERA5, not from a file downloaded from Copernicus. If yours is not read, please [tell us](https://github.com/MugambiD/bohemian-wind/issues).
