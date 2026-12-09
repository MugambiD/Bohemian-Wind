# Zambia benchmark: Bohemian Wind against the campaign's own report

Repeats the comparison in [`docs/validation/zambia-esmap.md`](../../docs/validation/zambia-esmap.md) from the public
files: steps 1 and 2 of Bohemian Wind on the eight 80 m masts of the World Bank's Zambia wind measurement campaign,
set against DNV GL's 24-month Site Resource Report for the campaign.

> **[COMPLIANCE]** Developer estimates prepared with open-source tools. Not an accredited or bankable assessment;
> not for financing decisions.

## What you need

1. The public files, in one folder, as they come. ENERGYDATA.info does not allow scripted downloads, so take them in a
   browser from <https://energydata.info/dataset/zambia-wind-measurement-data>:
   - the seven `wind-measurements_zambia_<mast>_wb-esmap_qc.csv` files and their seven `..._header.xlsx` sheets
     (Chanka, Choma, Lusaka, Mansa, Mpika, Mwinilunga, Petauke);
   - `wind-measurements_zambia_malawi_wb-esmap_raw.zip` (the catalogue's Malawi QC file is a copy of Mansa's, so
     Malawi is run from its raw logger files).
2. This repository, and internet access to `power.larc.nasa.gov` for step 2.

`manifest.json` holds the size and SHA-256 of every file the published figures came from; the script refuses a file
that differs. The report itself is not needed to run: its figures, with table and page, are in `report_values.csv`.

## Run

```
python tools/zambia_benchmark/reproduce_zambia.py --inputs FOLDER --bohemian-wind . --out zambia_out
```

About four minutes. `zambia_out/zambia_comparison.csv` gets one row per mast and statistic: the report's value and
page, Bohemian Wind's value, the difference and whether it is outside the tolerances (0.1 m/s, 2 percentage points,
0.02 in the shear exponent, 0.1 in r squared; these tolerances are the benchmark's own choice). `--convert` converts the
CSVs to TOA5 first, for version 0.3.8-dev, which has no ESMAP reader.

## Judgments to challenge

- The public QC files end on 22 December 2018; the report runs to 8 February 2019.
- Malawi's cup heights were matched to the report's monthly means per sensor (Appendix A), and its position is the
  centre of DNV GL's Malawi turbine layout, not the mast.
- The 130 m figure carries Bohemian Wind's long-term mean at 80 m up with its own shear exponent; step 2 itself stops
  at the mast's top height.
- Step 2 runs with the program's default settings: NASA POWER (MERRA-2) as the only reference, and a reference whose
  monthly r squared is below 0.8 is not applied.

Data: World Bank via ENERGYDATA.info, under a project funded by ESMAP (CC BY 4.0). Report: DNV GL (2019),
*Renewable Energy Wind Mapping for Zambia: 24-month Site Resource Report*, 10003564-HOU-R-02, Issue A.
