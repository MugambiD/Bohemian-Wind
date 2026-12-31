# Settings and their starting values

> **[COMPLIANCE]** Provisional working values for a first look at a site: engineering assumptions. None is a requirement of the place you work in, none is a price, and no result made with them is accredited, certified or bankable.

This page is drawn from the program (`python tools/settings_list.py`), so it says what the program does. 74 tools ask for 1,042 settings. 258 of them are numbers that start with a value, and behind these stand 136 quantities. Each quantity has one definition, in `bohemian_wind/definitions.py`: its name, its unit, what it means, the value it starts at, where that value is from and what takes its place.

- **In a project** a tool begins with what the project holds: its turbine, its place, its limits, its first costs. The quantities marked *project* below are filled in from it. A run that exists keeps what it was given.
- **A value of your own** counts for that run. The result says beside each value whether it is the program's starting value or yours.
- **Distances for a first look** can be kept under a name, as a [screening profile](site-baseline.md).

## Where a tool starts at another value

Every other tool that asks for one of these starts at the value of the lists below.

| Tool | Setting | Starts at | Elsewhere | Why |
|---|---|---|---|---|
| Wind, sun and a battery on one connection | Battery energy | 0 MWh | asked for | No battery: the wind and the sun are looked at by themselves first. |
| Wind, sun and a battery on one connection | Battery power | 0 MW | asked for | No battery: the wind and the sun are looked at by themselves first. |
| Cost of energy and break-even tariff | Cables and roads, per metre | 0 | asked for | It counts none until you give one, and asks for the capital cost. |
| Test the flow models on your masts | Height every mast measured | 80 m | asked for | It runs without a project, so there is no height to take over. 80 m is common on the masts of wind projects. |
| Line limit that follows the weather | Hub height | 100 m | 120 m | As in the versions before. One example turbine for all tools is proposed. |
| Road, cable and grid line lengths | Hub height | 100 m | 120 m | As in the versions before. One example turbine for all tools is proposed. |
| Civil works: quantities and your rates | Redraws of the terrain with its error | 10 | 20 | Half of those of Earthworks: this tool works them out once more, and ten give the range it shows. |
| Baseline assessment: what is there, and what it rules out | Rotor diameter | 160 m | 150 m | As in the versions before. One example turbine for all tools is proposed. |
| Road, cable and grid line lengths | Rotor diameter | 140 m | 150 m | As in the versions before. One example turbine for all tools is proposed. |
| Two baselines compared | Rotor diameter | 160 m | 150 m | As in the versions before. One example turbine for all tools is proposed. |
| Cost of energy and break-even tariff | Running cost per MW and year | 0 | asked for | It counts none until you give one, and asks for the capital cost. |
| Uncertainty and exceedance levels | Seed | 20261223 | 1 | The seed of the versions before: earlier figures come out again. |
| From the layout to its cost in one go | Terrain heights | project | srtm | It always works in a project, which has its terrain. |
| A new project | Rotor diameter | 163 m | 150 m | The example turbine of a new project. One for all tools is proposed. |
| A new project | Rated power | 4500 kW | 4200 kW | The example turbine of a new project. One for all tools is proposed. |

## What a tool does not take from the project

| Tool | Setting | Why |
|---|---|---|
| Bring in a turbine file | Name, Rotor diameter, Rated power | The turbine that is brought in is another one: what is filled in would win over its file. |
| Screening profiles | Name of a profile to keep | It is the name of a profile to keep, and a filled one would keep an entry nobody asked for. |
| Rights register for measurement data | To add an entry: name of the data | It is the name of a data set to add, and a filled one would add an entry nobody asked for. |
| Site check from a boundary | Height of the wind | A first look at a place comes before its turbine is chosen. |
| Several sites side by side | Height of the wind | A first look at a place comes before its turbine is chosen. |
| Noise at homes in octave bands | Height above the sea, for the air pressure | The methods work with the air at sea level. Another height is a trial of its own. |
| All stops and quiet modes on one clock | Latitude, Longitude, Year for the sun | It takes them from the runs whose stops it brings together. |

