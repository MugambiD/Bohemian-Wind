# Turbines: definition, checks, files and library

**What it does.** Holds a turbine in one file with its units, checks it, reads it from the formats people send, and keeps it in a library on the user's own computer. The generic turbine of the energy step stays the default; nothing changes in a project until a library turbine is chosen in it.

> [!IMPORTANT]
> **[COMPLIANCE]** A curve that passes the checks is plausible, not verified. Only the maker's signed document is evidence of what a turbine does. Every result is a screening estimate prepared by the user, not an accredited or bankable assessment, and not for financing decisions.

## The definition

One JSON file (`bohemian_wind/turbines/schema.json` describes every key and its unit).

| Part | Holds | Unit |
|---|---|---|
| Turbine | name, maker (text), rated power, rotor diameter, hub heights offered, pitch or stall regulation, design class | kW, m |
| Design class | wind class I, II, III or S; turbulence class A+, A, B, C or S; for class S the limits typed from the maker's document | m/s |
| Operating mode, one or more | kind (normal, noise-reduced, high-wind, other), cut-in, rated, cut-out and re-cut-in wind speeds, restrictions | m/s |
| Table, one for each air density | 10-minute mean wind speed at hub height, electrical power, thrust coefficient | kg/m³, m/s, kW |
| Sound of a mode | sound power by wind speed, total and by octave band, both A-weighted; whether those wind speeds are at hub height or at 10 m | dB(A) re 1 pW |
| Temperature | stops below, stops above, highest power at each temperature | °C, % of rated |
| Provenance | kind (generic, public, manufacturer-supplied, user-defined), document, its date, who entered it and when, may it be passed on, licence, credit, the file it was read from with its SHA-256 | |

A mark (SHA-256) is taken of the whole definition. One changed figure gives another mark.

## The checks

An **error** stops a turbine from entering the library. A **question** is shown and kept with it. A **note** is information.

| Check | Level | Basis |
|---|---|---|
| Wind speeds rise from row to row; columns of the same length; at least five rows | error | |
| Wind speeds above 60 | error | km/h or knots in the column |
| Power about 1,000 times too small or too large against the rating; rating under 40 or over 2,000 W/m² | error | kW, MW and W mixed up |
| Highest power above the rating: by more than 10 % / by more than 1 % | error / question | 1 % allows for rounding; some published tables hold the rotor's mechanical power |
| Power coefficient above 0.593 | error | Betz (1920): 16/27 of the wind's power is the most a rotor in open flow can take |
| Power coefficient above 0.52 | question | the program's choice: higher than the published figures of turbines on the market |
| Thrust coefficient below 0 or above 1.5 | error | thrust in kN or a percentage in the column |
| Thrust coefficient above 1 | question | simple momentum theory stops there; wake models take it as 0.999 |
| Power coefficient above the thrust coefficient | error | power taken cannot exceed thrust times wind speed |
| Power coefficient above Ct (1 + √(1 − Ct)) / 2 by more than 5 % | question | simple momentum theory |
| Thrust missing | question | wakes and added turbulence cannot be worked out |
| Air density missing, or outside 0.7 to 1.4 kg/m³ | error | nothing can be carried to the site's air without it |
| Two tables for one density in one mode; a denser table that gives less power below rated | error; question | |
| Re-cut-in above cut-out; cut-in not below cut-out | error | |
| Octave bands that do not add up to the total within 1 dB | question | often levels without A-weighting |
| A noise-reduced mode louder than the normal one, or with more power | question | tables changed over |

The checks see one curve at a time. They cannot tell whether it belongs to the turbine offered, whether it is guaranteed, or for which turbulence and shear it holds.

## Files in and out

| Read | What is expected |
|---|---|
| `.json` | the program's own definition, or a dictionary with `wind_speed`, `power` and `thrust_coefficient` (how the program hands its generic curve to a second wake engine, and FLORIS's own layout) |
| `.csv`, `.txt`, `.xlsx` | a heading row with a wind speed (m/s) and a power (kW, MW or W) column; also a thrust coefficient or thrust force, an air density, an operating mode, a sound power level. Several densities: a density column, or one column each (`Power 1.225 [kW]`). Several modes: a mode column, or a sheet each. Lines such as `Rotor diameter (m): 130` above the table are read |
| `.wtg` | WAsP turbine files (XML), with a table for each air density; a second table for the same density becomes another mode |
| `.yaml` | the sheets of NREL's public turbine-models repository with the CSV beside them, windIO turbine files (IEA Wind reference turbines), FLORIS turbines |

Written: `.json` (everything), `.csv` (curves, modes, densities, class, source) and `.wtg` (curves, modes, densities). The program says what the chosen format could not hold.

**What is assumed when a file is silent**, each time named in the notes kept with the turbine:

