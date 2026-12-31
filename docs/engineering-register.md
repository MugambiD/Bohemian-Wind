# Engineering register

What Bohemian Wind holds today, module by module: how it is done, what it rests on, what it leaves out, and how far it has been tested. The tables come from the program itself (`python tools/engineering_register.py`), and a test fails when this page falls behind.

> **[COMPLIANCE]** Developer screening tools. No result is an accredited or bankable assessment, and none is for financing decisions.

**Labels.** *Experimental*: works, with limited testing. *Calculation-verified*: checked against known answers, which proves the calculation and not that it fits a site. *Measurement-validated* and *Recommended*: held by nothing yet. A new model or tool enters as Experimental whatever its tests show, and a higher label is given, not claimed.

**Where to see tests against measurements:** [flow models](validation/flow-models.md), [wake models on operating farms](validation/wakes-operating-farms.md), [the whole chain on operating farms](validation/farm-energy.md), [public masts](validation/public-masts.md), [ways of carrying wind upwards](validation/extrapolation-methods.md), [ways of working out energy](validation/energy-methods.md), [long-term methods](validation/long-term-methods.md), [Zambia](validation/zambia-esmap.md), [all validation](validation.md).

**In all:** 74 tools and 57 models in 12 modules.

## Wind site prospecting

Is this place worth a closer look?

| Tool | What it does | Label |
|---|---|---|
| Site check from a boundary | What public sources show inside a boundary: wind indication, slope, buildings, roads, power lines, substations and protected areas, and what is not known. | Experimental |
| Several sites side by side | The same site check on every boundary of one file, in one table: land left, room, wind, homes, grid and what is not settled. Nothing is ranked. | Experimental |
| Wind at a place without a mast | The wind climate at a point from the Global Wind Atlas, or from a table of sectors: mean, rose, Weibull and shear. An indication, not a measurement. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| Met mast records **(default)** | Checked ten-minute records at the top measurement height: sector frequencies and Weibull fits. | The wind at the mast; carried elsewhere by a flow model. | Seconds to minutes. | An independent reproduction: public ESMAP mast records give the monthly mean the campaign's own report gives. ([page](validation.md)) | Calculation-verified |
| Global Wind Atlas at a point (no mast) | Mean wind speed and Weibull shape read from the atlas's grid point nearest the position; wind rose from reanalysis daily means. | The atlas is a model on a 250 m grid, not a measurement; the energy is given as a range and no exceedance level. | Seconds. | Atlas against two of the masts this program was tried on: within 1 % at one, 13 % high at the other. (the program's tests) | Experimental |
| Wind table (no mast) | One row per direction sector: frequency and Weibull A and k, or the mean speed. | Only as good as where the table came from; the energy is given as a range. | Seconds. | Reading checked; no evidence about any table's content. (the program's tests) | Experimental |

**Simplified:** Wind without a mast comes from the Global Wind Atlas: an indication, 13 % too high at one of two masts it was set against.

**Not there:** Mesoscale model runs of its own. No single score for a site: wind, land, grid and what is unknown are shown apart.

## Land and constraints

Where can turbines stand, and whose land is it?

| Tool | What it does | Label |
|---|---|---|
| [Land parcels and owners](methods/land-parcels.md) | Reads a parcel file with its owners and agreements, checks it for double claims and gaps, and says which turbines stand on whose land and what rent is due. | Experimental |
| [An owner leaves or joins](methods/owner-change.md) | Takes one or more landowners out of a project's layout, or adds them: the turbines lost, those that can be placed again, and a new layout, side by side, with energy, roads, homes, rent and cost; and what each owner is worth to the project. | Experimental |
| [Layouts on signed land](methods/owner-change.md) | The layout the signed land allows, the one with the land in negotiation, and the one with every parcel, side by side; and what the next signature would bring. | Experimental |
| Two baselines compared | The baseline of a site from the desk and the one checked in the field, or any two revisions, side by side: the features added, removed and changed, and the land and capacity each change takes or gives. | Experimental |
| Layouts and land side by side | Every kept layout of a project in one table: energy, wakes, homes affected, lengths, cost, and the ground its turbines stand on, in six states. | Experimental |
| Screening profiles | Named sets of screening values for a country, a project stage or a turbine class, each value said for what it is: an assumption, a rule, or your own. | Experimental |

**Simplified:** A parcel's rights are what your file says. Nothing is looked up in a land registry. The starting distances of the site baseline are provisional engineering assumptions, not any country's rules.

**Not there:** The distances of any national rule: a screening profile of your own can hold them, each with its clause. Legal title and land agreements. The rights in a parcel file are your record, not a title search.

## Measurement campaign design

Where should the mast go, and what must it carry?

| Tool | What it does | Label |
|---|---|---|
| Where to put the mast | Candidate mast positions compared by how well each would speak for the turbines, and a field checklist for the installation. | Experimental |

**Simplified:** Candidate positions are compared by the ground they stand for, not by access, permits or a mast's own structure.

**Not there:** Mast and foundation design. The mast's structural design and the installation itself.

## Measurement analysis and monitoring

What did the mast really record, and is it typical?