## The turbine

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Hub height**. From the ground to the axis of the rotor. | 120 m | An example: common for turbines of 4 to 6 MW. | The turbine chosen. | Civil works: quantities and your rates; Fitted wind against the records; Foundation size and hard positions and 13 more; *project* |
| **Rotor diameter** | 150 m | An example: common for turbines of 4 to 5 MW. | The turbine chosen. | Baseline assessment: what is there, and what it rules out; Bring in a turbine file; Civil works: quantities and your rates and 14 more; *project* |
| **Rated power** | 4200 kW | An example: common with a rotor of 150 m. | The turbine chosen. | Bring in a turbine file; Fitted wind against the records; *project* |
| **Rated power of a turbine** | asked for, in MW | – | The turbine chosen. | Cables from the turbines to the substation; Civil works: quantities and your rates; Foundation size and hard positions; *project* |
| **Tip height of the turbine**. The hub height and half the rotor. | 200 m | An example: a hub of 120 m and a rotor of 160 m. | The turbine chosen. | Baseline assessment: what is there, and what it rules out; Two baselines compared; *project* |
| **Cut-out wind speed** | 25 m/s | Common. | The turbine chosen. | Fitted wind against the records; Losses of the wind farm; *project* |
| **Rated wind speed of the plain power curve** | 12 m/s | Common. | The output of the layout, hour by hour. | Cables from the turbines to the substation; Substation and line to the grid |
| **Sound power level of a turbine** | 105 dB(A) | A generic value for a modern turbine of this class; no manufacturer's figure was used. | The supplier's declared sound power for the turbine and mode chosen. | Noise at homes; Noise at homes in octave bands; Noise limits, neighbours and quiet modes and 1 more; *project* |
| **Shear exponent of the 50-year wind** | 0.11 | The extreme wind profile of IEC 61400-1. | Measured strong winds. | Site beside the turbine's design class |
| **Wöhler exponent for turbulence with wakes** | 10 | About 4 for welded steel, 10 or more for blades. | The maker of the turbine. | Site beside the turbine's design class |

## The place, the air and the clocks

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Latitude** | asked for | – | – | All stops and quiet modes on one clock; Correct a wind map with masts; Land cover and roughness and 5 more; *project* |
| **Longitude** | asked for | – | – | All stops and quiet modes on one clock; Correct a wind map with masts; Land cover and roughness and 5 more; *project* |
| **Ground elevation**. Of the mast, above the sea. | asked for, in m | – | – | Long-term methods and references compared; Mast analysis; Noise at homes in octave bands and 4 more; *project* |
| **Air density at the hub** | asked for, in kg/m³ | – | Worked out from the temperature and the pressure of the mast. | Fitted wind against the records; Operating modes, storm stops and hot air; Power curve in the site's air and 2 more |
| **Or a mean wind speed** | asked for, in m/s | – | – | Power curve in the site's air; Turbines side by side at a site |
| **Height of that mean wind** | asked for, in m | – | – | Power curve in the site's air; Turbines side by side at a site |
| **Shear exponent**. How fast the wind grows with the height: v2 / v1 = (h2 / h1) to the power of it. | asked for | – | Measured from two or more heights on the mast. | Operating modes, storm stops and hot air; Power curve in the site's air; Site beside the turbine's design class and 1 more |
| **Wind climate, scale A** | 8 m/s | A plain wind that belongs to no project. | The project's own hours. | Cables from the turbines to the substation; Noise limits, neighbours and quiet modes; Substation and line to the grid |
| **Wind climate, shape k** | 2 | The Rayleigh wind that the standards use. | Fitted to the measured wind. | Cables from the turbines to the substation; Noise limits, neighbours and quiet modes; Power curve in the site's air and 2 more |
| **Surface roughness length** | 0.05 m | One roughness for the whole map, of open farmland with scattered trees. | Set from a land-cover map or a site visit. | Test the flow models on your masts; *project* |
| **Height of the wind** | 100 m | A height that the Global Wind Atlas gives, near common hubs. | The hub height. | Correct a wind map with masts; Land cover and roughness; Several sites side by side and 2 more; *project* |
| **Height to work from**. The measurement height that every later step starts from. | asked for, in m | The highest. | – | Fitted wind against the records; Long-term methods and references compared; Operating modes, storm stops and hot air and 1 more; *project* |
| **Height every mast measured** | asked for, in m | – | The height the project works from. | Several masts on one site; Test the flow models on your masts; *project* |
| **Height above ground**. Of a wind map. | asked for, in m | The height of the project's map. | – | Compare two wind maps |
| **Height of the top anemometer**. Of a mast that is planned. | 100 m | Common for a campaign of today. | The mast ordered. | Where to put the mast |
| **Year for the sun**. The year whose sun is worked out. | asked for | Next year. | – | All stops and quiet modes on one clock; Shadow flicker at homes; Shadow flicker stops and neighbours and 1 more; *project* |
| **Clock of the mast's logger, hours ahead of UTC**. Of the measured record, and of the hourly output made from it. East Africa is 3. | 0 | Many loggers run on UTC. | The logger's own setting. | All stops and quiet modes on one clock; Battery beside the wind farm; Generation against demand and 4 more |
| **Clock of the site, hours from UTC**. The clock on the wall. East Africa is 3. | asked for | – | – | Shadow flicker stops and neighbours |
| **Clock of the demand, hours from UTC** | 0 | The clock of the generation, when nobody says another. | The meter's own setting. | Battery beside the wind farm; Generation against demand |
| **Clock of the solar file, hours from UTC** | 0 | The clock of the wind file, when nobody says another. | What the solar program wrote it in. | Wind, sun and a battery on one connection |
| **Hours to add to the record's clock for local time** | 0 | None: the record runs on local time. | The logger's own setting. | Operating modes, storm stops and hot air |
| **Terrain heights** | srtm | Public heights: there for every place, and kept on this computer. | The terrain of the project, or a survey. | Access roads over the terrain; Civil works: quantities and your rates; Earthworks of roads and crane pads and 13 more |

