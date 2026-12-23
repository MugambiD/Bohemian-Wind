# The power curve in the site's air

**What it does.** Carries a turbine's power and thrust curve from the air density it is stated for to the density of the site at hub height, by every way the turbine's data allow, and sets the ways beside one another.

> [!IMPORTANT]
> **[COMPLIANCE]** A calculated curve is not a warranted one. Ask the maker for the curve at the site's air density. Results are screening estimates, not an accredited or bankable assessment, and not for financing decisions.

## Method

1. **Between the maker's tables** (two or more densities, the site's between them). At each wind speed the power and the thrust coefficient are read on a straight line between the two nearest densities. Below rated power, power goes with density, so the line is right; near rated the result stays between two real curves.
2. **Wind speed scaling**, for one table or a density outside the tables, pitch-regulated turbines. Each wind speed of the table becomes v × (ρ table / ρ site)^(1/3), and the power and the thrust coefficient are kept. This is the scaling of IEC 61400-12-1. The power coefficient and the highest power stay what they were.
3. **Larger exponent near rated** (option), after Svenningsen (2010): 1/3 up to 7.5 m/s, a straight line in between, 2/3 from 12.5 m/s.
4. **Stall-regulated turbines**: the power goes with the density at every wind speed.

Cut-in and cut-out stay at the wind speeds the maker gives. Between cut-in and the first point of the table the power goes with the wind speed cubed. After the last point it is kept up to cut-out.

The energy of a turbine is the time in each 0.02 m/s bin, exactly from the Weibull distribution of each sector, times the power at the bin's middle, over 8,766 hours.

## Inputs, assumptions and defaults

| Item | Value | Source |
|---|---|---|
| Default way | tables where there are two, else the 1/3 scaling | IEC 61400-12-1 |
| Exponent limits of the option | 7.5 and 12.5 m/s | Svenningsen (2010), as written in windpowerlib's documentation |
| Same density | within 0.0005 kg/m³ | the program's choice |
| Called out as far | more than 0.15 kg/m³ from a table | the program's choice |

## Limits

- The scaling assumes that power depends on density × speed cubed alone. Turbulence, shear and what the turbine's control does in thin air are left out. At a high site a turbine may also be derated for cooling: that is in the maker's document, not in a density scaling.
- The refined exponent is not always the better one. In one private check on a maker's own tables for fourteen densities, the truth lay between the two: at 1.0 kg/m³ and a mean wind of 7.1 m/s the plain scaling gave 0.8 % too much energy and the refined one 1.8 % too little. Where a turbine has several tables, the program shows this comparison for them.
- Using the 1.225 kg/m³ curve uncorrected in air of 1.0 kg/m³ gave 13.5 % too much energy in the same check.

## How it was tested

`tests/test_turbine_density.py`:

| Check | Against | Agreement |
|---|---|---|
| Scaling at 0.90, 1.00, 1.15 and 1.30 kg/m³ | an invented turbine whose power is a formula in density × speed cubed, so the answer is exact | 0.01 kW |
| The same on the IEA 3.4 MW reference turbine | PyWake's `DensityCompensation` | 0.000001 kW |
| Reading between tables | the straight line by hand; 0.44 × ½ρAv³ at 6 m/s | 0.01 % |
| Highest power never above the table's; power coefficient kept below rated | three turbines, 12 densities, both ways | no overshoot; under 10⁻⁹ |
| Refined exponent at 5, 7.5, 10, 12.5 and 15 m/s | by hand | exact |
| A year's energy | a closed form with the incomplete gamma function | 0.001 % |
| A year's energy, IEA 3.4 MW at 1.10 kg/m³, A 8.5 m/s, k 2.1 | PyWake: 13,424.1 MWh | 13,424.0 MWh |

**Label:** Experimental. The calculation is checked, as below; no higher label has been given. No measured power curve at a high site was available to test it on.

## Sources

- IEC 61400-12-1, *Power performance measurements of electricity producing wind turbines* (described, not quoted).
- L. Svenningsen (2010), *Proposal of an Improved Power Curve Correction*, EMD International; formula as given in the documentation of windpowerlib (MIT).
- PyWake 2.6 (DTU Wind and Energy Systems, MIT).
