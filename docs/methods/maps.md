# The map

> **[COMPLIANCE]** The map shows screening results and what people have entered. What is not on it is not evidence that nothing is there.

One map stands on every page that has a place on it: the site map, the module pages, the wind map, the layout, the noise screening, the overview, and every tool whose files or results hold places. It is the same map everywhere: one list of layers, one legend, one thing chosen. It is a light map for working on a screening. Full GIS work belongs in a GIS program.

## What it draws, with no connection

| Layer | Made from | How |
|---|---|---|
| Relief | the terrain the project holds | light from the north-west; heights drawn up to five times as steep as they are, less where the ground is steep; flat ground looks flat |
| Contour lines | the same terrain, smoothed over one cell | about a dozen from the lowest to the highest ground; never closer than 5 m on radar heights (SRTM), whose own error is several metres; rings of fewer than six cells are left out |
| Mean wind speed | the wind map as calculated | the classes and colours of the printed map and of the Google Earth file, so that two sites can be laid side by side; a slider wipes it off the ground beneath |
| Turbines | the last layout | the number at the position, and the circle of the rotor in its true size |
| Land left for turbines | the mask the last layout was placed on | cell by cell |
| No-turbine and no-build area | the site baseline with the distances in force | traced to 10 m |
| Baseline features | the site baseline | a layer for each category; points carry a letter |
| Land parcels | the parcel file a tool of the project used last | by the state of the agreement, as your file says it |
| Homes, noise and shadow flicker at homes | the homes in use; the last screening | the figures of the screening; within, over with the allowance, and over the level differ in colour and in form |
| Lines of equal noise | the settings of the last screening | the same method, worked out on the terrain grid |
| Roads, cables, the line to the grid, candidate masts, blade tips in view | the run of the tool that makes each: the newest that is up to date, else the newest | as the tool wrote them |

Where a project has no terrain yet, the layers stand on a plain ground with a scale. A tool on files of your own takes the terrain that is on the computer already, and asks for none.

Pictures and lines that take a moment are kept in the program's own cache, the folder `.bohemian-wind/cache/map layers` of your user folder, for the forty projects and places looked at last. Nothing of the map is written into a project: one that is only opened and looked at stays as it was, to the last byte. No calculation reads these pictures, and the folder can be deleted at any time.

## The first look

A map opens on what its page is about: the turbines, the mast, the project area. It goes closer until the picture of the terrain reaches the edges of the map, as long as nothing the page is about leaves it. Where that is not possible, for example when the turbines stand close to the edge of the terrain the project holds, the colour of the ground goes on beyond the picture: there is no relief there, because the project has none. A map that you have moved stays where you left it.

The mouse wheel moves the page, also with the pointer over a map. It zooms the map while you hold Ctrl, after a click into the map until the pointer leaves it, and on a page where there is nothing to scroll.

## Positions and distances

Under the pointer stand latitude and longitude, and UTM on WGS84 in the zone of the place (Krüger's series, the same as in the program's calculations, to the millimetre). The ruler measures on the WGS84 ellipsoid with the length of a degree at the middle of each leg: exact to well under one part in a thousand over the size of a site. It measures on the map, not up and down the hills.

## The background from the internet

Off until you switch it on, on the map itself: *Terrain only*, *Streets (OpenStreetMap)* or *My own map source*. The choice is kept for the computer, and the foot line names it.

- **Streets.** The first time, the map says what is sent and to whom: the area you look at, to the tile server of the OpenStreetMap Foundation, and nothing of your project. The rules of that server and how the program keeps them are in the [register](../engineering-register.md#the-map-and-what-the-program-asks-of-others).
- **My own map source.** An XYZ address with `{z}`, `{x}` and `{y}`, or the tile address of a WMTS service with `{TileMatrix}`, `{TileCol}` and `{TileRow}`, in web Mercator, and its credit line: for example imagery you hold a licence for. Its terms are your matter. The address stays in the settings of the computer. It is in no project, run record or report.

Pictures are fetched by the program, never by the page, and only for what is on the screen. When a server refuses or does not answer, the map says so in words and the project's own terrain shows. No satellite picture is built in.

## A picture to keep

*Save the map as a picture* writes a PNG of the map as it stands, with its legend, scale, north, credits and the screening notice.

## What it was checked against

- The five module pages that work with land, wind, measurement, layout and homes show their layers in all six demonstrations with the network cut, and no map server is asked.
- Against a tile server of the tests' own: the program names itself; a second look at the same place asks for nothing; a refusal is said in words.
- A turbine chosen on any map is chosen in the table, in the chart and in the right panel.
- 5,000 buildings move without stutter: on a computer without a graphics card half of the frames took 17 ms or less, and 95 % of them too.
- Contour lines stand where a slope of known height has them, to 3 m; positions agree with the program's own UTM to a millimetre.

## Where it stops

- No editing of shapes beyond the turbines, the boundary and what is added to the site baseline.
- One projection: web Mercator, as every tiled map has it. Distances are measured on the ellipsoid, not on the screen.
- Nothing on it is a survey.
