# Bohemian Wind in full

Everything the [front page](../README.md) leaves out: what each module does, which models are inside, how they are tested, and what the program does not do.

[Why](#why-bohemian-wind) · [What you can do](#what-you-can-do) · [Open models](#open-models-side-by-side) · [How it is checked](#how-it-is-checked) · [Download](#download) · [Your data](#your-data-stays-yours) · [Honest status](#honest-status-in-full-080-dev) · [For developers](#for-developers) · [Licence and credits](#licence-credits-and-citing)

## Why Bohemian Wind

Commercial wind software costs a licence fee and months of learning. The open-source models are free, but each is a separate tool written for programmers. Bohemian Wind puts them in one program anyone on a project team can use.

- **Free, all of it.** Mast analysis, wind maps, CFD, wakes, noise, flicker and reports. No licence, no account, no paid version. MIT licence.
- **Start with the question you have.** Pick one of six tasks. Each asks only for what it needs. No mast yet? Start from a site boundary and the Global Wind Atlas.
- **One project, one screen.** Mast data, wind map, layout, environment and reports in one project folder. Change a setting and every result that depends on it is marked out of date.
- **Every number shows what it rests on.** The model, how far that model has been tested, the run and its inputs. A result that has not been checked is never dressed up as one that has.
- **Your reports are yours.** Add your name, organisation and logo. The program claims nothing on your work and restricts nothing you share.
- **Built for real conditions.** Designed for Eastern and Southern Africa and other markets where measurements are scarce, connections are slow and licence budgets are small.

## What you can do

**Twelve modules, four workspaces.** Open any of them: none has to come before another.

| Explore | Measure | Design | Decide |
|---|---|---|---|
| Wind site prospecting | Measurement campaign design | Wind flow modelling | Grid, storage and offtake |
| Land and constraints | Measurement analysis and monitoring | Micrositing and energy | Project economics |
| | | Environmental and social screening | Development stage reviews |
| | | Preliminary civil and electrical works | Reporting and handover |

New in this version:

- **Environmental and social screening on one page,** in seven parts, from what is there to the conditions you promised to keep.
- **A register of every restriction:** what is limited, who set it, on which paper and until when. The layout keeps every active one it can work out.
- **Instrument watch:** what a daily look at the logger files would have reported, and when.
- **Gaps in the record,** rebuilt from the other cups of the mast, with the error tried on your own data first. Every rebuilt record is marked.

All four are labelled Experimental.

| Workspace | The question | What you get |
|---|---|---|
| **Explore** | Is this site worth a closer look? | A site check from a KML, KMZ or GeoJSON boundary: land left after buildings, roads, power lines, protected areas and steep ground, a capacity range with its assumptions, the nearest substation and a wind indication. Two sources are asked for buildings, and no capacity is given while only one has answered. Works without a mast. |
| **Measure** | What did my mast really record? | Logger files read as they arrive: faults flagged with reasons, wind speed, shear, turbulence, wind rose and a report. Long-term correction to a 20-year average. A folder watch that warns when data stops. Where to put the next mast. |
| **Design** | What can I build here? | Wind maps by three methods (a linear terrain model, the Global Wind Atlas, or CFD with OpenFOAM). Turbines placed on the land left after your exclusion zones and buffers. Wakes, losses and P50 to P90, or the P50 alone where a turbine stands in complex terrain. Noise and shadow flicker at every home. Road and cable lengths. |
| **Decide** | Which option should I take? | Layouts kept as scenarios and compared side by side: energy, homes affected, land, lengths and cost of energy. Generation against a demand profile. A project overview that names the next thing to investigate and why. Thirteen reports, each listing the points still open on its first page; one traces every figure back to its inputs. |

<table>
<tr>
<td width="50%"><img src="images/app-overview.jpg" alt="Project overview: the main figures, and one figure for each of the twelve modules"><br><b>Overview.</b> Where the project stands, module by module, and what to look into next.</td>
<td width="50%"><img src="images/app-design.jpg" alt="Layout on the wind map with turbine T07 selected and its figures on the right"><br><b>Design.</b> Choose a turbine on the map, chart or table: it is selected in all three.</td>
</tr>
<tr>
<td width="50%"><img src="images/app-3d.jpg" alt="The site in 3D: terrain, wind map, boundary, homes and turbines"><br><b>Site map.</b> Drag or add a turbine and see a preliminary energy estimate at once. Optional 3D terrain.</td>
<td width="50%"><img src="images/app-ask.jpg" alt="Ask Bohemian answering why a turbine yields less, quoting the completed run"><br><b>Ask Bohemian.</b> Plain questions answered from your completed runs. It never invents a figure.</td>
</tr>
</table>

**Also inside:** hourly output for hybrid solar and battery tools · two baselines compared · a field checklist · a one-page decision record · Word and PDF reports · Google Earth (KMZ) and GIS files that open in QGIS · environmental and permitting evidence, one of thirteen reports · light and dark themes · every tool from the command line and from AI assistants.

**Reads what your loggers send:** NRG SymphoniePRO and Symphonie, Campbell Scientific TOA5, SecondWind Nomad2, WindPRO exports, and the World Bank's public mast and LiDAR data, straight from the folder or from ZIP, RAR, 7z and tar archives.

## See it in a minute

**Without any data.** Choose **Try a demonstration** on the home screen and pick one of five real sites, each on a different kind of ground: Sujawal (Pakistan), Mpika (Zambia), Adigala (Ethiopia), Kagbeni (Nepal) or Launakalana (Papua New Guinea). Each is a public World Bank met mast with a year of its records, its terrain, the buildings around it, a long-term reference and a CFD wind map computed in advance, so **Run workflow** needs no internet. A demonstration's calculations take about a minute on our build machines and a few minutes on a slower computer. Then open **Model comparison** to see the CFD map beside the linear one, move a turbine, keep it as a scenario, and compare. The figures are screening estimates for learning the program, not assessments of these sites.

**On a real mast.** [Try it on a real mast](try-it-on-a-real-mast.md): two public files from Mpika, Zambia. You should get a mean of monthly means of **6.11 m/s at 80 m**; the campaign's own report gives 6.1 m/s. About twenty minutes, most of it the download.

**With your own data.** Choose **Analyse wind data** and point it at the folder your logger files arrive in. No project needed. Raw NRG `.rld` and `.rwd` files need NRG's free desktop program to convert them first; the screen says how.

## Open models, side by side

Bohemian Wind does not reinvent what the community has built. It wraps established open-source models behind one screen, lets you run several on the same site, and shows where they disagree.

| Task | Models |
|---|---|
| Wind flow | Own linear terrain model · Global Wind Atlas pattern · OpenFOAM CFD (steady RANS) |
| Wakes and energy | PyWake: Niayifar Gaussian, Jensen, TurbOPark · FLORIS and FOXES as optional second engines |
| Noise | ISO 9613-2 with the IOA Good Practice Guide terrain corrections |
| Shadow flicker | Astronomical worst case and expected hours, with terrain |
| Long-term correction | Monthly index against NASA POWER (MERRA-2), with an optional second reference such as ERA5 |

Every model carries one of four labels: **Experimental**, **Calculation-verified**, **Measurement-validated** or **Recommended for a defined use**. A label says how far the model has been tested. It never limits who may use it: everything is free to everyone.

## How it is checked

- **Known answers, at every version.** 26 cases with exact answers (shadow flicker, noise, cost of energy, wakes) and more than 400 automated tests run on Windows and Linux at every change. The [validation page](validation.md) lists each case and its result.
- **Public measurements.** Tested on public World Bank mast and LiDAR data from eight countries:
  - Measured means at eight Zambian masts within **0.074 m/s** of the campaign's 24-month independent report ([the comparison](validation/zambia-esmap.md)).
  - Vertical extrapolation from 60 to 80 m: mean error **1.1 %** on 47 masts, against 2.4 % for the usual fixed exponent of 0.14.
  - The default wind map, one mast predicting another 5 to 15 km away: mean error **2.3 %**, against 3.5 % with no model, on five pairs. It was better on two of them and worse on three.
  - The Global Wind Atlas stood within ±15 % at 16 of 21 public masts; the largest miss was 28 %.
  - The pass marks for the extrapolation and wind-map tests were written before any result was seen. The first run of the extrapolation test failed, on a fault in the program. [Method, datasets, every result, the failed run and the limits](validation/public-masts.md).
- **Every test can fail, and some did.** Faults found this way are fixed in the program and kept as tests.

No model has been independently reviewed yet. When one is, it will be listed here with the reviewer's agreement.

## Download

**Microsoft Store (Windows 10 or 11, 64-bit).** [Get Bohemian Wind](https://apps.microsoft.com/detail/9N4VQV5V951C). Free. Windows installs it, keeps it up to date and removes it. The Store version can be behind the one released here.

**Setup program (Windows 10 or 11, 64-bit).** Download `BohemianWind-<version>-Setup.exe` from [Releases](https://github.com/MugambiD/bohemian-wind/releases). It installs for you alone, with no administrator rights, and carries its own Python, every package and OpenFOAM: nothing else to install. Each setup program is tested by the build server before it is offered: every test is run from inside it, then the program is installed, used and removed. It is not signed yet, so Windows asks once whether to run it (**More info**, then **Run anyway**). Check the download against the `.sha256` file beside it. [How it is built](windows-installer.md).

**From the source (Windows, macOS, Linux).** Install Python 3.12, download this repository, then run `Start Bohemian Wind.bat` (Windows) or `./start.sh` (macOS, Linux). The first start sets itself up in a few minutes.

## Your data stays yours

Bohemian Wind runs on your computer. Your measurements and results stay there, and there is no account. It goes online only to fetch public reference data you ask for: NASA POWER and SRTM terrain for your site, and buildings and site features from OpenStreetMap and Microsoft's footprints. Those requests carry the site's position, never your measurements ([Privacy](privacy.md)). The online street map is off unless you switch it on, and the screen says what it would send. Ask Bohemian works offline ([AI and your data](ai-and-data.md)).

> [!IMPORTANT]
> **[COMPLIANCE]** Screening estimates prepared by the user with Bohemian Wind, free open-source software. Nothing here is an accredited or bankable assessment, and it must not be used for financing decisions. The same notice stays on screen in the application and is printed on every report.

## Honest status in full (0.8.0-dev)

Bohemian Wind is for the work before an independent assessment: finding sites, checking measurements, testing layouts and deciding what to investigate next. When a lender needs an energy yield assessment, that comes from an accredited assessor; Bohemian Wind prepares you for it.

- **Not in it:** turbine loads and the maker's own suitability check, manufacturer power curves (the program ships a generic curve and public reference turbines; you can bring in your own on your computer), detailed electrical and civil design, a lender's financial model, and any figure for a financing decision. Roads, foundations, cables, grid and cash flow are first estimates on your own costs.
- **Know before you rely on it:** the default wind map is labelled Experimental and is not for steep terrain; the CFD map is a screening run; the wake models and the energy were compared with three operating wind farms, and [several of the marks set beforehand were missed](validation/wakes-operating-farms.md); most tools are labelled Experimental; the baseline assessment and the restrictions register have not been compared with a study made by others; no model is labelled Measurement-validated yet; the site check depends on how well the public maps cover your area, and an empty map is never read as an empty site.

[What changed in this version](../CHANGELOG.md) · [How each calculation works](workflow.md)

## Documentation

[Worked example](worked-example.md) · [Try it on a real mast](try-it-on-a-real-mast.md) · [How each calculation works](workflow.md) · [Site baseline guide](site-baseline.md) · [Daily intake](daily-intake.md) · [Validation](validation.md) · [AI and your data](ai-and-data.md) · [Privacy](privacy.md) · [Windows setup program](windows-installer.md) · [Release checks](release-checks.md) · [Changelog](../CHANGELOG.md) · [Third-party notices](../THIRD_PARTY_NOTICES.md)

## For developers

```
pip install -r requirements.txt
python main.py                              # the application
python main.py demo demo-project            # a demonstration on public data (Sujawal, Pakistan), every step run
python main.py run "<project folder>"        # every calculation of a project
python main.py reports "<project folder>"    # its reports, and where each stands
python main.py qc "<mast data folder>"      # the data checks alone
python -m pytest tests -q
```

Contributions are welcome: read [CONTRIBUTING.md](../CONTRIBUTING.md). Every change comes with a test, and no client or private data enters the repository.

> [!CAUTION]
> **[COMPLIANCE]** This repository holds code and five public World Bank demonstration datasets. Never commit client or private data: mast data, converted exports, time series, client names, coordinates or reports. Results from client data need the owner's written consent before they are published. Manufacturer power and thrust curves must never be added.

## Work with us

Bohemian Wind is a product of **Bohemian Renewables Kenya**, a renewable energy project development consultancy. It is a tool: the reports you make with it are yours and carry your name or your company's, not ours.

Want an analysis run for you, training for your team, or a model added? [Open an issue](https://github.com/MugambiD/bohemian-wind/issues) or start a [discussion](https://github.com/MugambiD/bohemian-wind/discussions). Every question is answered.

## Licence, credits and citing

Code: MIT ([LICENSE](../LICENSE)). The names and logos of Bohemian Wind and Bohemian Renewables are not covered by the MIT licence. Built on PyWake (DTU Wind Energy, MIT) and OpenFOAM (OpenCFD Ltd, GPL-3.0, run as separate programs and shipped with its source); FLORIS (NREL, BSD-3-Clause) and FOXES (Fraunhofer IWES, MIT) are used when you install them. OpenFOAM® is a registered trade mark of OpenCFD Ltd; Bohemian Wind is not approved or endorsed by OpenCFD Ltd. Data: NASA POWER (MERRA-2), SRTM terrain (USGS), the Global Wind Atlas (DTU, CC BY 4.0), OpenStreetMap (© OpenStreetMap contributors, ODbL), Microsoft's building footprints (CDLA Permissive 2.0) and the World Bank's ESMAP measurement data (CC BY 4.0). Full notices: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

If Bohemian Wind helps your work, please cite it with the details in [CITATION.cff](../CITATION.cff).