## The mast and the long term

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Long-term years**. The last whole years that all references have, up to this number. | 20 | The last whole years of the reference. | Your own choice. | Long-term methods and references compared |
| **Longest gap to rebuild** | 31 days | A month: a working value. | The error that the tool shows for long stretches. | Gaps in the record |
| **Hidden stretches of each length** | 6 | A working value. | More, where the time allows. | Gaps in the record |
| **How alike two certificates err** | 0.5 | Half way: one tunnel's own error is in both certificates. | The two certificates. | Uncertainty of the measured wind speed |
| **Distance at which a mast and the one factor weigh the same** | 25 km | Masts closer than this mostly speak for their surroundings; farther away the one factor takes over. | A distance learnt from masts tested by leaving each out, by terrain. | Correct a wind map with masts |
| **Least monthly r² for a long-term reference to be applied** | 0.8 | A working rule: a reference that follows the mast's monthly means less closely than this is shown but not applied, and the measured mean stands. | Replaced by the open benchmark of long-term correction on public masts. | a project's settings |
| **Low and high case for a wind nobody measured** | 15 % of wind speed | A sensitivity case, not a statistical uncertainty and not a P90: the low and high wind are the atlas value less and plus this share. | Replaced as atlas values are compared with public masts in the open benchmark programme. | the program itself |
| **Two wind maps within this are in close agreement** | 2 % | A screening band. Two models that agree may both be wrong: agreement is not accuracy against measurements. | Replaced when maps are tested against withheld masts. | the program itself |
| **Two wind maps further apart than this need investigating** | 5 % | A screening band; between the two bands a place is worth a review. | Replaced when maps are tested against withheld masts. | the program itself |
| **Map round the masts, margin** | 10 km | A working value. | – | Correct a wind map with masts |
| **Longest distance between two masts** | 30 km | A working value. | – | Test the flow models on your masts |
| **Wind speeds times** | 1 | The wind as it was measured. | A long-term factor, for example. | Fitted wind against the records |
| **Way of rebuilding** | tested | The way that did best on hidden stretches of the same record. | – | Gaps in the record |
| **Method for the series that is written** | recommended | The method that the test on this record recommends. | – | Long-term methods and references compared |

## The wind map

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Half-width of the area** | 4 km | Smaller than the map, to save time. | The area of the wind map. | CFD: does the size of the cells matter? |
| **Half-width of the map area** | 10 km | A little wider than the area of a new wind map. | The area of the wind map. | Land cover and roughness |
| **Number of meshes** | 3 | Three show whether the error falls as it should. | – | CFD: does the size of the cells matter? |
| **Source** | atlas | The one that needs no measurement. | – | Wind at a place without a mast |
| **Map** | atlas | The one that needs no file of a program. | – | Correct a wind map with masts |
| **Land cover from** | ESA WorldCover (download) | Free and open, 10 m, for the whole land of the earth. | – | Land cover and roughness |

