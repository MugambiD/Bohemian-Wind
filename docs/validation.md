# Validation

Two different things are meant by "validated", and this page keeps them apart.

> [!IMPORTANT]
> **[COMPLIANCE]** Passing the cases below says the calculations do what their method says. It does not make any
> result an accredited or bankable assessment.

## 1. Cases with known answers (public)

`bohemian-wind validate` runs invented cases whose answers are known without the program: from geometry, from the
published method's formula written out afresh, or from arithmetic by hand. They cover shadow flicker (worst case,
expected case, budget, a ridge that hides the sun), noise after ISO 9613-2 with the IOA terrain corrections (a valley, a
ridge that hides the blade tip), quiet modes, the cost of energy, and the energy and wakes of four small layouts (one
turbine, two in line with the wind, two across it, three rows of three). Positions and hills are invented; no
measurement, site or client is in them.

The results of every version are kept in [`docs/validation/`](validation/): one JSON file per version and
[`latest.md`](validation/latest.md) as a table. The test suite fails when a case fails or when the file of the
current version is missing or disagrees with a fresh run. More than 400 further tests are in
`tests/`.

### The wake benchmark

For the four layouts, `wake-benchmark-<version>.json` in the same folder lists the gross energy, the energy after
wakes and the wake loss of every turbine, for each of the three wake models and for two wind roses, with the inputs
needed to repeat it: flat ground, the generic 4.5 MW turbine with a 163 m rotor at 120 m, air density 1.225 kg/m3,
turbulence intensity 10 %, Weibull A 8.5 m/s and k 2.2 in every sector. What is known without the program is checked
(the energy of one turbine, no loss where no wake can reach, the same loss when layout and wind are both turned
round). The sizes of the wake losses themselves are the models' figures as PyWake computes them: reference
figures to set another calculation against, not answers proved here.

## 2. Comparisons with measurements and other programs

How close the program comes on a real site can only be shown with real data. Such comparisons are published only
when the data are public or their owner agrees in writing.

- [**Eight public masts in Zambia**](validation/zambia-esmap.md): the mast data check and the long-term correction on the World Bank's 80 m masts,
  set against the campaign's own 24-month report by DNV GL. The measured mean at 80 m comes within 0.074 m/s at every
  mast; the long-term mean within 0.17 m/s, the rest being the difference between two reanalyses. It led to the rule
  that a reference that follows the mast too loosely does not correct it. Repeatable from the public files with
  [`tools/zambia_benchmark/`](../tools/zambia_benchmark/). It tests no wind map: the masts are too far apart.

- [**47 public masts, and five pairs of masts**](validation/public-masts.md): how well the measured shear carries the
  wind from 60 to 80 m, and how well the default wind map carries it from one mast to another. The pass marks were
  written before any figure was seen. The first run failed and is published with what it found, beside the method, the
  datasets, every mast's result and what the tests do not show. Repeatable with
  [`tools/public_mast_tests/`](../tools/public_mast_tests/).

To add one: a mast data set and, where there is one, an independent study of the same site, with written
permission to publish the comparison. A site with two or more masts a few kilometres apart would test the wind maps
as well. Open an issue to offer a case.
