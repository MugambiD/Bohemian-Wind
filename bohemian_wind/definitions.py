"""One definition for each quantity the program asks for: its name, its unit, what it means, the value it starts at, where that value is from and what takes its place.

A tool that asks for the hub height writes setting("hub_m") and has all of that from here. What differs in one tool (a narrower range, a help text of its own) stands there and nowhere else.
A tool that starts at another value gives the reason in words, or the program does not start: why="...". So two tools cannot begin with two hub heights without anybody knowing why.

- One name can stand for several quantities: "years" is the life of the project in one tool and the years of a long-term reference in another. The tool then says which one: of="reference_years".
- One quantity can have several names, because a name that a saved run holds does not change: the length of the line is "line_km" in one tool and "length_km" in another.
- known(project) is what a project knows of them. The form of a tool opens with it (workflows.py).

The settings of a project ("layout.hub_m") start at the same values. docs/settings.md is written from here and from the tools by tools/settings_list.py, and a test holds them together.

[COMPLIANCE] The starting values are provisional working values for a first look. None is a requirement of the place you work in, and none is a price.
"""
from __future__ import annotations

from dataclasses import dataclass

ASKED = object()                    # "no starting value in this tool": it asks, or it takes the project's by itself
AS_BEFORE = "As in the versions before. One example turbine for all tools is proposed."
# settings of a new project that start at another value than their quantity does, with the reason
IN_A_PROJECT = {"layout.rotor_m": (163.0, "The example turbine of a new project. One for all tools is proposed."), "layout.rated_kw": (4500.0, "The example turbine of a new project. One for all tools is proposed.")}


@dataclass(frozen=True)
class Quantity:
    key: str
    label: str
    unit: str = ""
    start: object = None            # None: nothing to start from, it is asked for
    names: tuple = ()               # the inputs of the tools that hold it, and the settings of a project ("layout.hub_m")
    low: float | None = None
    high: float | None = None
    source: str = ""                # where the starting value is from
    replace: str = ""               # what takes its place in a project
    meaning: str = ""               # where the label does not say enough
    kind: str = "number"
    slope: bool = False             # a per cent of rise over run: shown with its degrees
    group: str = ""                 # where it stands in the list for people


GROUPS: list = [""]
QUANTITIES: dict = {}
NAMES: dict = {}                    # {the name of an input: the keys of the quantities it can stand for}


def group(name: str) -> None:
    GROUPS.append(name)


def _add(kind: str, key: str, label: str, unit: str, start, names: str, low=None, high=None, source="", replace="", meaning="", slope=False) -> None:
    if key in QUANTITIES:
        raise ValueError(f"The quantity {key} is defined twice.")
    QUANTITIES[key] = Quantity(key, label, unit, start, tuple(names.split()), low, high, source, replace, meaning, kind, slope, GROUPS[-1])
    for n in names.split():
        NAMES.setdefault(n, []).append(key)


def number(key, label, unit, start, names, low=None, high=None, **more) -> None:
    _add("number", key, label, unit, start, names, low, high, **more)


def whole(key, label, unit, start, names, low=None, high=None, **more) -> None:
    _add("integer", key, label, unit, start, names, low, high, **more)


def choice(key, label, start, names, **more) -> None:
    _add("choice", key, label, "", start, names, **more)


def other(kind, key, label, start, names, **more) -> None:
    _add(kind, key, label, "", start, names, **more)


def quantity(name: str, of: str = "") -> Quantity:
    """The quantity behind the name of an input. of: which one, where the name stands for several."""
    keys = [of] if of else NAMES.get(name, [])
    if len(keys) != 1 or keys[0] not in QUANTITIES or name not in QUANTITIES[keys[0]].names:
        raise ValueError(f"“{name}” stands for {', '.join(NAMES.get(name, [])) or 'no quantity that is defined'}: say which, with of=.")
    return QUANTITIES[keys[0]]


def setting(name: str, of: str = "", why: str = "", default=None, **own):
    """The input of a tool, from the one definition of its quantity. default: another starting value, with the reason in why; ASKED: none in this tool. own: what differs here."""
    from .toolbox import Param  # noqa: PLC0415
    q = quantity(name, of)
    begins = q.start if default is None else None if default is ASKED else default
    if begins is not None and begins != q.start and not why:
        raise ValueError(f"“{name}” starts at {begins} here, and its definition ({q.key}) says {q.start}: give the reason with why=.")
    return Param(name, **{"label": q.label, "kind": q.kind, "unit": q.unit, "low": q.low, "high": q.high, "default": begins, "of": q.key, "why": why, **own})


def start(key: str):
    """The value that a quantity starts at."""
    return QUANTITIES[key].start


def unexplained(listing: list) -> list:
    """The names of inputs that start at different values in different tools, where neither a definition nor a reason says why. listing: toolbox.listing()."""
    seen: dict = {}
    for t in listing:
        for p in t["params"]:
            if p.get("default") not in (None, "", False) or p.get("of"):
                seen.setdefault((p["key"], p.get("of") or ""), []).append((t["key"], p.get("default"), bool(p.get("why"))))
    out = []
    for (name, of), rows in sorted(seen.items()):
        usual = QUANTITIES[of].start if of else None
        starts = {str(d) for _, d, why in rows if d not in (None, "") and not why and (not of or d != usual)}
        if (of and starts) or len(starts) > 1:
            out.append(name)
    loose = {n for n in {k for k, _ in seen} if len({str(d) for (k, of), rows in seen.items() if k == n and not of for _, d, _w in rows if d not in (None, "")} | ({"*"} if any(k == n and of for k, of in seen) else set())) > 1
             and any(k == n and not of and any(d not in (None, "") for _, d, _w in rows) for (k, of), rows in seen.items())}
    return sorted({*out, *loose})


def of_setting(path: str) -> Quantity | None:
    """The quantity behind a setting of a project, by its path ("layout.hub_m")."""
    return QUANTITIES[NAMES[path][0]] if len(NAMES.get(path, ())) == 1 else None