## A first look at a site, and the rules of a layout

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Capacity for each km² of land** | 5 MW/km² | A common rule of thumb for a first look (for example NREL technical report TP-7A40-52360, 2011, appendix A, which also gives 1 to 11 MW/km² for built plants). Real density follows from rotor diameter, spacing, the shape of the land and the prevailing wind. | Give a rotor diameter and a rated power and the capacity is counted from turbine spacing instead. | Baseline assessment: what is there, and what it rules out; Screening profiles; Several sites side by side and 2 more |
| **Distance kept from homes and other sensitive buildings** | 500 m | A screening distance. The distance a project needs follows from noise, shadow flicker, turbine size and the rules that apply to the site. | Set from the project's own noise and flicker runs, or from the applicable rule entered in a profile. | Screening profiles; Several sites side by side; Site check from a boundary |
| **Distance kept from buildings that are not homes** | asked for, in m | Until a value is set, buildings mapped as sheds, barns, warehouses and the like are kept at the same distance as homes. | Set by the user for the project; tip height is a common starting point. | Screening profiles; Site check from a boundary |
| **Distance kept from main roads** | 250 m | A screening distance, of the order of a tip height and a margin. | Set from turbine dimensions and the road authority's rule for the site. | Screening profiles; Several sites side by side; Site check from a boundary |
| **Distance kept from power lines** | 250 m | A screening distance, set apart from the road distance. | Set from the line's voltage and corridor width, turbine dimensions and the grid operator's rule. | Screening profiles; Several sites side by side; Site check from a boundary |
| **Distance kept from protected areas** | 0 m | Protected areas are ruled out whole; no further distance is added. | Set from the applicable rule. | Screening profiles; Site check from a boundary |
| **Distance kept from excluded areas** | 100 m | A screening distance round each area marked as excluded. | Set from the applicable rule. | a project's settings |
| **Slope above which ground is marked challenging**. Rise over run, not degrees. | 15 % | A screening threshold for crane pads and access roads: 15 % is 8.5 degrees. Steeper ground is marked, and is ruled out only when the user asks. | Set from the transport and crane requirements of the turbine chosen. | Screening profiles; Site check from a boundary |
| **Spacing along the prevailing wind** | 7 rotor diameters | A common first-look spacing; used only when a rotor diameter is given. | Replaced by a layout run, which places turbines by energy and wakes. | Screening profiles; Site check from a boundary |
| **Spacing across the prevailing wind** | 4 rotor diameters | A common first-look spacing; used only when a rotor diameter and a prevailing direction are given. | Replaced by a layout run. | Screening profiles; Site check from a boundary |
| **Least turbine spacing along the prevailing wind** | 7 rotor diameters | A common first-look spacing for placing turbines. | Replaced by the turbine supplier's spacing limits. | a project's settings |
| **Least turbine spacing across the prevailing wind** | 3 rotor diameters | A common first-look spacing for placing turbines. | Replaced by the turbine supplier's spacing limits. | a project's settings |
| **Distance kept from power lines and roads** | 250 m | A screening distance, of the order of a tip height and a margin. | Set from turbine dimensions and the line or road authority's rule. | a project's settings |
| **Steepest ground a turbine is placed on** | 15 % | A screening threshold for crane pads and access roads. | Set from the transport and crane requirements of the turbine chosen. | a project's settings |
| **Study area round the project area** | 2 km | This program's own practice for a first look. | The scope agreed with the authority. | Baseline assessment: what is there, and what it rules out |
| **Map layers** | download | One question to the free map servers. | A saved answer, or your own files. | Baseline assessment: what is there, and what it rules out; Several sites side by side; Site check from a boundary |

## Noise, shadow flicker, sight and wildlife

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Noise level used as a limit at homes** | 45 dB(A) | A screening level. Limits differ by country, by time of day and by the measure used. | The limit that applies to the site, entered with where it is written. | Noise at homes; Noise at homes in octave bands; Noise limits, neighbours and quiet modes and 1 more; *project* |
| **Allowance the plan keeps below the limits** | 0 dB | None. | Yours: the uncertainty of the calculation, for example. | Noise limits, neighbours and quiet modes |
| **Taken off for LA90** | 0 dB | None: the levels are LAeq. | The guide that your limits come from. | Noise limits, neighbours and quiet modes |
| **Uncertainty added for the second verdict** | 2 dB | Common for a declared sound power. | The supplier's declared uncertainty. | Noise at homes in octave bands; Noise limits, neighbours and quiet modes |
| **Receiver height** | asked for, in m | As the method says: 4 or 1.5 m. | – | Noise at homes in octave bands; Noise limits, neighbours and quiet modes |
| **Ground factor**. 0 is hard (water, rock, tarmac), 1 is soft (farmland, grass). | asked for | As the method says. | – | Noise at homes in octave bands; Noise limits, neighbours and quiet modes |
| **CNOSSOS-EU: time with air that carries sound** | 100 % | The case that carries most. | The measured wind and the clear nights of the site. | Noise at homes in octave bands |
| **Shadow flicker used as a limit, in a year** | 30 hours | A screening level on the astronomical worst case, widely used in first looks. | The limit that applies to the site, entered with where it is written. | Shadow flicker at homes; Shadow flicker stops and neighbours; *project* |
| **Shadow flicker used as a limit, in a day** | 30 minutes | A screening level on the astronomical worst case, widely used in first looks. | The limit that applies to the site, entered with where it is written. | Shadow flicker at homes; Shadow flicker stops and neighbours; *project* |
| **Minutes added before and after each shadow** | 2 min | An assumption: the sun is a disc and takes about a minute to pass the blade tip, and a rotor needs time to stop. | The control system of the turbine. | Shadow flicker stops and neighbours |
| **The day begins at** | 7 h | A working figure. | The rule on noise of the country. | All stops and quiet modes on one clock |
| **Share of the turbines that stop** | 100 % | All of them. | The turbines that the study names. | Stops for wildlife: time and energy |
| **Distance to look at** | 20 km | This program's own choice. The Scottish guidance expects larger distances for tall turbines. | The scope agreed with the authority. | Where the turbines can be seen |
| **Height of the eye** | 2 m | Scottish Natural Heritage, 2017, paragraph 45. | – | Where the turbines can be seen |
| **Cell size** | 90 m | Three cells of the public heights: this program's own choice. | – | Where the turbines can be seen |
| **Method** | ioa_2013 | The good practice guide of the Institute of Acoustics, May 2013. | The method that the authority asks for. | Noise at homes in octave bands; Noise limits, neighbours and quiet modes |
| **Draw a map** | yes | A place is found faster on a map than in a table. | – | Noise at homes; Noise at homes in octave bands; Noise limits, neighbours and quiet modes and 4 more |