| Tool | What it does | Label |
|---|---|---|
| [Mast analysis](methods/exclusions.md) | Check a mast's logger files and describe the wind that was measured. No project needed. | Calculation-verified |
| Instrument diagnostics (learned check) | Each anemometer set against what the others say it should read: finds a cup that drags or ices while its numbers still look plausible. Optional and offline; it suggests, it never changes the data. | Experimental |
| [Sensor health](methods/sensor-health.md) | Sets each cup and vane against its companions: where the mast shades a cup, when one stepped or wore, a vane that slipped, dropouts, copied records and the logger's clock. It recommends and drafts; it changes nothing. | Experimental |
| [Instrument watch](methods/instrument-watch.md) | Goes through the logger files as they came in and says what a daily check of the mast would have reported, and when: a cup that is dead or silent, does not fit the other heights, drops out now and then or reads low against its twin, a vane that turned or stood still. It suggests, it never changes the data. | Experimental |
| [Gaps in the record](methods/gap-filling.md) | Rebuilds the gaps of a cup from the other cups of the mast, and says first how well that works on this very mast: it hides stretches of the record, rebuilds them five ways and shows the error of each. The measured record is never changed, every rebuilt record is marked, and data recovery counts measured records only. | Experimental |
| [Uncertainty of the measured wind speed](methods/sensor-uncertainty.md) | A budget for every cup and every height: calibration, behaviour in real wind, mounting, logger, change since calibration and missing records, each with its source, from your certificates where you give them. | Experimental |
| [Wind profile and climate of a mast](methods/wind-profiles.md) | Shear and roughness by direction, month, hour, day and night and wind speed, veer, the wind over your rotor, turbulence, air density, and how much of a year the record covers. | Experimental |
| Rights register for measurement data | Record whose each set of measurement data is and what its owner agreed to, and check what a data folder or a project's data may be used for. Kept on this computer only. | Experimental |
| [Long-term methods and references compared](methods/measure-correlate-predict.md) | Carries a mast's campaign to the long term in up to eleven ways with one or more references, tests each on weeks and seasons it has not seen, and says which one the measurements support and why. No correction can win. It never changes a project's own correction. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| Monthly index against a reanalysis **(default)** | The mast's monthly means set against the reference's, month by month; the factor is the reference's long-term mean over its mean in the measured months. | The reference must follow the mast: below a monthly r squared of 0.8 the factor is shown and not applied. | Seconds; a download of a few hundred kB. | An independent reproduction, not a validation: eight public masts against the campaign's own report (docs/validation/zambia-esmap.md). ([page](validation.md)) | Calculation-verified |
| Gradient boosting (learned) | Decision trees fitted one after another to speed, direction and hour of the day of the references (scikit-learn). | Freely shaped: it can follow what is there and what is chance alike. It knows no wind above the strongest it was shown. The scatter given back is measured on weeks it did not see. Refuses: without scikit-learn, below 180 shared days, or when a reference runs against the mast. | Seconds a fit; about a minute with every test. | None on record. (the program's tests) | Experimental |
| Linear regression by direction (measure, correlate, predict) | One regression for every 30 degrees of the reference's direction, scatter given back. | The reference's direction tells which way the wind crosses the site. A sector below 200 hours takes the line of all directions. Refuses: below 180 shared days, without the reference's direction, when no sector has 200 hours, or when the reference runs against the mast. | Seconds. | None on record. (the program's tests) | Experimental |
| Linear regression, scatter given back (measure, correlate, predict) | Ordinary least squares on the shared hours; the residuals are given back so that the distribution keeps its width. | One straight line serves every direction and season; the scatter of an hour does not hang on the hour before. Refuses: below 90 shared days, or when the reference runs against the mast. | Seconds. | Intercept and slope agree with statsmodels 0.15.0 and brightwind 2.8.0 to ten figures. The regression only: not the scatter given back. (`tests/test_measure_correlate_predict.py`) | Experimental |
| Matrix (speed and direction together) (measure, correlate, predict) | For each class of reference speed (1 m/s) and direction (30 degrees), the mast hours that went with it are drawn, speed and direction of the same hour. | What the mast did in a class during the campaign is what it does in that class in other years. A class below 20 hours takes its whole speed class, then the regression line. Refuses: below 180 shared days, without the reference's direction, or when the reference runs against the mast. | Seconds. | None on record. (the program's tests) | Experimental |
| Quantile mapping (measure, correlate, predict) | Each percentile of the reference becomes the same percentile of the mast. | An hour that is windy for the reference is as windy, in rank, for the mast. Beyond the 1st and 99th percentile the last ratio is kept. Refuses: below 90 shared days, or when the reference runs against the mast. | Seconds. | None on record. (the program's tests) | Experimental |
| Regression on several references (measure, correlate, predict) | One least squares regression on all the references together, scatter given back. | Each reference adds something the others do not hold. References that say almost the same make its weights loose, and one may come out negative. Refuses: with one reference, below 90 shared days, or when a reference runs against the mast. | Seconds. | The weights agree with statsmodels 0.15.0 to ten figures. The regression only: not the scatter given back. (`tests/test_measure_correlate_predict.py`) | Experimental |
| Total least squares (measure, correlate, predict) | The line with the least distance square to itself, for noise in both series. | Mast and reference carry the same noise. No scatter is given back. Where the two follow each other loosely, its line turns steep and the result runs away. Refuses: below 90 shared days, or when the reference runs against the mast. | Seconds. | Intercept and slope agree with SciPy's orthogonal distance regression to seven figures and with brightwind 2.8.0 to four (its search stops earlier). The line only. (`tests/test_measure_correlate_predict.py`) | Experimental |
| Variance ratio (measure, correlate, predict) | A line that gives the reference the mast's mean and the mast's spread. | The two distributions have the same shape once centred and scaled. Refuses: below 90 shared days, or when the reference runs against the mast. | Seconds. | None on record. (the program's tests) | Experimental |
| Variance ratio by direction (measure, correlate, predict) | One variance ratio for every 30 degrees of the reference's direction. | As the variance ratio, in each direction. A sector below 200 hours takes the line of all directions. Refuses: below 180 shared days, without the reference's direction, when no sector has 200 hours, or when the reference runs against the mast. | Seconds. | None on record. (the program's tests) | Experimental |
| Weibull scale (measure, correlate, predict) | A Weibull distribution fitted to both; the mast's scale and shape change in the proportion the reference's do. | Both winds follow a Weibull distribution, and its scale and shape move together at mast and reference. Refuses: below 90 shared days, when the reference runs against the mast, or when no Weibull distribution fits. | Seconds. | None on record. (the program's tests) | Experimental |
| Gaps rebuilt from the other cups of the mast | One factor, a straight line, a factor by sector and part of the day, least squares on all cups, or the mean of the most similar records: each tested on hidden stretches of the same mast. | The other cups were right while the gap lasted, and the wind profile was one the mast has seen. Icing or a shaded sector breaks that. Records in which a cup reads a small part of its neighbours for an hour or more teach nothing. | Up to a minute or two for each height. | Hidden stretches of the user's own mast, in every run, with the same cups silent as in the real gaps. Invented masts with known answers (tests/test_gap_filling.py). ([page](methods/gap-filling.md)) | Experimental |
| Sensor health: shadow, steps, wear and slipped vanes from the records | Ratios of cup pairs by direction and by week, differences of vanes by week, steps by the standard normal homogeneity test with a significance simulated for each series, slopes by Sen's estimator. | Two cups share the same wind outside the mast's shadow. A fault common to both is not seen. Which cup changed is named only when a third cup sides with one of them at 20 to 1. | Seconds. | Planted faults on invented masts (tests/test_sensors.py) and planted in the records of public masts (docs/methods/sensor-health.md). ([page](methods/sensor-health.md)) | Experimental |
| Uncertainty budget of the cups | Calibration, accuracy class, mounting, logger, change since calibration and gaps, added as independent errors; for two cups with a stated correlation for each source. | Generic values stand in for what is not given and are marked. The correlations between two cups are this program's working values. The step to energy is not in it. | Seconds. | The accuracy-class term against NRG Systems' published 0.168 m/s for class 2.4 at 4 m/s, the mast's grip against the distances the IEA's Recommended Practice 11 gives for 1 % and 0.5 %, the sum against its total for a poor installation, two cups against the square root of two of the Wind Resource Assessment Handbook, and the gap test against a direct simulation. (`tests/test_sensor_uncertainty.py`) | Experimental |
| Which of two heights is wrong, told by a third | Two heights whose ratio no wind profile gives cannot both be right. The one that agreed with the other cups less than half as often over the day before is named, or the one they spoke against in the last hour. | Most cups of the mast are right. Where most of them are wrong, a healthy one can be named. Two cups at one height that freeze together pass. | Seconds. | Planted faults on invented masts (tests/test_which_cup_is_wrong.py, tests/test_a_cup_against_the_other_heights.py). Its limits were chosen on public masts whose faults no engineer has confirmed yet. In the check of the mast data it moved a mean on 4 of 37 public masts. ([page](methods/instrument-watch.md)) | Experimental |
| Wind profile and climate descriptors | Power-law exponent and roughness length by class from ratios of means, least-squares exponent of every record, veer of two vanes, rotor-equivalent speed of a power-law profile, turbulence by speed and sector, coverage of the year. | One exponent holds over the rotor. The wind above the top sensor is carried there, not measured. A constant offset between two vanes cannot be told from veer. | Seconds. | Exact profiles returned to their own exponent and roughness length; the rotor-equivalent speed against the closed form for a linear profile; the fit against numpy's own; day length against the almanac; planted classes and veer recovered. (`tests/test_profiles.py`) | Experimental |
| Instrument diagnostics: each cup against the others | A straight-line relation between every pair of anemometers, learned from the mast's own records by medians; stretches well off it are suggested for a look. | Suggests, never removes. With two cups it cannot say which is wrong. Honest differences between heights (a low-level jet, a wake) can be suggested too. | Seconds. | Planted faults in invented masts against two baselines (the tool's own example prints the count). No test on real measurements yet. (the program's tests) | Experimental |
| Pair checks: a cup against its twin, a vane against the other | The ratio of two cups at one height and the difference of two vanes, against what was usual for them before that week (medians by wind direction). | A fault that both twins share, or that was there from the first day, is not seen. Of a pair the lower cup is named, which need not be the faulty one. | Seconds. | Planted faults on invented masts (tests/test_pair_checks.py). Not yet tested on faults that an engineer confirmed. ([page](methods/instrument-watch.md)) | Experimental |

**Simplified:** Shadow of the mast: the cup out of the wake is used by direction. No speed-up at the side of the mast is corrected. Vertical extrapolation: one shear exponent by default. Twelve other ways were tried on 47 public masts, and none was shown to be better. LiDAR files are read as wind at heights. No correction for hills is applied.

**Not there:** Raw SymphoniePRO and Symphonie files without the maker's own free reader. Correction of LiDAR in complex terrain. Calibration of the instruments.

## Wind flow modelling

How does the wind change across the site?

| Tool | What it does | Label |
|---|---|---|
| Every model on this site | Each wind flow model that can run here and each wake model, side by side on the project: wind, energy, runtime and evidence label. Nothing is ranked. | shows labels of the models it compares |
| Compare two wind maps | Set two flow methods, or two settings of one, against each other on a project's terrain: where they agree and where they part. | shows labels of the models it compares |
| [Test the flow models on your masts](methods/wind-flow.md) | Each mast predicts the others with every flow model, on the records they share: errors in the mean wind, in its cube and by direction, beside the wind carried unchanged. | Experimental |
| Several masts on one site | Two, three or more masts joined and combined in one wind map: each foretells the others, and the wind at every turbine from all of them stands beside that from the project's own mast alone. | Experimental |
| [Land cover and roughness](methods/wind-flow.md) | What covers the ground round a site, how rough it is, and what that does to the wind at hub height, by direction. Gives the wind map its roughness. | Experimental |
| [CFD: does the size of the cells matter?](methods/wind-flow.md) | One wind direction of a project solved on two or three cell sizes, and what that says about the CFD wind map: how much of it is the site and how much the mesh. | Experimental |
| [CFD: solvers on this computer](methods/wind-flow.md) | How many wind directions a CFD run solves at a time on this computer: tried with 1, 2, 4 and 8 solvers for a few minutes, or set by you. More at a time is faster only up to a point, and beyond it the whole computer slows down. | measures this computer's speed: no engineering result |
| [Where the wind map can be trusted](methods/wind-flow.md) | The uncertainty of carrying the mast's wind to every point of the map, the class of the terrain, what it means for each turbine, and where one more mast would help most. | Experimental |
| Correct a wind map with masts | Compare the Global Wind Atlas, or any wind map, with masts' long-term means; correct it two ways and test each by predicting every mast from the others. The map as given is kept beside the corrected ones. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| Own linear flow model (terrain speed-up) **(default)** | Linear theory of flow over low hills (Jackson and Hunt, 1975), solved per wind direction sector on the terrain grid. | Terrain only, neutral air, gentle slopes: not valid where the ground is steeper than about 30 % (17 degrees). | Seconds on a laptop. | Between the turbines of three operating farms its error was 13 to 41 % smaller than taking the wind as the same everywhere, one of them held out. Askervein hill: 0.85 against 0.88 measured on the top, wrong behind the hill. Between masts 5 to 14 km apart it helps with the mean wind and not with its energy (docs/validation/flow-models.md). It knows only the terrain of the map. ([page](validation/flow-models.md)) | Experimental |
| CFD with OpenFOAM (steady RANS) | Steady Reynolds-averaged Navier-Stokes, k-epsilon, neutral surface layer, one run per wind direction sector. | Terrain only; no forest canopy, stability or Coriolis turning. A screening run, not a flow study. | Hours of computing; several GB of memory. | Invented hills with known behaviour. Askervein hill: the shelter behind it right, the top too weak (0.66 against 0.88) and not because of the cells. Between the turbines of two farms on rounded hills, six directions: 3.6 % off, no better than the linear model (docs/validation/flow-models.md). ([page](validation/flow-models.md)) | Experimental |
| Global Wind Atlas pattern scaled to the reference | The atlas value at each cell over the atlas value at the reference point; the same ratio for every direction. | Not a flow model: it repeats the atlas's own pattern, made with a linear model on cells of about 250 m. | Seconds. | Unit and coordinate checks. Between the turbines of three operating farms its error was 16 to 24 % smaller than taking the wind as the same everywhere; between masts 5 to 14 km apart it was best for the energy and worst for the mean (docs/validation/flow-models.md). ([page](validation/flow-models.md)) | Experimental |
| Own linear flow model tied to several masts | The linear model from each mast, corrected by the wind each measured against the main one on shared records, sector by sector, and joined with weights 1/distance. | As the linear model between the masts. A mast that measures wrong pulls the map round it. The model's error at the masts' height is taken to be the same at hub height. | Seconds on a laptop. | Passes through every mast. With the turbines of a held-out hilly farm as masts, two joined were 7.5 % closer than the nearer one alone (mark of 10 % missed), three were 10 % closer (docs/validation/flow-models.md). ([page](validation/flow-models.md)) | Experimental |
| Own linear flow model with a land-cover roughness map | The terrain speed-up of the linear model, times the effect of roughness that changes upwind: internal boundary layers ring by ring in each wind sector, relaxing to the geostrophic drag law (Troen and Petersen, 1989; Sempreviva and others, 1990). | Neutral air, gentle slopes, one roughness length for each land-cover class. Trees have a height only where a map of tree heights is given; no stability or obstacles. | Under a minute on a laptop. | Hand-worked single changes, uniform ground and the far limit (the program's tests). Between the turbines of three operating farms its error was 19 to 38 % smaller than taking the wind as the same everywhere: better than the linear model at one farm, worse at the held-out one. Tree heights changed that by less than 5 % either way. Land cover does not foretell the shear a mast measures (docs/validation/flow-models.md). ([page](validation/flow-models.md)) | Experimental |
| Own linear flow model with the terrain far around | The same linear theory, solved on two grids that add up: the broad terrain out to 30 km or more, and the detail of the map. | As the linear model: terrain only, neutral air, gentle slopes. It no longer depends on where the map ends. | Seconds on a laptop. | Within 0.4 % of one fine grid over the whole wide area, where the linear model cut off at the map's edge differs by 1 to 27 % (docs/validation/flow-models.md). Between the turbines of three operating farms it does as the linear model does. ([page](validation/flow-models.md)) | Experimental |
| WindNinja (mass-conserving, outside program) | A uniform wind changed as little as possible so that mass is conserved over the terrain (Forthofer and others, 2014), one run per wind direction. | Neutral air; no momentum, so no separation behind ridges; made for wind near the ground. | About a minute for twelve directions. | Flat ground gives the reference wind everywhere. Between the turbines of two hilly farms its error was 11 and 31 % smaller than taking the wind as the same everywhere; far too weak on the top of the Askervein hill (docs/validation/flow-models.md). ([page](validation/flow-models.md)) | Experimental |
| Distance-weighted from the masts | Each mast's own ratio weighted by the inverse square of the distance, fading to the one factor far from every mast (the nearest mast and the one factor weigh the same at 25 km). | The map's error changes smoothly with distance and not with the terrain between masts; as for one factor otherwise. | Seconds. | Tested on each use by leaving each mast out; no test on record beyond that. (the program's tests) | Experimental |
| One factor from the masts | The median, over the masts, of the measured long-term mean over the map's value there, applied to the whole map. | The map's error is the same everywhere; each mast's mean is long-term and right; the ratio at a mast's height holds at the map's height. | Seconds. | Tested on each use by leaving each mast out; no test on record beyond that. (the program's tests) | Experimental |

**Simplified:** Neutral air everywhere. Night and day, sea breezes and valley winds are not modelled. A forest is a rough surface, with the height of its trees if you ask for it. The wind inside and just above it is not modelled. CFD: steady flow, k-epsilon, no stability, no turning with height. Too weak on the top of a measured hill.

**Not there:** Stability, forest canopy and obstacles. Coupling to a weather model. A held-out test of CFD: between the turbines of two farms seen before it did as well as the linear map, and no better. An independent flow study, which steep ground needs.

## Micrositing and energy

How many turbines, where, and how much energy?

| Tool | What it does | Label |
|---|---|---|
| [Search for a better layout](methods/layout-search.md) | Looks for turbine positions with the most energy, the most turbines, the least wake loss, the lowest cost of energy, the greatest value, the shortest roads or the least noise at homes, or for the layouts between two or three of these. | Experimental |
| [How many turbines are worth it](methods/layout-search.md) | The best layout found for each number of turbines, and what each further turbine adds once the best places are taken and the wakes grow. | Experimental |
| [What each turbine brings](methods/turbine-worth.md) | The farm with and without each of its turbines: the energy it really adds, the road and cable only it needs, and what each MWh of it costs on your own costs. | Experimental |
| [Positions and quiet modes together](methods/layout-search.md) | Looks for positions that keep every home within the noise limit, by their place alone and by letting some turbines run quieter, and says which gives more energy. | Experimental |
| [Turbine library](methods/turbines.md) | The turbines kept on this computer and the public reference turbines: search them, open one, set two versions side by side, export one. | Experimental |
| [Bring in a turbine file](methods/turbines.md) | Read a turbine from CSV, Excel, WAsP .wtg, JSON or YAML, see its curves checked against physics, and keep it in the library on this computer. | Experimental |
| [Turbines side by side at a site](methods/turbines.md) | Several turbines on one wind climate and in the site's air: gross energy, capacity factor, specific power. In the order you give, never ranked. | Experimental |
| [Power curve in the site's air](methods/air-density-power-curve.md) | Carry a turbine's curve to the air density of the site, by the maker's tables or by scaling, and see what each way makes of a year's energy. | Experimental |
| [Operating modes, storm stops and hot air](methods/operating-modes.md) | What a turbine loses to quiet modes, stops for wildlife, waiting after a storm and hot air, record by record from the mast's own time series. | Experimental |
| [Site beside the turbine's design class](methods/turbine-suitability.md) | Set a site beside the limits of a turbine's design class, item by item: 50-year wind, gust, turbulence with and without wakes, shear, inflow angle, air. Never an overall verdict. | Experimental |
| Compare two wake models | A second opinion on a layout's wake loss: two wake models on the same wind and layout. FLORIS and FOXES, two other engines, can be chosen where they are installed. | Experimental |
| [What the wake loss rests on](methods/wake-study.md) | A layout's wakes taken apart: other wind farms nearby, wind direction, turbulence, how overlapping wakes add up, blockage, and turbines stopped for some directions. | Experimental |
| [Losses of the wind farm](methods/losses.md) | Every loss in one table that says what is calculated, measured, assumed or not considered, refuses a loss counted twice, and works out the ones that follow the hours. | Experimental |
| [Uncertainty and exceedance levels](methods/uncertainty.md) | The P50, P75, P90, P95 and P99 of one year, of several and of the long-term mean, from a table of uncertainties you can change and link, worked out in two ways. | Experimental |
| [Output by month, hour and direction](methods/production-tables.md) | A layout's output by month and hour of the day, month by month with its range, and by wind direction, for the farm and for every turbine. Every table adds up to the energy. | Experimental |
| [Fitted wind against the records](methods/energy-methods.md) | The yearly energy of one turbine from a mast's records, with a fitted distribution and record by record: how far they are apart, and why. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| Niayifar and Porte-Agel (2016) Gaussian wake **(default)** | Gaussian wake deficit whose growth follows the turbulence, which the wakes themselves add to. | Flat-terrain wake physics laid over each turbine's own wind. | Seconds for tens of turbines. | Single-wake and row cases with known answers, and the three models against each other (docs/validation.md). Three operating farms: the default passed its mark on gentle ground and missed it in hills; with the wind map its error behind another turbine in hills is 43 % smaller than alone (docs/validation/wakes-operating-farms.md). ([page](validation.md)) | Calculation-verified |
| FLORIS empirical Gaussian wake | FLORIS velocity model 'empirical_gauss', run by NREL's FLORIS on the layout with one wind for the whole farm. | The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second energy estimate. | Seconds for tens of turbines. | Compared with PyWake on a row of turbines (same Jensen wake: the two agree closely). (the program's tests) | Experimental |
| FLORIS Gaussian wake (Bastankhah and Porte-Agel; Niayifar turbulence) | FLORIS velocity model 'gauss', run by NREL's FLORIS on the layout with one wind for the whole farm. | The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second energy estimate. | Seconds for tens of turbines. | Compared with PyWake on a row of turbines (same Jensen wake: the two agree closely). (the program's tests) | Experimental |
| FLORIS Jensen top-hat wake | FLORIS velocity model 'jensen', run by NREL's FLORIS on the layout with one wind for the whole farm. | The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second energy estimate. | Seconds for tens of turbines. | Compared with PyWake on a row of turbines (same Jensen wake: the two agree closely). (the program's tests) | Experimental |
| FLORIS TurbOPark | FLORIS velocity model 'turbopark', run by NREL's FLORIS on the layout with one wind for the whole farm. | The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second energy estimate. | Seconds for tens of turbines. | Compared with PyWake on a row of turbines (same Jensen wake: the two agree closely). (the program's tests) | Experimental |
| FOXES Gaussian wake (Bastankhah; growth from the ambient turbulence) | FOXES wake model 'Bastankhah2014_quadratic_ambk0_0.004_ambk1_0.38', run by Fraunhofer IWES's FOXES on the layout with one wind for the whole farm. | The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second energy estimate. No wake-added turbulence. | Seconds for tens of turbines. | Run beside PyWake and FLORIS on the same row of turbines in the program's tests; no measurement test. (the program's tests) | Experimental |
| FOXES Jensen top-hat wake | FOXES wake model 'Jensen_quadratic_k0075', run by Fraunhofer IWES's FOXES on the layout with one wind for the whole farm. | The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second energy estimate. No wake-added turbulence. | Seconds for tens of turbines. | Run beside PyWake and FLORIS on the same row of turbines in the program's tests; no measurement test. (the program's tests) | Experimental |
| Jensen (1983) top-hat wake, k = 0.075 | Top-hat wake that widens linearly with distance. | A fixed wake decay; the classic onshore value. | Seconds for tens of turbines. | Single-wake and row cases with known answers, and the three models against each other (docs/validation.md). Three operating farms: the default passed its mark on gentle ground and missed it in hills; with the wind map its error behind another turbine in hills is 43 % smaller than alone (docs/validation/wakes-operating-farms.md). ([page](validation.md)) | Calculation-verified |
| Nygaard et al. (2022) TurbOPark | Gaussian wake with turbulence-driven expansion, made for large farms. | Calibrated on offshore farms; onshore it tends to give the largest losses of the three. | Seconds for tens of turbines. | Single-wake and row cases with known answers, and the three models against each other (docs/validation.md). Three operating farms: the default passed its mark on gentle ground and missed it in hills; with the wind map its error behind another turbine in hills is 43 % smaller than alone (docs/validation/wakes-operating-farms.md). ([page](validation.md)) | Calculation-verified |
| Power curve in the site's air: wind speed scaling **(default)** | A maker's table is read between two densities where there are two; else every wind speed of the table is moved by the cube root of the density ratio and the power is kept (pitch-regulated), or the power goes with density (stall-regulated). | The power depends on density x speed cubed alone. Turbulence, shear and the turbine's own control at low density are left out. | At once. | A curve that depends on density x speed cubed alone, for which the answer is exact, and PyWake's own density scaling. ([page](methods/air-density-power-curve.md)) | Experimental |
| Power curve in the site's air: larger exponent near rated (Svenningsen 2010) | As the wind speed scaling, with the exponent rising from 1/3 at 7.5 m/s to 2/3 at 12.5 m/s. | The two wind speeds were chosen for turbines rated at 12 to 13 m/s. It is not always closer to a maker's own tables than the plain scaling. | At once. | The published exponents at and between the two wind speeds, by hand. ([page](methods/air-density-power-curve.md)) | Experimental |
| Site figures beside the limits of a design class **(default)** | The 50-year wind from independent storms (Cook 1982, Harris 1999), representative turbulence by wind speed, effective turbulence after Frandsen, shear, inflow angle, density and temperature, each beside the limits of IEC 61400-1 classes or limits typed by the user. | Storms are alike and independent, and their squared speeds fall off exponentially; the standard deviation of the wind does not change with height; one kind of turbine. No loads are worked out. | Seconds. | Each formula against scipy, PyWake or a hand calculation (docs/methods/turbine-suitability.md); the 50-year wind has no measurement to be checked against. ([page](methods/turbine-suitability.md)) | Experimental |
| Best cells first, then swaps **(default)** | The windiest cell first, then the windiest that keeps the spacing; the most-waked turbines are then tried elsewhere and moved when the energy of the farm rises. | Every turbine starts at its windiest free cell; few swaps are tried. | Seconds. | Set against the search with several starts on two public sites, 10 to 30 turbines: its layouts give 0.4 to 1.6 % less energy by the same wind map and wakes. ([page](methods/layout-search.md)) | Experimental |
| Fast wind-farm model of the search | One wake of the chosen wake model, worked out once and read from a table; the energy of each turbine from the site's own wind distribution, every 2 degrees of wind direction. | The turbulence that wakes add is left out. It only ranks layouts: the full wake model gives every figure shown. | Half a millisecond a layout of ten turbines. | Within 0.6 % of the full model's energy for twelve turbines, and within 0.3 % of the same difference from layout to layout, for each of the three wake models (docs/methods/layout-search.md). ([page](methods/layout-search.md)) | Experimental |
| Search with several starts (simulated annealing) | Several starting layouts, each changed by thousands of small moves; worse ones are accepted less and less often. The best of every start is worked out again with the full wake model, and the best of those is given. | The rules, the wind map and the costs are taken as given. The search does not prove that no better layout exists. | Seconds to a few minutes. | Finds the true best of every combination in cases small enough to try them all; gives the same layout for the same seed; never breaks a planted rule (docs/methods/layout-search.md). Whether the energy gained is real rests on the wind map. ([page](methods/layout-search.md)) | Experimental |
| Preview by ratio with a top-hat wake | The last completed run's figure for each turbine, multiplied by the change a simple top-hat wake model (Jensen 1983, k = 0.075) and the existing wind map give between the old and the new positions. | One thrust value for each sector; top-hat wakes with k = 0.075 added in quadrature; other losses unchanged; zones, setbacks and the boundary not applied. | Milliseconds on an ordinary laptop. | Unmoved turbines give the completed run's figures exactly; a turbine moved into another's wake loses energy and one moved out gains (the program's tests). Not compared with measurements. (the program's tests) | Experimental |

**Simplified:** The search for a layout rests on the same wind map and wake model as the placement it is set against. Generic turbines unless you bring your own curves. Wakes are not bent by hills or by the turning of the wind. Blockage is shown apart, by two models that nobody agrees on, and is in no energy figure. Most losses and uncertainties start as assumptions. The program says which. Suitability sets a site beside a design class, item by item. It is no load calculation.

**Not there:** Loads, fatigue and site-specific certification. Wakes of large farms over tens of kilometres. Loads and the maker's own site suitability check. No maker's curve comes with the program: you bring in your own.

## Environmental and social screening

What is there, what does it rule out, and who says so?

| Tool | What it does | Label |
|---|---|---|
| [Baseline assessment: what is there, and what it rules out](methods/baseline-assessment.md) | From a boundary or a baseline file, with open data if you ask for it: every constraint of the site with the land it takes, the land left, the distances somebody has stated, and what nobody has checked. | Experimental |
| Noise at homes | The noise level at every home from turbine positions alone. No mast, wind map or project needed. | Calculation-verified |
| [Noise at homes in octave bands](methods/noise-bands.md) | The noise level at every home, band by band from 63 Hz to 8 kHz, by a named method (UK, Germany, Denmark, New Zealand, ISO 1996 and 2024, CNOSSOS-EU), with the others beside it. | Experimental |
| Shadow flicker at homes | Worst-case shadow flicker at every home from turbine positions alone. No mast, wind map or project needed. | Calculation-verified |
| [Where the turbines can be seen](methods/visibility.md) | A map of how many hubs and blade tips are in view from every place round the farm, on the terrain and the curve of the earth, with neighbouring farms, and what is seen from the viewpoints you name. | Experimental |
| [Restrictions register](methods/restrictions-register.md) | Every restriction the project has recorded, by domain: what is limited, by what rule, who set it and on which paper, with what is not known, disputed or past its date. | Experimental |
| [Noise limits, neighbours and quiet modes](methods/noise-receptors.md) | Every home against limits by wind speed and time of day, with neighbouring farms added, what each turbine contributes, and the quieter modes that would keep every home within its limit. | Experimental |
| [Shadow flicker stops and neighbours](methods/flicker-schedule.md) | Shadow flicker with neighbouring farms added and windows that face one way, the hours to expect, and a calendar of stops, by turbine, date and clock time, that keeps every home within your limits. | Experimental |
| [Stops for wildlife: time and energy](methods/wildlife-stops.md) | A timetable of stops from rules you type (months, hours round sunset and sunrise, low wind, warm air, no rain) and the share of the time and energy it takes, hour by hour. | Experimental |
| [All stops and quiet modes on one clock](methods/stops-on-one-clock.md) | The stops for wildlife, the calendar of flicker stops, the plan of quiet modes and the operating rules of the register together, in steps of minutes, each step counted once. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| ISO 9613-2 general method at 500 Hz **(default)** | Geometric spreading, air absorption and the alternative ground attenuation, A-weighted at 500 Hz, summed over the turbines. | Downwind propagation; one frequency; terrain screening ignored unless the IOA Good Practice Guide corrections are chosen. | Seconds, also for tens of thousands of homes. | Cases with hand-calculated answers, the terrain corrections included (docs/validation.md). ([page](validation.md)) | Calculation-verified |
| ISO 9613-2 in octave bands, 63 Hz to 8 kHz | Spreading, air absorption from temperature, humidity and pressure, ground effect by band in three stretches, hills as thin edges; summed over bands and turbines. Named ways of applying it: UK guide 2013, German interim method 2015, Danish order, NZS 6808 as applied in Australia, ISO 1996 and 2024; and CNOSSOS-EU beside them. | Downwind propagation; a point source at the hub; no trees, buildings or reflections; the generic spectrum comes from turbines up to 2 MW. | Seconds for hundreds of homes. | The published test cases T01 to T04, T06 and T08 of ISO/TR 17534-3, every band within 0.05 dB; TC01 to TC07 of ISO/TR 17534-4 for CNOSSOS-EU, within 0.02 dB; PyWake's own ISO 9613-2 on flat ground; the air table of the standard. ([page](methods/noise-bands.md)) | Experimental |
| Astronomical worst-case shadow flicker **(default)** | The sun's position every minute of a year; a minute counts when the line from the window to the sun passes through the rotor disc. | Worst case: clear sky, rotor always turning and facing the home, no obstacle; the sun as a point. Hills hide the sun only if chosen. | Seconds to a minute. | Geometry cases with known answers (docs/validation.md). ([page](validation.md)) | Calculation-verified |

**Simplified:** The desk baseline knows what OpenStreetMap holds. In rural areas many homes, paths, wells and graves are not on it: "none mapped" is never read as none. Noise from generic sound power unless you type the maker's. Flicker is the worst case unless sunshine shares are given. What a home hears or sees has not been set against measurements.

**Not there:** An environmental impact assessment: the baseline assessment is a screening record. Photomontages, radar and telecom studies, bird collision models. The environmental and social studies a permit asks for.

## Preliminary civil and electrical works

How much road, cable and line would it take?

| Tool | What it does | Label |
|---|---|---|
| From the layout to its cost in one go | Roads, earthworks, foundations, cables, the line to the grid and your own costs, one after the other from a project's layout, each handing its files to the next. | Experimental |
| Road, cable and grid line lengths | The length of cables and roads between the turbines, or from a central substation to each of them, and of the line to the connection point: as the crow flies, and routed over the ground. | Experimental |
| [Access roads over the terrain](methods/access-roads.md) | Roads to every turbine with a limit on the gradient along the road, room for long blades on bends, streams counted and existing roads used again: lengths, profiles, curves, and where no road fits and why. | Experimental |
| [Earthworks of roads and crane pads](methods/earthworks.md) | Cut, fill and topsoil of the access roads and of a crane pad at every turbine, balanced where the ground allows, with the band the error of the public heights gives. | Experimental |
| [Foundation size and hard positions](methods/foundations.md) | The size, concrete and steel of a round gravity foundation from the turbine's loads and your soil, and each position classed by its slope, its road and its access gradient. | Experimental |
| [Civil works: quantities and your rates](methods/civil-quantities.md) | The bill of quantities of roads, crane pads, foundations and stream crossings, times the rates you type, with a contingency. The program holds no price list. | Experimental |
| [Cables from the turbines to the substation](methods/collector-network.md) | The collector cables as a shortest tree, as branches and as strings: each stretch sized, with losses at full load and over the year, voltage change, reactive power and lengths, side by side. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| Access roads by least effort over cells and headings | Dijkstra's search over 32 headings, the gradient judged along the direction of travel, curves of a least radius and hairpins; then a level line of least cut and fill. | Public 30 m terrain smoothed over two cells; one vehicle; junctions, soil, drainage design and land boundaries left out. | Seconds to a minute. | Planes and hills whose answer is known: the climb on a plane came out 19 to 27 % longer than the least possible. No built road to compare with. ([page](methods/access-roads.md)) | Experimental |
| Cut and fill by sections and by a fine grid | Roads: areas of the section on sloping ground, the prismoidal rule between stations, a level line that balances cut and fill within the gradient limit. Pads: the level and direction that move the least soil. The sum is repeated on terrain with its published random error. | One soil for the whole site; no rock, groundwater, drainage or stability; nothing smaller than a terrain cell. | Seconds to a minute. | Shapes worked by hand, within 1 %. On public 30 m terrain the height error alone multiplies the volume of a gentle site. No built earthwork to compare with. ([page](methods/earthworks.md)) | Experimental |
| Round gravity foundation, checked as a rigid body | Overturning, eccentricity, pressure over Meyerhof's effective area against a typed pressure or his bearing capacity formula, and sliding; the least diameter that passes. | A rigid round slab on one level soil; static loads. No fatigue, reinforcement, settlement, stiffness or earthquake. The rough rule for the loads is not verified. | Instant. | The checks against a published worked example (Demirci, 2023: 2 MW turbine, 19 m base) and Meyerhof's published factors. The loads of the rough rule are not part of it. ([page](methods/foundations.md)) | Experimental |

**Simplified:** Terrain of 30 m cells cannot price earthworks: its height error alone multiplies the volume on gentle ground. One soil for the whole site. Roads are not set against built ones.

**Not there:** Geotechnics, drainage and pavement design. Structural design of foundations. Detailed road, foundation and electrical design.

## Grid, storage and offtake

Who takes the energy, and when?

| Tool | What it does | Label |
|---|---|---|
| Generation against demand | A year of hourly generation set against a demand profile: what the site uses itself, exports, curtails under an export limit, and imports. | Experimental |
| Battery beside the wind farm | A battery hour by hour against a demand or an export limit: energy given back, imports and curtailment with and without it, and other sizes side by side. | Experimental |
| [Substation and line to the grid](methods/grid-connection.md) | Connections side by side: transformers, line, what each can carry, losses and energy delivered over the year, voltage, and the reactive power to add. No ranking, and no grid study. | Experimental |
| [Line limit that follows the weather](methods/line-rating-and-hybrid.md) | What a line lets out hour by hour with a fixed rating and with one that follows the wind and the air, and the energy held back by each. | Experimental |
| [Wind, sun and a battery on one connection](methods/line-rating-and-hybrid.md) | Wind and solar output behind one connection, hour by hour, with a battery if you like: what is sent, what is held back, and how well the connection is used, alone and together. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| Collector layouts by rule | Shortest tree (Prim); a tree with a limit on the turbines behind a cable (Esau and Williams, improved); strings (Clarke and Wright's savings and a sweep, improved). Crossings are avoided where another link exists. | Good answers found by rule, not proven best ones. Straight lines unless roads are given; no land, soil or crossing of streams. | Seconds for a hundred turbines. | Eight small farms against every possible layout: the shortest strings found in seven, 2.6 % longer in one. No built network to compare with. ([page](methods/collector-network.md)) | Experimental |
| Load flow of a radial network | Backward and forward sweep over pi circuits with fixed power at the turbines and a fixed voltage at the substation, at a hundred load levels for the year. | Three equal phases, steady state, constant resistance at working temperature; no losses in the insulation or the screens. | Instant. | Against pandapower (an independent open load flow program) on random networks, and against a two-node case solved by hand. ([page](methods/collector-network.md)) | Experimental |
| Rating of an overhead conductor in the weather of the hour | The steady heat balance of a bare conductor (IEEE Std 738): its own losses and the sun against wind, still air and radiation. | Steady state; one conductor, one weather record for the whole line; sag, joints and equipment left out. | Instant. | Published examples of IEEE Std 738 and CIGRE brochure 601, and the open package linerate in four kinds of weather. ([page](methods/line-rating-and-hybrid.md)) | Experimental |
| Transformers and line to the point of connection | Transformers in parallel and a line as a pi circuit corrected for its length, solved by the radial load flow; ratings from the heat balance of a conductor in hot, slow air and from the mean air at the transformers. | Three equal phases, steady state, fixed voltage at the grid. Nothing is known of the grid behind it. Example conductors and transformer losses when none are typed. | Seconds. | Load flow against pandapower at three voltages, line constants against a textbook case and an open table, line rating against published examples of the standard and the open package linerate. ([page](methods/grid-connection.md)) | Experimental |

**Simplified:** The grid behind the connection point is not known to the program. A battery follows a simple rule hour by hour, not a market.

**Not there:** Load flow, fault level and stability studies of the grid itself. Grid studies: being near a line says nothing about its capacity.

## Project economics

At what tariff does it break even, on your own costs?

| Tool | What it does | Label |
|---|---|---|
| Cost of energy and break-even tariff | From your own costs: the tariff at which a project breaks even, the return a tariff gives, what moves it, and what each kept scenario costs. | Experimental |
| [Cost table](methods/cost-table.md) | Your own costs item by item, priced on the turbines, the capacity, the lengths and the bill of quantities, with what each rests on and what is not considered. | Experimental |
| [Yearly cash flow](methods/cash-flow.md) | From your cost table and a tariff: every year of the project, the cost of energy, the present value, the return and the payback, in real or nominal terms. | Experimental |
| [What moves the cost of energy](methods/economics-study.md) | From the lows and highs in your cost table: what each input does by itself, what all of them do together, and the value of each at which the project breaks even. | Experimental |
| [Alternatives side by side, with their costs](methods/alternatives.md) | Two to six turbines, suppliers, layouts or road and cable plans in one table, each with its own costs and energy, and which differences are larger than what your inputs leave open. | Experimental |

| Model | Method and basis | Assumes or leaves out | Computing | Evidence | Label |
|---|---|---|---|---|---|
| Yearly cash flow before tax and debt | Whole years, money at the end of each; present values at the end of construction; the cost of energy as the one price that just earns the return; every rate of return is looked for. | One energy a year; costs and prices as typed, none checked. Tax and a loan only as an illustration. Not a financial model for a lender, and not for financing decisions. | Instant. | Closed forms; the worked examples of NREL's manual (Short, Packey and Holt, 1995); the six projects of NREL's Cost of Wind Energy Review, 2024 edition; NREL's finance model SAM year by year on an invented wind farm. The costs and the energy a user types are not part of it. ([page](methods/cash-flow.md)) | Experimental |

**Simplified:** Your own costs. The program holds no price list. Tax and a loan are illustrations you ask for.

**Not there:** Finance models for lenders. A financial model for a lender: tax and a loan come only as an illustration you ask for. Not for financing decisions.

## Development stage reviews

What is known, what is open, and what comes next?

| Tool | What it does | Label |
|---|---|---|
| Evidence and decision record | What a project knows, topic by topic (confirmed, none mapped, known in part, conflicting, unknown), and a one-page record for the decision. | Experimental |
| Stage reviews and consolidated report | One report for a project: each stage with its state and open points, and every figure with the step, the run and the inputs it comes from. | Experimental |

**Simplified:** A record of what is known. It scores nothing and decides nothing.

**Not there:** Permitting law of any country. The decision itself, which stays yours.

## Reporting and handover

What can I hand to someone else today?

| Tool | What it does | Label |
|---|---|---|
| [Repeat a run](methods/repeat-a-run.md) | Runs an earlier tool run again from its own record and says whether the same figures and files come out, or lists every one that does not. | Experimental |

**Simplified:** Word reports from templates. PDF needs Word or LibreOffice on the computer.

**Not there:** Reports in other languages than English. An assessment for a lender, which only an independent accredited assessor can give.

## The map, and what the program asks of others

One map stands on every page that has a place on it: the same layers, the same legend, the same choice. It works with no connection, from what the project holds. How it is drawn and what it leaves out: [the map](methods/maps.md).

| What | From | Terms, as read | What the program does |
|---|---|---|---|
| Street pictures behind the map, off until you switch them on | the tile server of the OpenStreetMap Foundation (tile.openstreetmap.org) | Data: Open Database Licence. Server: its tile usage policy (operations.osmfoundation.org/policies/tiles), read on 24 December 2026: use the given address and keep it changeable; name the program and a contact in the User-Agent, never pose as a browser or another program; send no Referer from a program that is not a web page; keep pictures as the headers say, seven days at least where they cannot be read; ask again with the marks the server gave; never fetch in bulk or ahead of need; show the credit; the service may be refused without notice | Asks for the pictures on the screen and no others, four side by side at most, as `Bohemian-Wind/<version> (+repository)`. Keeps them on disk for as long as the headers say and seven days at least, then asks only whether they changed. Shows "© OpenStreetMap contributors" on the map and on every picture made from it. Says a refusal in words, shows the terrain, and leaves the server alone for an hour |
| A map source of your own | the address you type | Yours to keep: the program does not know them | Asks for the pictures on the screen, keeps them only as that server's headers allow, and shows the credit line you typed. The address stays in the settings of the computer |
| Buildings and site features, for "Get buildings" and the site check | OpenStreetMap, through public Overpass servers | Open Database Licence; the servers ask for light use | Asks once for an area at your request and keeps the answer in the project |
| The features of a desk baseline: twenty-one kinds, named in its [method page](methods/baseline-assessment.md) | OpenStreetMap, through the same servers | The same | Asks twice, at your request: for the kinds in a box round the project area, and for the protected and military areas that hold its middle. Keeps the answer in the project, gives every feature its source and date, and puts the credit on the map, the record and the files |
| Building outlines | Microsoft Global ML Building Footprints | Community Data License Agreement, Permissive 2.0 | The same |
| Heights of the ground | SRTM 1 arc-second, as Terrain Tiles on Amazon S3 | Public domain (U.S. Geological Survey, NASA) | Fetches the 1° tiles of the site once and keeps them |
| Long-term wind | NASA POWER | Free to use, with credit | Fetches the years asked for and keeps them in the project |

No satellite picture is built in.

Databases of protected areas (WDPA), of key biodiversity areas (WDKBA) and the World Heritage lists are not asked for and not carried: the terms of the first two, read on 24 December 2026, allow neither use by or for a company nor passing them on without a licence, and the World Heritage Centre asks for written permission. Outlines you hold a right to can be brought in the site baseline.