SITE = "A soil investigation."
CRANE = "The crane and transport requirements of the turbine chosen."
MAKER = "The turbine maker's foundation loads."
OWNER = "The owner of the line."
GRID = "The connection agreement and the grid code."
YOURS = "Yours: the program holds no price list."
BALLYCAR = "As in a published wind farm assessment (Ballycar, Ireland, 2024"

group("The turbine")
number("hub_height", "Hub height", "m", 120.0, "hub_m layout.hub_m map.height_m", 10, 300, meaning="From the ground to the axis of the rotor.", source="An example: common for turbines of 4 to 6 MW.", replace="The turbine chosen.")
number("rotor_diameter", "Rotor diameter", "m", 150.0, "rotor_m layout.rotor_m", 1, 400, source="An example: common for turbines of 4 to 5 MW.", replace="The turbine chosen.")
number("rated_power", "Rated power", "kW", 4200.0, "rated_kw layout.rated_kw", 0.1, 50000, source="An example: common with a rotor of 150 m.", replace="The turbine chosen.")
number("rated_power_mw", "Rated power of a turbine", "MW", None, "rated_mw", 0.01, 30, replace="The turbine chosen.")
number("tip_height", "Tip height of the turbine", "m", 200.0, "tip_m", 50, 350, meaning="The hub height and half the rotor.", source="An example: a hub of 120 m and a rotor of 160 m.", replace="The turbine chosen.")
number("cut_out", "Cut-out wind speed", "m/s", 25.0, "cut_out_ms", 10, 40, source="Common.", replace="The turbine chosen.")
number("rated_speed", "Rated wind speed of the plain power curve", "m/s", 12.0, "rated_speed_ms", 6, 20, source="Common.", replace="The output of the layout, hour by hour.")
number("sound_power", "Sound power level of a turbine", "dB(A)", 105.0, "sound_power_dba environment.sound_power_dba", 60, 130,
       source="A generic value for a modern turbine of this class; no manufacturer's figure was used.", replace="The supplier's declared sound power for the turbine and mode chosen.")
number("extreme_shear", "Shear exponent of the 50-year wind", "", 0.11, "extreme_shear", 0, 0.3, source="The extreme wind profile of IEC 61400-1.", replace="Measured strong winds.")
number("woehler", "Wöhler exponent for turbulence with wakes", "", 10.0, "wohler_m", 3, 15, source="About 4 for welded steel, 10 or more for blades.", replace="The maker of the turbine.")

group("The place, the air and the clocks")
number("latitude", "Latitude", "", None, "lat latitude site.lat", -90, 90)
number("longitude", "Longitude", "", None, "lon longitude site.lon", -180, 180)
number("elevation", "Ground elevation", "m", None, "elevation_m altitude_m site.elevation_m", -430, 6000, meaning="Of the mast, above the sea.")
number("air_density_at_hub", "Air density at the hub", "kg/m³", None, "air_density_site density", 0.6, 1.4, replace="Worked out from the temperature and the pressure of the mast.")
number("mean_wind_speed", "Or a mean wind speed", "m/s", None, "mean_ws", 2, 15)
number("height_of_mean_wind", "Height of that mean wind", "m", None, "at_height_m", 10, 300)
number("shear_exponent", "Shear exponent", "", None, "shear data.shear_alpha", -0.1, 0.6, meaning="How fast the wind grows with the height: v2 / v1 = (h2 / h1) to the power of it.",
       replace="Measured from two or more heights on the mast.")
number("weibull_scale", "Wind climate, scale A", "m/s", 8.0, "weibull_a", 1, 30, source="A plain wind that belongs to no project.", replace="The project's own hours.")
number("weibull_shape", "Wind climate, shape k", "", 2.0, "weibull_k", 0.8, 6, source="The Rayleigh wind that the standards use.", replace="Fitted to the measured wind.")
number("roughness_length", "Surface roughness length", "m", 0.05, "z0_m map.z0_m", 0.0001, 3, source="One roughness for the whole map, of open farmland with scattered trees.",
       replace="Set from a land-cover map or a site visit.")
number("wind_height", "Height of the wind", "m", 100.0, "height_m wind_height_m", 10, 300, source="A height that the Global Wind Atlas gives, near common hubs.", replace="The hub height.")
number("work_height", "Height to work from", "m", None, "work_height_m height_m mast_height_m data.work_height_m", 1, 300, source="The highest.", meaning="The measurement height that every later step starts from.")
number("height_every_mast_measured", "Height every mast measured", "m", None, "height_m", 5, 300, replace="The height the project works from.")
number("map_height", "Height above ground", "m", None, "height_m", 10, 300, meaning="Of a wind map.", source="The height of the project's map.")
number("planned_mast_height", "Height of the top anemometer", "m", 100.0, "mast_height_m", 10, 200, meaning="Of a mast that is planned.", source="Common for a campaign of today.", replace="The mast ordered.")
whole("sun_year", "Year for the sun", "", None, "year environment.year", 1950, 2099, meaning="The year whose sun is worked out.", source="Next year.")
CLOCK = (-12, 14)
number("clock_of_the_record", "Clock of the mast's logger, hours ahead of UTC", "", 0.0, "mast_utc_offset_h generation_utc_offset_h wind_utc_offset_h utc_offset_h", *CLOCK,
       meaning="Of the measured record, and of the hourly output made from it. East Africa is 3.", source="Many loggers run on UTC.", replace="The logger's own setting.")
number("clock_of_the_site", "Clock of the site, hours from UTC", "", None, "utc_offset_h", *CLOCK, meaning="The clock on the wall. East Africa is 3.")
number("clock_of_the_demand", "Clock of the demand, hours from UTC", "", 0.0, "demand_utc_offset_h", *CLOCK, source="The clock of the generation, when nobody says another.", replace="The meter's own setting.")
number("clock_of_the_solar_file", "Clock of the solar file, hours from UTC", "", 0.0, "solar_utc_offset_h", *CLOCK, source="The clock of the wind file, when nobody says another.", replace="What the solar program wrote it in.")
number("clock_to_local_time", "Hours to add to the record's clock for local time", "", 0.0, "clock_offset_h", -14, 14, source="None: the record runs on local time.", replace="The logger's own setting.")
choice("terrain_heights", "Terrain heights", "srtm", "terrain", source="Public heights: there for every place, and kept on this computer.", replace="The terrain of the project, or a survey.")

