# Try it on a real mast: Mpika, Zambia, from public data

Twenty minutes, two public files, and a result you can check against a consultant's published report. This is the
quickest way to see what Bohemian Wind does with real measurements, and to judge it before trusting it with your own.

> **[COMPLIANCE]** The results are a developer's screening estimate prepared with open-source tools. They are not an
> accredited or bankable energy yield assessment and must not be used for financing decisions.

The mast is one of eight 80 m masts of the World Bank's wind measurement campaign in Zambia. Its data are public
(World Bank via ENERGYDATA.info, under a project funded by ESMAP, licence CC BY 4.0), and the campaign's own report
gives the figures to compare with: DNV GL, *Renewable Energy Wind Mapping for Zambia: 24-month Site Resource Report*,
10003564-HOU-R-02, Issue A (2019).

## 1. Get the two files

Download both in a browser (the site does not allow scripted downloads) and put them **alone in one folder**:

| File | Size | SHA-256 |
|---|---|---|
| [`wind-measurements_zambia_mpika_wb-esmap_qc.csv`](https://energydata.info/dataset/zambia-wind-measurement-data/resource/7a1726f8-154c-4307-a009-a412dfbfc61b) | 41.4 MB | `73471a60c683446244c38ef0f46955b3213898963422fd16ce971c90abaaeddc` |
| [`wind-measurements_zambia_mpika_wb-esmap_header.xlsx`](https://energydata.info/dataset/zambia-wind-measurement-data/resource/f6744771-4deb-4fe4-90d3-e196e69d774e) | 23 KB | `fc76e9ee42c76a67ac37c0501273d696b9cb79ca60454692b260e7f57d395d4c` |

The first holds the ten-minute records, the second the sensor heights and the mast's position. To check a download
in PowerShell: `(Get-FileHash .\wind-measurements_zambia_mpika_wb-esmap_qc.csv).Hash`.

## 2. Check the mast data, then correct to the long term

1. Start Bohemian Wind and choose **Create project**. Name it *Mpika*; leave the site details empty, since the header
   sheet carries the position.
2. Open **Mast data**. Under *Logger files: a folder, or one file* choose the folder with the two files, then **Check the
   mast data**. On a laptop this takes under a minute.
3. Open **Long-term correction** and run it with the settings as they are. It downloads the reference for the
   site (NASA POWER, MERRA-2) and needs the internet for a few seconds.

From the command line, the same with a copy of this repository: `python main.py qc FOLDER` for the mast data check.

## 3. What you should get

Run with Bohemian Wind 0.3.10-dev and with the version on `main` on 19 December 2026.

| Figure | Bohemian Wind | The campaign's report |
|---|---|---|
| Records read | 109,814 ten-minute records, 20 November 2016 to 22 December 2018 | period to 8 February 2019 |
| Valid at 80 m | 109,755 records, 99.95 % | 100 % (Table 4-1, rounded) |
| Mean wind speed at 80 m, **mean of monthly means** | **6.11 m/s** | **6.1 m/s** (Table 4-1) |
| Mean wind speed at 80 m, mean of all valid records | 6.06 m/s | not given |
| Shear exponent, 60 to 80 m | 0.23 | 0.20 (Table 4-5, its average over its heights) |
| Monthly r squared with MERRA-2 | 0.91 over 25 months | 0.92 (Table 4-3) |
| Long-term mean at 80 m | 6.21 m/s (factor 1.016, long-term years 2006 to 2025) | 6.1 m/s, from ERA5 (Table 4-4) |
| Mast elevation, time zone | 1,417 m, UTC+2, read from the header sheet | |

**Two means, both right.** The mean of all valid records (6.06 m/s) counts every ten minutes the same. The record runs
25 months, so some calendar months were measured three times and others twice, and the plain mean leans towards the
months measured more often. The mean of monthly means (6.11 m/s) gives every calendar month the same weight, and it is
what the report's Table 4-1 uses. The mast data check shows both, each with its name; the later calculations carry the monthly one.

**Why the long-term means differ.** The report corrected with ERA5 over 2002 to 2018; Bohemian Wind downloads
MERRA-2 and uses 2006 to 2025. Different reanalyses and different years give different long-term factors. All eight
masts, and what was changed in the program because of the comparison, are in
[Eight public masts in Zambia](validation/zambia-esmap.md).

## 4. What this does and does not show

- It shows that the reader, the quality checks, the statistics and the long-term correction give a consultant's
  figures on a real campaign, from the same public files.
- It does **not** test the wind map, the layout, the energy, noise or shadow flicker: the eight masts are hundreds of
  kilometres apart, and no public site with two masts a few kilometres apart has been found to test a wind map on.
  Those steps are tested on invented cases with known answers ([Validation](validation.md)).
- The public file says that it contains unchecked periods and that its quality control ends on 23 December 2018.
  Bohemian Wind passes both notes on in its findings.

If your figures differ from the table, [open an issue](https://github.com/MugambiD/bohemian-wind/issues) with the
version you ran: that is exactly the report this page is for.
