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

A plain comma-separated file passes unchanged.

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
