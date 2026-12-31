# From the layout to its cost in one go

**What it does.** Runs eight tools one after the other from a project's layout, each handing its files to the next: access roads, earthworks, foundations, civil quantities, cables, the line to the grid, the cost table and the cost of energy.

> **[COMPLIANCE]** A first sketch for comparing options. Not a design, not a cost estimate for a lender, and not for financing decisions.

| | |
|---|---|
| Tool | From the layout to its cost in one go (`bohemian-wind tool run design_chain`), module *Preliminary civil and electrical works* |
| Label | Experimental |
| Code | `bohemian_wind/toolbox/design_chain.py` |
| Changes a project's result | No |

## What is handed on

| From | To | What |
|---|---|---|
| The project's layout | every stage | Positions, rotor, hub height, rating, hourly output, P50 energy |
| Access roads | Earthworks, foundations, civil quantities | The roads and the stream crossings |
| Cables | Line to the grid | Where the substation stands, and the reactive power the cables make |
| Roads, cables, line, civil quantities | Cost table and cost of energy | Lengths, concrete, steel and soil |

Each stage is a run of its own tool, with its own folder and record. Open any of them, change an input and run it alone.

## The energy at the grid

The cables take the output of the layout before the electrical loss that the layout assumes. What they leave goes into the
transformers and the line. What comes out is the energy at the grid connection with this design, and every stage gives the
same figure for it.

The layout's own yearly energy holds the assumed loss, 2.5 % at first, until you choose otherwise. In *Layout and energy*,
*Loss in cables, transformers and line*, *As this project's own cables and line give it* puts the loss of this design in its
place. The yearly energy, the costs and the reports then hold that one. Never both.

## Choices it makes

- The cables are counted in strings. The other two layouts stand in that stage's own result.
- Without a substation of yours, it goes to the point nearest to all the turbines together.
- Without the length of the line, it is the straight distance to the connection point and a tenth more.
- Of the voltages given, the figures at the top are those of the one that loses the least energy.
- The heights are those of the project. Nothing is downloaded.
- The roads keep out of what the site baseline and the restrictions register close to them. The cables go round the areas of the
  register. One that crosses a closed place of the baseline is named.

## The cost of energy

The last stage is the [yearly cash flow](cash-flow.md) on the terms of the project: its return, life, ageing, years of construction and tariff, as they stand under *Project economics*. So the cost of energy here is the one that every other tool gives for this layout. Without an entrance the roads stand on rough lengths, and the first line says so.

## In a report

*Preliminary works, grid and costs*, under Reports, sets these runs out in one Word document: roads, earthworks, foundations, quantities, cables, the line, your costs, the cash flow and, if you ran it, what moves the result. It takes the newest run of each tool that is up to date, alone or from the chain. A run that is out of date is named and left out. Nothing is worked out anew. Every assumption stands in one table at the end, beside the runs and the files they were given.

## What it does not do

- It does not change the layout by itself. The electrical loss that the layout assumed stands beside the one worked out here, with the net energy that each gives. `losses.csv` holds the layout's table with this design's figures in place of the assumed ones: the tool *Losses of the wind farm* reads it. The costs take them only if you ask for it.
- When the line would hold energy back, the design's losses are not used: that is a limit of the connection and no loss of a cable.
- It does not move a turbine because its road or its foundation is dear.
- A turbine that no road reaches stops the cost: without its road the figure would be too low. Without any entrance, the costs take the layout's shortest straight length, and say so.
- A stage without what it needs is left out, and the table says why. The program holds no prices: without your cost table the chain stops at the quantities.

## Limits

Those of each tool: [roads](access-roads.md), [earthworks](earthworks.md), [foundations](foundations.md), [civil quantities](civil-quantities.md), [cables](collector-network.md), [grid](grid-connection.md), [cost table](cost-table.md), [cash flow](cash-flow.md).

## Tests

`tests/test_design_chain.py`: each stage gives what its tool gives alone with the same inputs, and the lengths and concrete in the costs are those of the design.
