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
| Ratio between two heights | The ratio stays beyond any wind profile for an hour (shear exponents from -1.5 to 2.5, above 4 m/s) | Two heights |
| Drop | A cup reads a quarter or less of its twin, while the twin reads 3 m/s or more. One record is enough | Two cups at one height |
| Level | Over eight hours a cup reads low against its twin: 6 % or more, and ten times what the pair usually wanders | Two cups at one height, four weeks of wind |
| Vanes | Over eight hours the angle between two vanes is 20 degrees or more off its usual value, and ten times what it usually wanders | Two vanes, four weeks |
| A still vane | A vane does not move for two hours, while the other one does | Two vanes |

It also lists the times at which several sensors went silent at the same record. That points to a cable, a connector or the logger.

## Method

**Twins see the same wind.** Two cups at one height differ by their own small offset and by the mast's wake, which depends on the wind direction. The usual ratio is therefore kept by direction: the median in sectors of 10 degrees where the past holds 150 records or more, else 30 degrees, else one value. It is looked at again every week, from the records before that week.

**How much is too much.** The usual scatter is taken from the pair's own past: the median absolute deviation of its eight-hour values. So a nervous pair is not called faulty for being nervous.

**Which one.** Of twin cups the lower one is named, because dirt, ice and friction slow a cup. A twin that reads high looks the same. Of two vanes that part, both are named.

**Alerts** on one sensor less than a day apart are one line.

## What it cannot see

- A fault that both twins share.
- A fault that was there from the first day: it is part of what is usual. [Sensor health](sensor-health.md) looks at the whole record at once and sees smaller changes.
- Anything in the first two to four weeks of a mast, except by the rules, the ratio and the drop.
- Faults in light wind.

## How it was tested

`tests/test_pair_checks.py`: invented masts with a cup that drops out for ten minutes now and again, one that drags by 8 %, a dead one, a vane that turns by 25 degrees and one that stands still. Each is found on its own sensor. Masts without faults raise next to nothing. What comes later in a record never changes an earlier alert.

The settings were chosen on public masts whose faults no person has confirmed yet. A test on masts that were not used for that is still to come, so the label is Experimental. To run one on your own prepared masts, with faults that an engineer has labelled: `python -m bohemian_wind.ai.pair_checks MASTS --labels labels.csv --out FOLDER`.