group("The mast and the long term")
whole("reference_years", "Long-term years", "", 20, "years", 5, 80, source="The last whole years of the reference.", replace="Your own choice.", meaning="The last whole years that all references have, up to this number.")
number("longest_gap", "Longest gap to rebuild", "days", 31, "longest_days", 0.01, 366, source="A month: a working value.", replace="The error that the tool shows for long stretches.")
whole("hidden_stretches", "Hidden stretches of each length", "", 6, "blocks", 2, 30, source="A working value.", replace="More, where the time allows.")
number("certificates_alike", "How alike two certificates err", "", 0.5, "calibration_correlation", 0, 1, source="Half way: one tunnel's own error is in both certificates.", replace="The two certificates.")
number("range_of_a_mast", "Distance at which a mast and the one factor weigh the same", "km", 25.0, "range_km", 1, 500, source="Masts closer than this mostly speak for their surroundings; farther away the one factor takes over.",
       replace="A distance learnt from masts tested by leaving each out, by terrain.")
number("least_r2", "Least monthly r² for a long-term reference to be applied", "", 0.8, "longterm.min_r2", 0, 1,
       source="A working rule: a reference that follows the mast's monthly means less closely than this is shown but not applied, and the measured mean stands.",
       replace="Replaced by the open benchmark of long-term correction on public masts.")
number("atlas_allowance", "Low and high case for a wind nobody measured", "% of wind speed", 15.0, "atlas_speed_allowance_pct", 0, 50,
       source="A sensitivity case, not a statistical uncertainty and not a P90: the low and high wind are the atlas value less and plus this share.",
       replace="Replaced as atlas values are compared with public masts in the open benchmark programme.")
number("maps_agree", "Two wind maps within this are in close agreement", "%", 2.0, "map_close_pct", 0, 50,
       source="A screening band. Two models that agree may both be wrong: agreement is not accuracy against measurements.", replace="Replaced when maps are tested against withheld masts.")
number("maps_differ", "Two wind maps further apart than this need investigating", "%", 5.0, "map_investigate_pct", 0, 50,
       source="A screening band; between the two bands a place is worth a review.", replace="Replaced when maps are tested against withheld masts.")
number("margin_round_the_masts", "Map round the masts, margin", "km", 10.0, "margin_km", 0, 200, source="A working value.")
number("longest_distance_of_masts", "Longest distance between two masts", "km", 30.0, "max_km", 0.1, 60, source="A working value.")
number("speed_factor", "Wind speeds times", "", 1.0, "speed_factor", 0.5, 2.0, source="The wind as it was measured.", replace="A long-term factor, for example.")
choice("way_of_rebuilding", "Way of rebuilding", "tested", "method", source="The way that did best on hidden stretches of the same record.")
choice("long_term_method", "Method for the series that is written", "recommended", "method", source="The method that the test on this record recommends.")

group("The wind map")
number("cfd_area", "Half-width of the area", "km", 4.0, "half_km", 1, 15, source="Smaller than the map, to save time.", replace="The area of the wind map.")
number("land_cover_area", "Half-width of the map area", "km", 10.0, "half_km", 2, 30, source="A little wider than the area of a new wind map.", replace="The area of the wind map.")
whole("meshes", "Number of meshes", "", 3, "meshes", 2, 3, source="Three show whether the error falls as it should.")
choice("wind_source", "Source", "atlas", "source", source="The one that needs no measurement.")
choice("map_to_correct", "Map", "atlas", "source", source="The one that needs no file of a program.")
choice("land_cover_source", "Land cover from", "ESA WorldCover (download)", "source", source="Free and open, 10 m, for the whole land of the earth.")

group("A first look at a site, and the rules of a layout")
FIRST = (0, 5000)
number("density_of_power", "Capacity for each km² of land", "MW/km²", 5.0, "density_mw_km2", 0.5, 20,
       source="A common rule of thumb for a first look (for example NREL technical report TP-7A40-52360, 2011, appendix A, which also gives 1 to 11 MW/km² for built plants). Real density follows from rotor diameter, "
              "spacing, the shape of the land and the prevailing wind.", replace="Give a rotor diameter and a rated power and the capacity is counted from turbine spacing instead.")
number("distance_homes", "Distance kept from homes and other sensitive buildings", "m", 500.0, "home_setback_m layout.rules.receptor_setback_m", *FIRST,
       source="A screening distance. The distance a project needs follows from noise, shadow flicker, turbine size and the rules that apply to the site.",
       replace="Set from the project's own noise and flicker runs, or from the applicable rule entered in a profile.")
number("distance_other_buildings", "Distance kept from buildings that are not homes", "m", None, "other_building_setback_m", *FIRST,
       source="Until a value is set, buildings mapped as sheds, barns, warehouses and the like are kept at the same distance as homes.",
       replace="Set by the user for the project; tip height is a common starting point.")
number("distance_main_roads", "Distance kept from main roads", "m", 250.0, "road_setback_m", *FIRST, source="A screening distance, of the order of a tip height and a margin.",
       replace="Set from turbine dimensions and the road authority's rule for the site.")
number("distance_power_lines", "Distance kept from power lines", "m", 250.0, "line_setback_m", *FIRST, source="A screening distance, set apart from the road distance.",
       replace="Set from the line's voltage and corridor width, turbine dimensions and the grid operator's rule.")
number("distance_protected_areas", "Distance kept from protected areas", "m", 0.0, "protected_buffer_m", 0, 10000, source="Protected areas are ruled out whole; no further distance is added.", replace="Set from the applicable rule.")
number("distance_excluded_areas", "Distance kept from excluded areas", "m", 100.0, "layout.rules.exclusion_buffer_m", *FIRST, source="A screening distance round each area marked as excluded.", replace="Set from the applicable rule.")
number("steepest_ground", "Slope above which ground is marked challenging", "%", 15.0, "slope_max_pct", 1, 100, slope=True, meaning="Rise over run, not degrees.",
       source="A screening threshold for crane pads and access roads: 15 % is 8.5 degrees. Steeper ground is marked, and is ruled out only when the user asks.",
       replace="Set from the transport and crane requirements of the turbine chosen.")