## Land, owners and the search for a layout

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Distance to land that does not take part** | asked for, in m | Half a rotor diameter: no blade passes over it. | The agreement, parcel by parcel. | An owner leaves or joins; How many turbines are worth it; Land parcels and owners and 3 more |
| **Distance to the edge between two owners who both take part** | 0 m | None: both take part. | The agreements. | An owner leaves or joins; How many turbines are worth it; Land parcels and owners and 3 more |
| **Distance to ground outside every parcel** | asked for, in m | The same distance as to land that does not take part. | – | An owner leaves or joins; How many turbines are worth it; Land parcels and owners and 3 more |
| **Most turbines on one owner's land** | 0 | 0: no limit. | – | An owner leaves or joins; Layouts on signed land; Search for a better layout |
| **Most turbines on one parcel** | 0 | 0: no limit. | – | An owner leaves or joins; Layouts on signed land; Search for a better layout |
| **Turbines wanted** | asked for | Today's number. | – | An owner leaves or joins; Layouts on signed land; Positions and quiet modes together and 1 more |
| **Stop after** | 240 s | Four minutes: a working value. | – | An owner leaves or joins; How many turbines are worth it; Layouts on signed land and 2 more |
| **Seed**. Where the draw of chance begins. The same seed gives the same result. | 1 | Any number is as good as another. | – | Alternatives side by side, with their costs; An owner leaves or joins; How many turbines are worth it and 5 more |
| **Or in groups of at least** | 0 | 0: all turbines in one piece. | – | Search for a better layout |
| **The distance wanted from them** | 1000 m | A working value. | Yours. | Search for a better layout |
| **From** | 5 turbines | A working value. | Yours. | How many turbines are worth it |
| **To** | 20 turbines | A working value. | Yours. | How many turbines are worth it |
| **In steps of** | 5 | A working value. | Yours. | How many turbines are worth it |

