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

