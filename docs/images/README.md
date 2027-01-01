# Images

| File | What it is |
|---|---|
| `banner.jpg` | Field photograph supplied by Bohemian Renewables, cropped |
| `app-*.jpg` | Screenshots of version 0.5.0-dev on two of its demonstrations, Sujawal (Pakistan) and Kagbeni (Nepal). Their measurements are public: World Bank / ESMAP, CC BY 4.0 |
| `film.webp`, `film-*.jpg`, and the 98-second film `bohemian-wind-one-project.mp4` (with sound, on the [`film` branch](https://github.com/MugambiD/bohemian-wind/tree/film)) | One project made in Bohemian Wind (0.5.1-dev) on its public demonstration at Kagbeni, Nepal, shown on a terrain view drawn for the film. The mast, the wind speeds, the CFD, the areas, the energy, the roads and cables, the substation, the noise and flicker counts and the tariffs come from the program's own run. The two turbine prices are illustrative scenarios ([their basis](../turbine-cost-scenarios.md)). The boundary, the nest, home, shrine and spring of the studies, the turbines and the costs are invented: no project is planned there |
| [`../handbook/images/*.jpg`](../handbook/images) | Screenshots for the handbook, on the demonstration Adigala (Ethiopia). Its measurements are public: World Bank / ESMAP, CC BY 4.0. Terrain: SRTM data courtesy of the U.S. Geological Survey |
| `flow_hill_speedup.png` | Made by the flow model on an idealised hill |
| `bohemian-renewables-logo.png` | Bohemian Renewables house style. A trademark of Bohemian Renewables; not covered by the MIT licence |
| `social-preview.png` | The repository's social preview (1280 x 640): a still of the film, with the screening notice. Upload it under *Settings*, *Social preview* |

## Sources of the film and its stills

- **Mast data:** World Bank via ENERGYDATA.info, under a project funded by the Energy Sector Management Assistance Program (ESMAP), CC BY 4.0. Averaged for the chart.
- **Satellite picture:** "Sentinel-2 cloudless - https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016 & 2017)", CC BY 4.0. Changed: colours graded, and clouds over ground below 5,200 m painted over.
- **Terrain:** SRTM data courtesy of the U.S. Geological Survey, through Terrain Tiles on AWS.
- **Homes, roads and rivers:** © OpenStreetMap contributors, Open Database License 1.0, and Microsoft Global ML Building Footprints.
- **Opening map:** "Blue Marble", NASA Earth Observatory, for the first two seconds.
- **Wind flow:** computed with OpenFOAM (OpenCFD Ltd), run as a separate program. OpenFOAM® is a registered trade mark of OpenCFD Ltd; this film is not approved or endorsed by OpenCFD Ltd.
- **Sound:** the narrator is a computer voice, made with Kokoro-82M (Apache 2.0). The music and the wind were made for this film.

The photographs in the application (`bohemian_wind/app/static/img/hero.jpg`, `mast.jpg`, `land.jpg`) are field photographs supplied by Bohemian Renewables. They show no people, and their location data has been removed. To use other pictures, replace the three files with pictures of the same names.
