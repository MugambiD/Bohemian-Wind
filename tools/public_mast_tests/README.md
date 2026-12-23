# Tests on public masts

Repeats the two tests in [`docs/validation/public-masts.md`](../../docs/validation/public-masts.md) from the public files.

> **[COMPLIANCE]** Developer screening tests on public data. Not an accredited or bankable assessment; not for financing decisions.

**You need** the World Bank's mast files, each with the header published beside it, in one folder. ENERGYDATA.info allows no scripted downloads: take them in a browser. The file names are in `extrapolation.csv`, with the SHA-256 of each.

```
python tools/public_mast_tests/extrapolation.py FOLDER       # 47 masts; about 10 to 20 s each
python tools/public_mast_tests/wind_map_pairs.py FOLDER      # 10 masts; needs the internet for the terrain
```

With some of the files only, the tests run on those and say how many. Each line shows the new figure beside the published one.

| File | What it is |
|---|---|
| `extrapolation.csv` | The published result at each of the 47 masts, with the SHA-256 of its file |
| `runs.csv` | The same masts in each run: the first one, which failed, the one after the fault was mended, and version 0.5.1-dev |
| `pairs.csv` | The published result at each of the five pairs, in both directions |
| `long_term_methods.csv` | The published result of every long-term method and reference at 20 masts, both ways round, in both runs |

## Long-term methods

Repeats [the test of long-term methods](../../docs/validation/long-term-methods.md): one year learned, the months after it predicted.

```
python tools/public_mast_tests/long_term_methods.py FOLDER --references REFS                 # 20 masts; one to three minutes each
python tools/public_mast_tests/long_term_methods.py FOLDER --references REFS --one-clock     # the first run
python tools/public_mast_tests/long_term_methods.py --summary tools/public_mast_tests/long_term_methods.csv
```

`REFS` is a folder of your own. NASA POWER is downloaded into it. For ERA5, put one file for each mast in `REFS/era5`, named like `zambia_mpika.csv`: the point time series from Copernicus with u100 and v100, 2016 to 2019 ([how to get it](../../docs/methods/reference-data.md)). Without those files the test runs on MERRA-2 alone. The learned method needs `pip install scikit-learn`.
