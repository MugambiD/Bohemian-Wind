# Uncertainty of the measured wind speed

> **[COMPLIANCE]** A screening budget prepared by the user. Not a calibration certificate, not an accredited or bankable assessment, and not for financing decisions.

How well is the mean wind speed at the mast known? This tool answers for every cup, and for every height as the mast analysis uses it. Each part of the answer carries its source: your certificate, the mast's own records, or a generic value that is marked as such.

```
bohemian-wind tool run sensor_uncertainty --data "my mast" --certificates certificates.csv
```

`certificates.csv` has one cup a line. Only `sensor` is needed; fill in what you know.

```
sensor,expanded_ms,coverage_k,class_index,type,calibrated_by,mounting_pct,logger_pct
V1,0.10,2,1.5,Cup X,Tunnel Y,,
```

## The parts

All are standard uncertainties, one sigma, in per cent of the mean wind speed U.

| Part | Where it comes from, best first |
|---|---|
| Calibration | The certificate: expanded uncertainty / coverage factor. Otherwise generic |
| Operation in real wind | (0.05 m/s + 0.005 U) x k / √3, with the accuracy class k. This is the form of IEC 61400-12-1. It covers gusts, slanting flow and friction. No class given: 2.4, the highest class A of five cups in a published table |
| Mounting | Your figure. Otherwise the mast's geometry. Otherwise what the ratio of the two cups shows as the wind goes round. Otherwise generic |
| Logger | Your figure, otherwise generic |
| Change since calibration | What the [sensor health](sensor-health.md) comparison found. Without a companion, generic |
| Missing records | The cup's own gaps, laid at 60 other times over the best record of the mast. The scatter of the mean is the answer. It respects the length of the gaps |

**Mounting from geometry.** A lattice mast slows the wind in front of it by (0.126 CT - 0.006)(L/R - 0.08): L is the width of its face, R the distance of the cup from its centre, CT its thrust coefficient from the solidity. The error lies anywhere between nothing and that, so it is divided by √3.

**Mounting from the two cups.** Outside the shadow the ratio of two cups should not depend on the direction. Its scatter over the directions, divided by √2, is given to each cup. A boom that slows the wind alike from all sides does not show in a ratio, so the generic figures for boom and clamps are added.

**Together.** The parts of one cup are added as independent errors: the root of the sum of their squares. Two cups at one height share some errors, and a second cup does not help against those. For each part, with weights w (the share of the records each cup gives) and correlation r:

u² = (w₁u₁)² + (w₂u₂)² + 2 r w₁w₂u₁u₂

| Part | Correlation of two cups | Why |
|---|---|---|
| Calibration | 0.5 (you can change it) | One tunnel's own error is in both certificates |
| Operation | 1, or 0.5 for cups of different types | One type overspeeds and drags alike |
| Mounting | 0 | Booms on opposite sides are disturbed at different winds |
| Logger | 1 | One logger counts both |
| Change | 0 | A knock is one cup's own |
| Missing records | 1 | The same hours are missing |

These are **working values of this program**, not taken from a standard.

## Generic values

From the IEA's Recommended Practice 11, section 7.3. It gives two standard uncertainties for each source.

| Source | Good installation, % | Poor installation, % |
|---|---|---|
| Calibration | 1.0 | 5.0 |
| Change in calibration | 0.2 | 3.0 |
| Mast | 0.5 | 2.0 |
| Boom | 0.5 | 2.0 |
| Clamps and other parts | 0.1 | 2.0 |
| Shear across the cup | 0.2 | 2.0 |
| Logger | 0.2 | 1.0 |

When nobody knows how well the mast was installed, the tool takes the geometric mean of the two figures. That is this program's own provisional choice. A cup of which nothing is known comes out near 3.5 %.

## How it was tested

`tests/test_sensor_uncertainty.py`:

| What | Against | Result |
|---|---|---|
| Accuracy class term | Published example: class 2.4 at 4 m/s, largest error 0.168 m/s | the same |
| Slowing by the mast | Published distances for CT 0.5: 1 % at 3.7 face widths, 0.5 % at 5.7 | 1.1 % and 0.5 % |
| Generic values added up, poor installation | The source's own total, "in excess of 7 %" | 7.4 % |
| ... good installation | The source's own total, 1.5 % | 1.3 %. The source does not show its sum |
| Two equal cups, nothing shared | √2 better, as the Wind Resource Assessment Handbook states | the same |
| Two cups that share an error | 400,000 direct draws | within 1 % |
| Missing records | Finite sampling theory for independent days | within 25 %; one long gap costs more than five times the same loss in single hours |

The label is **Experimental**: the arithmetic is checked, and no higher label has been given. The check does not say that the generic values fit your mast.

## Limits

- The figure is for wind speed. The energy calculation does the step to energy, with a measurement line of its own (2.5 % by default). Nothing is carried over by itself.
- A part-year record has a seasonal error as well. That belongs to the long-term correction.
- A cup alone at its height reads low in the shadow of the mast. That is a bias, not an uncertainty: the tool says how large it may be and does not add it.
- Not in it, because no record shows it: a wrong slope typed into the logger, a wrong height, two certificates with the same mistake.

## Sources

- IEA Wind, *Recommended Practice 11: Wind Speed Measurement and Use of Cup Anemometry*, 1st edition 1999, second print 2003: sections 5.2 (mast) and 7.3 (budget). [Public PDF](https://iea-wind.org/wp-content/uploads/2023/10/Recommended-Practice-11.2-Anemometry_secondPrint-t11.pdf)
- NRG Systems, *#40C Anemometer Uncertainty*, Rev 3.0, 2015: accuracy classes and the worked example. [Public PDF](https://www.nrgsystems.com/assets/resources/40C-Anemometer-Uncertainty-AppNote.pdf)
- *Wind Resource Assessment Handbook* (figures by AWS Truepower), chapter on uncertainty: 1.3 to 2.5 % for one cup, √2 better for two. Read in [a public lecture copy](https://www.inscc.utah.edu/~krueger/5270/UNCERTAINTY_IN_WIND_RESOURCE_ASSESSMENT.pdf)
- JCGM 100:2008, *Guide to the expression of uncertainty in measurement*, 5.1.2 and 5.2.2.
- IEC 61400-12-1, *Power performance measurements of electricity producing wind turbines*: accuracy classes of cup anemometers.
