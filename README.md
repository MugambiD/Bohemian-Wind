<p align="center"><a href="https://cdn.jsdelivr.net/gh/MugambiD/Bohemian-Wind@18c1b03ac00ce554ec57c4a84c2ea1b1f3ac9e6d/docs/media/bohemian-wind-one-project.mp4"><img src="docs/images/film.webp" alt="One wind project in the Himalaya: the mast, the wind over the ground, the land left for turbines, the turbines and the break-even tariff" width="100%"></a></p>

<h1 align="center">Bohemian Wind</h1>

<p align="center"><b>Wind project development, without the licence fee.</b><br>
From a first look at a site to wind maps, turbines, energy and costs, on your own computer.</p>

<p align="center">
  <a href="https://apps.microsoft.com/detail/9N4VQV5V951C"><img alt="Get it from the Microsoft Store" src="https://img.shields.io/badge/Get_it_from_the-Microsoft_Store-0067b8?style=for-the-badge&logo=windows&logoColor=white" height="44"></a>
  <a href="https://github.com/MugambiD/bohemian-wind/releases/tag/v0.5.0-dev"><img alt="Download for Windows (0.5.0-dev)" src="https://img.shields.io/badge/Download_for_Windows-0.5.0--dev-007A74?style=for-the-badge&logo=windows&logoColor=white" height="44"></a>
  <a href="https://cdn.jsdelivr.net/gh/MugambiD/Bohemian-Wind@18c1b03ac00ce554ec57c4a84c2ea1b1f3ac9e6d/docs/media/bohemian-wind-one-project.mp4"><img alt="Watch the film" src="https://img.shields.io/badge/Watch_the_film-98_seconds-0F2742?style=for-the-badge" height="44"></a>
</p>

<p align="center">Free and open source, CFD included. No account. Works offline.<br>Your measurements stay on your computer.</p>

## One project, from the map to the economics

<table>
<tr>
<td width="50%"><img src="docs/images/film-mast.jpg" alt="A met mast in a Himalayan valley, its wind speed record and the months a dead sensor spoiled"><br><b>Read the mast.</b> Faults flagged, with the reason.</td>
<td width="50%"><img src="docs/images/film-wind.jpg" alt="The wind map and stream lines over steep ground"><br><b>Model the wind.</b> CFD with OpenFOAM is included.</td>
</tr>
<tr>
<td width="50%"><img src="docs/images/film-land.jpg" alt="The site with homes, a shrine and a spring kept clear, and the land left for turbines"><br><b>Respect the land.</b> Homes, shrines, water and steep ground kept clear.</td>
<td width="50%"><img src="docs/images/film-turbines.jpg" alt="Six turbines on a terrace below snow mountains, and their yearly energy"><br><b>Place the turbines.</b> Energy, wakes, noise and shadow flicker.</td>
</tr>
<tr>
<td width="50%"><img src="docs/images/film-economics.jpg" alt="The break-even tariff and what moves it"><br><b>Know the cost.</b> A break-even tariff from your own figures.</td>
<td width="50%"><img src="docs/images/film-reports.jpg" alt="Pages of a report made by the program"><br><b>Share it.</b> Ten reports, in your own name.</td>
</tr>
</table>

<sub>A demonstration, not a planned project. The mast is real and public: Kagbeni, Nepal (World Bank / ESMAP, CC BY 4.0). The boundary, field finds, turbines and costs are invented. [Picture credits](docs/images/README.md).</sub>

## Try it in a minute

1. [Get it from the Microsoft Store](https://apps.microsoft.com/detail/9N4VQV5V951C), or [download it for Windows](https://github.com/MugambiD/bohemian-wind/releases).
2. Choose **Try a demonstration**: five real sites, from Pakistan to Papua New Guinea.
3. Press **Run workflow**. The data is inside, so it runs without internet.

Then bring your own: NRG, Campbell Scientific, SecondWind and WindPRO files, or just a site boundary. On macOS or Linux, [run it from the source](docs/about.md#download).

## Twelve modules, four questions

| | |
|---|---|
| **Explore**<br>*Is it worth a closer look?* | Site prospecting · Land and constraints |
| **Measure**<br>*What did the mast really record?* | Campaign design · Measurement analysis and monitoring |
| **Design**<br>*What can I build here?* | Wind flow · Turbines, layouts and energy · Environmental and social screening · Civil and electrical works |
| **Decide**<br>*Which option should I take?* | Grid, storage and offtake · Project economics · Stage reviews · Reporting |

Open any of them. None has to come before another.

## Tested in the open

| 0.074 m/s | 1.1 % | 26 of 26 |
|---|---|---|
| the largest gap to an independent report, on the means of eight Zambian masts | mean error carrying the wind from 60 to 80 m, on 47 public masts | known answers matched, at every version |

Where a model falls short, we publish that too: [validation](docs/validation.md).

## Honest status of this version (0.5.0-dev)

Bohemian Wind is for the work before an independent assessment. No model has been independently reviewed yet, and the default wind map is not for steep terrain. [What it does and does not do](docs/about.md#honest-status-in-full-050-dev).

> [!IMPORTANT]
> **[COMPLIANCE]** Screening estimates prepared by the user with Bohemian Wind, free open-source software. Nothing here is an accredited or bankable assessment, and it must not be used for financing decisions. The same notice stays on screen in the application and is printed on every report.

## Help it grow

- **Try it**, then [tell us the first thing that confused you](https://github.com/MugambiD/bohemian-wind/issues/new).
- **Build with us:** read [CONTRIBUTING.md](CONTRIBUTING.md). Never add client or private data.
- **Need a hand?** An analysis, training or a new model: [ask here](https://github.com/MugambiD/bohemian-wind/discussions).

[Bohemian Wind in full](docs/about.md) · [Worked example](docs/worked-example.md) · [Try it on a real mast](docs/try-it-on-a-real-mast.md) · [All documents](docs/README.md) · [What changed](CHANGELOG.md)

<p align="center"><img src="docs/images/bohemian-renewables-logo.png" alt="Bohemian Renewables" width="200"><br>
<sub>A product of <b>Bohemian Renewables Kenya</b>. Code: <a href="LICENSE">MIT licence</a>; names and logos are not covered by it. <a href="docs/about.md#licence-credits-and-citing">Credits and citing</a>.</sub></p>

<p align="center">
  <a href="https://github.com/MugambiD/bohemian-wind/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/MugambiD/bohemian-wind/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/MugambiD/bohemian-wind/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/MugambiD/bohemian-wind?include_prereleases&label=release&color=007A74"></a>
</p>
