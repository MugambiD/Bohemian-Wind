# Restrictions register: who set what, on which paper

> **[COMPLIANCE]** A record prepared by its user. It is not an environmental impact assessment, and nothing in it says that a requirement of a law, an authority or a financier is met. The program states no country's law. Local law, the authorities and the specialists of the site come first.

The [baseline assessment](baseline-assessment.md) says what is there. The register says what follows from it: what is ruled out or asked for, by what rule, by whom, and on which paper. It grows from the first permit for a mast to the years of operation.

| | |
|---|---|
| Where | *Environmental and social screening*; the tool *Restrictions register* (`bohemian-wind tool run restrictions_register`); `bohemian-wind restrictions` |
| Label | Experimental |
| Code | `bohemian_wind/register.py`, `bohemian_wind/environment/restrictions.py`, `bohemian_wind/works_held.py` |
| Changes a project's result | Yes: the layout keeps every active restriction it can work out |

## One record a restriction

**What is limited,** one of eleven: no works at all, no turbine, height, only with a named agreement or permit, hold until investigated, limit at a receptor, construction rule, operating rule, monitoring with a trigger, access kept open, design rule.

**The form of the rule,** one of ten: distance (fixed, or by the turbine's size, and on one side only where a direction is given), outline, corridor, height surface, three-dimensional volume, threshold at a receptor, time window, condition, allowance, condition on the whole project.

Beside them stand the domain (one of fifteen), the features it belongs to, what it holds for (turbines, roads, cables, the line, the substation, storage, temporary works, or all works), from where to where it is counted, who set it (an office or a firm, never a private person), its maturity (working value, proposal, agreed, condition), its status (active, disputed, superseded), the paper with its author, date, revision and page, the stage at which it became known, the dates it holds for, and what is watched.

**A value that nobody knows yet is not known.** It is never stored as 0. The record names the body to ask and whether it was asked. It takes no land, and it is counted beside the land left.

**A restriction never changes the baseline.** It points to features by their IDs, has an outline of its own, or belongs to the whole project.

## From where to where

Every distance says both.

| From | What it means for a turbine |
|---|---|
| The tower centre | The distance as it stands |
| The foundation edge | The size of the foundation is added. Where the project gives none, half the rotor is added: it asks for more ground, never for less |
| The blade tip in plan, or the edge of any works | Half the rotor is added |
| The blade tip in three dimensions | The rotor is a ball round the hub, and the feature has a height of its own |

| To | |
|---|---|
| The nearest point of the feature, a bank or flood line, a runway threshold | The nearest point of what is drawn |
| Its centre | The middle of the outline |
| A surface or a volume | One height over an outline; an outline with a lower and an upper height; or a straight link between two points with their heights and a half-width |

Two examples with a rotor of 150 m. 200 m to the blade tip in plan puts the tower 275 m away. A clearance of 50 m in three dimensions, on a hub of 120 m, puts the tower 67.8 m from a tree line 15 m high, because the blades turn above the trees: √((50 + 75)² − (120 − 15)²). To the ground beside it the same clearance gives 35.0 m. The two ways are never swapped, and a change of the rotor or the hub works both out again.

A height says its datum. Above sea level each tip is counted from the ground height the project holds. Where it holds none, the answer is "not known".

## What it holds for

Turbines, roads, cables, the overhead line, the substation, storage and temporary works are each checked by themselves. An area without turbines does not stop a road. One without any works stops everything.

The program takes the roads, the cables, the substation and the crane pads from the latest run of their tools in the project, and the overhead line as a straight line from the substation to the connection point. A road counts by its edge, the other works by their middle line. A kind the project does not hold is said to be "not checked", never kept. The tools for access roads and for cables take the register themselves and go round the areas that hold for them. Where a road or a cable runs through one all the same, the tool names it with the metres.

## What is worked out, and what is only recorded

| Form of rule | Worked out | Recorded only |
|---|---|---|
| Distance, outline, corridor | The land and the layout | |
| Height surface | One height over an outline | A sloped surface, such as those round a runway: ask the authority |
| Volume | An outline between two heights; a link between two points | Any other shape |
| Threshold at a receptor | Noise in dB(A), shadow flicker in hours a year and minutes a day, against the project's own screening | Any other |
| Time window, condition | Stops of turbines | Windows for works; a stop on something that is detected |
| Allowance | Against the ground that the roads and crane pads open | Where the project holds no earthworks: "not known" |
| Condition on the whole project | | Always |

What is only recorded says "recorded, not checked by the program" wherever it appears. It is never counted as kept.

## Several on one place

All of them stay listed, and the layout keeps every active one, so the strictest governs. A disputed one is kept by the layout until a person settles it, and the page shows the land without it beside. A superseded one takes nothing and stays in the record with the paper that replaced it. A newer date alone changes nothing.

## Dates

An entry past its "valid until" is marked, and one that ends within 180 days is marked too. The number can be set. A mark is all it is: no reminder and no task.

## The file

`constraints/YYYYMMDD_CODE_Restrictions_RevNN.geojson` in the project. It is plain text that QGIS opens as a layer with every field. Beside the entries it keeps every change: when, which entry, and the entry as it stood before. A revision ends when you close a milestone and name it. The file then stays as it is, and the next revision begins with the same entries. An ID is never given twice.

A file that cannot be read stops the calculation of the land. It is never taken for an empty register.

## Three ways in

- a form on the page,
- a point, a line or an area drawn on the map,
- a table brought as a file: CSV or Excel, GeoJSON, a zip of shapefiles, a GeoPackage or a KMZ. `bohemian-wind restrictions template` writes an empty table with every column, and `--example` the same with the entries of an invented site. A table is taken whole or not at all, and every row that is wrong is named.

## Projects of an earlier version

The distances somebody has stated become records without loss: no turbine, that distance, from the tower to the nearest point. A public promise of the developer counts as agreed, everything else as a proposal until you say more. Opening such a project writes nothing, and its land is the same, cell by cell. The first change writes the file.

## What it was checked against

`tests/test_restrictions_register.py`:

- A project with three stated distances of version 0.7.0-dev: three records, the same land cell by cell, the same first finding. The same was done once with that version's own code on the same project.
- A record changed twice can be read as it was, with the dates. A closed revision stays as it is, byte for byte.
- An entry added, changed or taken out changes no baseline file and no feature.
- Two papers on one feature, a disputed one, one past its date, and a condition on the whole project.
- The file was opened with GDAL 3.12.4, the library QGIS reads files with, on 25 December 2026: 22 entries, every field, and its coordinate system.

`tests/test_measuring_restrictions.py`: the distances above worked out by hand; a height limit of 1,450 m above the sea with tips of 149 and 151 m on ground at 1,300 m, and with no ground height; a volume, a link and a range of bearings; the cells of the land against the exact position of a tower, for every kind of rule; a road through an area without turbines and through one without any works.

All on invented sites, most of them in the open ocean.

## Where it stops

- A height limit is checked for turbines only: the program does not hold the height of a pylon or a crane.
- It reads no permit and no report by itself: a person enters what they say.
- It cites a paper and links to your file. It stores no document.
- It gives no verdict on any requirement.
