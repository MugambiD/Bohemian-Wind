# Gaps in the record

> **[COMPLIANCE]** Rebuilt records are estimates, not measurements. Not an accredited or bankable assessment, and not for financing decisions. The method is **Experimental**.

While one cup is dead, the others often still turn. Its records can then be rebuilt from theirs. How well that works depends on the mast, so this tool tries it on the mast itself before it fills anything.

```
bohemian-wind tool run gap_filling --timeseries timeseries_by_height.csv
```

## Three rules

- **The measured record is never changed.** The file holds the measured column as it was, a second column with the rebuilt records, and a third that marks each rebuilt one with 1, or with 2 where the cup had not begun yet or had ended. Another calculation that reads the file sees measured records only.
- **Recovery counts measured records only.** Rebuilding never raises it.
- **A gap in which the whole mast is silent stays a gap.** Only another mast or a [long-term reference](measure-correlate-predict.md) can speak of it.

## Every gap is listed

The table names every gap of each height, the ones before a cup's first good record and after its last as well, and says why one was not rebuilt:

| Reason | What to do |
|---|---|
| Whole mast silent | Nothing here. Another mast or a long-term reference |
| Longer than the days you set (31) | Set more days, and look at the error of long stretches first |
| Before the first good record, or after the last | Tick *Also before a cup began and after it ended* |
| No other good cup, or too few records like it | Nothing, or another way of rebuilding |

**A gap at an end is rebuilt only when you ask,** and only while other cups turned. Its records carry a mark of their own: nothing on the far side of the gap shows that the cup would have read as it did later. The tool offers it wherever such a gap lasts a day or more.

## Method

**Hide, rebuild, compare.** Stretches of 6 hours, 1 day, 1 week, 1 month and 3 months are hidden in parts of the record that are complete. Each way learns from the rest, a day on either side of the stretch left out, and rebuilds what is hidden. Then the measured and the rebuilt mean of each stretch are compared.

**The test is like the gap.** In a hidden stretch the same cups are taken as silent that are silent in the real gaps, in the same shares. A way that needs the cup next to it does well while that cup turns. The error in the table is the one you will have, not that of a better day. This holds for the mean of a stretch and for the error of a single record.

| Way | What it does |
|---|---|
| One factor | The nearest cup times one number |
| A straight line | The nearest cup, with a slope and an offset |
| By sector and part of the day | The nearest cup times a factor for the wind direction (30 degrees) and the quarter of the day, drawn towards the one factor where there are few records |
| All cups | Least squares on every cup of the mast and the hour |
| Similar records (learned) | The mean of the 40 records most like it: speed, ratios between the cups, direction, hour |

**The simplest way is used** unless a finer one is better by 0.25 percentage points in the mean of a stretch. The table shows every one of them, so you can choose another. Where another way follows single records much better, for hours and strong winds, a note names it.

**Where the cups do not agree, nothing is rebuilt.** If the hidden stretches of a height come out more than 5 % off on average, a fault in the record is likelier than wind. The tool says so and leaves that height alone. You can still choose a way yourself.

**Records that do not fit teach nothing.** A cup that is iced up or worn can go on giving numbers for weeks, at a small part of the wind. A relation learned from them is a relation to a fault. *Mast data* leaves such spells out already, unless you switched that off; a file from elsewhere may still hold them. So a spell is left out of the learning, of this cup and of the others, when:

- for an hour of windy records or more (4 m/s) the ratio to another height is beyond any wind profile (shear exponents from -1.5 to 2.5), or cups at one height are four times apart;
- the other cups agree among themselves, which tells which one is wrong. Where only two cups turn, the lower one is left out;
- over the whole spell the cup reads less than half of its neighbours, or more than double; and
- no twin at its own height reads the same. On some nights the wind is stronger at 40 m than at 80, and then both cups at 80 m say so. That is weather.

These records stay in the file and count as measured, as before. The tool says how many there are and when, so that you can look at that cup.

Where the nearest cup is silent too, the next one is used. Fewer than 2,000 records in common are not enough to learn from.

## What it assumes

The other cups were right while the gap lasted. Icing stops all of them at once or makes them all read low, and a mast's wake shades one more than the other. The error in the table does not cover a time unlike any the mast has seen, such as the only monsoon in a record of eleven months.

## How it was tested

`tests/test_gap_filling.py`: invented masts where the true wind is known. The rebuilt mean lies where it should, the hidden stretch is never seen by the method, the measured column comes back as it was, and recovery stays the same. A cup that reads a thirtieth of the wind for weeks does not move what is rebuilt; every gap is in the table, at both ends too; and the error of a single record grows when the test silences the cup that is silent in the gap.