## Roads, soil and foundations

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Entrance of the site, latitude**. Where the road comes in from outside. | asked for | – | – | Access roads over the terrain; An owner leaves or joins; From the layout to its cost in one go and 2 more |
| **Entrance of the site, longitude**. Where the road comes in from outside. | asked for | – | – | Access roads over the terrain; An owner leaves or joins; From the layout to its cost in one go and 2 more |
| **Steepest gradient along the road** | 12 % | As in a published wind farm assessment (Ballycar, Ireland, 2024: 12 % or less on most of the site). | The crane and transport requirements of the turbine chosen. | Access roads over the terrain; Civil works: quantities and your rates; Earthworks of roads and crane pads and 1 more |
| **Least radius of the curves**. On the centre line. | 50 m | A working value; give the blade length to work it out. | The crane and transport requirements of the turbine chosen. | Access roads over the terrain |
| **Strip kept clear on bends** | 15 m | A working value. | The crane and transport requirements of the turbine chosen. | Access roads over the terrain |
| **Blade held between, share of its length**. From the front support to the rear axles. | 0.6 | A working value. | The haulier's trailer. | Access roads over the terrain |
| **Steering of the rear axles**. 1: they follow the front support's circle. 0: fixed axles. | 1 | A working value: rear axles that steer. | The haulier's trailer. | Access roads over the terrain |
| **Wheelbase of the delivery truck, in all** | 15 m | A working value. | The haulier's truck. | Access roads over the terrain |
| **Steepest ground across the road** | 50 % | FAO Conservation Guide 13/5 cuts the whole width into the hill above 50 to 55 %. | The civil works contractor. | Access roads over the terrain |
| **Land draining to a stream, at least** | 1 km² | A working value. | A visit to the site. | Access roads over the terrain |
| **Running width**. Of the road, without its shoulders. | 5 m | As in a published wind farm assessment (Ballycar, Ireland, 2024). | The crane and transport requirements of the turbine chosen. | Access roads over the terrain |
| **Formation width of the road**. The running width with its shoulders. | 5 m | The running width, until the shoulders are known. | The road design. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Cells the ground is searched on** | 30 m | The spacing of the public heights. | A survey. | Access roads over the terrain |
| **Cells the ground is walked on** | 100 m | Fine enough for a first route; a design uses a survey. | A finer grid where the terrain allows. | Road, cable and grid line lengths |
| **Steepest ground a road may cross** | 20 % | Ground steeper than this is closed to the route. | The transport requirements of the turbine chosen. | Road, cable and grid line lengths |
| **Cut slopes, horizontal to 1 vertical** | 1 | 45 degrees, the steepest named for soil in a published assessment (Ballycar, Ireland, 2024). Rock stands steeper. | A soil investigation. | Access roads over the terrain; Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Fill slopes, horizontal to 1 vertical** | 1.5 | Common practice, FAO Conservation Guide 13/5. | A soil investigation. | Access roads over the terrain; Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Crane pad, length** | 68 m | As in a published wind farm assessment (Ballycar, Ireland, 2024: about 68 m by 25 m). | The crane and transport requirements of the turbine chosen. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Crane pad, width** | 25 m | As in a published wind farm assessment (Ballycar, Ireland, 2024: about 68 m by 25 m). | The crane and transport requirements of the turbine chosen. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Direction of every crane pad** | asked for, in ° from north | The direction that moves the least soil, turbine by turbine. | – | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Level circle round the turbine** | 30 m | A little wider than a foundation of 28 m, as in the same assessment. | The foundation design. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Topsoil stripped** | 0.2 m | A working value. Kept apart, never used as fill. | A soil investigation. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Swell on a truck** | 25 % | Loam, in a published table for earthmoving. | A soil investigation. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Shrinkage in a compacted fill** | 10 % | Loam, in a published table for earthmoving. | A soil investigation. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Random error of the heights, one deviation** | 3 m | The published figure for the public heights (Rodriguez, Morris and Belz, 2006). | A survey, which has far less. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Length the error holds together over** | 60 m | 45 to 90 m for the public heights, by the same source. | A survey. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Redraws of the terrain with its error** | 20 | A working value: enough for a range. | More, where the time allows. | Civil works: quantities and your rates; Earthworks of roads and crane pads |
| **Stone on the roads** | 0.3 m | The thin end of the 0.3 to 0.9 m in a published wind farm assessment (Ballycar, Ireland, 2024). | The pavement design, from the bearing strength of the ground. | Civil works: quantities and your rates |
| **Stone on the crane pads** | 0.5 m | Within the same range. | The pavement design, from the bearing strength of the ground. | Civil works: quantities and your rates |
| **Contingency** | 20 % | For what a first look cannot see. | A design and tenders. | Civil works: quantities and your rates |
| **Friction angle of the soil** | 30 ° | A medium sand. Your soil may be weaker. | A soil investigation at every position. | Civil works: quantities and your rates; Foundation size and hard positions; From the layout to its cost in one go |
| **Cohesion of the soil** | 0 kPa | None: a sand. | A soil investigation at every position. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Weight of the soil** | 18 kN/m³ | Common soil. | A soil investigation at every position. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Pressure the soil may carry** | asked for, in kPa | Worked out from the friction, the cohesion and the weight. | A soil investigation at every position. | Civil works: quantities and your rates; Foundation size and hard positions; From the layout to its cost in one go |
| **Safety on the soil's strength** | 3 | Used when no bearing pressure is typed. | A soil investigation at every position. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Depth of the underside** | 3 m | As in a published wind farm assessment (Ballycar, Ireland, 2024). | The foundation design. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Check this diameter instead** | asked for, in m | The least diameter that passes. | – | Civil works: quantities and your rates; Foundation size and hard positions |
| **Diameter of the pedestal** | 6 m | A working value. | The foundation design. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Steel for each m³ of concrete** | 110 kg | As in a published wind farm assessment (Ballycar, Ireland, 2024): about 100 t for 900 m³. | The foundation design. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Extreme load over the steady thrust at rated wind** | 2 | A rough rule for gusts and dynamics. | The turbine maker's foundation loads. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Load in normal operation, share of the extreme** | 0.5 | A working value. | The turbine maker's foundation loads. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Extreme overturning moment at the foot of the tower** | asked for, in MNm | – | The turbine maker's foundation loads. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Extreme horizontal load** | asked for, in kN | – | The turbine maker's foundation loads. | Civil works: quantities and your rates; Foundation size and hard positions |
| **Weight of the turbine and tower** | asked for, in kN | – | The turbine maker's foundation loads. | Civil works: quantities and your rates; Foundation size and hard positions |

