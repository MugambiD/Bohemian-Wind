# Gaps in the record

> **[COMPLIANCE]** Rebuilt records are estimates, not measurements. Not an accredited or bankable assessment, and not for financing decisions. The method is **Experimental**.

While one cup is dead, the others often still turn. Its records can then be rebuilt from theirs. How well that works depends on the mast, so this tool tries it on the mast itself before it fills anything.

```
bohemian-wind tool run gap_filling --timeseries timeseries_by_height.csv
```

## Three rules

- **The measured record is never changed.** The file holds the measured column as it was, a second column with the rebuilt records, and a third that marks each rebuilt one. Another calculation that reads the file sees measured records only.
- **Recovery counts measured records only.** Rebuilding never raises it.
- **A gap in which the whole mast is silent stays a gap.** Only another mast or a [long-term reference](measure-correlate-predict.md) can speak of it.

## Method

**Hide, rebuild, compare.** Stretches of 6 hours, 1 day, 1 week, 1 month and 3 months are hidden in parts of the record that are complete. Each way learns from the rest, a day on either side of the stretch left out, and rebuilds what is hidden. Then the measured and the rebuilt mean of each stretch are compared.

| Way | What it does |
|---|---|
| One factor | The nearest cup times one number |
| A straight line | The nearest cup, with a slope and an offset |
| By sector and part of the day | The nearest cup times a factor for the wind direction (30 degrees) and the quarter of the day, drawn towards the one factor where there are few records |
| All cups | Least squares on every cup of the mast and the hour |
| Similar records (learned) | The mean of the 40 records most like it: speed, ratios between the cups, direction, hour |

**The simplest way is used** unless a finer one is better by 0.25 percentage points in the mean of a stretch. The table shows every one of them, so you can choose another.

**Where the cups do not agree, nothing is rebuilt.** If the hidden stretches of a height come out more than 5 % off on average, a fault in the record is likelier than wind. The tool says so and leaves that height alone. You can still choose a way yourself.

Where the nearest cup is silent too, the next one is used. Fewer than 2,000 records in common are not enough to learn from.

## What it assumes

The other cups were right while the gap lasted. Icing stops all of them at once or makes them all read low, and a mast's wake shades one more than the other. The error in the table does not cover a time unlike any the mast has seen, such as the only monsoon in a record of eleven months.

## How it was tested

`tests/test_gap_filling.py`: invented masts where the true wind is known. The rebuilt mean lies where it should, the hidden stretch is never seen by the method, the measured column comes back as it was, and recovery stays the same.