number("spacing_along", "Spacing along the prevailing wind", "rotor diameters", 7.0, "spacing_downwind_d", 2, 20, source="A common first-look spacing; used only when a rotor diameter is given.",
       replace="Replaced by a layout run, which places turbines by energy and wakes.")
number("spacing_across", "Spacing across the prevailing wind", "rotor diameters", 4.0, "spacing_crosswind_d", 2, 20, source="A common first-look spacing; used only when a rotor diameter and a prevailing direction are given.",
       replace="Replaced by a layout run.")
number("least_spacing_along", "Least turbine spacing along the prevailing wind", "rotor diameters", 7.0, "layout.along_d", 2, 20, source="A common first-look spacing for placing turbines.", replace="Replaced by the turbine supplier's spacing limits.")
number("least_spacing_across", "Least turbine spacing across the prevailing wind", "rotor diameters", 3.0, "layout.cross_d", 2, 20, source="A common first-look spacing for placing turbines.", replace="Replaced by the turbine supplier's spacing limits.")
number("distance_lines_and_roads", "Distance kept from power lines and roads", "m", 250.0, "layout.rules.line_buffer_m", *FIRST, source="A screening distance, of the order of a tip height and a margin.",
       replace="Set from turbine dimensions and the line or road authority's rule.")
number("steepest_ground_for_a_turbine", "Steepest ground a turbine is placed on", "%", 15.0, "layout.rules.slope_max_pct", 1, 100, slope=True, source="A screening threshold for crane pads and access roads.",
       replace="Set from the transport and crane requirements of the turbine chosen.")
number("study_area", "Study area round the project area", "km", 2.0, "study_km", 0.2, 20, source="This program's own practice for a first look.", replace="The scope agreed with the authority.")
choice("open_data", "Map layers", "download", "map", source="One question to the free map servers.", replace="A saved answer, or your own files.")

group("Noise, shadow flicker, sight and wildlife")
APPLIES = "The limit that applies to the site, entered with where it is written."
number("noise_limit", "Noise level used as a limit at homes", "dB(A)", 45.0, "limit_dba limit_day_dba limit_night_dba environment.noise_limit_dba", 10, 90,
       source="A screening level. Limits differ by country, by time of day and by the measure used.", replace=APPLIES)
number("noise_allowance", "Allowance the plan keeps below the limits", "dB", 0.0, "allowance_db", 0, 10, source="None.", replace="Yours: the uncertainty of the calculation, for example.")
number("taken_off_for_la90", "Taken off for LA90", "dB", 0.0, "la90_db", 0, 5, source="None: the levels are LAeq.", replace="The guide that your limits come from.")
number("sound_uncertainty", "Uncertainty added for the second verdict", "dB", 2.0, "uncertainty_db", 0, 10, source="Common for a declared sound power.", replace="The supplier's declared uncertainty.")
number("receiver_height", "Receiver height", "m", None, "receiver_m", 0.5, 30, source="As the method says: 4 or 1.5 m.")
number("ground_factor", "Ground factor", "", None, "ground_factor", 0, 1, meaning="0 is hard (water, rock, tarmac), 1 is soft (farmland, grass).", source="As the method says.")
number("favourable_time", "CNOSSOS-EU: time with air that carries sound", "%", 100.0, "favourable_pct", 0, 100, source="The case that carries most.", replace="The measured wind and the clear nights of the site.")
number("flicker_hours", "Shadow flicker used as a limit, in a year", "hours", 30.0, "limit_hours_year environment.flicker_hours_limit", 0, 500, source="A screening level on the astronomical worst case, widely used in first looks.", replace=APPLIES)
number("flicker_minutes", "Shadow flicker used as a limit, in a day", "minutes", 30.0, "limit_min_day environment.flicker_minutes_limit", 0, 600, source="A screening level on the astronomical worst case, widely used in first looks.", replace=APPLIES)
whole("minutes_round_a_shadow", "Minutes added before and after each shadow", "min", 2, "guard_min", 0, 30,
      source="An assumption: the sun is a disc and takes about a minute to pass the blade tip, and a rotor needs time to stop.", replace="The control system of the turbine.")
number("start_of_the_day", "The day begins at", "h", 7.0, "day_from", 0, 24, source="A working figure.", replace="The rule on noise of the country.")
number("turbines_that_stop", "Share of the turbines that stop", "%", 100.0, "turbines_pct", 0, 100, source="All of them.", replace="The turbines that the study names.")
number("distance_of_sight", "Distance to look at", "km", 20.0, "radius_km", 1, 35, source="This program's own choice. The Scottish guidance expects larger distances for tall turbines.", replace="The scope agreed with the authority.")
number("height_of_the_eye", "Height of the eye", "m", 2.0, "eye_m", 0.5, 300, source="Scottish Natural Heritage, 2017, paragraph 45.")
number("cell_of_the_view", "Cell size", "m", 90.0, "cell_m", 30, 250, source="Three cells of the public heights: this program's own choice.")
choice("sound_method", "Method", "ioa_2013", "method", source="The good practice guide of the Institute of Acoustics, May 2013.", replace="The method that the authority asks for.")
other("bool", "draw_a_map", "Draw a map", True, "map draw", source="A place is found faster on a map than in a table.")