## Cables, the line and the grid

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Substation, latitude** | asked for | The place nearest to all the turbines together. | – | Cables from the turbines to the substation; From the layout to its cost in one go; Substation and line to the grid |
| **Substation, longitude** | asked for | The place nearest to all the turbines together. | – | Cables from the turbines to the substation; From the layout to its cost in one go; Substation and line to the grid |
| **Connection point, latitude**. Where the farm meets the grid. | asked for | – | – | From the layout to its cost in one go; Road, cable and grid line lengths |
| **Connection point, longitude**. Where the farm meets the grid. | asked for | – | – | From the layout to its cost in one go; Road, cable and grid line lengths |
| **Length of the line to the grid** | asked for, in km | The straight way to the connection point and a tenth more. | The route survey. | Alternatives side by side, with their costs; From the layout to its cost in one go; Substation and line to the grid |
| **Voltage of the cables** | 33 kV | Common for wind farms. | The connection agreement. | Cables from the turbines to the substation |
| **Voltage of the line** | asked for, in kV | – | – | Line limit that follows the weather |
| **Power factor at the turbines** | 1 | They feed active power only. | The turbine's data sheet. | Cables from the turbines to the substation |
| **Power factor the turbines can hold** | 1 | They give no reactive power. | The turbine's data sheet: 0.95 is common. | Substation and line to the grid |
| **Power factor at the point of connection** | 0.95 | Wanted both ways at full load. | The connection agreement and the grid code. | Line limit that follows the weather; Substation and line to the grid |
| **Share of the cable rating kept** | 0.9 | For cables side by side and warmer ground. | The derating of the cable maker for the ground measured. | Cables from the turbines to the substation |
| **Soil temperature** | 25 °C | With 1.2 K m/W and 0.8 m of cover, for the example cables. | Measured soil temperature and thermal resistivity. | Cables from the turbines to the substation |
| **Extra length** | 5 % | Slack, bends and the tails into each turbine. | The cable route survey. | Cables from the turbines to the substation |
| **Reactive power the collector cables make** | 0 Mvar | None, until the cables are laid out. | The cables between the turbines. | Substation and line to the grid |
| **Grid frequency** | 50 Hz | Most of Africa, Asia and Europe. | The connection agreement and the grid code. | Cables from the turbines to the substation; Substation and line to the grid |
| **Aluminium in each conductor** | 240 mm² | An example conductor. | The conductor chosen. | Line limit that follows the weather; Substation and line to the grid |
| **Transformers side by side** | 2 | One can fail and part of the farm still feeds in. | The substation design. | Substation and line to the grid |
| **Overload allowed on the transformers** | 0 % | None. | The maker's loading guide. | Substation and line to the grid |
| **Line longer than the straight way by** | 1.1 times | For a connection given by its place. | The route survey. | Substation and line to the grid |
| **Yearly mean air at the transformers** | 25 °C | Each degree over 20 °C takes 1 per cent off their rating. | The site's own temperature. | Substation and line to the grid |
| **Hot air of the line's fixed rating** | 40 °C | With slow wind, full sun (1,000 W/m²) and a conductor at 75 °C. | Weather measured along the route. | Line limit that follows the weather; Substation and line to the grid |
| **Slow wind of the line's fixed rating** | 0.6 m/s | Across the line; common in line ratings. | Weather measured along the route. | Line limit that follows the weather; Substation and line to the grid |
| **Hottest conductor** | 75 °C | Common for aluminium on steel; sag decides. | The owner of the line. | Line limit that follows the weather |
| **Wind shear down to the line** | 0.2 | Over open country with some bushes and trees. | Measured wind at the height of the line. | Line limit that follows the weather |
| **Angle between the wind and the line** | 20 ° | A line has bends: the span the wind runs along decides. | Wind direction and the route. | Line limit that follows the weather |
| **Height of the line** | 10 m | A working value. | The owner of the line. | Line limit that follows the weather |
| **Circuits** | 1 | One. | The line as it is built. | Line limit that follows the weather |
| **Voltage change to warn at** | 5 % | Common in grid codes. | The connection agreement and the grid code. | Cables from the turbines to the substation; Substation and line to the grid |
| **Value of a lost MWh** | asked for | – | Yours: the tariff, as a rule. | Cables from the turbines to the substation; Substation and line to the grid |

## Demand, battery and limits

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Export limit** | asked for, in MW | None. | The connection agreement and the grid code. | Battery beside the wind farm; Generation against demand; Losses of the wind farm and 1 more |
| **Or a constant demand** | asked for, in MW | – | – | Battery beside the wind farm; Generation against demand |
| **Battery power** | asked for, in MW | – | – | Battery beside the wind farm; Wind, sun and a battery on one connection |
| **Battery energy** | asked for, in MWh | – | – | Battery beside the wind farm; Wind, sun and a battery on one connection |
| **Round-trip efficiency** | 85 % | A provisional starting value. | The battery maker's figure. | Battery beside the wind farm; Wind, sun and a battery on one connection |

## Energy, losses and uncertainty

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Capacity of the wind farm**. Of all the turbines together. | asked for, in MW | The layout of the project. | – | Cost of energy and break-even tariff; Cost table; Losses of the wind farm and 4 more |
| **Energy a year**. Net, after every loss, in a normal year. | asked for, in GWh | The P50 of the layout. | – | Cost of energy and break-even tariff; Cost table; Losses of the wind farm and 2 more |
| **Number of turbines** | asked for | The layout of the project. | – | Cost table; What moves the cost of energy; Yearly cash flow |
| **Outages follow the wind** | 0 | As likely in any wind. | Records of a wind farm in operation. | Losses of the wind farm |
| **Error of each energy that is its own** | 2.2 % | The wakes (1 %) and the losses (2 %) of the program's own uncertainty budget. | – | Alternatives side by side, with their costs |
| **Error of a turbine's power curve** | 6 % | The program's own uncertainty budget. | A measured power curve. | Alternatives side by side, with their costs |
| **Link from one year to the next** | 0 | Independent years. | The long-term reference. | Uncertainty and exceedance levels |
| **Show also every pair linked by** | 0.3 | An example, not a finding. | – | Uncertainty and exceedance levels |
| **Monte Carlo draws** | 100,000 | A working value. | – | Uncertainty and exceedance levels |
| **Low turbulence intensity**. Calm, stable nights. | 6 % | A working value. | The turbulence measured at the mast. | What the wake loss rests on |
| **High turbulence intensity**. Hot days with rising air. | 16 % | A working value. | The turbulence measured at the mast. | What the wake loss rests on |
| **Neighbours counted within** | 15 km | A working value. | – | What the wake loss rests on |
| **Scaling to the site's air** | iec | IEC 61400-12-1. | – | Operating modes, storm stops and hot air; Power curve in the site's air; Turbines side by side at a site |
| **Second wake model** | jensen075 | It comes with the program and is built in another way than the program's own. | – | Compare two wake models |

