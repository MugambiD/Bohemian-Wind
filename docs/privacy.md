# Privacy

Bohemian Wind is a program that runs on your own computer. This page says what it does with data. It applies to every
way of getting it: the setup program, the Microsoft Store and the source code. It is written for the version it comes
with; earlier versions do less of what is listed here, and nothing more.

## What stays on your computer

- Your projects, the measurement data you open, the turbine layouts, homes and other files you give it, and every
  result it makes. Projects are kept where you choose (by default `Documents\Bohemian Wind`).
- Its settings and its log, in the folder `.bohemian-wind` of your user folder, with the terrain, the pictures of a street
  map and the other downloads it uses again, and the pictures it draws for the maps of your latest projects. The address of a map source of your own is kept there and nowhere else: not
  in a project, a run record or a report. Your report details (name, organisation,
  logo, foot line) are kept there and in the project, and go only into the reports you create.

The program has no account and no sign-in. It sends nothing about you, your projects or your use of it to Bohemian
Renewables or anyone else: no analytics, no crash reports, no advertising.

## What it downloads, and only when a project asks for it

| When | From | What the service receives |
|---|---|---|
| Long-term correction | NASA POWER (power.larc.nasa.gov) | the site's latitude and longitude and the years asked for |
| Long-term methods compared, when you tick the download | NASA POWER (power.larc.nasa.gov) | the mast's latitude and longitude and the years asked for |
| Terrain for the wind map, and for a tool that needs the ground | the public SRTM tiles on Amazon S3 (elevation-tiles-prod) | which 1° tiles cover the site |
| Land cover, when you ask the tool for it | ESA WorldCover on Amazon S3 (esa-worldcover) | which part of which 3° tile covers the site, so roughly where it is |
| Tree heights, when you tick the download | Canopy Height Maps v2 of Meta and the World Resources Institute on Amazon S3 (dataforgood-fb-data) | which part of which map tile covers the site, so roughly where it is |
| Site check, when you let it ask the map | OpenStreetMap through public Overpass servers; Microsoft's Global ML Building Footprints as a second source of buildings, unless you choose the map alone | the area around your boundary, as a bounding box or tile names |
| A desk baseline, when you press *Ask OpenStreetMap* | OpenStreetMap through public Overpass servers | the area around the project area as bounding boxes, and the middle of the site. The boxes reach 2 km beyond the project area as a rule, 30 km for airfields and 20 km for protected areas |
| "Get buildings" | OpenStreetMap through public Overpass servers; Microsoft's Global ML Building Footprints (Azure storage and its README on GitHub) | the area around the site, as a bounding box or tile names |
| Streets behind the map, off until you switch them on | the tile server of the OpenStreetMap Foundation (tile.openstreetmap.org) | which map tiles you look at, so roughly where the site is |
| A map source of your own behind the map, off until you name it and switch it on | the address you typed | which map tiles you look at, and whatever that address holds, a key for example |

Like any web request, each of these also tells the service your computer's internet address, and the program names itself and its version (for example `Bohemian-Wind/0.6.0`). Their own privacy
terms apply to what they receive. The page you see asks no other server for anything: the program fetches the map
pictures, keeps them on this computer for a week at least, and asks for no more than is on the screen. *Layers* on the
map says how much is kept and removes it. The credit on the map links to www.openstreetmap.org (its copyright page, and
*report a map issue*); a link opens in your browser when you press it, and not before. Your measurements are never part of a request. The program asks for nothing else from
the internet, and once a project's reference data are there it runs offline.

## AI, inside and outside the program

- **Ask Bohemian**, the question panel, recognises your question by its words and answers from your completed runs. It
  works offline. You can point it at a language model running on this same computer; an address anywhere else is refused.
- **The learned sensor check** (Experimental, optional) runs on your computer and changes no data.

Neither sends anything anywhere. If you connect an outside assistant (see [AI and your data](ai-and-data.md)), what it sees
and where it sends it is
governed by that assistant, not by Bohemian Wind.

## Removing it

Removing the program (Settings, Apps) leaves your projects where they are. Delete the folder `.bohemian-wind` in your
user folder to remove its settings, its log and what it keeps to draw its maps as well.

## Questions

Open an issue at [github.com/MugambiD/bohemian-wind/issues](https://github.com/MugambiD/bohemian-wind/issues).

Bohemian Renewables Kenya, December 2026.