group("Land, owners and the search for a layout")
number("distance_not_taking_part", "Distance to land that does not take part", "m", None, "setback_m", *FIRST, source="Half a rotor diameter: no blade passes over it.", replace="The agreement, parcel by parcel.")
number("distance_between_owners", "Distance to the edge between two owners who both take part", "m", 0.0, "between_m", *FIRST, source="None: both take part.", replace="The agreements.")
number("distance_outside_parcels", "Distance to ground outside every parcel", "m", None, "outside_m", *FIRST, source="The same distance as to land that does not take part.")
whole("most_on_one_owner", "Most turbines on one owner's land", "", 0, "per_owner", 0, 500, source="0: no limit.")
whole("most_on_one_parcel", "Most turbines on one parcel", "", 0, "per_parcel", 0, 500, source="0: no limit.")
whole("turbines_wanted", "Turbines wanted", "", None, "n_turbines", 1, 300, source="Today's number.")
number("search_seconds", "Stop after", "s", 240.0, "seconds", 5, 7200, source="Four minutes: a working value.")
whole("seed", "Seed", "", 1, "seed", 0, 2_147_483_647, meaning="Where the draw of chance begins. The same seed gives the same result.", source="Any number is as good as another.")
whole("least_group", "Or in groups of at least", "", 0, "min_cluster", 0, 100, source="0: all turbines in one piece.")
number("distance_wanted", "The distance wanted from them", "m", 1000.0, "clear_m", 1, 50000, source="A working value.", replace="Yours.")
whole("fewest_turbines", "From", "turbines", 5, "fewest", 1, 299, source="A working value.", replace="Yours.")
whole("most_turbines", "To", "turbines", 20, "most", 2, 300, source="A working value.", replace="Yours.")
whole("step_of_turbines", "In steps of", "", 5, "step", 1, 50, source="A working value.", replace="Yours.")

group("Roads, soil and foundations")
number("entrance_latitude", "Entrance of the site, latitude", "", None, "entrance_lat access_lat", -90, 90, meaning="Where the road comes in from outside.")
number("entrance_longitude", "Entrance of the site, longitude", "", None, "entrance_lon access_lon", -180, 180, meaning="Where the road comes in from outside.")
number("steepest_road", "Steepest gradient along the road", "%", 12.0, "max_gradient_pct", 2, 30, slope=True, source=BALLYCAR + ": 12 % or less on most of the site).", replace=CRANE)
number("least_radius", "Least radius of the curves", "m", 50.0, "min_radius_m", 10, 300, meaning="On the centre line.", source="A working value; give the blade length to work it out.", replace=CRANE)
number("strip_kept_clear", "Strip kept clear on bends", "m", 15.0, "clear_width_m", 5, 60, source="A working value.", replace=CRANE)
number("blade_held", "Blade held between, share of its length", "", 0.6, "bogie_share", 0.3, 0.95, meaning="From the front support to the rear axles.", source="A working value.", replace="The haulier's trailer.")
number("rear_steering", "Steering of the rear axles", "", 1.0, "rear_steering", 0, 1, meaning="1: they follow the front support's circle. 0: fixed axles.", source="A working value: rear axles that steer.", replace="The haulier's trailer.")
number("wheelbase", "Wheelbase of the delivery truck, in all", "m", 15.0, "wheelbase_m", 4, 60, source="A working value.", replace="The haulier's truck.")
number("ground_across", "Steepest ground across the road", "%", 50.0, "max_cross_pct", 5, 120, slope=True, source="FAO Conservation Guide 13/5 cuts the whole width into the hill above 50 to 55 %.", replace="The civil works contractor.")
number("stream_area", "Land draining to a stream, at least", "km²", 1.0, "stream_km2", 0, 1000, source="A working value.", replace="A visit to the site.")
number("running_width", "Running width", "m", 5.0, "width_m", 2.5, 15, meaning="Of the road, without its shoulders.", source=BALLYCAR + ").", replace=CRANE)
number("formation_width", "Formation width of the road", "m", 5.0, "width_m", 2.5, 20, meaning="The running width with its shoulders.", source="The running width, until the shoulders are known.", replace="The road design.")
number("road_search_cell", "Cells the ground is searched on", "m", 30.0, "cell_m", 10, 200, source="The spacing of the public heights.", replace="A survey.")
number("first_route_cell", "Cells the ground is walked on", "m", 100.0, "cell_m", 25, 200, source="Fine enough for a first route; a design uses a survey.", replace="A finer grid where the terrain allows.")
number("steepest_ground_for_a_road", "Steepest ground a road may cross", "%", 20.0, "max_slope_pct", 3, 60, slope=True, source="Ground steeper than this is closed to the route.", replace="The transport requirements of the turbine chosen.")
number("cut_slope", "Cut slopes, horizontal to 1 vertical", "", 1.0, "side_cut", 0, 5, source="45 degrees, the steepest named for soil in a published assessment (Ballycar, Ireland, 2024). Rock stands steeper.", replace=SITE)
number("fill_slope", "Fill slopes, horizontal to 1 vertical", "", 1.5, "side_fill", 0.5, 5, source="Common practice, FAO Conservation Guide 13/5.", replace=SITE)
number("pad_length", "Crane pad, length", "m", 68.0, "pad_length_m", 0, 200, source=BALLYCAR + ": about 68 m by 25 m).", replace=CRANE)
number("pad_width", "Crane pad, width", "m", 25.0, "pad_width_m", 0, 100, source=BALLYCAR + ": about 68 m by 25 m).", replace=CRANE)
number("pad_direction", "Direction of every crane pad", "° from north", None, "pad_direction_deg", 0, 360, source="The direction that moves the least soil, turbine by turbine.")
number("platform", "Level circle round the turbine", "m", 30.0, "platform_m", 0, 100, source="A little wider than a foundation of 28 m, as in the same assessment.", replace="The foundation design.")
number("topsoil", "Topsoil stripped", "m", 0.2, "topsoil_m", 0, 2, source="A working value. Kept apart, never used as fill.", replace=SITE)
number("swell", "Swell on a truck", "%", 25.0, "swell_pct", 0, 100, source="Loam, in a published table for earthmoving.", replace=SITE)
number("shrinkage", "Shrinkage in a compacted fill", "%", 10.0, "shrink_pct", -20, 50, source="Loam, in a published table for earthmoving.", replace=SITE)
number("error_of_the_heights", "Random error of the heights, one deviation", "m", 3.0, "height_error_m", 0, 30, source="The published figure for the public heights (Rodriguez, Morris and Belz, 2006).", replace="A survey, which has far less.")
number("length_of_that_error", "Length the error holds together over", "m", 60.0, "error_length_m", 1, 1000, source="45 to 90 m for the public heights, by the same source.", replace="A survey.")
whole("redraws_of_the_terrain", "Redraws of the terrain with its error", "", 20, "redraws", 0, 200, source="A working value: enough for a range.", replace="More, where the time allows.")
number("stone_on_roads", "Stone on the roads", "m", 0.3, "road_stone_m", 0, 2, source="The thin end of the 0.3 to 0.9 m in a published wind farm assessment (Ballycar, Ireland, 2024).", replace="The pavement design, from the bearing strength of the ground.")
number("stone_on_pads", "Stone on the crane pads", "m", 0.5, "pad_stone_m", 0, 2, source="Within the same range.", replace="The pavement design, from the bearing strength of the ground.")
number("contingency", "Contingency", "%", 20.0, "contingency_pct", 0, 200, source="For what a first look cannot see.", replace="A design and tenders.")
SOIL = "A soil investigation at every position."
number("friction_of_the_soil", "Friction angle of the soil", "°", 30.0, "friction_deg", 0, 50, source="A medium sand. Your soil may be weaker.", replace=SOIL)
number("cohesion_of_the_soil", "Cohesion of the soil", "kPa", 0.0, "cohesion_kpa", 0, 2000, source="None: a sand.", replace=SOIL)
number("weight_of_the_soil", "Weight of the soil", "kN/m³", 18.0, "soil_weight_kn_m3", 10, 28, source="Common soil.", replace=SOIL)
number("bearing_pressure", "Pressure the soil may carry", "kPa", None, "bearing_kpa", 10, 20000, source="Worked out from the friction, the cohesion and the weight.", replace=SOIL)
number("bearing_safety", "Safety on the soil's strength", "", 3.0, "bearing_safety", 1, 5, source="Used when no bearing pressure is typed.", replace=SOIL)
number("foundation_depth", "Depth of the underside", "m", 3.0, "depth_m", 1, 8, source=BALLYCAR + ").", replace="The foundation design.")
number("foundation_diameter", "Check this diameter instead", "m", None, "diameter_m", 3, 60, source="The least diameter that passes.")
number("pedestal", "Diameter of the pedestal", "m", 6.0, "pedestal_m", 1, 15, source="A working value.", replace="The foundation design.")
number("steel_in_concrete", "Steel for each m³ of concrete", "kg", 110.0, "steel_kg_m3", 0, 400, source=BALLYCAR + "): about 100 t for 900 m³.", replace="The foundation design.")
number("gust_factor", "Extreme load over the steady thrust at rated wind", "", 2.0, "gust_factor", 1, 5, source="A rough rule for gusts and dynamics.", replace=MAKER)
number("load_in_operation", "Load in normal operation, share of the extreme", "", 0.5, "normal_share", 0, 1, source="A working value.", replace=MAKER)
number("overturning_moment", "Extreme overturning moment at the foot of the tower", "MNm", None, "moment_mnm", 0.01, 3000, replace=MAKER)
number("horizontal_load", "Extreme horizontal load", "kN", None, "horizontal_kn", 0, 50000, replace=MAKER)
number("weight_of_the_turbine", "Weight of the turbine and tower", "kN", None, "vertical_kn", 0, 200000, replace=MAKER)

