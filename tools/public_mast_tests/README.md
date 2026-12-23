# Tests on public masts

Repeats the two tests in [`docs/validation/public-masts.md`](../../docs/validation/public-masts.md), and the one in [`docs/validation/energy-methods.md`](../../docs/validation/energy-methods.md), from the public files.

> **[COMPLIANCE]** Developer screening tests on public data. Not an accredited or bankable assessment; not for financing decisions.

**You need** the World Bank's mast files, each with the header published beside it, in one folder. ENERGYDATA.info allows no scripted downloads: take them in a browser. The file names are in `extrapolation.csv`, with the SHA-256 of each.

```
python tools/public_mast_tests/extrapolation.py FOLDER       # 47 masts; about 10 to 20 s each
python tools/public_mast_tests/wind_map_pairs.py FOLDER      # 10 masts; needs the internet for the terrain
python tools/public_mast_tests/energy_methods.py FOLDER      # 47 masts; about 10 to 20 s each
python tools/public_mast_tests/extreme_wind.py FOLDER        # 47 masts; the 50-year wind of one year against the other
```

With some of the files only, the tests run on those and say how many. Each line shows the new figure beside the published one.

| File | What it is |
|---|---|
| `extrapolation.csv` | The published result at each of the 47 masts, with the SHA-256 of its file |
| `runs.csv` | The same masts in each run: the first one, which failed, the one after the fault was mended, and version 0.5.1-dev |
| `pairs.csv` | The published result at each of the five pairs, in both directions |
| `extreme_wind.csv` | The 50-year wind at each mast, and from each half of the record where it holds two years. Both marks of the storm method were missed: see [the page of the method](../../docs/methods/turbine-suitability.md) |
