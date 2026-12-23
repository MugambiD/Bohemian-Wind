# Wind profile and climate of a mast

> **[COMPLIANCE]** A screening description of the measured wind. Not an accredited or bankable assessment, and not for financing decisions.

One shear exponent hides most of what a mast has to say. This tool shows the rest: how the shear changes with direction, season, hour and wind speed, how the wind turns with height, what a rotor would see, how turbulent it is, and how much of a year the record really holds. It describes. It changes nothing in the mast analysis.

```
bohemian-wind tool run wind_profiles --data "my mast" --hub_m 120 --rotor_m 160
```

## What it gives

| Table | Method |
|---|---|
| Shear exponent and roughness length: all records, by 12 directions, calendar month, hour, day and night, 1 m/s of wind | Ratio of the mean speeds of the two highest heights that stand far enough apart (15 %), over the records in which every height reads 3 m/s or more. A class with fewer than 100 records gets no figure |
| One exponent for all heights | Least-squares line of ln(speed) on ln(height) |
| The exponent of every record | The same line, record by record, and the one of the two highest heights. In a file |
| The wind at your hub | 13 ways of carrying it there, side by side. The first is the program's own |
| Over your rotor | Rotor-equivalent wind speed: the cube root of the area mean of the cubed speed |
| Veer | Difference of the lowest and the highest vane, in degrees per 100 m, clockwise positive, at 4 m/s or more |
| Turbulence intensity | By 1 m/s and by direction: mean, standard deviation, 90th percentile as counted, and mean + 1.28 standard deviations |
| Air density | By calendar month, from the mast's thermometer, barometer and hygrometer, as in the mast analysis |
| What the record covers | Share of each month, hour and direction. The mean when each month, or each hour of each month, counts the same |

## Formulas

- Power law: u₂/u₁ = (z₂/z₁)^α.
- Log law: u₂/u₁ = ln(z₂/z₀)/ln(z₁/z₀), solved for the roughness length z₀. Where the wind does not grow with height there is no z₀, and the table says "none".
- Rotor: u_eq³ = Σ sᵢ uᵢ³, with sᵢ the share of the rotor's area in slice i of 200. Each record uses its own exponent.
- Day and night: the sun above or below the horizon, from the position and the clock's time zone.

## Things to know when reading it

- **A roughness length is only the ground's in a neutral atmosphere.** By night z₀ often comes out at metres. That is stability, not trees.
- **Veer needs care.** Two vanes never point north alike, and a constant difference looks like a constant veer. By day in 8 m/s or more the air is well mixed and turns little, so the difference left then is given as the likely mounting offset. "Night less day" does not depend on it.
- **Classes by wind speed** use the mean speed of all heights. Sorting by one height alone would lean the shear: a chance high reading there goes with a low shear.
- **Above the top sensor nothing is measured.** The tool gives the share of the rotor that turns there. With an 80 m mast, a 120 m hub and a 160 m rotor it is 80 %.
- **The ways of carrying the wind differ little in the mean and more in the hours.** Which did best on public masts is in [the test on 47 masts and three LiDARs](../validation/extrapolation-methods.md).
- **The hours are those of the logger.** When the [clock](sensor-health.md) was changed during the campaign, the tool warns: hours are then mixed.

## Limits

- One power law over the whole rotor. A low-level jet or a profile that bends is not seen.
- The turning of the wind over the rotor is not in the rotor-equivalent speed. It lowers it a little.
- The displacement of the wind by a forest is not taken into account.
- Two masts of one site are described one at a time.

## How it was tested

`tests/test_profiles.py`:

| What | Against |
|---|---|
| Exponent and roughness length | Exact profiles with z₀ from 0.0002 to 1.5 m give back their own numbers |
| Exponent of every record | numpy's own least-squares line |
| By direction, by month | An invented wind with a known exponent in each class, within 0.01 |
| Each way of carrying the wind | An invented wind on which that way must be exact. The first is the same as the program's own shear |
| Rotor-equivalent speed | The closed form for a straight profile, (1 + ¾g²)^⅓, and a numerical integral for a power law |
| Veer | 4 degrees by night over 40 m with a vane 7 degrees off: both are found |
| Day length | 12 h on the equator, 16.45 h at Greenwich at midsummer |
| Turbulence | The program's existing table |
| Coverage | A record of 18 months with known seasons |

The label is **Experimental**: the arithmetic is checked, and no higher label has been given. The check does not say how well a power law fits your site.

## Sources

- S. Emeis, *Wind Energy Meteorology*, Springer 2013: profiles and stability.
- R. Wagner, M. Courtney, J. Gottschall, P. Lindelöw-Marsden, *Accounting for the speed shear in wind turbine power performance measurement*, Wind Energy 14 (2011), 993-1004.
- J. W. Spencer, *Fourier series representation of the position of the sun*, Search 2 (1971), 172: declination and equation of time.
