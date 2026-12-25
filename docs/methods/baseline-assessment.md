# Baseline assessment: what is there, and what it rules out

> **[COMPLIANCE]** A screening record prepared by its user. It is not an environmental impact assessment, and nothing in it says that a legal requirement is met. The distances the program proposes are provisional working values. Local law, the authorities and the specialists of the site come first.

What stands on the land and round it, the distance kept from each thing, the land that is left, and what nobody has looked at. It is the first part of the page *Environmental and social screening*, and *Land and constraints* leads to the same page. The tool *Baseline assessment* does the same on a boundary file without a project.

How the baseline file itself is made, layer by layer, is in the [site baseline guide](../site-baseline.md).

## The page in seven parts

The parts are not steps. None has to come first, and a paper from outside can enter at any of them. *Baseline assessment* in the menus opens the first. The page of the module names all seven, each with its tools.

| Part | What it holds |
|---|---|
| Baseline studies: what is there | This assessment: the features by domain, the distance kept from each, the land left, what a visit saw, whose land it is |
| Whom to ask, and what to study | The distances not known, with whom to ask and what has been published; how far out to ask; fifteen domains with things to look for in each; rules you have checked for a country |
| Studies | The program's own screenings of noise, shadow flicker and views. A specialist's finding enters as an entry of the register |
| Environmental studies: what they rule out | The [restrictions register](restrictions-register.md): every restriction by domain, with who set it and on which paper |
| The layout against them | Each turbine, road and cable that stands where it is not wanted; the land, megawatts and energy that are left; the land for each kind of works |
| Stops and quiet modes | The operating rules, the three tools, and [all stops on one clock](stops-on-one-clock.md) |
| Standards, conditions and promises | [Four published numbers, what a reviewer will ask, and conditions with their dates](standards.md). No verdict in any of them |

**Fifteen domains** are the order of the page, of the Word records and of the guide's table: from settlements over heritage, nature, water and aviation to effects of several projects together. Each category of the baseline belongs to one of them. Under each domain stand things to look for and what a study covers, in our own words from public sources. A thing to look for is not a restriction and has no distance.

## Three ways in

| Way | What happens |
|---|---|
| Start a desk baseline from open data | OpenStreetMap is asked once, at your request, for the kinds below. Its answer is kept in the project (`constraints/open data`), so that the same baseline can be made again |
| Bring a baseline file | A zip of shapefiles, a GeoPackage or a KMZ by the rules of the guide. It is checked and copied, and never written to |
| Add on the map | A point, a line or an area with its category, name, distance, source and date |

Every change made in the program is the next revision, a file of its own beside the earlier ones. Asking the open map again renews its features and keeps what you added and what somebody has seen.

The project area comes first: the project's boundary, or an outline drawn on the map or typed.

**What the map is asked for:** buildings, settlements, schools, clinics, places of worship, lodges and camps, roads by class, tracks, railways, power lines by voltage, substations, towers, pipelines, rivers, streams, drainage lines and canals, lakes and dams, wetlands, protected areas, heritage sites, cemeteries, airfields, military areas and quarries. Nothing else is asked for, and every other category stays "unknown". The public servers of the map have busy hours: when none of the three has room, the program waits 10, 30 and then 60 seconds before it asks again. *Stop* ends the waiting at once.

**The study area** is the project area and 2 km round it, adjustable from 0.2 to 20 km. A feature beyond it is kept when its distance still reaches the project area, and it is named. Airfields are looked for within 30 km and protected areas within 20 km: from a desk nobody can say what distance they ask for. Those beyond the study area stay in the baseline, take no land, are not counted as being in the study area, and are named among the open points.

How the map's words become categories, where they leave room:

- A building that the map only calls a building is *Building, use not known*. It is kept as far away as a home and screened as a possible home, but it is not counted as a home until somebody says so. One the map calls a barn, a warehouse or a ruin takes that category.
- A power line without a voltage is taken as 66 kV or more, a pipeline without a substance as oil or gas: the larger distance until somebody knows better.
- A road is paved or unpaved by its surface, and by its class where the surface is not mapped.
- A place mapped as a point where the category is an area is drawn 50 m round the point. An outline that crosses itself is replaced by the outline round it. The note of the feature says so.
- One receptor a home. A village whose buildings are mapped is not counted beside them, and a building inside the grounds of a school, a clinic, a place of worship or a lodge is counted with the grounds.

## What the project knew before

A baseline file that somebody brings takes the place of the project's zones, homes and boundary files, as it always has. A baseline that is begun in the program takes in what they held, so that no land comes free by it and no home is lost:

- The homes of the project's own file stand in it as homes. A building on the map within 30 m of one gives way to it, and a building marked "not a home" is one that nobody lives in.
- The buildings fetched with *Get buildings* stand in it as buildings whose use is not known, among them those a machine found in pictures from above (Microsoft's footprints) where OpenStreetMap has none. The page says how many each source holds. In many rural areas the open map alone shows a site as empty that is not.
- The project's own zones and lines stand in it, each with the distance the project kept from it.
- The setback from homes set in the project becomes your value for homes and for buildings that may be homes. Where it is the larger one, it also holds for villages, schools, clinics, places of worship and lodges.

All of it is read again each time the open map is asked. What somebody has seen on the ground stays.

## The land

The project area is laid out in cells of 10 m (more on areas above some 150 km²). A cell is ruled out for turbines when its middle lies inside a feature or nearer to it than its distance. Distances are measured from the feature itself, in metres on the ground, by the same code that places the turbines.

- **No-build area:** the ground of a feature on which nothing may be built, not even a road.
- **No-turbine area:** the features and the distance kept round each, and the stated distances.
- **Edge:** the rotor stays inside the project area, half a rotor from its edge.
- **Land left:** the rest. Slope, wind speed and the search radius round the mast are not in this figure. *Layout and energy* takes them off as well.

The project area has one figure, on every page and in every report: its size by its corners on the ellipsoid of the Earth (WGS 84), holes left out, and land that two of its outlines share counted once. The counted cells are fitted to it, so that the parts add up to the whole.

Every category has three figures. **By itself** is what it would take if it were the only one. **Only this one** is what comes back when it alone is taken out. **All together** is the land left with everything counted once. Where two constraints lie on the same ground, the figures by themselves add up to more than all together, because that ground is in both, and the figures of only this one add up to less, because it is in neither.

## What a feature is, and where

Most of what a map holds has no name, only an ID. A feature is therefore called by its name or by what it is, always with where it is, told from the middle of the project area: "a building, use not known, 1.2 km north-east of the middle of the site". A line is told by the point where it passes nearest, a large area by its near edge, and an area less than 200 m across, such as a house, by its own middle. The ID stands beside it in small print, to find the feature again in a GIS program.

## The turbines of the present layout

The page and the Word record name every turbine of the present layout that stands where the baseline does not want it, with each reason:

- **outside the project area**, and how far from its edge;
- **in the no-turbine area**: how far from which feature, and the distance that is kept. The distance is exact, without cells;
- **nearer to a place than somebody has stated**;
- **inside the project area, with a rotor that would reach over its edge**. A border between two outlines of the area is no edge.

When there is none, the page says so.

## Distances, and which one holds

1. A **stated distance** always holds (below).
2. **Your value for a category**, set in the project or taken from a screening profile.
3. The feature's **own distance**, from its file.
4. The program's **starting value**, a provisional engineering assumption. Nine categories have none in a baseline of format 2: protected areas, nests and other sensitive habitat, graves, sacred sites, heritage sites, airports, radar, military areas and quarries. Their distance is **not known: ask**. Only the feature's own ground is ruled out, and the number of distances not known stands beside the land left. [Values](values.md) has the three choices for them, and what an older file keeps.

Your value for a category replaces the features' own, larger ones included. This order is as it has always been, so an older project gives the same land. New is the warning that names every feature whose own, larger distance is replaced by a smaller value.

Each value shows where it comes from and what kind it is: engineering assumption, regulatory requirement, user-defined, or measurement-validated. A regulatory value needs the rule and its clause.

**The three choices for a distance not known** are under *Whom to ask, and what to study*: ask, and leave it open; hold a working distance of your own; or try a published value. A value that is tried shows the land it would take and the turbines that stand nearer, and changes nothing in the project.

## Distances somebody has stated

A distance that an authority, an expert or a neighbour has stated for one named place, or that the developer has promised in public, is entered once: the place, the distance, who stated it, when, and in which document. From then on

- the layout keeps it, whatever the value of the category says;
- the present layout and every scenario are checked against it: the nearest turbine, how far it stands, whether the distance is kept, and which turbines are to be moved or dropped;
- one that the present layout does not keep is the first finding on the page and the first warning of the layout.

It is counted from the tower to the nearest point of the place, and half a metre is let pass.

## What is known, and what is not

| State | When |
|---|---|
| Confirmed present | A source shows it. The page says beside it whether anybody has seen it on the ground |
| Confirmed absent | A named person looked, or asked the authority, and found none. For birds and bats the expert and the date of the survey are needed |
| None mapped | The map was asked and holds none. That is not the same as none there |
| Conflicting | Two sources differ, for example a mapped quarry and a person who found none, or a feature of the desk study that the visit did not find |
| Unknown | Nobody has looked |

No category ever shows a bare 0. A desk baseline says first that nobody has checked it on the ground.

## Desk, then field

On a visit each feature is confirmed, changed, new or gone, with a note and a photo. The result is the field baseline, and the desk baseline stays beside it. The page shows what the visit changed in the land left and in the homes. A feature that is gone takes no land any more and stays in the record. Photos are copied into the project. In the Word record they stand without what the camera wrote into the file (place, time, device). Photograph places, not people.

## One constraint, both ways

For one category, one feature, one restriction or one domain the page shows the land it takes by itself and the land that comes free when it alone is taken out. When you ask for the energy, four quick layouts of the same number of turbines are placed by the same rules, without fine-tuning:

| Figure | From |
|---|---|
| Only this one | Everything in place, against everything but this one |
| By itself | No constraint of the baseline and the register, against this one alone. Homes, slope, wind and the edge of the project area hold in both |

Beside them stands what the land could hold at 5 MW per km², a rule of thumb. The figures are rough and say whether a constraint is worth a conversation. They are never the energy of a layout, and nothing in the project changes. There is no money on this page.

## By domain and by kind of works

The fifteen domains of the page each have the same three figures. What stands twice on the same ground within a domain counts once in it.

Turbines, roads, cables, the overhead line, the substation, storage and temporary works each have their own land left. For the turbines every distance counts. For the others it is the ground on which nothing may be built, and the entries of the [restrictions register](restrictions-register.md) that hold for them.

## Homes and viewpoints, handed on

One receptor a home goes on to *Noise and shadow flicker*, at its point nearest to the turbines. The tables there, the map, the CSV files and *Ask Bohemian* call it as the baseline does: by its name or by what it is, with where it is and its ID. For each lodge, viewpoint and heritage site the page says how many turbines it sees and how far away the nearest one stands: blade tips in view over the bare ground. Trees and buildings may hide some.

## Open points it always raises

- **Outer zones.** A protected place can have a buffer zone, a protection zone or a wildlife corridor of its own. They are taken as outlines from the authority that drew them and never worked out from the core.
- **Birds and bats.** A nest, a roost or a colony has a distance by species, from a named expert. Before a survey the answer is "unknown".
- **Airfields and towers.** The surfaces an aviation authority keeps clear, and the radio links between towers, reach further than any distance on the page: ask the authority, ask the operator.
- **Land.** Private, customary, state or trust, protected, or not known, and who must agree. This is a record of what you were told. It is no title search, and titles and agreements are kept elsewhere.
- **How old the sources are.** A home drawn from a picture more than three years old is named as such. Two sources that differ in their count of buildings by more than a tenth are set against each other.
- **Asked or not.** Each constraint is not asked, asked, or agreed in writing.

## What you can take with you

*Save as map files and a table* writes, in the project's `constraints/assessment` folder: the baseline with its categories, distances, sources and dates and the no-build and no-turbine areas (shapefiles and KMZ), the areas of the stated distances, the table by category (CSV), and everything the assessment found (JSON). Where the register holds an entry, it goes with them: every restriction with every field as a table and as a layer for QGIS, the four published numbers, the reviewer's questions, and the conditions and promises. *Site baseline record* under Reports is the same in Word: the map, the tables, the open points and the photos. It names the format of the baseline and the distances not known. The *Restrictions record* holds the register by domain, with every paper. *Development stage reviews* lists the distances not known, the questions nobody has asked, what is disputed and the papers near their end.

Where features come from OpenStreetMap, the files carry the credit "© OpenStreetMap contributors" and are under its Open Database Licence when you pass them on. Buildings from Microsoft's footprints carry the notice of their own licence, the Community Data License Agreement, Permissive 2.0.

## Open data it does not use

The World Database on Protected Areas and the World Database of Key Biodiversity Areas may not be used by or for a company, nor passed on, without a licence (their terms, read on 24 December 2026). The World Heritage Centre asks for written permission for its lists. The program fetches and carries none of them. If you hold a licence, or have outlines from an authority, bring them in the baseline file or add them on the map.

## What it was checked against

- A desk baseline made twice from the same answer of the map gives the same files, byte for byte, and the same areas to the last digit.
- The land left when one category is taken out equals the land of a baseline that never held it.
- In a project with zones, homes, fetched buildings and a setback of its own, a baseline begun in the program frees no cell that was ruled out before, and every home the project knew is still screened.
- A change saved while the figures are still being worked out is in them: they are never kept for a state of the project they do not belong to.
- After a layout is placed on the baseline, no turbine stands nearer to any feature than its distance, measured from every turbine to every feature without cells.
- An area in the open sea at 40 degrees north: its size agrees with the ellipsoid's own formula to 0.02 %.
- An invented layout with one turbine 240 m outside the area and one whose rotor would reach over its edge: both are named, with those distances.
- An invented site with a stated distance of 5 km and a turbine at 3.8 km: the first finding names the turbines.
- A road, a railway and a power line, each about 300 km long with 700 corners: the no-turbine area drawn round the site agrees with the counted cells at more than 99 of 100 places drawn at random.
- Older projects: the land of every rule is the same, cell by cell, as before this page was built.
- The files were opened in QGIS 3.34.4 on 24 December 2026, by its own Python: every layer opens with its coordinate system, every outline is valid, and all 70 features of the invented site carry the same category as in the program. QGIS then drew the distances itself, from the features and the distance written with each. Its areas and the program's agree to 0.007 km² for every one of the 26 categories, and the land left is 40.51 km² in QGIS and 40.48 km² in the program.

All on invented sites. It has not been set against a baseline study made by others.

## Where it stops

- What OpenStreetMap does not hold is not there. In rural areas that is much: paths, wells, graves and single homes are often missing.
- No national rule is built in. A profile of your own can hold them, each with its clause.
- No assessment of impact, no species list, no archaeology, no radar or telecom study.
- The counting on cells of 10 m is good to about half a cell at every edge. The layout and the stated distances are checked with the exact distance.