group("Cables, the line and the grid")
number("substation_latitude", "Substation, latitude", "", None, "substation_lat", -90, 90, source="The place nearest to all the turbines together.")
number("substation_longitude", "Substation, longitude", "", None, "substation_lon", -180, 180, source="The place nearest to all the turbines together.")
number("connection_latitude", "Connection point, latitude", "", None, "connection_lat", -90, 90, meaning="Where the farm meets the grid.")
number("connection_longitude", "Connection point, longitude", "", None, "connection_lon", -180, 180, meaning="Where the farm meets the grid.")
number("line_length", "Length of the line to the grid", "km", None, "line_km length_km", 0, 600, source="The straight way to the connection point and a tenth more.", replace="The route survey.")
number("cable_voltage", "Voltage of the cables", "kV", 33.0, "voltage_kv", 1, 150, source="Common for wind farms.", replace="The connection agreement.")
number("line_voltage", "Voltage of the line", "kV", None, "voltage_kv", 1, 765)
number("power_factor_at_the_turbines", "Power factor at the turbines", "", 1.0, "power_factor", 0.8, 1.0, source="They feed active power only.", replace="The turbine's data sheet.")
number("power_factor_held", "Power factor the turbines can hold", "", 1.0, "turbine_pf", 0.8, 1.0, source="They give no reactive power.", replace="The turbine's data sheet: 0.95 is common.")
number("power_factor_at_the_grid", "Power factor at the point of connection", "", 0.95, "power_factor", 0.8, 1.0, source="Wanted both ways at full load.", replace=GRID)
number("cable_rating_kept", "Share of the cable rating kept", "", 0.9, "derating", 0.3, 1.2, source="For cables side by side and warmer ground.", replace="The derating of the cable maker for the ground measured.")
number("soil_temperature", "Soil temperature", "°C", 25.0, "soil_c", 0, 50, source="With 1.2 K m/W and 0.8 m of cover, for the example cables.", replace="Measured soil temperature and thermal resistivity.")
number("cable_slack", "Extra length", "%", 5.0, "slack_pct", 0, 50, source="Slack, bends and the tails into each turbine.", replace="The cable route survey.")
number("reactive_power_of_the_cables", "Reactive power the collector cables make", "Mvar", 0.0, "collector_mvar", 0, 200, source="None, until the cables are laid out.", replace="The cables between the turbines.")
number("grid_frequency", "Grid frequency", "Hz", 50.0, "frequency_hz", 16, 60, source="Most of Africa, Asia and Europe.", replace=GRID)
number("conductor_size", "Aluminium in each conductor", "mm²", 240.0, "aluminium_mm2", 25, 1000, source="An example conductor.", replace="The conductor chosen.")
whole("transformers", "Transformers side by side", "", 2, "transformers", 1, 8, source="One can fail and part of the farm still feeds in.", replace="The substation design.")
number("overload", "Overload allowed on the transformers", "%", 0.0, "overload_pct", 0, 50, source="None.", replace="The maker's loading guide.")
number("route_factor", "Line longer than the straight way by", "times", 1.1, "route_factor", 1, 3, source="For a connection given by its place.", replace="The route survey.")
number("mean_air", "Yearly mean air at the transformers", "°C", 25.0, "mean_air_c", -20, 45, source="Each degree over 20 °C takes 1 per cent off their rating.", replace="The site's own temperature.")
number("hot_air", "Hot air of the line's fixed rating", "°C", 40.0, "hot_air_c", 0, 55, source="With slow wind, full sun (1,000 W/m²) and a conductor at 75 °C.", replace="Weather measured along the route.")
number("slow_wind", "Slow wind of the line's fixed rating", "m/s", 0.6, "slow_wind_ms", 0, 10, source="Across the line; common in line ratings.", replace="Weather measured along the route.")
number("hottest_conductor", "Hottest conductor", "°C", 75.0, "conductor_c", 50, 150, source="Common for aluminium on steel; sag decides.", replace=OWNER)
number("shear_to_the_line", "Wind shear down to the line", "", 0.2, "shear", 0, 0.6, source="Over open country with some bushes and trees.", replace="Measured wind at the height of the line.")
number("wind_on_the_line", "Angle between the wind and the line", "°", 20.0, "wind_angle_deg", 0, 90, source="A line has bends: the span the wind runs along decides.", replace="Wind direction and the route.")
number("height_of_the_line", "Height of the line", "m", 10.0, "line_m", 5, 100, source="A working value.", replace=OWNER)
whole("circuits", "Circuits", "", 1, "circuits", 1, 6, source="One.", replace="The line as it is built.")
number("voltage_change", "Voltage change to warn at", "%", 5.0, "voltage_limit_pct", 0.5, 20, source="Common in grid codes.", replace=GRID)
number("value_of_a_lost_mwh", "Value of a lost MWh", "", None, "loss_value", 0, 1e6, replace="Yours: the tariff, as a rule.")

