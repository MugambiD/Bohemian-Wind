# Site Baseline Guide

**Mapping everything that limits where a wind farm can go: desk study, field check, one file.**
Revision 1.0 · December 2026 · Bohemian Renewables · Bohemian baseline format, version 1

> [!CAUTION]
> **[COMPLIANCE]** The default buffers in this guide are screening values chosen for Bohemian Wind. They are not any country's rules and not a substitute for the setbacks in national law, by-laws, utility wayleaves, aviation decisions or an ESIA. Where the rules at the site say otherwise, the rules at the site win. Bohemian Wind's results are developer estimates prepared with open-source tools: nothing here is an accredited or bankable assessment, and it must not be used for financing decisions.

This guide is for every developer, GIS analyst and field team who prepares a site baseline, whether or not they use Bohemian Wind. Part D sets out one file format with strict rules; [Bohemian Wind](../README.md) reads it in Layout and energy and checks it the moment it is chosen. Every example in this guide is invented: it describes no real project.

## The seven hold points

Work stops at each of these until it is signed off. They are cumulative: a baseline is not issued with an open hold point behind it.

| | Hold point | Stops | Section |
|---|---|---|---|
| **A** | Coordinate system fixed for the project | Any digitising | [§6.1](#61-coordinate-system) |
| **B** | Project area agreed with the land team | Mapping beyond a first sketch | [§3.1](#31-the-project-area) |
| **C** | Baseline 1A checked: no errors, every warning answered | Planning the field visit | [§9.3](#93-the-check) |
| **D** | Field team briefed, permissions in hand, community informed | Anyone travelling to site | [§7.1](#71-before-anyone-travels) |
| **E** | Field data copied off the devices the same day | Leaving the area | [§7.4](#74-the-same-day-copy) |
| **F** | Baseline 1B checked: no errors, every warning answered | The first layout | [§9.3](#93-the-check) |
| **G** | Revision named, registered and issued | Any layout, report or permit drawing that uses it | [§10.2](#102-revisions-and-the-register) |

<!-- part: A | Understand the baseline -->

## 1 Introduction

*What this guide is, who it is for, and how to read it.*

<!-- lead -->
A site baseline is the map every later decision about a wind farm is drawn on: where turbines may stand, where roads and cables can run, and which homes the noise and shadow flicker studies count. A baseline that is complete, checked and dated lets a layout be defended line by line. A baseline that misses a borehole, places a school 200 m out of position or counts one house a dozen times sends errors into every study that follows, and they surface late: in a land negotiation, a permit drawing or a public hearing.

This guide covers the whole life of a baseline: the desk study (Baseline 1A), the field check (Baseline 1B), the one file that carries it, its revisions, and its use in Bohemian Wind. It is written for wind projects in East and Southern Africa, and the method transfers to solar and other land-hungry projects with a different list of buffers.

### 1.1 Who this is for

| Reader | Read this first | Why |
|---|---|---|
| Project developer | Parts A and D (§1–§3, §9–§11) | Decides what the baseline must hold, who signs the project area, and when a revision is issued. |
| GIS analyst | Parts B and D (§4–§6, §9–§10) | Draws the baseline, keeps the categories and IDs consistent, and runs the check. |
| Field team lead | Part C (§7–§8) and §13 | Plans the visit, verifies every feature, records new ones, and keeps people's data safe. |
| Environmental and social specialist | §2, §5, §8, §13 | Checks that sensitive habitats, cultural sites and receptors are complete, and sets the buffers the ESIA needs. |
| Layout designer, Bohemian Wind user | §5, §9, §12 | Reads the buffers and receptors, and knows what the software does with them. |
| Reviewer | §9, §14, §15.1 | Knows what a clean baseline looks like and where they usually go wrong. |

*Table 1. Reading routes through this guide.*

### 1.2 How to read the callouts

Six kinds of callout run through the text. Each marks a place where time, money or trust has been lost before.

> [!NOTE]
> **The rule.** A rule of the Bohemian baseline format (R1 to R10, Part D). A file that breaks one is refused or warned about by the check, with the rule's code.

> [!TIP]
> **Pro tip.** Field or desk practice that is faster, cheaper or more reliable than the obvious way.

> [!WARNING]
> **Watch out.** A mistake that recurs. Usually cheap to avoid and expensive to find.

> [!NOTE]
> **Correction.** A belief that circulates and is wrong. Flagged because repeating it in a report invites a finding.

> [!IMPORTANT]
> **Hold point.** Work stops here until the check is signed off.

> [!CAUTION]
> **[COMPLIANCE]** A legal, licensing or data-protection duty. Kept in the text, next to the work it applies to, so that it travels with every copy.

## 2 What a baseline is

*Two stages, one purpose: the first layout starts from facts, not guesses.*

<!-- lead -->
A baseline records what is on the ground and what the ground is for. It holds the land the project can use, the area studied round it, and every feature that limits a turbine, a road or a cable: homes and schools, roads and power lines, rivers and wetlands, graves and sacred sites, protected areas and airstrips.

### 2.1 Baseline studies, from the desk and in the field

The **baseline studies** say what is there. They have two stages: Baseline 1A from a desk, and Baseline 1B, the same baseline checked in the field.

| | Baseline 1A: from the desk | Baseline 1B: checked in the field |
|---|---|---|
| When | Before anyone visits, as soon as a project area is sketched | Before the first layout is shown to anyone outside the team |
| Made from | Recent satellite imagery, open data, official maps and registers | Baseline 1A, checked on the ground, with GPS tracks, photos and conversations |
| Holds | Every feature that can be seen or found from a desk | The same, each with a status (verified, changed, not found, not visited), and what only a visit reveals |
| Good for | Screening, a first buildable area, planning the visit | The first layout, the noise and flicker screening, land and permit discussions |
| Not good for | Anything shown to landowners or authorities | A legal boundary or a cadastral survey |

*Table 2. The two stages of a baseline.*

The **environmental studies** say something else: what is ruled out, by whom and on which paper. They are kept in a register of their own that never changes the baseline: the [restrictions register](methods/restrictions-register.md).

**Two formats.** From December 2026 the program writes format 2. Its layers and fields are those of format 1, and nine categories have no starting distance any more: protected areas, nests and other sensitive habitat, graves, sacred sites, heritage sites, airports, radar, military areas and quarries. Their distance is not known until its authority or a named expert has given it. A file named `Baseline1` or `Baseline2` is format 1 (the desk study, and the one checked in the field). It is read as before, with the starting distances it always had, and a project made before keeps every distance it had.

### 2.2 What it is for, and what it is not

A baseline is for the first layout, for the siting rules that shape it, and for the receptors that the noise and shadow flicker screening counts. It shows land teams where the constraints are before they negotiate, and it is the base map of every permit drawing that follows.

It is not an environmental and social impact assessment, not a cadastral survey and not a statement of the setbacks a country requires. It feeds those studies; it does not replace them.

### 2.3 No-build areas and buffers

Two different ideas are easy to confuse:

- A **no-build area** is the feature itself where nothing may be built: not a turbine, a road, a cable trench or a crane pad. A grave, a wetland or a protected area is one.
- A **buffer** is the distance round a feature within which no turbine may stand. Roads and cables may still cross it. A home with a 500 m buffer can have a road passing 50 m away.

> [!NOTE]
> **Correction.** "The buffer layer is just a bigger exclusion layer." It is not. The exclusion area tells the civil engineer where not to dig; the buffer area tells the layout designer where not to put a turbine. A baseline that merges them either blocks roads that could be built or lets turbines stand where they must not. Bohemian Wind keeps them apart and draws both from the features (§12).

> [!NOTE]
> **Correction.** "Shrink the project area by the rotor radius in the baseline." Do not. The rotor radius depends on the turbine, which changes during development. The baseline holds the land as it is; the layout keeps the blades inside it. Bohemian Wind keeps every turbine a rotor radius inside the project area by itself.

## 3 Project area and study area

*The land the project can use, and the land round it that the turbines can affect.*

<!-- lead -->
Two outlines frame every baseline. Everything else is mapped inside the larger one.

### 3.1 The project area

The project area is the land the project can use: under option, lease or agreement, or under negotiation with a realistic prospect. It comes from the land team, not from the GIS analyst's judgement, and it can be several polygons. Each polygon needs an ID and a note of its status (signed, in negotiation).

> [!IMPORTANT]
> **Hold point B: project area agreed with the land team.** Stops: mapping beyond a first sketch. The land team confirms the outline, its source (survey, deed plan, GPS walk, sketch) and the date. A baseline built round the wrong project area is redrawn, not edited.

### 3.2 The study area

The study area reaches at least **2 km** beyond the project area, all round. Two kilometres covers the homes a wind farm can affect: shadow flicker reaches about ten rotor diameters (1.6 km for a 160 m rotor), and Bohemian Wind's cautious bound for ten turbines of 105 dB(A) to stay under 38 dB(A) at a home is about 1.9 km.

Some features matter from farther away. Map them beyond the study area when they are known, as single features with a note:

- airports and airstrips, whose obstacle surfaces can reach 15 km and more. A desk baseline from open data looks for them within 30 km, and for protected areas within 20 km;
- radar and navigation aids, which their owners assess case by case;
- nests and roosts of large raptors, colonies and flyways, whose buffers the ecologist sets;
- existing and approved wind farms, for wakes.

> [!TIP]
> **Pro tip.** Make the study area by buffering the project area by 2 km, then round its outline off with a few straight sides. A study area that follows every kink of the project area is hard to read on a map and gains nothing.

> [!WARNING]
> **Watch out.** Do not clip features at the study area's edge. A road that leaves the study area goes on to its next junction; a river goes on until it leaves the map sheet. Clipped features end in the middle of nowhere and confuse everyone who reads the map later.

<!-- part: B | Desk study: Baseline 1A -->

## 4 Sources for the desk study

*Where the features come from, and what each source may be used for.*

<!-- lead -->
Baseline 1A is only as good as its sources. Every feature records where it came from (field Source, §6.6), and every source is used within its licence.

### 4.1 Imagery

Use the most recent high-resolution imagery available for the area, and note its date. Imagery older than two years misses new houses, boreholes and fences; in growing rural areas it misses a lot of them. When two imagery services disagree, map from the more recent one and note the other.

> [!CAUTION]
> **[COMPLIANCE]** Each imagery service has its own terms on tracing features from its pictures and on publishing what is traced. Check the terms of the service you use before you digitise, and record the service in Source or Notes.

### 4.2 Open and official data

| Source | Good for | Licence and use |
|---|---|---|
| OpenStreetMap | Roads, tracks, rivers, buildings, place names | Open Database Licence: credit "© OpenStreetMap contributors", and share alike if the derived database is published |
| Microsoft building footprints | Buildings OpenStreetMap lacks (machine-detected) | Community Data License Agreement, Permissive 2.0: pass the agreement on with the data |
| National topographic maps and gazetteers | Rivers, trig points, place names, older roads | Government copyright: check terms; mind the map's datum (§6.1) |
| Protected-area registers and gazette notices | Protected areas, forest reserves, game management areas | Use the gazetted boundary from the authority where you can get it; international compilations have terms that restrict commercial use |
| Utility network maps | Power lines and substations with their voltages | Ask the utility; record the date of the map |
| Civil aviation authority | Airports, airstrips, navigation aids, obstacle rules | Ask the authority; published charts change, so note the edition |
| Mining and land registers | Mining licences, quarries, titled land | Online registers in several countries; note the date of the search |
| Elevation data (SRTM) | Slopes, drainage lines, ridges | NASA, public domain; credit the source |

*Table 3. Sources for Baseline 1A.*

### 4.3 What not to use

Do not trace from files without a known origin (a KMZ passed between teams with no date or author), and do not copy another company's baseline into yours.

> [!CAUTION]
> **[COMPLIANCE]** Client and third-party data are used only for the assignment they were given for. Testing a tool on them, quoting them in a case study or reusing them on another project needs the owner's written consent. A baseline received from a partner stays inside the project it came with.

## 5 What to map: the categories

*One list of categories, used the same way on every project.*

<!-- lead -->
Every feature gets one category from the list below. A fixed list makes baselines comparable between projects and teams, and it lets software read them without guessing. Where a feature fits none of them, use **Other**, give its buffer in Buffer_m and say what it is in Notes.

### 5.1 How a category works

Each category says:

- how the feature is **drawn**: as a point, a line or an area, or as one of two or three of these;
- its **default buffer**: a distance in metres, or a multiple of the turbine's **tip height** (falling over) or **rotor diameter** (blades and wakes). With a 120 m hub and a 160 m rotor, the tip height is 200 m and the rotor radius 80 m. Nine categories have none, and say "not known: ask";
- whether it is a **no-build** area (§2.3);
- whether it is a **receptor**: a place where people live or spend long hours, which the noise and shadow flicker screening counts.

A feature can change any of these for itself: Buffer_m, NoBuild and Receptor in its own record win over the category's values (§6.6). A no-build point or line can also say how wide its no-build area is (NoBuild_m): a pylon footing, say, or a pipeline's wayleave.

### 5.2 The list

<!-- categories:start -->
| Domain | Category | Drawn as | Default buffer | No-build | Receptor | Notes |
|---|---|---|---|---|---|---|
| 01 Settlements and receptors | **Home, lived in** | point, area | 500 m |  | yes | Draw a home on its own as a point, or as its outline. A noise and shadow flicker receptor. |
| 01 Settlements and receptors | **Building, use not known** | point, area | 500 m |  | yes | Nobody has said yet what it is. Kept as far away as a home and counted as a possible home until somebody has looked: then give it its own category. |
| 01 Settlements and receptors | **Village or settlement** | area | 500 m |  | yes | A group of homes as one outline. Add receptor points on its edge facing the site, or the noise and flicker screening takes the nearest point of the outline. |
| 01 Settlements and receptors | **School** | point, area | 500 m |  | yes |  |
| 01 Settlements and receptors | **Clinic or hospital** | point, area | 500 m |  | yes |  |
| 01 Settlements and receptors | **Place of worship** | point, area | 500 m |  | yes |  |
| 01 Settlements and receptors | **Lodge, hotel or camp** | point, area | 500 m |  | yes |  |
| 01 Settlements and receptors | **Workplace with staff** | point, area | 300 m |  | yes | Occupied by day. Whether it counts for noise and flicker depends on the local rules: set Receptor to no where it does not. |
| 01 Settlements and receptors | **Building, not lived in** | point, area | 1 × tip height |  |  | Kept a tip height away, so that a turbine falling over cannot reach it. |
| 01 Settlements and receptors | **Ruin or abandoned building** | point, area | rotor radius |  |  | Only the blades must not swing over it. Check in the field that nobody lives there. |
| 01 Settlements and receptors | **Public facility** | point, area | 1 × tip height |  |  |  |
| 02 Cultural heritage | **Grave or cemetery** | point, area | not known: ask (100 m in format 1) | yes |  |  |
| 02 Cultural heritage | **Sacred or cultural site** | point, area | not known: ask (200 m in format 1) | yes |  | Agree the area and its buffer with the community. |
| 02 Cultural heritage | **Archaeological or heritage site** | point, area | not known: ask (100 m in format 1) | yes |  |  |
| 03 Protected areas and habitats | **Protected area** | area | not known: ask (500 m in format 1) | yes |  | Use the gazetted boundary. The buffer follows the area's own rules and the ESIA. |
| 03 Protected areas and habitats | **Outer zone of a protected place** | area | none | yes |  | The outline its authority gives for a buffer or protection zone. Never drawn from the core area: ask for it. |
| 03 Protected areas and habitats | **Natural forest or woodland** | area | none |  |  | Turbines may stand here, at the cost of clearing: it also slows the wind. |
| 04 Birds | **Sensitive habitat, nest or roost** | point, area | not known: ask (500 m in format 1) | yes |  | The ecologist sets the buffer: for a large eagle's nest it can be several kilometres. |
| 06 Land animals | **Wildlife corridor or dispersal area** | area | none | yes |  | The outline given by the wildlife authority or a named expert. |
| 07 Water | **Borehole, well, spring or water tank** | point, area | rotor radius | yes |  |  |
| 07 Water | **River, flowing all year** | line, area | 100 m | yes |  |  |
| 07 Water | **Seasonal river or stream** | line, area | 50 m | yes |  |  |
| 07 Water | **Gully, runoff or drainage line** | line, area | 30 m | yes |  | Kept clear for the water: a crossing for a road is designed later. |
| 07 Water | **Canal or irrigation channel** | line, area | rotor radius | yes |  |  |
| 07 Water | **Lake, dam or pond** | point, area | 100 m | yes |  | A dam's wall and spillway are part of it. |
| 07 Water | **Wetland, swamp or dambo** | area | 50 m | yes |  |  |
| 08 Aviation and airspace | **Military area** | area | not known: ask (500 m in format 1) | yes |  |  |
| 08 Aviation and airspace | **Airport or airstrip** | point, area, line | not known: ask (3000 m in format 1) | yes |  | Ask the civil aviation authority: its obstacle surfaces can reach 15 km and more. |
| 08 Aviation and airspace | **Radar or navigation aid** | point, area | not known: ask (5000 m in format 1) | yes |  | Case by case with its owner. |
| 09 Land and livelihoods | **Farm structure** | point, area | rotor radius |  |  | Kraals, dips, troughs and pens. |
| 09 Land and livelihoods | **Survey beacon or trig point** | point | rotor radius | yes |  | Protected by law in most countries. |
| 09 Land and livelihoods | **Fence, wall or hedge** | line | none |  |  | Recorded for the record: no buffer. |
| 09 Land and livelihoods | **Plantation or woodlot** | area | none |  |  |  |
| 09 Land and livelihoods | **Cropland or irrigated field** | area | none |  |  | Turbines may stand here: the landowner's wishes go in the land agreement. |
| 09 Land and livelihoods | **Land not available** | area | none | yes |  | Land the project cannot use, for any reason: no buffer beyond it. |
| 09 Land and livelihoods | **Zone or line of your own** | line, area | none |  |  | From the zones file of a project, when a baseline is begun in it: each keeps the distance the project kept from it (Buffer_m). |
| 09 Land and livelihoods | **Other** | point, line, area | none |  |  | Anything else: give its buffer in Buffer_m and say what it is in Notes. |
| 10 Mining and competing uses | **Quarry or mine** | point, area | not known: ask (300 m in format 1) | yes |  | Blasting and a mining licence can ask for more. |
| 11 Infrastructure and utilities | **Telecom or radio tower** | point, area | 1.1 × tip height | yes |  | Microwave links between towers need their own check with the operator. |
| 11 Infrastructure and utilities | **Met mast or lidar** | point | 2 × rotor diameters | yes |  | A mast kept for testing the turbines later must stay out of their wakes: agree the distance with the assessor. |
| 11 Infrastructure and utilities | **Water-pumping windmill or small turbine** | point | 1 × rotor diameter | yes |  |  |
| 11 Infrastructure and utilities | **Wind turbine, existing or approved** | point | 3 × rotor diameters | yes |  | Three rotor diameters is a minimum for wakes: the neighbour's agreement may ask for more. |
| 11 Infrastructure and utilities | **Substation** | point, area | 1.1 × tip height | yes |  |  |
| 11 Infrastructure and utilities | **Highway or trunk road** | line, area | 1.1 × tip height | yes |  |  |
| 11 Infrastructure and utilities | **Paved road** | line, area | 1 × tip height | yes |  |  |
| 11 Infrastructure and utilities | **Unpaved public road** | line | 1 × tip height | yes |  | A public road that people travel on. A farm track goes under Track. |
| 11 Infrastructure and utilities | **Track or farm road** | line | rotor radius |  |  | Can be moved for a turbine, so only the blades are kept off it. |
| 11 Infrastructure and utilities | **Railway** | line, area | 1.1 × tip height | yes |  |  |
| 11 Infrastructure and utilities | **Power line, 66 kV and above** | line | 1.5 × tip height | yes |  | Grid owners often ask for more (three rotor diameters, for example) because of the wakes on the conductors. |
| 11 Infrastructure and utilities | **Power line below 66 kV** | line | 1.1 × tip height |  |  |  |
| 11 Infrastructure and utilities | **Telephone or fibre line, overhead** | line | 1 × tip height |  |  |  |
| 11 Infrastructure and utilities | **Water pipeline** | line | rotor radius |  |  |  |
| 11 Infrastructure and utilities | **Oil or gas pipeline** | line | 1.5 × tip height | yes |  |  |
| 13 Noise, flicker and views | **Viewpoint or lookout** | point | none |  |  | Recorded for what is seen from it: no distance is kept. |

*Table 4. The categories in the order of the fifteen domains, and their default buffers. "Tip height" is hub height plus half the rotor diameter; "rotor radius" is half the rotor diameter. Bohemian Wind also reads many other words for each category ("borehole", "dambo", "kraal", "33 kV line"): `bohemian-wind baseline categories` lists them.*
<!-- categories:end -->

### 5.3 Setting the buffers

The defaults are a start for screening, chosen to be on the cautious side where it costs little. Before a layout is shown outside the team, set each buffer from the rules that apply at the site:

1. national law and regulations (environment, roads, energy, water, heritage);
2. county, district or municipal by-laws;
3. the wayleave rules of power, pipeline and telecom operators;
4. the civil aviation authority's decision for the site;
5. the commitments of the ESIA and its management plans;
6. agreements with landowners and communities.

Record the reason for every buffer that departs from the default, in Notes ("county by-law, 2019") or in the baseline report.

> [!WARNING]
> **Watch out.** A buffer table copied from another country, or from a project ten years old, is a liability, not a shortcut. Read the rules for this site.

> [!NOTE]
> **Correction.** "Every building is a home." Not so: stores, kraals, churches and ruins carry different buffers. But until the field visit shows otherwise, treat a building of unknown use as a home. A home taken for a store is the expensive mistake; the reverse costs a few hundred metres.

## 6 Digitising rules

*How to draw the features so that the file can be read, checked and trusted.*

<!-- lead -->
The rules below are small, and each one is there because breaking it has cost a project weeks. Most are checked automatically by `bohemian-wind baseline check` (§9.3).

### 6.1 Coordinate system

Draw and deliver in **WGS 84**: as latitude and longitude, or as **WGS 84 / UTM** in the site's zone (for example zone 35 South for central Zambia; zones 36 and 37, North or South of the equator, for Kenya). Set the coordinate system in the GIS project before the first feature is drawn.

> [!WARNING]
> **Watch out.** Older national maps in the region use other datums: **Arc 1950** in much of Southern Africa and **Arc 1960** in East Africa. A layer in one of them, read as if it were WGS 84, lands typically one to three hundred metres out of place: enough to move a home across a buffer line. Reproject such layers properly, with the transformation the national mapping agency publishes, and never by shifting them by eye.

> [!IMPORTANT]
> **Hold point A: coordinate system fixed for the project.** Stops: any digitising. One system, written in the project's set-up note, used by everyone who draws.

> [!NOTE]
> **The rule (R4).** WGS 84 latitude and longitude, or WGS 84 / UTM. Every shapefile carries its .prj part. A feature more than 50 km from the project area is refused as misplaced (E15).

### 6.2 One feature, one record

- One real thing is one record: one borehole, one road, one village.
- Draw a single home as a **point** where it stands; an outline is allowed where it matters (a large homestead), but then do not also draw its corners as points.
- Draw a group of homes as a **village or settlement** outline, and add receptor points on the side facing the site for the homes nearest to it.
- Draw a road or a river as one line from junction to junction, not a new record at every bend.
- Use the geometry the category allows (Table 4): a village is an area, a borehole a point.

### 6.3 Receptors

Receptors are what the noise and shadow flicker screening counts, so they are drawn with most care.

- One point for each home or other receptor, at the building, on the side facing the site where the building is large.
- Each point has its own ID. Where several points must stand for one building, they share the building's ID with a suffix (H012-1, H012-2); the screening takes the point nearest the turbines and counts the building once.
- Schools, clinics, places of worship and lodges are receptors too, each with its category.

> [!WARNING]
> **Watch out.** Do not make receptor points from the corners of building outlines. A GIS tool that turns every vertex of a polygon into a point produces one "receptor" for each corner: a house drawn with twelve corners becomes twelve receptors, and the noise and flicker tables list corners instead of homes. Draw the points, or let Bohemian Wind take the nearest point of each outline.

### 6.4 Lines

- Rivers and streams along the middle of the channel; a river wider than about 30 m as an area.
- Roads along the centreline, as one public road category for the whole road.
- Power lines from pylon to pylon, with the voltage in the category (above or below 66 kV) or in Notes.
- Snap the ends of connected lines to each other: a road that stops 2 m short of a junction cannot be followed by a routing tool.

### 6.5 Areas

- Every outline is closed and has an area.
- No outline crosses itself (a bow tie). Run the geometry checker of your GIS before delivery (in QGIS: Vector, Geometry Tools, Check Validity; then Fix Geometries).
- Holes are allowed, for an island in a lake or a field inside a forest.
- No slivers: two areas that share an edge share it exactly, by snapping.

### 6.6 Fields

<!-- fields:start -->
| Field | Type | Required | What it holds | Example |
|---|---|---|---|---|
| Category | text | Yes | A category from §5.2 | Home |
| ID | text | Yes | The feature's own name: unique in its layer, the same in every revision | H012 |
| Source | text | Expected | Satellite imagery, Field visit, Drone survey, Topographic survey, Public data or Other | Field visit |
| Buffer_m | number | No | The feature's own buffer in metres, 0 to 20,000. Empty: the category's default | 650 |
| NoBuild | yes or no | No | Yes where nothing may be built on the feature. Empty: the category's value | yes |
| NoBuild_m | number | No | For a no-build point or line: how far round it, or each side of it, nothing may be built, in metres. Empty: 7.5 m | 15 |
| Receptor | yes or no | No | Yes where it counts for noise and shadow flicker. Empty: the category's value | no |
| Status | text | Baseline 1B | Verified, Changed, New, Not found or Not visited (§8.1) | Verified |
| Photo | text | No | File names or numbers of its photos | IMG_0412; IMG_0413 |
| Notes | text | No | Anything else: the rule behind a buffer, what an Other is | County by-law, 2019 |
| Name | text | No | The feature's name on the ground, beside its ID | Hillside Primary School |
| Src_date | text | No | The date of the picture, survey or map it was drawn from: a day, a month or a year | 2026-05-14 |
| Tenure | text | No | Whose land it is: private, customary, state or trust, protected. Empty: not known. Also on ProjectArea | customary |
| Agree_with | text | No | Who must agree: an office, a council, a company. Not a private person's name (§13). Also on ProjectArea | Land committee |
| Asked | text | No | Not asked, asked, or agreed in writing. Also on ProjectArea | asked |

*Table 5. The fields of the Point, Line, Polygon and Receptor layers. The last five are optional and change no distance: the baseline assessment shows them. ProjectArea and StudyArea need ID, Source and Notes only. Field names are read without regard to case; older names are read too (Descriptio or Description for Category, Buffer for Buffer_m, Immission for Receptor, Add_Info for Notes, and an Exclusion field of distances for NoBuild_m), with a warning where the content needs it.*
<!-- fields:end -->

> [!TIP]
> **Pro tip.** In QGIS, give Category, Source and Status a drop-down list (Layer Properties, Attributes Form, Value Map) filled from the list in this guide. Typing the same word by hand two hundred times produces a dozen spellings of it; a drop-down produces one.

### 6.7 IDs

An ID is unique in its layer and stays with its feature for good. House H012 is H012 in every revision; a feature that disappears retires its ID, and a new one gets a new ID. Stable IDs let a reviewer compare two revisions, and let a landowner's or a community's comment be traced to the right feature.

<!-- part: C | Field check: Baseline 1B -->

## 7 Planning the field check

*Who goes, with what, with whose permission, and what they verify.*

<!-- lead -->
Baseline 1B is Baseline 1A checked on the ground. A field check that is planned from the Baseline 1A check list visits the features that matter, in an order that makes sense, and comes back with the evidence to settle each one.

### 7.1 Before anyone travels

- **Permissions:** the landowners of the project area, the local administration (chief, ward or village leaders, district or county officers) and any authority whose land is crossed.
- **Community entry:** say who the team is and what it is doing, in the local language where possible, before cameras come out. A baseline team is often the first outsiders the community sees from a project, and the impression lasts.
- **Safety:** a vehicle suited to the tracks, a way to call for help where there is no network, water and heat precautions, and a plan for wildlife, dogs and livestock.
- **Kit:** a tablet or phone with the baseline loaded for offline use (for example QField), a camera or phone that records position and bearing, power banks, printed maps of each day's route, and the field forms (§15.2).

> [!IMPORTANT]
> **Hold point D: field team briefed, permissions in hand, community informed.** Stops: anyone travelling to site.

### 7.2 What to verify, in what order

1. Receptors within 1.5 km of where turbines are likely: their existence, use and occupation.
2. Features whose category is uncertain from imagery: a building that may be a store or a home, a line that may be a track or a stream.
3. Sensitive sites: graves, sacred sites and cultural sites, which imagery rarely shows.
4. Water: boreholes, wells, springs, the course of seasonal streams, wetlands and flood marks.
5. Lines: the voltage of power lines, the class of roads, pipelines.
6. New features not in Baseline 1A.

### 7.3 Tracks and coverage

Record a GPS track for every day of field work. Tracks show where the team was, which areas were not reached, and why a feature has the status "not visited". They go in the Survey layer of the baseline file, which Bohemian Wind keeps as a record and does not use for siting.

### 7.4 The same-day copy

Copy the day's data (edits, photos, tracks, forms) off every device the same evening, to two places. A phone lost on the last day loses the whole visit.

> [!IMPORTANT]
> **Hold point E: field data copied off the devices the same day.** Stops: leaving the area.

## 8 What to record in the field

*Every feature leaves the field with a status, and every change with evidence.*

### 8.1 A status for every feature

| Status | Means | Evidence |
|---|---|---|
| Verified | Seen, and the category, position and use are as in Baseline 1A | Photo with position and bearing |
| Changed | Seen, and something differs: moved, a different use, a new extent | Photo; the change in Notes |
| New | Found on the visit, and in no earlier baseline | Photo with position and bearing |
| Not found | Looked for at its position and not there | Photo of the empty spot; track |
| Not visited | Not reached: access refused, no road, time | The reason in Notes |

*Table 6. Field status of a feature.*

### 8.2 Buildings and people

Ask, do not assume, whether a building is lived in, lived in seasonally, used for work, or empty. A house that is empty today may be lived in during the planting season. Record the answer and who gave it (a role, not a name: "household head", "village elder").

### 8.3 Graves, sacred and cultural sites

Find them through the community's elders and leaders, not by searching. Record what the community says about their extent and the distance it asks for, and respect a request not to photograph or not to visit.

### 8.4 Water

Seasonal streams and wetlands look different in the dry season. Look for flood marks, debris lines and channels, and ask where water stands in the rains. A drainage line that is dry in September can carry a flood in April across the access road.

### 8.5 Photos

Every photo has a position and a bearing, and its file name or number is in the feature's Photo field. Photograph buildings, not people.

> [!CAUTION]
> **[COMPLIANCE]** Photos of people, and records that link a home to a named person, are personal data (§13). Take them only with consent, keep them out of the baseline file, and store them where only the project team can read them.

<!-- part: D | Deliver: the one file -->

## 9 The one file

*The Bohemian baseline format, version 1: one file with strict rules, checked by software.*

<!-- lead -->
A baseline travels as one file, with a name that says what it is and a set of rules that a machine can check. The rules below are the ones Bohemian Wind applies when a baseline is chosen in Layout and energy, and the ones `bohemian-wind baseline check` applies from the command line.

### 9.1 The ten rules

> [!NOTE]
> **The rules.**
> - **R1 One file:** a zip of shapefiles, a GeoPackage (.gpkg) or a KMZ, named `YYYYMMDD_CODE_Baseline1A_RevNN` (Baseline1B once it is checked in the field). Files named Baseline1 or Baseline2 are read as before.
> - **R2 Layers by role:** each recognised from its name. ProjectArea is required; StudyArea, Point, Line, Polygon and Receptor hold the site; Exclusion and Buffer are optional and only compared; Survey holds tracks, kept but not used for siting.
> - **R3 Complete shapefiles:** each with its .shp, .shx, .dbf and .prj parts.
> - **R4 Coordinates:** WGS 84 latitude and longitude, or WGS 84 / UTM. Nothing more than 50 km from the project area.
> - **R5 Fields:** Category and ID required; Source, Buffer_m, NoBuild, NoBuild_m, Receptor, Status, Photo and Notes as they apply.
> - **R6 Categories:** from the list of §5.2, each with a default buffer the project can change, or, for nine of them, none. A buffer set in the project for a category comes first, then a feature's own Buffer_m, then the default. Where there is none, the distance is not known: only the feature's own ground is ruled out, and the program counts it beside the land left.
> - **R7 Valid geometry:** areas closed, with an area, not crossing themselves; lines with a length; features inside the study area.
> - **R8 One receptor per ID:** several points with one ID are one receptor, assessed at its point nearest the turbines; a receptor drawn only as an outline is assessed the same way.
> - **R9 Buffers from the features:** each drawn from its own value; the rotor kept inside the project area by the layout, not by the baseline.
> - **R10 A check list:** an error stops the file being used, a warning does not; each names its rule, layer and feature.

### 9.2 Layers

| Layer | Required | Geometry | What goes in |
|---|---|---|---|
| ProjectArea | Yes | Area | The land the project can use (§3.1) |
| StudyArea | Expected | Area | At least 2 km round the project area (§3.2); made by the software if missing, with a warning |
| Point | As needed | Point | Features drawn as points: single homes, boreholes, towers, graves, beacons |
| Line | As needed | Line | Roads, tracks, power lines, pipelines, rivers, streams, drainage lines, fences |
| Polygon | As needed | Area | Villages, dams, wetlands, protected areas, quarries, fields, airstrips |
| Receptor | Expected | Point | One point for each home or other receptor (§6.3) |
| Exclusion | No | Area | An exclusion area drawn by hand; only compared with what the software draws |
| Buffer | No | Area | A buffer area drawn by hand; only compared, and checked to hold every no-build feature and receptor |
| Survey | Baseline 1B | Line or point | GPS tracks of the field work (§7.3) |

*Table 7. The layers of a baseline file. A layer's name only has to contain its role: 20260610_XX001_Baseline1B_Receptor_Rev03 is read as the Receptor layer. "Immission" is read as Receptor too.*

> [!WARNING]
> **Watch out.** Send the whole shapefile. A .shp without its .shx, .dbf and .prj is a set of shapes with no attributes and no position on Earth. The check refuses it (E04), and so will every GIS team that receives it.

> [!WARNING]
> **Watch out.** Leave out everything that is not a baseline layer: contours, scratch layers, merge leftovers and copies of older revisions. A file that holds two Point layers is refused (E07), because nobody can tell which one is current.

### 9.3 The check

Run the check before every issue:

```
bohemian-wind baseline check 20260610_XX001_Baseline1B_Rev03.zip
```

It prints every finding and writes `baseline_check.md` and `baseline_check.csv` beside the file. An **error** stops the file being used; a **warning** does not, but each one needs an answer: put right, or explained in the register (§10.2). A **note** is information.

> [!IMPORTANT]
> **Hold points C and F: Baseline 1A and Baseline 1B checked.** Stops: the field visit plan (C), the first layout (F). The check shows no errors, and every warning is put right or explained.

<!-- checks:start -->
| Code | Level | What it means | Put it right |
|---|---|---|---|
| E01 | Error | The file is not a zip of shapefiles, a GeoPackage or a KMZ | Zip the shapefiles, or save a GeoPackage |
| E02 | Error | The file name does not follow §10.1, or its date is not a date or lies in the future | Rename the file |
| E03 | Error | The file cannot be read, or holds no layers | Export it again from the GIS |
| E04 | Error | A shapefile part (.shp, .shx, .dbf or .prj) is missing | Zip all the parts |
| E05 | Error | The coordinate system is not WGS 84 or WGS 84 / UTM | Reproject the layer (§6.1) |
| E06 | Error | A layer's name holds no role of §9.2 | Rename it after its role, or leave it out |
| E07 | Error | Two layers have the same role | Keep the current one only |
| E08 | Error | There is no project area | Add the ProjectArea layer |
| E09 | Error | A layer holds geometry its role does not take | Move the features to the right layer |
| E10 | Error | No Category field, or a feature without a category | Fill in Category |
| E11 | Error | A category is not in the list | Use the list's name, or Other with Buffer_m |
| E12 | Error | A category is drawn with geometry it does not take (a village as a point) | Redraw it, or choose the right category |
| E13 | Error | An area has fewer than three corners, no area, or crosses itself; or the study area does not hold the project area | Fix Geometries; redraw |
| E14 | Error | A line has no length | Delete it or redraw it |
| E15 | Error | A feature lies more than 50 km from the project area | Check the coordinate system and the coordinate order |
| E16 | Error | A feature of category Other has no Buffer_m | Give its buffer |
| E17 | Error | Buffer_m is not a number from 0 to 20,000 | Correct it |
| E19 | Error | The shapefile's parts disagree (shapes and records), or its table cannot be read | Export the layer again |
| W01 | Warning | Categories are read from feature names or from a Description field | Category in Category, the name in ID |
| W02 | Warning | A category is read from a near spelling or from extra words | Use the list's name |
| W03 | Warning | Features have no ID: they are numbered from their record | Give every feature an ID |
| W04 | Warning | An ID is used by more than one feature in a layer | One ID per feature |
| W05 | Warning | No Source field, features without a source, or sources not in the list | Fill in Source |
| W06 | Warning | An outline was not closed: it was closed from its last corner to its first | Close it in the GIS |
| W07 | Warning | Features lie wholly outside the study area | Check them; widen the study area if they belong |
| W08 | Warning | Four or more receptor points share an ID, as the corners of an outline do: each ID is one receptor | One point per home (§6.3) |
| W09 | Note | A receptor outline has no receptor point: its nearest point is used | Nothing, or add a point |
| W11 | Warning | A hand-drawn Buffer layer leaves out no-build features or receptors | Let the software draw the buffer area |
| W12 | Warning | One category carries different buffers in the file | One value, or a reason in Notes |
| W13 | Warning | A layer is empty | Leave it out |
| W14 | Note | The Survey layer: kilometres of tracks, kept as a record | Nothing |
| W15 | Note | Fields the format does not use | Nothing, or tidy them up |
| W16 | Warning | No study area (2 km is made), or one narrower than 2 km | Draw it (§3.2) |
| W17 | Note | A NoBuild or Exclusion field holds distances: it is read as NoBuild_m | Nothing, or rename it NoBuild_m |
| W18 | Warning | No feature is a receptor | Add the Receptor layer |
| W19 | Warning | A Baseline 1B without a Status on any feature | Record the field status (§8.1) |
| W20 | Warning | A record has no shape and is left out | Delete it or draw it |
| W21 | Warning | NoBuild or Receptor is not yes or no: the category's value is used | Write yes or no |
| W22 | Warning | The .shp holds shapes beyond those its index and table hold: GIS programs do not show them, and they are left out | Save the layer again |

*Table 8. The check list's codes. Codes not listed are not used in version 1 of the format.*
<!-- checks:end -->

### 9.4 Packaging

- The baseline file holds the layers and nothing else. Photos, field forms, the report and the register travel beside it, in the same folder.
- A KMZ for Google Earth is welcome as a copy for viewing, with the same name and content; the shapefiles or the GeoPackage are the record.
- Zip the files themselves, not a folder that holds them, and keep the layer names inside the zip the same as the file's name plus the role.

## 10 Naming and revisions

*A name that says what a file is, and a register that says what changed.*

### 10.1 The name

`YYYYMMDD_CODE_Baseline1A_RevNN`, for example `20260610_XX001_Baseline1B_Rev03.zip`:

- **YYYYMMDD:** the date of the newest change in the file, not the date it was sent;
- **CODE:** the project's code, letters, digits and hyphens;
- **Baseline1A or Baseline1B:** 1A for the desk study, 1B once checked in the field;
- **RevNN:** the revision, from Rev00 for the first issue, one up for every change.

Layers inside the file carry the same name plus their role: `20260610_XX001_Baseline1B_Rev03_Receptor.shp`.

### 10.2 Revisions and the register

Any change, however small, is a new revision with a new date. Keep a register beside the files:

| Revision | Date | Baseline | What changed | By | Checked by |
|---|---|---|---|---|---|
| Rev00 | 2026-03-02 | 1A | First issue | GIS analyst | Project developer |
| Rev01 | 2026-04-15 | 1A | Project area extended to the east (land team, 10 Apr) | GIS analyst | Project developer |
| Rev02 | 2026-06-10 | 1B | Field check: 14 features changed, 6 not found, 23 added | Field lead | GIS analyst |

*Table 9. An example register (invented).*

> [!IMPORTANT]
> **Hold point G: revision named, registered and issued.** Stops: any layout, report or permit drawing that uses it. Every drawing and report names the baseline revision it was made from.

> [!WARNING]
> **Watch out.** Two files with the same name and different contents are the most expensive mistake in this guide. Never overwrite an issued revision; issue a new one.

## 11 The Baseline 1B report

*A short report that lets someone who was not there trust the file.*

A Baseline 1B report of ten to twenty pages, plus annexes, usually holds:

1. **Purpose and scope:** the project, the baseline revision, the project and study areas.
2. **Site description:** land use, settlement pattern, terrain, water, vegetation, access.
3. **Method:** sources and imagery dates for Baseline 1A; dates, team roles, routes and coverage of the field check.
4. **Results:** features by category and status; the changes from Baseline 1A, with the reasons.
5. **Receptors:** how many, of which kinds, and those nearest the likely turbine areas.
6. **Sensitive sites:** graves, sacred and cultural sites, habitats; what the community asked for.
7. **Buffers:** the buffers used and the rule behind each one that departs from the default.
8. **Open items:** what was not reached and why; what needs a specialist.
9. **Annexes:** the check list, the register, the photo log, the track map.

> [!CAUTION]
> **[COMPLIANCE]** The report describes places, not people. Name roles, not individuals; keep landowners' names, phone numbers and identity details in the land team's register, not in the baseline report.

<!-- part: E | Use and protect -->

## 12 Using the baseline in Bohemian Wind

*What the software does with each part of the file.*

<!-- lead -->
In Bohemian Wind, choose the file on the page **Baseline assessment** (the first item of Environmental and social screening) or under **Site baseline** in Layout and energy. It is checked at once; a file with errors is not taken, and the check list opens to show why. A file that passes takes the place of the exclusion zones, homes and boundary files.

The same page also makes a baseline: a desk baseline from open data, and features added on the map or marked as seen on a visit. Each change is the next revision, by the rules of this guide. What the page works out, and how, is in [Baseline assessment](methods/baseline-assessment.md).

| Part of the file | Where it is used | How |
|---|---|---|
| ProjectArea | Layout and energy | Turbines stand inside it, a rotor radius from its edge |
| StudyArea | Layout and energy; Noise and shadow flicker | Inside it, the baseline's receptors count; buildings fetched from open data count only beyond it |
| Point, Line, Polygon | Layout and energy | Each feature removes its no-build area and its buffer; each category is a line in the record of siting rules |
| Receptor (and receptor outlines) | Noise and shadow flicker | One receptor per ID, at its point nearest the turbines, for noise and shadow flicker |
| Buffers | Layout and energy; Baseline assessment | Yours for a category, else the feature's Buffer_m, else the default. A warning names every feature whose own, larger distance is replaced by a smaller value of yours. A distance that somebody has stated for one place always holds |
| Exclusion, Buffer | Check only | Compared with what the software draws from the features |
| Survey | Check only | Kept as the record of the field work |
| The whole baseline | Environmental and permitting evidence | The pack holds the baseline as used (shapefiles and KMZ, with each buffer, the receptors and the exclusion and buffer areas drawn), its check list, and the turbines as a shapefile |

*Table 10. The baseline in Bohemian Wind.*

From the command line:

```
bohemian-wind baseline check FILE        check a file and write its check list beside it
bohemian-wind baseline template CODE     an empty baseline, layers and fields ready (--utm 36S, --baseline 1B)
bohemian-wind baseline example           the invented baseline of the demo site, to try the rules on
bohemian-wind baseline categories        the category list with its default buffers, as CSV
```

> [!TIP]
> **Pro tip.** Start a new baseline from `bohemian-wind baseline template`, or from "Make an empty baseline" in Layout and energy. The layers, fields and coordinate system are set, and the category list comes in the zip. It is the shortest way to a file that passes the check.

## 13 Data protection and consent

*A baseline maps where people live. Treat it accordingly.*

<!-- lead -->
A map of homes, with photos and notes on who lives where, is personal data in every country of the region. A baseline does not need names to do its job, so keep them out of it.

| Country | Law | Authority |
|---|---|---|
| Kenya | Data Protection Act, 2019 | Office of the Data Protection Commissioner |
| Zambia | Data Protection Act No. 3 of 2021 | Data Protection Commissioner |
| Zimbabwe | Cyber and Data Protection Act [Chapter 12:07] | Postal and Telecommunications Regulatory Authority (as Data Protection Authority) |
| Malawi | Data Protection Act, 2024 | Malawi Communications Regulatory Authority |

*Table 11. Data protection laws in the main markets (a pointer, not legal advice: read the current text, and check whether your organisation must register as a data controller).*

- Give homes and other features IDs, never people's names.
- Keep any register that links a home to a person with the land team, separate from the baseline and readable only by those who need it.
- Ask before photographing people; photograph buildings, not faces.
- Share the baseline only for the purpose it was made for, and only with people who need it.

> [!CAUTION]
> **[COMPLIANCE]** Do not publish a baseline, or a map made from it, that shows individual homes, without the project owner's approval and a check against the data protection law that applies.

<!-- part: F | Reference -->

## 14 Troubleshooting

*Symptom to cause to action.*

| Symptom | Most likely causes | Action |
|---|---|---|
| The check says a part is missing (E04) | Only the .shp was sent or zipped | Zip the .shp with its .shx, .dbf and .prj (and .cpg) |
| The check refuses the coordinate system (E05) | The layer is in Arc 1950, Arc 1960 or a local grid | Reproject to WGS 84 or WGS 84 / UTM with the national transformation |
| Features lie far from the site (E15) | Latitude and longitude swapped; metres read as degrees; wrong UTM zone | Check the .prj and the coordinate order; re-export |
| A layer is not recognised (E06) | Its name holds no role, or it is not a baseline layer | Rename it after its role, or leave it out |
| Two layers have the same role (E07) | An older revision or a merge leftover is in the file | Keep the current layer only |
| A category is not in the list (E11) | A name, a code or a misspelling in Category | Use the list's name; put the name in ID |
| Categories read from names (W01) | Category holds "House_011" instead of "Home" | Put the category in Category and the name in ID |
| Many receptor points share an ID (W08) | Points made from the corners of outlines | One point per home; or keep the outline and let the software choose the point |
| Buffers differ within a category (W12) | Values typed by hand; rules applied inconsistently | One value per category, or a reason in Notes |
| The Buffer layer misses features (W11) | Rivers or lines left out when it was built | Let the software draw the buffer area; drop the hand-drawn layer |
| An outline crosses itself (E13) | Digitising slip; a merge of overlapping shapes | Fix Geometries, then check again |
| The file has no study area (W16) | Not drawn | Draw it 2 km or more round the project area |

*Table 12. Troubleshooting.*

## 15 Annexes

*Checklist, forms, glossary and references.*

### 15.1 Before issue: the checklist

- [ ] Coordinate system as fixed for the project (Hold point A)
- [ ] Project area as agreed with the land team, with its date (Hold point B)
- [ ] Study area at least 2 km round the project area
- [ ] Every feature has a category from the list, an ID and a source
- [ ] Every receptor is one point per home, or one outline
- [ ] Buffers set from the rules at the site, departures explained
- [ ] Baseline 1B: every feature has a status; tracks in the Survey layer
- [ ] `bohemian-wind baseline check` shows no errors; every warning answered
- [ ] Name, date and revision follow §10.1; the register is updated (Hold point G)
- [ ] No names, phone numbers or faces in the file or the report (§13)

### 15.2 Field forms

Carry these on site, printed or in the field app:

1. **F-01 Daily plan:** route, team, permissions, safety contacts.
2. **F-02 Feature check:** ID, status, use, occupation, photo numbers, notes.
3. **F-03 New feature:** category, position, photo numbers, source of information.
4. **F-04 Sensitive site:** what the community said, the extent and distance asked for, whether photos are allowed.
5. **F-05 Day close:** tracks and photos copied, areas not reached and why (Hold point E).

### 15.3 Glossary

| Term | Meaning |
|---|---|
| Baseline 1A | The desk study: features mapped from imagery, open data and official sources. |
| Baseline 1B | Baseline 1A checked in the field, with a status for every feature. |
| Buffer | The distance round a feature within which no turbine may stand. |
| No-build area | The feature itself, where nothing may be built. |
| Project area | The land the project can use. |
| Receptor | A home or other place where people live or spend long hours, counted for noise and shadow flicker. |
| Rotor diameter | The diameter of the circle the blades sweep. |
| Study area | The area mapped round the project area, at least 2 km wide. |
| Tip height | Hub height plus half the rotor diameter: the highest point of a blade. |
| UTM | Universal Transverse Mercator: a grid of 60 zones in metres, used with the WGS 84 datum. |
| WGS 84 | The datum of GPS and of web maps. |

*Table 13. Glossary.*

### 15.4 References

- Kenya, Data Protection Act, 2019.
- Zambia, Data Protection Act No. 3 of 2021.
- Zimbabwe, Cyber and Data Protection Act [Chapter 12:07].
- Malawi, Data Protection Act, 2024 (No. 3 of 2024).
- QGIS documentation: geometry validity checks and Fix Geometries; attribute forms and value maps.
- QField documentation: field data collection with QGIS projects.
- OpenStreetMap, copyright and licence (Open Database Licence).
- Bohemian Wind: [README](../README.md), [worked example](worked-example.md), and the code that applies these rules, `bohemian_wind/environment/baseline.py`.

---

*Site Baseline Guide · Revision 1.0 · December 2026 · Bohemian Renewables. Laws and rules are summarised from their published texts and change; read the current text before relying on them. Nothing here is legal advice.*
