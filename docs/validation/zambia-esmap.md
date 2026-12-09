# Eight public masts in Zambia, against the campaign's own report

> [!IMPORTANT]
> **[COMPLIANCE]** A comparison of developer estimates with a published consultant's report. It says how close the
> program's first two steps come on measured data. It does not make any result an accredited or bankable assessment.

**What was compared.** Steps 1 (mast data) and 2 (long-term correction) of Bohemian Wind, run with their default
settings on the public data of the eight 80 m masts of the World Bank's wind measurement campaign in Zambia, set against
the figures of the campaign's 24-month report: DNV GL, *Renewable Energy Wind Mapping for Zambia: 24-month Site
Resource Report*, 10003564-HOU-R-02, Issue A (2019). The masts are Chanka, Choma, Lusaka, Malawi, Mansa, Mpika,
Mwinilunga and Petauke, measured from late 2016.

**Data.** World Bank via ENERGYDATA.info, under a project funded by ESMAP (CC BY 4.0):
<https://energydata.info/dataset/zambia-wind-measurement-data>. Seven masts were read from DNV GL's quality-checked
CSVs with Bohemian Wind's ESMAP reader. The catalogue's Malawi CSV is a copy of Mansa's, byte for byte, so Malawi
was run from its raw logger files.

**Repeat it.** [`tools/zambia_benchmark/`](../../tools/zambia_benchmark/): one command, with the public files
checked against their SHA-256, about four minutes. The report's figures are in `report_values.csv` there, each with
its table and page.

## Results

| Mast | Measured 80 m, report | Measured 80 m, BW | r² MERRA-2, report | r² MERRA-2, BW | Long-term 80 m, report (ERA5) | Long-term 80 m, BW 0.3.8-dev | Long-term 80 m, BW now | α, report | α, BW | Long-term 130 m, report | Long-term 130 m, BW* |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Chanka | 6.5 | 6.47 | 0.91 | 0.91 | 6.4 | 6.57 | 6.57 | 0.21 | 0.20 | 7.2 | 7.23 |
| Choma | 6.4 | 6.36 | 0.47 | 0.44 | 6.3 | 6.64 | 6.36 (not applied) | 0.24 | 0.24 | 7.1 | 7.13 |
| Lusaka | 6.3 | 6.31 | 0.88 | 0.85 | 6.3 | 6.46 | 6.46 | 0.34 | 0.36 | 7.8 | 7.68 |
| Malawi | 5.9 | 5.85 | 0.94 | 0.94 | 5.8 | 5.75 | 5.75 | 0.35 | 0.29 | 6.9 | 6.64 |
| Mansa | 5.8 | 5.76 | 0.94 | 0.93 | 5.8 | 5.81 | 5.81 | 0.31 | 0.29 | 6.8 | 6.70 |
| Mpika | 6.1 | 6.11 | 0.92 | 0.91 | 6.1 | 6.21 | 6.21 | 0.20 | 0.23 | 7.0 | 6.95 |
| Mwinilunga | 6.0 | 5.98 | 0.92 | 0.92 | 5.9 | 6.01 | 6.01 | 0.28 | 0.35 | 7.2 | 7.13 |
| Petauke | 5.6 | 5.67 | 0.95 | 0.95 | 5.6 | 5.63 | 5.63 | 0.26 | 0.26 | 6.5 | 6.39 |

Wind speeds in m/s; BW is Bohemian Wind. The report's measured mean (its Table 4-1) is a mean of monthly means, so
Bohemian Wind's mean of monthly means is the figure set against it. α is the shear exponent: the report's average
over its heights (Table 4-5; the exact recipe is not given), Bohemian Wind's the 60-80 m exponent it carries the wind
upward with. *Bohemian Wind's long-term mean at 80 m carried to 130 m with its own α, outside the program: step 2
stops at the mast's top height.

**Measured statistics: reproduced.** The 80 m mean is within 0.074 m/s of the report at every mast (0.035 m/s on
average), data recovery within 0.41 percentage points, air density within 0.01 kg/m³, and the monthly r squared
with MERRA-2 within 0.03 of the report's own MERRA-2 column.

**Shear: close at most masts.** Within 0.03 of the report at five of the eight; 0.074 above it at Mwinilunga and
0.055 below it at Malawi (+0.004 on average). Step 1 already warns at Mwinilunga and Lusaka that the exponent is
outside the usual range.

**Long-term: the reference decides.** The report used ERA5 at every mast (r squared 0.94 to 0.99) and found MERRA-2
loose at Choma (0.47). Bohemian Wind downloads MERRA-2 (NASA POWER). At the seven masts where MERRA-2 follows the
mast closely, its long-term mean is 0.01 to 0.17 m/s above the report's at six and 0.05 below it at Malawi: the
difference between the two reanalyses over different long-term years (2006 to 2025 here, 2002 to 2018 in the report).
At Choma, version 0.3.8-dev applied MERRA-2's factor at r squared 0.44 and put the long-term mean 4.3 % above the
measured one (6.64 m/s, against the report's 6.3).

## What changed because of it

A reference whose monthly means follow the mast's with r squared below 0.8 no longer corrects it: the factor is shown
but not applied, and the measured mean of monthly means stands for the long term, with the uncertainty of an
uncorrected campaign. At Choma this gives 6.36 m/s against the report's 6.3. Over the eight masts the long-term mean at
80 m now differs from the report's by 0.087 m/s on average (largest 0.17 m/s, at Chanka), against 0.122 m/s
(largest 0.34 m/s) before. Every other figure is unchanged: the ESMAP reader gives exactly what the converter used for
0.3.8-dev gave. With ERA5 given as a second reference, step 2 can also carry whichever of the two follows the mast more
closely ([the workflow](../workflow.md#2-long-term-correction)); this comparison was run without one.

## Limits

- **Period.** The public quality-checked files end on 22 December 2018; the report's period runs to 8 February 2019.
  On a mean of monthly means the effect is small.
- **Malawi** was run from raw logger files that DNV GL's checks had not cleaned; its cup heights were matched to the
  report's monthly means per sensor (Appendix A, within 0.05 m/s), and its position is the centre of DNV GL's Malawi
  turbine layout, not the mast.
- **Tolerances** for the comparison file's pass column (0.1 m/s, 2 percentage points, 0.02 in α, 0.1 in r squared) are
  this comparison's own choice.
- **No flow test.** The closest two masts are 221 km apart, so none can be held out to test a wind map, which reaches
  some kilometres from its mast. That needs a site with masts a few kilometres apart and permission to publish.