## Costs and economics

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **Life** | 25 years | Common for a wind farm. | The certificate of the turbine and the agreements for the land. | Alternatives side by side, with their costs; An owner leaves or joins; Cables from the turbines to the substation and 9 more |
| **Return you want, a year**. Before tax and debt; above inflation in real terms. | 8 % | A provisional starting value. | Yours. | Alternatives side by side, with their costs; An owner leaves or joins; Cables from the turbines to the substation and 8 more |
| **Energy lost to ageing, a year** | 0 % | None considered. | Published: 1.6 % a year in the United Kingdom, 0.17 % for newer plants in the United States. | Alternatives side by side, with their costs; Cost of energy and break-even tariff; From the layout to its cost in one go and 2 more |
| **Tariff per MWh** | asked for | – | Yours. | Alternatives side by side, with their costs; An owner leaves or joins; Cost of energy and break-even tariff and 7 more |
| **Price of the energy after that, per MWh** | asked for | – | Yours to assume: the program has no price forecast. | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **Years the tariff is paid** | asked for, in years | The whole life. | The agreement. | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **Rise of the tariff, a year** | asked for, in % | It follows inflation. | The agreement. | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **Inflation, a year** | asked for, in % | – | Yours. | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **Rise of the yearly costs above inflation** | 0 % | None: they rise with inflation. | The contracts. | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **Energy curtailed and not paid** | 0 % | None considered. | A study of the grid company. | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **First year of operation** | asked for | – | – | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **Years over which it is written off** | 20 years | A working value. | The tax law of the country. | Yearly cash flow |
| **How far the cost items go together**. 0: each on its own. 1: all in step. | 0.5 | A provisional value half way. | – | Alternatives side by side, with their costs; What moves the cost of energy |
| **Capital cost per MW** | asked for | – | Yours: the program holds no price list. | An owner leaves or joins; Cost of energy and break-even tariff; How many turbines are worth it and 2 more; *project* |
| **Running cost per MW and year** | asked for | – | Yours: the program holds no price list. | An owner leaves or joins; Cost of energy and break-even tariff; How many turbines are worth it and 2 more; *project* |
| **Running cost per MWh** | 0 | None, until you give one. | Yours: the program holds no price list. | Cost of energy and break-even tariff |
| **Cables and roads, per metre** | asked for | – | Yours: the program holds no price list. | An owner leaves or joins; Cost of energy and break-even tariff; How many turbines are worth it and 2 more; *project* |
| **Capital cost that does not depend on the turbines**. The grid line and the substation, for example. | 0 | None, until you give one. | Yours: the program holds no price list. | An owner leaves or joins; Cost of energy and break-even tariff; How many turbines are worth it and 2 more |
| **Currency** | USD | Turbines are often sold in it. | Yours. | An owner leaves or joins; Cables from the turbines to the substation; Civil works: quantities and your rates and 6 more; *project* |
| **Capital spent in each year of construction**. In per cent. The last figure is the year before operation starts. | 100 | All of it in the year before operation starts. | The plan of the works. | Alternatives side by side, with their costs; Cost of energy and break-even tariff; From the layout to its cost in one go and 2 more |
| **Terms** | real | In money of the price year, without inflation. | – | Alternatives side by side, with their costs; What moves the cost of energy; Yearly cash flow |
| **Electrical losses in the costs** | as the layout assumed | The table of losses of the layout. | The cables and the line of the design. | From the layout to its cost in one go |

## Where a value is from

| Setting | Starts at | Where that value is from | What takes its place | Asked for by |
|---|---|---|---|---|
| **What the values are** | user-defined | What somebody types is his own. | – | Screening profiles |
| **Where the figures come from** | as in the file | What the file says. | – | Bring in a turbine file |

## What it was checked against

`tests/test_one_definition.py`: a quantity starts at one value in every tool, or the reason stands beside it; every number that starts with a value has a definition with a source; the settings of a new project and the calculations themselves start at the same values; a tool that is opened in a project begins with what the project holds; this page says what the program does.

## Where it stops

- Files, names and texts that a tool asks for are not listed here. The tool's own form says what it takes.
- A setting that starts without a value is asked for, or taken from the project. Its form says which.
- A source named here says where the starting value is from. It does not make the value right for your site.
