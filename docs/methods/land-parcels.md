# Land parcels and owners

**What it does.** Reads a parcel file with its owners and agreements, checks the file itself, and says which turbines stand
on whose land, how much buildable ground each parcel holds and what rent is due. The search for a layout and the tools that
take an owner out or add one use the same reading.

Tool: `parcels` (Explore, Land and constraints). Module: `bohemian_wind/land.py`. Label: Experimental.

    bohemian-wind tool run parcels --parcels farms.geojson --project "Projects/My site" --out "Mwangi, J."

> **[COMPLIANCE]** The parcels, owners and agreements are the developer's own record. This is not a title search and not
> legal advice. Nothing here may be used for financing decisions.

## Inputs

| Field in the map file or the table | Also read as | Meaning |
|---|---|---|
| `parcel_id` | parcel, parcel_no, plot, plot_no, lr_no, title_no, id, name | the parcel; the same number twice for one owner is one parcel in pieces |
| `owner` | landowner, land_owner, owner_name, proprietor | missing: the parcel is taken as an owner of its own, and said |
| `status` | rights, land_rights, tenure, agreement | mapped to signed, in negotiation, refused or unknown |
| `rent_fixed`, `rent_per_turbine`, `rent_per_mw`, `revenue_share_pct` | rent_per_parcel, rent_turb, rent_mw, royalty_pct | a year, in your currency; the share in per cent of the revenue |
| `setback_m` | setback | the distance this parcel asks for when it does not take part |

The map file can be GeoJSON, KML, KMZ, a zipped shapefile or a GeoPackage. A CSV table can stand beside it, one line for a
parcel or for an owner; what it says replaces the map file's. Each run writes `terms_to_edit.csv`, which can be edited and
given back.

## Method

**Status.** The words are read in this order: a refusal; what is no agreement or no longer one (not signed, unsigned,
expired, disputed); talks (negotiating, offer, draft, to be signed, in principle); an agreement (signed, lease, option,
owned). A word that is not understood is *unknown*, never *signed*. Your own words can be mapped and come first.

**Who takes part.** A rule by status (all but refused; signed; signed and in negotiation; all), then the owners or parcels you
take out or add. An owner stands for every parcel of theirs. Names that differ only in capitals are one owner.

**Where a turbine may stand.** On a parcel that takes part, and at least

- the *distance to land that does not take part* from every such parcel (the parcel's own figure when it has one);
- the *distance between owners* from the parcel of another owner who also takes part (0 unless you set it; never between two
  parcels of one owner);
- the *distance to ground outside every parcel* from the edge of the whole file. Two parcels less than 15 m apart are taken
  as neighbours: a drawing gap, not somebody else's land.

Distances are measured from the turbine's centre to the parcel's outline, exactly, not on cells.

**Ground claimed twice** counts as both owners': both must take part. **Ground shut in between parcels** that belongs to none
is listed with its place. Both are measured on points; pieces under 500 m² are left out as drawing slivers.

**The ground under the turbines.** Beside every layout, the one in use and every one that is kept, stand its turbines and
megawatts in six states:

| State | The turbine stands |
|---|---|
| Signed | on a parcel whose agreement is signed |
| In negotiation | on a parcel where talks go on |
| Unknown | where nobody has recorded an agreement, or in a project without parcels |
| Refused | on a parcel whose owner has refused |
| Restricted | where the restrictions register, a distance of the site baseline, a closed zone or the distance to a home keeps turbines away |
| Needs a check | where the records leave it open: two owners hold the ground, no parcel does, it lies outside the project area, an agreement has ended or is disputed, the file uses words that the program does not know, or a place is on hold until somebody has looked |

A turbine counts once, so the six add up to the layout. Where several hold, the first of restricted, refused, needs a check,
unknown, in negotiation and signed counts, and the table by turbine still names the parcel, its agreement and the reason.
What counts is the ground under the tower.

The parcels are those that a tool of this project was given last. The count is never stored: a parcel that is signed today
counts as signed under every layout from then on. The page of the layout, the scenarios, this tool, *Layouts and land side by
side*, *Alternatives side by side*, the decision record and the reports read the same record (`bohemian_wind/landstates.py`).
A turbine on ground that is confidential without its area is counted, and then no list of turbines is written.

**Access.** The parcels that take part are laid on cells of 5 m or a little more. Turbines are in one piece when a road could
join them over that ground alone; up to 60 m of nobody's ground is crossed (a road reserve).

**Rent.** For each parcel: the fixed sum, plus the sum for each turbine, plus the sum for each MW, plus the share of tariff ×
energy of the turbines standing on it. The share is left out, and said, when no tariff is given.

## Defaults

| Value | Why | Change it |
|---|---|---|
| Distance to land that does not take part: half a rotor diameter | no blade passes over a neighbour who has not agreed; local law may ask for more | `setback_m`, or the parcel's own field |
| Distance to ground outside the file: the same | the owner there is not known | `outside_m` |
| Distance between two owners who both take part: 0 | an agreement matter | `between_m` |
| Fixed rent on every parcel taking part | it is owed whether or not a turbine stands there | `fixed_rent_on` |

## Limits

- No boundary survey, no title search, no way-leaves, no spouses' or community consents: ask a land lawyer.
- One status and one owner for a parcel: shared ownership has to be written as one name.
- The rent is that of one year at today's figures: no escalation, no signing fee.

## How it was tested

`tests/test_land.py`, against figures worked by hand on invented squares:

| Case | By hand | Program |
|---|---|---|
| 1 km² farm with a 200 m x 200 m hole | 96 ha | 96 ha |
| Point off a corner by 300 m and 400 m | 500 m | 500.0 m |
| 100 m x 1,000 m claimed twice | 10 ha | within 1 % |
| 200 m x 1,000 m drawn by nobody | 20 ha | within 5 % |
| Turbine 99 m and 101 m from a neighbour who left, 100 m asked | out, in | out, in |
| Three farms in a row, the middle one leaves | two pieces, the far turbine cut off | the same |
| 1,000 + 2 x 4,000 + 2 % of 70 x 22,000 MWh | 39,800 | 39,800 |

`tests/test_the_ground_under_the_turbines.py` sets a parcel round each turbine of an invented layout, one for each state, with
restrictions over three of them, and holds the count of every tool, page and report against the others.

Twenty wordings of an agreement are read, among them "unsigned", "unsecured", "lease expired" and "to be signed": none of
these counts as signed.