group("Demand, battery and limits")
number("export_limit", "Export limit", "MW", None, "export_limit_mw", 0, 100000, source="None.", replace=GRID)
number("constant_demand", "Or a constant demand", "MW", None, "constant_demand_mw", 0, 100000)
number("battery_power", "Battery power", "MW", None, "power_mw", 0, 10000)
number("battery_energy", "Battery energy", "MWh", None, "energy_mwh", 0, 100000)
number("round_trip", "Round-trip efficiency", "%", 85.0, "round_trip_pct", 30, 100, source="A provisional starting value.", replace="The battery maker's figure.")

group("Energy, losses and uncertainty")
number("capacity", "Capacity of the wind farm", "MW", None, "capacity_mw farm_mw", 0.01, 100000, meaning="Of all the turbines together.", source="The layout of the project.")
number("yearly_energy", "Energy a year", "GWh", None, "energy_gwh", 0.001, 1000000, meaning="Net, after every loss, in a normal year.", source="The P50 of the layout.")
whole("number_of_turbines", "Number of turbines", "", None, "turbines", 1, 10000, source="The layout of the project.")
number("outages_follow_the_wind", "Outages follow the wind", "", 0.0, "outage_wind_link", 0, 5, source="As likely in any wind.", replace="Records of a wind farm in operation.")
number("error_of_its_own", "Error of each energy that is its own", "%", 2.2, "own_error_pct", 0, 30, source="The wakes (1 %) and the losses (2 %) of the program's own uncertainty budget.")
number("error_of_a_curve", "Error of a turbine's power curve", "%", 6.0, "curve_error_pct", 0, 30, source="The program's own uncertainty budget.", replace="A measured power curve.")
number("link_of_years", "Link from one year to the next", "", 0.0, "yearly_link", -0.9, 0.95, source="Independent years.", replace="The long-term reference.")
number("link_shown", "Show also every pair linked by", "", 0.3, "link_shown", 0, 1, source="An example, not a finding.")
whole("draws", "Monte Carlo draws", "", 100_000, "draws", 1000, 1_000_000, source="A working value.")
number("low_turbulence", "Low turbulence intensity", "%", 6.0, "ti_low_pct", 2, 30, meaning="Calm, stable nights.", source="A working value.", replace="The turbulence measured at the mast.")
number("high_turbulence", "High turbulence intensity", "%", 16.0, "ti_high_pct", 2, 40, meaning="Hot days with rising air.", source="A working value.", replace="The turbulence measured at the mast.")
number("reach_of_neighbours", "Neighbours counted within", "km", 15.0, "reach_km", 0.5, 100, source="A working value.")
choice("scaling_to_the_air", "Scaling to the site's air", "iec", "method", source="IEC 61400-12-1.")
choice("second_wake_model", "Second wake model", "jensen075", "second", source="It comes with the program and is built in another way than the program's own.")

group("Costs and economics")
number("project_life", "Life", "years", 25, "years economics.years", 1, 60, source="Common for a wind farm.", replace="The certificate of the turbine and the agreements for the land.")
number("return_wanted", "Return you want, a year", "%", 8.0, "return_pct economics.return_pct", 0, 40, meaning="Before tax and debt; above inflation in real terms.", source="A provisional starting value.", replace="Yours.")
number("ageing", "Energy lost to ageing, a year", "%", 0.0, "ageing_pct economics.ageing_pct", 0, 5, source="None considered.",
       replace="Published: 1.6 % a year in the United Kingdom, 0.17 % for newer plants in the United States.")
