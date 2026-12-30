# Files you bring

Every table goes through one reader (`bohemian_wind/tables.py`), so a file that one tool reads is read by all.

## What is read

| | |
|---|---|
| Separator | Comma, semicolon or tab. The one that cuts the headings into the most columns is taken |
| Decimals | `12.5`, and `12,5` where the separator is a semicolon or a tab. `1.234,5` is 1234.5 |
| Letters | UTF-8, Windows-1252, and the "Unicode text" of Excel (UTF-16) |
| Dates | `2024-01-31 14:10` is best. `31/01/2024`, `31.01.2024` and `01/31/2024` are read too |
| Lists in a cell | In the columns months, hours, days, directions, sectors and years, `6,7` stays June and July |
| Excel | `.xlsx`: the first sheet that holds something, wherever a tool asks for a CSV. Values as they stand, not formulas |

A plain comma-separated file passes unchanged.

A table of one column is read with care: `12,5` is one number there. Where the program cannot tell one number from two, or a decimal comma from thousands, it refuses the file and says why.

## Day or month first?

The whole column decides. If any first figure is above 12, the day comes first. If every date could be read both ways, the order that gives even steps is taken. If that does not settle it, the file is refused and asks for dates like `2024-01-31`.

## Nothing is left out without a word

- **A place that cannot be read** stops the file and is named. A home or a turbine that vanished would change every distance, noise level and hour of flicker.
- **An outline or a line in a homes file** does not count as a home, and the result says which. A home is a point.
- **A turbine that stands where another stands** is counted once, and the result says so. WindPRO, for one, writes a turbine and its symbol.
- **Rows without an output or a wind speed** are counted, and the result says how many. No gap is filled.
- **Times that cannot be read** may be 1 % of a file at most.
- **A cost that stands in the table twice,** letter for letter, is counted twice and named.

Logger files, wind atlases, terrain and power curves have readers of their own.

## A mast as a plain table

Most masts reach a developer as a table and not as logger files. Choose its folder in the mast check. CSV, tab-separated text and Excel are read.

**It needs** one line of column names, a time (one column, or a date and a time side by side), and a mean wind speed whose name holds its height. One line of units under the names is fine, and so are lines above them.

| Names like these | are read as |
|---|---|
| `ws_80m`, `Speed 80 m [m/s]`, `WS80 Avg`, `Anemometer 80.0m;avg [m/s]`, `V80_mean` | Mean wind speed at 80 m |
| `sd_80m`, `Speed 80 m SD [m/s]`, `WS80 Std` | Its standard deviation |
| `Speed 80 m Max`, `Gust 80 m` | The highest value in the record |
| `TI 80 m [%]` | Turbulence intensity, used where there is no standard deviation |
| `wd_78m`, `Direction 78 m [°]`, `Vane 78 m` | Wind direction |
| `Temperature 10 m [°C]`, `Pressure 5 m [hPa]`, `RH 5 m [%]` | Air temperature, pressure, humidity |
| `WS 80 m NW`, `WS 80 m SE` | Two cups at one height, with their booms |

**Units** in brackets are turned into m/s, °C and hPa: km/h, knots, mph, K, °F, mbar, kPa, Pa, mmHg. Without a unit, wind counts as m/s; a table whose speeds cannot be m/s is refused.

**The result says how every column was read.** Check that line first. A column that is not understood is left out and named, and a height is never guessed.

**Names such as `Ch1Avg`** say nothing of the height. Put a file `columns.csv` beside the table:

```
column,kind,height_m,statistic,boom_deg
Ch1Avg,wind speed,80,mean,315
Ch1SD,wind speed,80,standard deviation,
Ch7Avg,wind direction,78,mean,
Ch12Avg,leave out,,,
```

The kinds are wind speed, wind direction, turbulence intensity, temperature, pressure, humidity, battery and leave out.

**What a table cannot tell:** whether a time marks the start or the end of its record, and what was changed in it before it reached you. Prefer the logger's own files where you can get them. When both stand in one folder, those are read.

## Where your files stay

The program reads your files where they are and leaves them as they are. A project keeps their full paths. It also keeps the way to each file from the project folder, and a short mark of what is in it.

**Moving a project.** Move the project folder together with the files beside it, to another drive or another computer, and it finds them again. The files are checked to be the same, and no result goes out of date. Moved without them, the page asks where a file is now. Show one, and those that lay beside it are found by the same move. A file with other content is taken only as a new choice, and the results that rest on it are then out of date.