- no power unit in the heading: kW, and the checks compare the result with the rating;
- no rating: the highest value of the normal curve;
- no cut-out: the last wind speed with power;
- no air density: nothing is assumed, and the turbine cannot enter the library until it is typed. One exception: where the file's own power and power coefficient columns agree with 1.225 kg/m³ within 1 %, that is taken. A coefficient before the generator's losses looks like another density, so no other value is worked out this way.

The text exports that other wind programs write in a layout of their own have no public description, so they are not read. Ask for a `.wtg` or a CSV. An XML file that declares entities of its own is not opened.

## The library

A folder on the user's computer (`Bohemian Wind projects/Turbine library`, or the folder named in the environment variable `BOHEMIAN_WIND_TURBINES`), one sub-folder a turbine and one file a version. It needs no connection and nothing is sent anywhere.

- A new import never writes over an earlier one: it becomes the next version. The same content again is recognised and not stored twice.
- Each file carries its own mark (SHA-256). A file edited by hand is noticed and refused: import the turbine again as a new version.
- A project names a turbine with its version, so a later import changes no project.
- A manufacturer's figures count as private until the user records that they may be passed on. An export meant for someone else refuses private figures. An export for the user's own use is allowed and stays marked. The mark is a reminder between honest people, not a lock.
- A turbine is not copied into a project's folder, because project folders are passed on. On another computer the project says which turbine it needs.

**Reference turbines.** Seven public research designs come with the program: IEA 3.4 MW and 15 MW, NREL 5 MW and 6 MW, and the 4, 5.5 and 7 MW land turbines of NREL's Annual Technology Baseline (these three without a thrust curve). They are nobody's product. Sources, licences and what was changed: [`SOURCES.md`](../../bohemian_wind/turbines/shipped/SOURCES.md). No maker's curve is in the repository.

## In a project

Turbines of your own library that have a hub height and a thrust curve stand in the list of turbine sizes under Layout and energy, below the generic ones. The project keeps the turbine's name and version. The layout then uses its power and thrust curve at the site's air density. Projects that use a generic turbine are unchanged. A result made with a library turbine says so in its points to check. The public reference turbines stand in the list as well: choose one, and the program keeps a copy of it in your library, which the project then names. *Turbine library* makes such a copy too.

A turbine that runs above 25 m/s loses that part in a layout, whose wake calculation stops at 25 m/s. The result says so.

## The tools

Each has a screen, a command (`bohemian-wind tool run KEY --example`) and an assistant function.

| Tool | What it does | More |
|---|---|---|
| `turbine_import` | reads a file, shows what the checks found, stores it | this page |
| `turbine_library` | lists, searches, opens, sets two versions side by side, exports | this page |
| `turbine_compare` | several turbines on one wind climate: gross energy, capacity factor, specific power; in the order given, never ranked | this page |
| `turbine_density` | the curve in the site's air, by every way | [air density](air-density-power-curve.md) |
| `turbine_operation` | quiet modes, stops, storms and hot air from a time series | [operating modes](operating-modes.md) |
| `turbine_suitability` | the site beside the design class, item by item | [suitability](turbine-suitability.md) |

## How it was tested

`tests/test_turbine_definition.py`, `tests/test_turbine_formats.py`, `tests/test_turbine_library.py` and `tests/test_turbine_tools.py`, on invented curves:

- 31 planted faults, each found and named; the Betz and the question limits from both sides (0.519 passes, 0.521 is asked about, 0.594 is an error);
- JSON brings back every figure; CSV and `.wtg` bring back every mode, density, power and thrust value;
- PyWake's own `.wtg` reader (DTU) gives the same power and thrust from a file this program wrote;
- the 76 curves of turbine-models 0.2.2 were read once: 53 pass, 7 are refused because they are normalised and have no power unit, 9 need their air density typed, and 7 small turbines go more than 10 % above their stated rating;
- a layout with a library turbine gives each turbine the energy of the integral of its own curve at the site's density (within 0.4 %), and the generic turbine is, point by point, the PyWake turbine it was before;
- a stored version is never overwritten, an edited file is noticed, and a private turbine does not leave by the export for sharing.

## Limits

A power curve holds for the turbulence, shear and inflow it was measured or calculated in; the definition keeps no such conditions. The checks look at physics, not at contracts. Class S limits are what the user types.

## Sources

- A. Betz (1920), *Das Maximum der theoretisch möglichen Ausnützung des Windes durch Windmotoren*.
- H. Glauert (1935), *Airplane Propellers*, for momentum theory.
- The layout of `.wtg` files as read and written by PyWake (DTU Wind and Energy Systems, MIT).
- windIO, plant turbine schema (IEA Wind, Apache 2.0); FLORIS turbine files (NREL, BSD 3-Clause); turbine-models (NREL, BSD 3-Clause).