number("tariff", "Tariff per MWh", "", None, "tariff_per_mwh economics.tariff_per_mwh", 0, 1e6, replace="Yours.")
number("tariff_after", "Price of the energy after that, per MWh", "", None, "after_per_mwh economics.after_per_mwh", 0, 1e6, replace="Yours to assume: the program has no price forecast.")
whole("tariff_years", "Years the tariff is paid", "years", None, "tariff_years economics.tariff_years", 1, 60, source="The whole life.", replace="The agreement.")
number("tariff_rise", "Rise of the tariff, a year", "%", None, "tariff_rise_pct economics.tariff_rise_pct", -20, 30, source="It follows inflation.", replace="The agreement.")
number("inflation", "Inflation, a year", "%", None, "inflation_pct economics.inflation_pct", -5, 50, replace="Yours.")
number("rise_of_running_costs", "Rise of the yearly costs above inflation", "%", 0.0, "running_rise_pct economics.running_rise_pct", -10, 20, source="None: they rise with inflation.", replace="The contracts.")
number("curtailment", "Energy curtailed and not paid", "%", 0.0, "curtailment_pct economics.curtailment_pct", 0, 90, source="None considered.", replace="A study of the grid company.")
whole("first_year", "First year of operation", "", None, "start_year economics.start_year", 1990, 2150)
whole("writing_off", "Years over which it is written off", "years", 20, "writing_off_years", 1, 60, source="A working value.", replace="The tax law of the country.")
number("costs_go_together", "How far the cost items go together", "", 0.5, "link_costs", 0, 1, meaning="0: each on its own. 1: all in step.", source="A provisional value half way.")
number("capital_per_mw", "Capital cost per MW", "", None, "capex_per_mw layout.costs.capex_per_mw", 0, 1e9, replace=YOURS)
number("running_cost_per_mw", "Running cost per MW and year", "", None, "opex_per_mw_year layout.costs.opex_per_mw_year", 0, 1e8, replace=YOURS)
number("running_cost_per_mwh", "Running cost per MWh", "", 0.0, "opex_per_mwh", 0, 1e5, source="None, until you give one.", replace=YOURS)
number("link_cost", "Cables and roads, per metre", "", None, "link_per_m layout.costs.link_per_m", 0, 1e6, replace=YOURS)
number("other_capital", "Capital cost that does not depend on the turbines", "", 0.0, "other_capex", 0, 1e12, meaning="The grid line and the substation, for example.", source="None, until you give one.", replace=YOURS)
other("text", "currency", "Currency", "USD", "currency layout.costs.currency", source="Turbines are often sold in it.", replace="Yours.")
other("text", "years_of_construction", "Capital spent in each year of construction", "100", "build_pct economics.build_pct", meaning="In per cent. The last figure is the year before operation starts.", source="All of it in the year before operation starts.",
      replace="The plan of the works.")
choice("real_or_nominal", "Terms", "real", "terms economics.terms", source="In money of the price year, without inflation.")
choice("electrical_loss_in_the_costs", "Electrical losses in the costs", "as the layout assumed", "losses", source="The table of losses of the layout.", replace="The cables and the line of the design.")

group("Where a value is from")
choice("kind_of_values", "What the values are", "user-defined", "kind", source="What somebody types is his own.")
choice("kind_of_curve", "Where the figures come from", "as in the file", "kind", source="What the file says.")


# ---------- what a project knows ----------

# the quantities that a project can hold: a tool that is opened in it begins with them
HELD = ("hub_height", "wind_height", "rotor_diameter", "rated_power", "rated_power_mw", "cut_out", "tip_height", "sound_power", "noise_limit", "flicker_hours", "flicker_minutes", "sun_year", "roughness_length",
        "work_height", "height_every_mast_measured", "capital_per_mw", "running_cost_per_mw", "link_cost", "currency", "latitude", "longitude", "elevation")


def _turbine(project) -> dict:
    """The turbine that is chosen in a project: the one its layout stands on while nothing about it has changed, else as the settings name it."""
    L = project.s.get("layout") or {}
    t = (project.result("layout") or {}).get("turbine")
    if isinstance(t, dict) and t.get("rated_kw") and t.get("hub_m") == L.get("hub_m") and t.get("rotor_m") == L.get("rotor_m"):
        return t
    try:
        t = project.turbine()
        return {"hub_m": t.hub_m, "rotor_m": t.rotor_m, "rated_kw": t.rated_kw, "cut_out": t.cut_out}
    except Exception:  # noqa: BLE001  (a turbine whose file is not here, or a size that no turbine has: what was typed)
        return {k: L.get(k) for k in ("hub_m", "rotor_m", "rated_kw")}


def known(project) -> dict:
    """{key of a quantity: its value} for what a project holds of them: its turbine, its place, its limits, its first costs."""
    s = project.s
    L, E, M = s.get("layout") or {}, s.get("environment") or {}, s.get("map") or {}
    t, C = _turbine(project), L.get("costs") or {}
    hub, rotor, kw = t.get("hub_m"), t.get("rotor_m"), t.get("rated_kw")
    out = {"hub_height": hub, "wind_height": hub, "rotor_diameter": rotor, "rated_power": kw, "rated_power_mw": round(float(kw) / 1000.0, 3) if kw else None, "cut_out": t.get("cut_out"),
           "tip_height": round(float(hub) + float(rotor) / 2.0, 1) if hub and rotor else None,
           "sound_power": E.get("sound_power_dba"), "noise_limit": E.get("noise_limit_dba"), "flicker_hours": E.get("flicker_hours_limit"), "flicker_minutes": E.get("flicker_minutes_limit"),
           "sun_year": E.get("year"), "roughness_length": M.get("z0_m"), "work_height": (s.get("data") or {}).get("work_height_m"), "height_every_mast_measured": M.get("masts_height_m"),
           "capital_per_mw": C.get("capex_per_mw"), "running_cost_per_mw": C.get("opex_per_mw_year"), "link_cost": C.get("link_per_m"), "currency": C.get("currency")}
    try:
        site = project.site(need_position=False)
        out.update(latitude=site.get("lat"), longitude=site.get("lon"), elevation=site.get("elevation_m"))
        out["height_every_mast_measured"] = out["height_every_mast_measured"] or (project.climate().get("height_m") if project.result("data") else None)      # the height it works from
    except Exception:  # noqa: BLE001, S110  (a project with no wind yet has no place to give)
        pass
    return {k: v for k, v in out.items() if v not in (None, "")}


def by_name(held: dict) -> dict:
    """{the name of an input: its value} of what a project knows, for the names that stand for one quantity alone."""
    return {n: held[keys[0]] for n, keys in NAMES.items() if len(keys) == 1 and "." not in n and keys[0] in held}
