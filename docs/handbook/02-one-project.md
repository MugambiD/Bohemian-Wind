# One project from the mast to the cost

A whole project, in the order in which most people do it. You can begin anywhere. The figures are those of the demonstration *Adigala, Ethiopia*, which comes with the program: a public mast of 80 m, eleven months of records. Open it and follow.

> **[COMPLIANCE]** The turbines, the rules and the layout of this demonstration are examples. The figures are screening estimates and say nothing about a real project at this place.

## 1. The land

**Task:** *Assess a potential site*, then *Manage land parcels*.

Bring the outline of your area as KML, GeoJSON or a table of points. The site check fetches what public maps hold: buildings, roads, power lines, rivers, protected areas. It then says how much ground is left at your distances.

**Look at:** how many buildings the maps know, and how old the picture is. In the countryside many homes are on no map. "None mapped" is not "none".

**You decide:** the distances to keep. The program offers starting values. The country's rules are yours to find and to enter.

## 2. The mast

**Task:** *Import and analyse measurement data*.

Give the folder with the logger files. The program finds the format, reads every file and marks what it doubts: a frozen cup, a vane that stands still, two cups that do not agree. Nothing is deleted. Each mark has its rule beside it.

In Adigala 48,897 records are read. The mean wind at 80 m is 6.70 m/s. The wind grows with height by an exponent of 0.142.

**Look at:** the months. Adigala has eleven. One missing month can be the windiest one.

**You decide:** which periods to leave out, with your reason. The program keeps both.

## 3. The long term

**Task:** *Establish the long-term wind climate*.

Eleven months are one year's weather. The program compares them with twenty years of a public reanalysis and corrects the mean. Here the factor is 1.043, and the wind of the long term is 6.99 m/s.

**Look at:** how well the reference follows the mast. Here it explains only a fifth of the changes from month to month (r = 0.45). The program applies the factor and says so in a caution. A reference that moves against the mast is never applied.

## 4. The wind map

**Task:** *Model the wind resource and generate wind maps*.

A mast measures one point. A flow model carries the wind to the rest of the site. The program's own linear model takes seconds. Others stand beside it, up to CFD.

**Look at:** *Where the wind map can be trusted*. The further a turbine stands from the mast, and the steeper the ground, the less the map knows.

## 5. The turbines

**Tasks:** *Select and compare turbines*, *Design and optimise a wind farm layout*.

Choose a turbine and its hub height. The program places as many as you ask for where the wind is best and the rules allow it. Drag one on the map and see the estimate change. Or read in positions of your own.

![A turbine is chosen: its energy, its wind, the nearest home, the noise there, its road and its cable](images/one-turbine.jpg)

In Adigala ten turbines of 4.5 MW make 192.0 GWh a year in free wind. The wakes take 1.4 %. The other losses take 9.1 %. What is left is the P50: **172.0 GWh a year**.

**Keep the layout** under a name. Then try another. *All layouts side by side* shows both with what changed and why.

![Two layouts in one table: energy, losses, roads, cables and homes, with the difference beside each figure](images/all-layouts.jpg)

## 6. The homes

**Task:** *Assess environmental and social impacts*.

The program calculates noise and shadow flicker at every home at once. In Adigala the loudest home gets 44.1 dB(A) against a limit of 45. With an allowance of 2 dB for what the method does not know, two homes are over it. Fifteen homes are over a limit for flicker in the worst case.

**You decide:** move a turbine, plan a stop, or talk to the home. The program works out what each of the first two costs in energy.

## 7. Roads, foundations and cables

**Task:** *Design preliminary civil and electrical infrastructure*.

*From the layout to its cost* does it in one go: the roads over the terrain, the earth to move, the foundations, the quantities, the cables between the turbines and the line to the grid. Give the point where trucks arrive and the point where the grid is.

**Look at:** the range of the earthworks. Public heights are off by some metres, and the volumes with them.

## 8. The cost

**Task:** *Assess project costs and economics*.

Give your unit costs once, in *Costs of this project*. Every tool reads them there. You get the capital, the cost of energy, the yearly cash flow and what moves the result most. The return, the life, the ageing and the years of construction are settings of the project, so that no two tools use different ones.

## 9. The report

**Task:** *Prepare reports, stage reviews and decision records*.

*What is still open* lists what nobody has settled yet. The *decision record* puts on one page what is known, how sure it is and where it comes from, with a place for the decision and for the name of the person who takes it.

No report says that a project is ready, complete or approved. That is for people to say.

## When something changes

Change a setting or move a turbine, and what rests on it is marked as out of date, with the reason. *Bring them up to date* works it out again in the right order. What does not rest on it stays valid. Earlier results are kept.
