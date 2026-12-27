# Tests on public masts

Repeats the tests on public files: the two in [`docs/validation/public-masts.md`](../../docs/validation/public-masts.md), the [ways to an energy figure](../../docs/validation/energy-methods.md), the comparison of [ways to carry the wind upwards](../../docs/validation/extrapolation-methods.md) and the test of [sensor health](../../docs/methods/sensor-health.md#how-it-was-tested).

> **[COMPLIANCE]** Developer screening tests on public data. Not an accredited or bankable assessment; not for financing decisions.

**You need** the World Bank's mast files, each with the header published beside it, in one folder. ENERGYDATA.info allows no scripted downloads: take them in a browser. The file names are in `extrapolation.csv`, with the SHA-256 of each.

```
python tools/public_mast_tests/extrapolation.py FOLDER       # 47 masts; about 10 to 20 s each
python tools/public_mast_tests/wind_map_pairs.py FOLDER      # 10 masts; needs the internet for the terrain
python tools/public_mast_tests/energy_methods.py FOLDER      # 47 masts; about 10 to 20 s each
python tools/public_mast_tests/extreme_wind.py FOLDER        # 47 masts; the 50-year wind of one year against the other
python tools/public_mast_tests/extrapolation_methods.py FOLDER   # 13 ways on 47 masts and 3 LiDARs
python tools/public_mast_tests/shear_from_ground.py FOLDER   # land cover and tree heights against the shear; needs the internet for the maps
python tools/public_mast_tests/sensor_faults.py FOLDER       # shadows, planted faults and clocks on 47 masts
python tools/public_mast_tests/wake_turbulence.py FOLDER     # one turbulence for the year against each record's own, in a wake loss
```

They read each mast with the checks of the published run: without the check [against the other heights](../../docs/workflow.md#mast-data), which came later. With some of the files only, the tests run on those and say how many. Each line shows the new figure beside the published one.

| File | What it is |
|---|---|
| `extrapolation.csv` | The published result at each of the 47 masts, with the SHA-256 of its file |
| `runs.csv` | The same masts in each run: the first one, which failed, the one after the fault was mended, and version 0.5.1-dev |
| `pairs.csv` | The published result at each of the five pairs, in both directions |
| `extreme_wind.csv` | The 50-year wind at each mast, and from each half of the record where it holds two years. Both marks of the storm method were missed: see [the page of the method](../../docs/methods/turbine-suitability.md) |
| `extrapolation_methods.csv`, `extrapolation_methods_lidar.csv` | Every way at every mast and LiDAR, with its group |
| `shear_from_ground.csv` | The exponent measured in each direction at 41 masts, and what the ground upwind foretells |
| `wake_turbulence.csv` | The wake loss of one reference farm at 46 masts, both ways. A calculation and not a test: see [wake models](../../docs/validation/wakes-operating-farms.md) |
| `sensor_faults.csv` | What the sensor check found at each mast, and the planted faults |
| `long_term_methods.csv` | The published result of every long-term method and reference at 20 masts, both ways round, in both runs |

## Long-term methods

Repeats [the test of long-term methods](../../docs/validation/long-term-methods.md): one year learned, the months after it predicted.

```
python tools/public_mast_tests/long_term_methods.py FOLDER --references REFS                 # 20 masts; one to three minutes each
python tools/public_mast_tests/long_term_methods.py FOLDER --references REFS --one-clock     # the first run
python tools/public_mast_tests/long_term_methods.py --summary tools/public_mast_tests/long_term_methods.csv
```

`REFS` is a folder of your own. NASA POWER is downloaded into it. For ERA5, put one file for each mast in `REFS/era5`, named like `zambia_mpika.csv`: the point time series from Copernicus with u100 and v100, 2016 to 2019 ([how to get it](../../docs/methods/reference-data.md)). Without those files the test runs on MERRA-2 alone. The learned method needs `pip install scikit-learn`.
