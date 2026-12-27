# Instrument watch

> **[COMPLIANCE]** Screening of instruments for the user's own look. Not a calibration, not an accredited or bankable assessment, and not for financing decisions. The checks are **Experimental**.

A mast that nobody visits for weeks can lose a cup without a sign. This tool goes through the logger files as they came in and says what a daily check would have reported, and on which day. Each week is judged with what was known before it.

It changes nothing. An alert is a reason to look at the record, the site log and the other instruments.

```
bohemian-wind tool run instrument_watch --data "my mast"
```

## The checks

| Check | Raised when | Needs |
|---|---|---|
| Rules | A cup at zero, or the very same value, for an hour. A value outside 0 to 60 m/s | One cup |
| Silence | A cup or a vane gives no record for a day, counted in records in which another sensor wrote. Also from the first day | Two sensors |
| Third height | Two heights stay beyond any wind profile for an hour (shear exponents from -1.5 to 2.5, above 4 m/s), and the other cups agree with one of them. The other one is named | Three heights |
| Ratio between two heights | The same, where no third cup turned that could say. Both are named | Two heights |
| Drop | A cup reads a quarter or less of its twin, while the twin reads 3 m/s or more. One record is enough | Two cups at one height |
| Level | Over eight hours a cup reads low against its twin: 6 % or more, and ten times what the pair usually wanders | Two cups at one height, four weeks of wind |
| Vanes | Over eight hours the angle between two vanes is 20 degrees or more off its usual value, and ten times what it usually wanders | Two vanes, four weeks |
| A still vane | A vane does not move for two hours, while the other one does | Two vanes |

It also lists the times at which several sensors went silent at the same record. That points to a cable, a connector or the logger.

## Method

**Twins see the same wind.** Two cups at one height differ by their own small offset and by the mast's wake, which depends on the wind direction. The usual ratio is therefore kept by direction: the median in sectors of 10 degrees where the past holds 150 records or more, else 30 degrees, else one value. It is looked at again every week, from the records before that week.

**How much is too much.** The usual scatter is taken from the pair's own past: the median absolute deviation of its eight-hour values. So a nervous pair is not called faulty for being nervous.

**Which one.** When two heights cannot both be right, a third often tells. Each cup is counted against the others: how often did it agree with one of them in the wind? A cup that agreed less than half as often as the other over the day up to that record is named. Where the day does not tell, as at the start of a fault, the last hour decides. The healthy cup is left alone. With no third cup turning, both are named and the table says so. Of twin cups the lower one is named, because dirt, ice and friction slow a cup. A twin that reads high looks the same. Of two vanes that part, both are named.

**Alerts** on one sensor less than a day apart are one line.

## Which of two heights is wrong

The same question stands behind three things: the third height above, the check of *Mast data* that leaves out a cup which [does not fit the other heights](../workflow.md#mast-data), and the learning of [Gaps in the record](gap-filling.md). *Instrument watch* answers it record by record, as a daily check would. *Mast data* looks at the whole record and takes a spell only when all of this holds:

- for an hour of windy records or more (4 m/s) the ratio to another height is beyond any wind profile;
- the other cups agree among themselves. Where only two cups turn, the lower reading is the one left out;
- over the whole spell the cup reads less than half of its neighbours, or more than double;
- no twin at its own height reads the same: on some nights the wind really is stronger at 40 m than at 80.

It was tried on 37 public masts. On 33 the mean at every height stayed the same to a hundredth of a m/s. On four a mean moved, by 6 % at most: three had a cup that read next to nothing in a wind of 3 to 17 m/s, one a cup that read 12 m/s where the others read 4. No engineer has confirmed these faults, so the check is Experimental.

**What it lets pass:** two cups at one height that freeze together, a cup that reads some per cent low, and anything on a mast where most cups are wrong. A LiDAR is left alone.

## An example

The demonstration **Mpika, Zambia** (a public mast, World Bank / ESMAP, CC BY 4.0) has two cups at each of four heights, so every check on cups can run. Twelve months of records give two alerts:

| Seen on | Sensor | What was seen |
|---|---|---|
| 3 December 2016, 16:20 | One of the 60 m cups | Read a quarter or less of its twin, for one record |
| 3 March 2017, 01:10 | The other 60 m cup | Read low against its twin, for 60 records |

Both are short: 61 records in a year. Such a mast shows what the tool is for: a quiet list, and a day to look up in the site log. A mast on which cups stood dead for months shows long alerts instead, and there [Gaps in the record](gap-filling.md) is the next tool.

## What it cannot see

- Which cup is right, on a mast where most of them are wrong. The third height is a vote.
- A fault that both twins share.
- A fault that was there from the first day, unless the cup is silent or another height speaks against it: it is part of what is usual. [Sensor health](sensor-health.md) looks at the whole record at once and sees smaller changes.
- Anything in the first two to four weeks of a mast, except by the rules, the silence, the heights and the drop.
- Faults in light wind.

## How it was tested

`tests/test_pair_checks.py`: invented masts with a cup that drops out for ten minutes now and again, one that drags by 8 %, a dead one, a vane that turns by 25 degrees and one that stands still. Each is found on its own sensor. Masts without faults raise next to nothing. What comes later in a record never changes an earlier alert.

The settings were chosen on public masts whose faults no person has confirmed yet. A test on masts that were not used for that is still to come, so the label is Experimental. To run one on your own prepared masts, with faults that an engineer has labelled: `python -m bohemian_wind.ai.pair_checks MASTS --labels labels.csv --out FOLDER`.
