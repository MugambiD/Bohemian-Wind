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

**An outline is counted from the tower, unless you choose otherwise.** The form asks: from the tower, from the edge of the foundation, or from the blade tip in plan. Counted from the tower, a turbine is kept out while its blades may stand over the area. The page and the *Restrictions record* then name it: which turbine, and how many metres its blades reach in. The same is said of an area of the baseline where nothing may be built and round which less than half the rotor is kept, such as a protected area whose distance nobody knows yet.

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

## Confidential entries

A nest, a grave or a shrine can be marked confidential, as a feature of the baseline or as an entry of the register. An entry that belongs to a confidential feature is treated at least as strictly as the feature. You choose one of three ways:

| Way | What leaves the project shows |
|---|---|
| Area without the reason, the starting choice | The restricted area under a neutral number, with no category, name, source or note |
| Generalised | No outline of its own. The cells of 1 km that its area touches are drawn as land that is not available, together with those of every other generalised entry. The size of the cells can be set. Their net is laid from the place the project is measured from and does not follow the entry |
| Left out | Nothing of it |

It holds for everything that leaves the project: map files, tables, the picture that the map saves, Word records, the permitting pack, the rules named in a layout, the noise and flicker tables, and what the command line and the assistant are given.

- **Every figure stays true.** Land, megawatts and energy are worked out with every entry. A file says how many entries it does not show as they are, and that the land it shows as free is then more than the land left. A category without a mapped feature says "none shown here" in place of "none mapped".
- **The number of entries is always whole.** The *Restrictions record* says how many the register holds and how many of them it does not show as they are: "1 entry, 1 of them shown without its reason (A1)". An area without its reason is drawn on the map of the record with that code beside it.
- **A turbine that a confidential entry does not want** is named where the area is shown. Elsewhere the file gives the number of such turbines, and the page names them. The same holds for every scenario, and for roads, cables and a value that is not kept. No file says that all is well when it is so only without the confidential entries.
- **A layout or a screening made before an entry was marked** may still name it. The program then asks for a new run before it writes a report from it.
- **Inside the project the full record stays.** The project folder holds everything: pass on what is written out, not the folder. A file written before an entry was marked stays as it was.
- `bohemian-wind restrictions list --full` shows everything, for yourself.

What a circle of a known size gives away cannot be hidden by leaving out its name. Where the centre must not be found, take generalised or left out.

## Dates

An entry past its "valid until" is marked, and one that ends within 180 days is marked too. The number can be set. A mark is all it is: no reminder and no task.

## The file

`constraints/YYYYMMDD_CODE_Restrictions_RevNN.geojson` in the project. It is plain text that QGIS opens as a layer with every field. Beside the entries it keeps every change: when, which entry, and the entry as it stood before. A revision ends when you close a milestone and name it. The file then stays as it is, and the next revision begins with the same entries. An ID is never given twice.

A file that cannot be read stops the calculation of the land. It is never taken for an empty register.

## Three ways in

- a form on the page, under *Environmental studies: what they rule out*: what is limited and the form of the rule come first, and the form then asks only for what that rule needs,
- a point, a line or an area drawn on the map, or a feature of the baseline chosen by its name,
- a table brought as a file: CSV or Excel, GeoJSON, a zip of shapefiles, a GeoPackage or a KMZ. `bohemian-wind restrictions template` writes an empty table with every column, and `--example` the same with the entries of an invented site. A table is taken whole or not at all, and every row that is wrong is named.

## What you see of it

**On the page** each entry stands under its domain with what it asks, who set it, how firm it is, its paper, its land by itself and only this one, and how the present layout, each scenario and the works stand to it: kept, not kept, not known, or not checked. *Without it* shows the land that comes free, and the energy both ways when you ask for it. *Settle* changes where an entry stands, with the paper that settles it.

**On the map** the ground an entry rules out is a layer of its own, in red where the present layout does not keep it. An entry whose value is not known, or that is only recorded, is drawn as its own place with a dotted line: it takes no land.

**In Word,** the *Restrictions record* holds the register by domain with every paper, the three figures, the distances not known with whom to ask, the works, the stops, the four published numbers, the reviewer's questions with their answers, the conditions and promises with their dates, and the revisions. It is written as it may leave the project: what is confidential stands in it the way you chose.

**Where the project stands,** one of sixteen stages from site screening to repowering, is one line of the project, and a field of each entry. They are milestones as practised, not the legal order of any country. Nothing is managed by them.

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

`tests/test_confidential.py`: a nest, a home, a restriction that belongs to the nest and one of its own, each way, in an invented project. Every kind of file the program writes is opened, zipped parts included, and searched for the names, the sources and the notes. For the two stricter ways the search is also for the coordinates. The land with and without the marks is the same, cell by cell.

`tests/test_the_seven_parts.py` and `tests/test_restrictions_record.py`: an entry typed, drawn, changed and settled in the browser; the three choices for a distance not known; the Word record against the figures of the page, entry by entry; the same record with an entry marked confidential in each of the three ways.

All on invented sites, most of them in the open ocean.

## Where it stops

- A height limit is checked for turbines only: the program does not hold the height of a pylon or a crane.
- It reads no permit and no report by itself: a person enters what they say.
- It cites a paper and links to your file. It stores no document.
- It gives no verdict on any requirement.
