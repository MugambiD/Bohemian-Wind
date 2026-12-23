# Exclusions and corrections an engineer decides

> **[COMPLIANCE]** Screening estimates prepared by the user. Not an accredited or bankable assessment, and not for financing decisions.

A mast's records pass through three layers. Each stays apart from the others, and none changes the logger files.

| Layer | Who decides | Where it is seen |
|---|---|---|
| Automatic checks | The program: range, frozen and dead sensors, spikes, the profile | Flag tables, `flags.json` |
| The campaign's remarks | Whoever ran the campaign | "Campaign and checks" in the workbook. They change nothing by themselves |
| **Exclusions and corrections** | **A named person, line by line, with a reason** | `exclusions_applied.csv`, `exclusions.json`, the findings, two sheets of the workbook |

## The file

A CSV with one decision a line. Give it to the mast tool (`--exclusions my_file.csv`), or tick it under the advanced inputs.

```
from,to,sensor,action,factor,offset,direction_from,direction_to,reason,who,date
2025-03-10 14:40,2025-04-02 09:10,V1 WS 80 m,leave out,,,,,Cup iced: the 60 m cup reads normal wind,A. Engineer,2025-05-01
2025-05-01,2025-05-20,V1,use other cup,,,,,Bird nest on the boom: site visit photo,A. Engineer,2025-05-22
2025-06-01,2025-08-14,V2,scale,1.012,0,,,Wrong slope in the logger: see the certificate,A. Engineer,2025-08-20
2025-01-01,2025-02-11,D1,vane offset,,-28,,,North mark 28 deg off: site visit photo,A. Engineer,2025-02-12
2025-01-01,2025-12-31,V3,leave out,,,95,125,In the shadow of the mast,A. Engineer,2026-01-10
```

| Column | What to write |
|---|---|
| `from`, `to` | Needed. `2025-03-31` or `2025-03-31 14:40`, on the logger's clock, both ends included. A date alone means the whole day |
| `sensor` | Needed. The name the program prints, or its first word (`V1`, `D2`, `Ch3`); a height (`80 m`: every cup there); `all cups`, `all vanes` or `all` |
| `action` | Needed. One of the four below |
| `factor`, `offset` | For `scale`: factor x reading + offset (m/s for a cup). For `vane offset`: the degrees to add, under `offset` |
| `direction_from`, `direction_to` | Not needed. The line then holds only while the wind blows from this sector, read clockwise |
| `reason`, `who` | Needed. A line without them stops the run |
| `date` | When it was decided. If it is missing, the result says so |

| Action | What it does |
|---|---|
| `leave out` | The records are not used |
| `use other cup` | The records are not used, and the other cup at that height stands in. Refused when there is no other cup |
| `scale` | Readings are multiplied by the factor, then the offset is added. The standard deviation is multiplied only |
| `vane offset` | Degrees are added to the direction |

A line that starts with `#` is not applied. To undo a decision, delete its line or put `#` in front of it.

## Method

1. The automatic checks run on the records as logged.
2. Vane offsets are applied, then cup corrections. They go into new columns named `(corrected)`; the logged columns stay beside them.
3. Exclusions are applied. A sector is read on the corrected vane, whatever the order of the lines.
4. The statistics are worked out twice, without the layer and with it. Both are given for every height.

The run states, for each line, how many records it touched and how many of them were in use before. The file's SHA-256 goes into the run's list of inputs, so a result can be traced to the decisions behind it.

## Rules and limits

- **With no file, nothing changes.** The layer's code is not entered.
- **A correction brings no record back.** What the automatic checks left out stays out. A cup whose readings were ten times too high is flagged by the profile check, and scaling it by 0.1 does not return it. Correct the slope in the logger's settings for that.
- **A record is corrected once.** Two corrections of the same records stop the run.
- **Every mistake is listed at once**, with its line number. A file with a mistake is refused whole, never applied in part.
- **Dates are read one way only.** 03/04/2025 is refused, because it can mean two days. A spreadsheet may rewrite dates when it saves: format those columns as text.
- A factor may lie between 0.05 and 20, an offset between -5 and 5. These limits catch typing slips. Beyond 0.8 to 1.25 the result asks you to look again.
- The program records the reason. It does not judge it.
- Monthly summary tables hold no records, so the file cannot be used with them.

## How it was tested

`tests/test_exclusions.py`, on invented masts whose faults are known:

- The records each line touches, against a hand count. The mean with and without the layer, against the plain analysis.
- Logged columns and logger files, byte for byte the same afterwards.
- A run with no file against a run whose file holds no line, in two logger formats: the same wind climate, flags and time series, byte for byte.
- 18 kinds of mistake, each refused with its reason. A drafted file is refused until a person signs it.

Before and after the layer was added to the program, five masts were run with no file (an invented mast in two formats, two public 80 m masts and a public LiDAR). All 88 output files agree, but for the clock times and folder names written in them.

## Sources

The idea of keeping flagged records, with the reason, beside the original is common practice: see National Renewable Energy Laboratory, *Wind Resource Assessment Handbook* (NREL/SR-440-22223, 1997), chapter on data validation. The file format and the rules above are this program's own.
