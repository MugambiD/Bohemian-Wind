# Changelog

What changed in each version of Bohemian Wind. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [semantic versioning](https://semver.org/). Until 1.0, versions ending in `-dev` are previews: settings, file formats and results may still change between them.

**[COMPLIANCE]** Every version produces screening estimates only. Nothing here is an accredited or bankable assessment, and it must not be used for financing decisions.

## [Unreleased]

### Changed
- **After a turbine was moved, the results come about a quarter sooner.** *From the layout to its cost*, the longest of them, is worked out by a second copy of the program while the noise, the view, the uncertainty and the comparison of models run in the first. It is the same calculation with the same figures. The second copy has no window, takes about 450 MB while it works, and ends with the update. It starts only where the computer has 2 GB of memory free, and *Stop* ends both.

## [0.9.0-dev] - 2027-01-02

### In short
The energy of a layout, its cost of energy and the ground under its turbines each have one record, and every page, tool and report reads it. What is out of date is named with its reason, and one button brings it up to date. One map for the whole project takes most of the window, and sixteen tasks are the way in.

**What can change a figure you have.** A project of an earlier version opens with its figures as they are. They can change when you bring it up to date:

1. **The losses in the cables, the transformers and the line** rest on the project's own output, and are taken off once. The energy that *From the layout to its cost* brings to the grid is about 2 % larger with the starting values. The yearly energy of the layout stays as it is.
2. **The cost of energy** has the same terms and the same lengths in every tool. In a project where one tool was given an ageing or several years of construction, the others count them too, and their cost goes up. *Alternatives side by side* and *Layouts and land side by side* take the roads and cables that were laid out, and your costs of today.
3. ***Site check from a boundary* and *Several sites side by side*** ask two sources for buildings, give no capacity while only one has answered, and leave out the holes of a boundary.
4. **A road can become longer, or be refused,** because none runs through ground that the site baseline closes.
5. ***Mast data*** reads only the logger files that are in the data folder now. A project whose files were replaced or taken away can give another result.

A result that an earlier version worked out in one of these ways is named as out of date, with what that version did. The older result stays in the project.

**Before you go back to an older version:** 0.8.0-dev opens such a project, may ask for *Layout and energy* once more, and says nothing about tools that are out of date. The project file as 0.8.0-dev left it is kept beside the new one.

### Added
- **Sixteen tasks, the shortest way in.** What a wind developer comes to do, from *Assess a potential site* to *Prepare reports*, each with its calculations, screens and tools at three levels: guided, advanced and the expert toolbox. A task says where your project stands in it and with which method it starts, and why. A task is a door and no step: any of them opens first. The twelve modules stay underneath, and every one of the 74 tools is reached from exactly one task. `bohemian-wind tasks` lists them, and an AI assistant finds them too.
- **Four jobs begin on the first page,** without a project and without another step before them: analyse a met mast, calculate noise, make a wind map, assess an existing layout. The last two ask for the wind, the positions and the turbine in one short form, run what is needed, and keep the result in a small project that can grow into a full one.
- **One map for the whole project, on most of the window.** It takes about 65 % of a window of 1536 by 864, where it had 31 %, and all of the width when the column beside it is folded away. It goes with you from page to page: the place, the zoom, what is chosen and the layers you switched on stay. The same page shows its result as the map, a chart or a table.
- **What a turbine has to say, in one panel over the map.** Choose a turbine: its energy, wind and wake loss, the ground it stands on, the nearest home with the noise and the shadow flicker there, its parcel and the agreement, every rule its place breaks, its road and its cable. They stood on six pages. What nobody has recorded is said to be not known.
- **All layouts in one table, with what changed and why.** *Scenarios* sets every kept layout beside the others: energy, losses, lengths of roads, cables and line, homes over a limit, ground by its state, capital, cost of energy and return. It says which turbines were moved, left out or added, and takes the difference in energy and in the cost of energy apart into parts that add up to it. There is no score and no rank. **You can mark the layout that you have chosen,** and the reports name it so. `bohemian-wind layout table FOLDER` and `layout choose FOLDER NAME` do it on the command line.
- **More to see on the map:** the slope of the ground as the siting rules read it, the land cover, the wakes behind the turbines, the substation with the line to the grid, and the turbines of the other layouts. The first three are worked out only when you switch them on.
- **A public reference turbine can be chosen directly** in *Layout and energy*. The program keeps a copy of it in your library. It had to be copied there first, in another tool.
- **One door for models.** One new file adds a model of wind flow, wakes, long-term correction or noise, or a method that learns from data. It then stands on the screens, on the command line, for the assistant and in the reports, beside the program's own. It is Experimental, never a default, and never recommended by itself. What it gives is looked at before anything is worked out from it, and a result says which state of the file made it. The program comes without any added model. How to write one: `docs/methods/adding-a-model.md`.
- **One list of what is out of date, and one button for all of it.** Move a turbine, change a setting or a cost, sign a parcel: the program names every result that rests on it, with the reason, on every screen. The roads, the grid, the costs and the cash flow used to look up to date. *Bring them up to date* runs them in the right order, and every earlier run is kept. The test is what a result was worked out from, and not when it ran: a calculation that gave the same again leaves the rest standing, and a turbine moved back finds its earlier results. `bohemian-wind update FOLDER` does it on the command line.
- **One record of the energy of a layout, from the wind to the grid connection.** *Layout and energy* shows the gross energy, the wakes, each other loss once, and what is left. Every tool, cost and report takes its energy from there. The loss in cables, transformers and line is the one that the table assumes, as before. You can choose the one that the project's own cables and line give in its place: the yearly energy, the costs and the reports then hold that one, and say so.
- **The ground under the turbines in six states.** Beside every layout, the one in use and every one that is kept, stand its turbines and megawatts on signed land, in negotiation, unknown, refused, restricted, and on ground that needs a check. The page of the layout, the scenarios, the tools, the decision record and the reports read one record, and name the parcel and the reason for each turbine. It is your own record, and no title search. **Refused land is now counted apart from land that nobody knows anything of; the two were one group.** A turbine inside a restriction used to count by its parcel alone.
- **One cost of energy for one layout.** The return, the life, the ageing, the years of construction, the tariff and your cost table are now settings of the project, under *Project economics*, and every tool reads them there. *From the layout to its cost* has fields for the life, the ageing and the years of construction. One layout could show three costs of energy, because each tool had settings of its own. A value that you type into one tool counts for that run, the result says so, and one click takes it into the project. The page shows the cost of energy on your own cost table, with the lengths of the roads and cables that were laid out. **In a project where a tool was given an ageing or several years of construction, *From the layout to its cost* now counts them too, and its cost of energy goes up.** With the starting values nothing changes.
- **ERA5 from open-meteo.com is read as it comes,** with its lines about the place, its units and its clock, wherever the program takes a long-term reference. It is the easiest way to ERA5, because it needs no account. `docs/methods/reference-data.md` says which model to choose there.
- **A scenario or a draft can be deleted,** with a question first; `bohemian-wind layout delete` does the same on the command line. The one in use stays.
- **A typical year for a mast that missed a calendar month.** *Layout and energy*, *Hour by hour*, now offers to fill the month from the long-term reference: hour by hour from ERA5 or another hourly series, else by the ratio of the monthly means. It is done only when you ask, every filled hour is marked as filled, and it can be taken out again. The yearly energy stays as it is.
- **What one tool was given need not be given again to the next.** A tool that opens in a project takes the cost table, the tariff, the length of the line, the hourly files, the parcels, the masts and more from the newest run that had them, and says under the field which run that was. *Alternatives side by side* has a field for the length of the line, so two layouts are compared without an extra file. The long-term methods begin with the references of the project's own long-term step. A field you empty stays empty.
- **Several reports can be asked for at once.** They are written one after the other, and wait while a calculation runs. A second click takes one off the line. *Create* used to answer that the program was still at work.
- **The sizes of *Layout and energy* in *Turbines side by side*:** name one, such as `4.5 MW, 163 m rotor`, among your own turbines. It stands there with the curve that a layout uses for it.
- **A handbook, in six chapters,** in `docs/handbook/`: where to begin, one whole project step by step, how each number is made, where every number has its one place, how the program is built, and the words it uses. Its lists of tasks, tools, models, settings, reports and commands are made from the program itself, so they say what this version does. `python tools/handbook.py` makes one page of it that you can search and read without a connection.

### Changed
- **Turbines are moved on the map of the layout.** Drag one and its panel shows at once, as a preliminary figure, what the move does to the energy. Then run the updated layout, screen its homes and keep it under a name, all on the same page. Turbines used to be moved on the site map, under another workspace.
- **Less on every page.** The side panels start folded. The inputs that matter come first; the methods, further settings and sensitivity are one fold further, and open by themselves at the level *Advanced*. What to check before relying on the figures stands once, above them: the first points in short, all of them at one click. The button *Guided workflow* is now the tab *Workflow* in the right panel. The toolbox is called *Expert toolbox*, and its one box searches the models too.
- **The module pages and *Environmental and social screening* stand on the same map.** The parts of the screening that are lists open with the list, and the map is one click away.
- **The report *Scenario comparison* is the table of the screen,** with what changed and why.
- **The folder of the Global Wind Atlas goes on** from *Several sites side by side* to *Site check from a boundary* and *Wind at a place without a mast*, and *Every model on this site* takes it too: it used to compare fewer models of wind flow where the folder stood with another tool. The sound power of the turbine is asked for beside the turbine, and counts for the screening as before.
- **One definition for each quantity the program asks for.** Its name, its unit, the value it starts at, where that value is from and what takes its place stand in one place. The tools, the settings of a project and the tables of assumptions read them there, so a setting has one name on every screen and in every result. 14 settings started at different values in different tools without a word. Where a tool still does so, the reason is written down. **No starting value has changed.** The new page [Settings and their starting values](docs/settings.md) lists them all; it is drawn from the program.
- **A tool that opens in a project starts with more of what the project knows:** the rated power, the cut-out and the tip height of its turbine, its noise limit by day and by night, the year of its shadow flicker, its roughness length, its elevation, and its hub height as the height of the wind. *Fitted wind against the records* started with 4,200 kW in every project, and *Foundation size and hard positions* with no rated power. Runs that exist keep what they were given.
- ***Layouts and land side by side* and the comparison of two scenarios price every layout on your costs and terms of today,** and on the lengths of its own roads and cables where those were laid out. They used to show the figure of the day a layout was kept. A layout without a design of its own stands on rough lengths and on the line to the grid of the last design in the project.
- ***Alternatives side by side* takes the lengths of the roads and cables that were laid out** for a layout, where *From the layout to its cost* has run for it. Where nobody has laid them out the table says "rough lengths". **This changes the costs of these alternatives.**
- **A cost that changes puts no energy out of date.** The first cost of energy beside a layout follows a changed amount, life or return at once. The layout used to ask for a new run.
- **The project file of an earlier version is kept** beside the new one, as `project as 0.8.0-dev left it.json`, before the first change is written.
- ***From the layout to its cost* takes less than half the time.** The roads are searched only as far as the turbine that comes next, a crane pad is looked at only where its slopes run, and the bill of quantities takes the volumes that the earthworks have just worked out. The cells, the checks and the figures are the same. *Noise and shadow flicker* takes about half the time too, because it looks only at the minutes when the sun can stand behind a rotor.
- **After one turbine was moved, the rest follows sooner.** *Where the turbines can be seen* looks again only from the turbine that moved, and the wind flow model works out its slow part once for all directions of the wind. The figures are the same to the last digit. *Every model on this site* comes after the results you wait for.
- **After a small change, *From the layout to its cost* is quick.** It takes from its last run every stage that is asked the very same: a new cost or tariff needs no new search for the roads. The record of a stage says from which run it was taken.
- **A new project gets a folder of its own name** inside the folder chosen under *Save in*, and the form says where before it is made. It used to go straight into that folder.

### Fixed
- **In a project of an earlier version, a file that changed puts every result that used it out of date.** You raised the prices in your cost table and pressed the button: the design followed, and *Yearly cash flow* and *What moves the cost of energy* stayed on the old prices with a green dot, as did a *Site check* after its boundary had changed. Runs of 0.8.0-dev and before did not note what they rested on, but they kept a fingerprint of every input file, and the program compares it now. A run without such notes never stands before a later one that has them.
- **A result that an earlier version worked out in another way is named and not used,** also in *Site check from a boundary*, *Several sites side by side*, *Layouts and land side by side*, *Alternatives side by side*, the decision record, the consolidated report, and the searches for a layout that were given a cost. The list says what the earlier version did. The record of a site check is not written from such a run.
- **One cost of energy also where the cost came before the design.** A cost that stood on rough lengths is out of date once *From the layout to its cost* has laid out the roads and cables. It stayed as it was. And a design in which a turbine has no road gives its too short lengths to no cost tool, whichever version made the earlier run.
- **A finished calculation is never taken for one that was broken off.** When a virus scan or a backup held one small file in the moment in which a calculation ended, the next one took its result away, or the copy of the result before it.
- **Homes, a baseline or a register that the project gets later reach the tools that ran before.** They were made anew without them, and then stood as up to date.
- **An update does not change which land parcels and agreements count for the project.** They are those that somebody gave last, and not those of the tool that happened to be made anew last.
- **A site check that is made anew on a day without the internet** takes the answer that the public map gave to an earlier check of the same boundary, and says from which day it is.
- **The ageing and the years of construction that you change put a search for a layout out of date** when it gave a cost of energy.
- **A report of an earlier version says that its results or your prices have changed since.**
- **A downloaded map of land cover or of tree heights is kept also when another program is looking at it.**
- **`tools/speed.py` says for each part how many runs were expected, completed and failed.** A figure with a run missing is marked as incomplete, in the table and in the file, and the script ends with an error.
- **A calculation started right after another one stays on the page.** While the page was still reading the project after the first one, a second one lost its card, its *Stop* and its result, although it was calculated.
- **A tool can be run as soon as its page is open.** Its form is filled in from the project a moment later, and a tool that was run before that said "Project folder is needed". It waits for the project now.
- **A button pressed straight after a number was typed works at the first press.** The press ends the typing, and the page was drawn again while the button was still down, so that nothing happened and you had to press again. A run that is started this way takes the number you typed, and does not start when that number is refused.
- **A number typed back is saved.** You changed a number, changed it back, and the page was drawn again before you left the field: the field then showed the one number while the project kept the other.
- **A calculation runs also when another program is looking at its last result.** A virus scan or the search of Windows often has a file open that was just written, and the program then said that the earlier result could not be set aside. It asks again for some seconds now. The same holds for downloads, baseline files and stored CFD runs.
- **What you have unfolded stays unfolded** when the page is brought up to date. *Losses other than wakes*, *More terms* and some others folded away again after each change.
- **The marks in the bar above a page follow what you type.** A page could stand there as out of date, or as up to date, until another one was opened.
- **Undo brings a loss back into its field too,** and a loss that is refused does not stay in the field.
- **The quick estimate on the map names a setting it cannot use,** such as a roughness of 0, by the name of its field.
- **The page *Costs* follows what you type on it.** A changed tariff, return or amount left the cost of energy and the return above it as they were until another page was opened.
- **A turbine that you have moved stays where you put it while the new layout is worked out.** It went back to its old place until the result came, as if the move had been lost.
- **The turbine is no longer named as changed when nobody changed it.** In a project of an earlier version the first new run of the layout put the results that rest on it out of date for that reason too.
- **`bohemian-wind bench` says how much memory it took on Windows too.**
- **The words of a tick box stand below it** in the narrow column beside a map. They were squeezed into half of it.
- **The overview opens for every task when something is out of date.** For a task with a comparison or a tool on its list, such as the one of the demonstration in Nepal, it stopped with an error after the first changed setting, and the window did not come back when it was opened again.
- **A page that cannot be drawn says so,** and every other page opens. One such page used to leave the whole window empty.
- **Every screen follows every change.** A layout that you marked as chosen, renamed or deleted stood in the table of all layouts as before until the next calculation, and the list of reports and the overview kept their open points. They are asked for again now after any change of the project.
- **After *Bring them up to date* a tool's page shows its new run.** It went on showing the run of before, as out of date, and its form kept the inputs of that run.
- **The card of a turbine no longer lies over the list of what is out of date**, nor over a message or a notice.
- **The open list of what is out of date stays as it is while the page behind it is drawn anew.** A click that had just begun could lose its button, and the keyboard its place.
- **Two questions at the same moment cannot stop the program any more.** While results were brought up to date, two readers could wait for each other for ever: the page got no answer until the program was started again. Nothing was lost.
- **The long-term correction works in the first days of a year.** From 1 January until the reference held a day of the new year, *Long-term correction* stopped in every project that asked NASA POWER.
- **The invented demonstration can be made on every day of the year.** From 1 to 5 January it stopped, and with it every tool that shows itself on it. The reference of the year that has just begun holds no day yet then.
- **A demonstration shows the same shadow flicker in every year.** It took the year after the one in which it was opened, so its hours changed a little on 1 January.
- **The hourly reference in the first weeks of a year.** NASA POWER gives its last weeks late. A year that was fetched before they were there is asked for again, and a year of which nothing is out yet is passed over and named. The first was kept as if it were whole, the second stopped *Long-term methods and references compared*.
- **Roads, cables and line stand in the table of all layouts without a cost table too.** They used to appear only when prices had been given.
- **The land tools show the parcels by the state of their agreement.** On their own pages the parcels were drawn in one colour. The map now names its colours too: signed, in negotiation, refused, unknown.
- **The cables of a design stand on the map.** After *Cables between the turbines* or *From the layout to its cost* only their substation was drawn.
- **A run that gives the same again is the same layout.** A kept scenario was no longer shown as the one in use after *Layout and energy* had run once more without a change.
- **The path of a file that you type is taken in when you leave its field.** It was lost unless you pressed Enter.
- **A design that left a turbine without a road prices nothing.** *From the layout to its cost* gave no cost of energy then, because it would be too low, and *Yearly cash flow*, *What moves the cost of energy* and *Cost table* still took its lengths. They now stand on rough lengths and say so, and the form gives the reason.
- **A cost tool takes the lengths that were laid out for the layout, also where its form names no file.** It used to take the shortest straight tree between the turbines. The length of the line goes from one tool to the next to the metre.
- **The time that was measured stands beside the data recovery.** The overview said "Data recovery 100 %" for a mast of ten months. It now adds the length of the record and how many of the 12 calendar months it holds.
- **An older layout says why a missing month cannot be filled in it,** and that one more run of *Layout and energy* is enough. The offer was missing there without a word.
- **Land that is known in part is called so.** The decision record, the overview and the stage reviews said "Land rights: unknown" above 46 counted parcels. Where parcels are on record and not all of them are signed, the state is now "known in part", with the count of each.
- **A kept scenario carries its own files** of homes, zones, boundary, site baseline and positions. When one of them was replaced or taken away since, the scenario came back out of date and nothing could make it whole. Now the files come back with it, the question before it names them, and the ones of now stay in `constraints/earlier`. A scenario kept by an earlier version holds no files, and comes back as before.
- **No road runs through ground that the site baseline closes.** A small place, such as a grave, was missed between the cells of the search, a road could be pulled across a closed area, and *From the layout to its cost* read the restrictions register only, not the baseline. The roads now keep the distance of each place. The finished road is checked, and one that cannot keep a distance is named. **A road can become longer, or be refused.** *Cables between the turbines* names each cable that crosses such a place.
- **Texts made from old logger files stay out of a new run.** The program keeps what a converter made from each logger file, and it used to read all of it again, also from files that had been taken away or replaced, or that belong to another folder of the same name. It now knows which file each text came from, by its content, and reads only those that are in the data folder. **This can change the result of a project whose logger files were replaced or taken away.**
- **A logger file that cannot be converted is named, with the converter's own reason,** in the findings, on the screen and in the report. It used to be passed over, or put down to a password.
- **An hourly series that cannot reach the energy it stands for says so.** The hours of a typical year were cut at the rated power and the rest of the energy was lost without a word: the losses of the cables and the line were then worked out for less than the layout gives. Hours of high output now count a little more instead. When no hours of the project can give the energy, the result says how much is missing.
- **The tools that go from hour to hour ask for hours in their real order.** *Generation against demand*, *Battery beside the wind farm*, the line limit that follows the weather and wind with sun took hours sorted by size, and gave a battery that nobody needs. They now refuse them, and say why.
- **No output is taken for a wind farm of another size without a word.** *Losses of the wind farm*, *Output by month, hour and direction* and *Cost of energy* now compare the capacity that was typed with the output or the layout it is used on.
- **The mouse wheel no longer changes a figure.** Turned over a number field that had the cursor, it stepped the value, and the program saved it without a word: an elevation, a hub height. Now the page scrolls and the figure stays.
- **What you are typing stays when the page is drawn again.** After a run, a saved setting or inputs filled in late, the field keeps the cursor and the text typed so far. A saved setting no longer takes away what stands typed in another field.
- **A finished calculation is kept when another program has the project file open.** Windows does not let such a file be replaced, and the result was taken away again ("Access is denied"). The program now asks again for some seconds. If the file stays closed, the result and its files stay, the new project file waits beside the old one, and the page says so until it is in its place.
- **Every tool that measures now takes a mast with NRG's logger files.** The mast data check left such a mast's records in a shape of their own, and the long-term methods, the gaps in the record, the cross-check between masts and the instrument check refused the project. It now writes the same file for every kind of logger. A project checked earlier is read as well: nobody has to check the mast again. The sensor tools find the text files that the check made of the .rld files.
- **A list of homes from another region is no list of this site.** *Layout and energy* counted homes that lie hundreds of kilometres away, and so the warning that no homes are loaded stayed away. It now says how far the nearest is.
- **Turbines side by side opens with no path in the field for the names.** In a project it was filled with the file of positions, and the tool stopped.
- **Parcels in negotiation have their colour on the site map.** They were drawn as unknown.
- ***Layouts and land side by side* asks for your table of agreements too,** and takes it from the run before. A parcel that only the table called signed counted as not recorded there.
- **The life of the project is no longer offered as the years of a long-term reference.** Both inputs are called "years" inside the program.
- **The electrical loss is taken off once.** *Cables between the turbines* and *Substation and line to the grid* started from an energy that had lost the assumed electrical loss of the layout already, and took their own loss off after it. Now they start before it. **This makes the energy that these tools and *From the layout to its cost* bring to the grid larger, by about 2 % with the starting values. The yearly energy of the layout stays as it is, and so does its cost of energy.**
- **No project is brought to another size without a word.** With another power than the layout's, the two tools scaled the project's output to it. They now stop and say so, and do it only when you ask. A table that adds up a year of 8,760 hours says so, since the yearly energy of a layout is for the average year of 8,766.
- **The Word reports go back too** when the program ends in the middle of a calculation on the command line that had written them already.
- **The electrical losses rest on the project's own output.** Without a typical year, *From the layout to its cost* took a wind of A 8 m/s and k 2 that belongs to no project, and a report could show two yearly energies for one layout. It now uses the hours that were measured, weighted to the layout's energy, or the project's own wind climate. The two cable tools take a project too. A wind that was typed in the form is named in the first line of the result. **This changes the electrical losses, and with them the cost of energy where the design's own losses are used.**
- **The first look at a site no longer calls inhabited land free.** *Site check from a boundary* asked OpenStreetMap alone, and where that map is empty it gave all the land and a large capacity. It now asks Microsoft's building footprints in the same check and says what each source shows. While only one source has answered, it gives no capacity and says why. A list of buildings of your own counts as the second source. *Several sites side by side* does the same. **This can change the land left and the capacity of a site check.**
- **A first look promises no more than is known.** *Site check from a boundary* and *Several sites side by side* gave a capacity for homes that somebody had seen but that have no coordinates yet, and for a list of buildings or a saved map answer made for another place. Now they give none, and say why and what to give them. **A hole in a boundary stays a hole** in both tools: the land inside it was counted as the site's. **This can make the land and the capacity of these two tools smaller.**
- **Fetched buildings and the land left are there at once.** The buildings from *Get buildings* stand on the site map as soon as they are fetched, also before there is a map of the terrain. *Land and constraints* works the land left out for the rules as they stand, before any turbine is placed, and says which rule could not be applied yet. Beside a layout that is out of date it shows the land that the next run will use.
- **A run shows at the click.** After *Run* the page could stand still for half a minute while the program read in what the tool needs, most of all when a map was being drawn at the same time. The page now says *Working* at once, *Stop* can be pressed from the first moment, and the reading in takes about a tenth of the time.
- **The map of a project with a full site baseline comes about ten times as fast.** Until a new one is ready, the last map stays there to look at, and a place for the site baseline can already be chosen on it. A rule changed on *Land and constraints* shows on the map and in the land left without another click.
- **No turbine is lost without a question.** A turbine dragged farther from the mast than the layout looks was left out of the energy, and a small note said so. The map now says it at once and asks before it runs: keep the turbine, with a wider search and a wider wind map where that is needed, run without it, or go back. A layout that leaves turbines out says so before any figure, with a button that takes them in.
- **Restoring a scenario says first what it changes.** A kept run comes back with the settings it was made with, and could take the site baseline off the project again without a word. The program now lists each setting that changes, as it is now and as it will be. You can take only the positions and keep the settings of now, and say whether the layout of now is kept first.
- **The decision record reads the restrictions register and the parcels** before it says that nothing is known. A record could say "Graves: none mapped" and "Land rights: unknown" while the register held a burial ground and the project 46 parcels. Entries kept confidential stay untold, and the record says that there may be some. The page of the land, the stage reviews, the permitting pack and Ask Bohemian read the same lines. The parcels stay on the map when their file is no longer on the computer.
- **Choosing another baseline file keeps the one that was in use.** It was taken away from the project, with everything drawn on it, and a kept scenario that rested on it could not come back. Every revision now stays in the project's `constraints` folder. A file with the same name and another content is kept too, under `constraints/earlier`.
- **A project that is moved with its files finds them again.** The wind data, the second reference and the atlas were kept by their full paths only, so after a move of the folder the next run did not find them. The program now also keeps the way to them from the project, and checks that they are the same files: no result goes out of date. It asks once for a file that it cannot find, and finds the others by the same move. The runs of its tools go along too: *Preliminary works, grid and costs* left out the roads, the foundations and the costs of a moved project.
- **A form that was filled from the project follows the project.** After a change of the data folder, or in another project, a tool still offered the folder and the files of before. What you typed yourself stays.
- **One thing is told in one way.** The length of a record stands in months everywhere, with the calendar months that are whole enough to count beside it. A count of homes says how many come from the open data and how many from the site baseline. Each length of road says what it holds: with the stretch on the pads, without it, or the line of a search that links the turbines.
- **Advice that you have followed is not given again.** The page of the long-term correction asked for a second reference when there was one. The parcels tool asked what the status "unknown" means. The turbine library counted a turbine only at the next run after it was copied there. *Turbine suitability* did not find the air temperature under some loggers' names.
- **No page of a Word report begins or ends with a single row of a table,** or with a caption whose table stands on the next page.
- **"Confidential" stands beside the name of a restriction,** no longer last in a folded part of its form. After *Add it to the register* the page stands at the register and says that it is working. The log of a layout counts a confidential entry without calling it "more", and on the map in a Word report the code of its area no longer lies on the name of a turbine.
- **The log of the program holds real faults again.** Every window that closed or moved on in the middle of an answer left thirty lines of error text there.
- **The volume of earth is told as a range.** *Earthworks of roads and crane pads* led with the volume on the heights as given, which can be a small part of what its own redraws of the heights show: 6,275 m³ against 25,300 to 36,300 m³ on one site. The range now comes first, in the tool, in the bill of the civil works and in the reports. The figures themselves are the same.
- **The energy methods use the mast's own air temperature and pressure** whatever the logger calls its sensors. For some masts they fell back to a standard density. **This can change that tool's figures.**
- **A turbine is chosen by a name that the program knows.** A name with a typing mistake was accepted, and the rated power and the rotor of the turbine before it stayed. Such a name is now refused, and the nearest ones are named.
- **A project carries its turbine with it.** The project kept only the name of a turbine from your library, so on another computer the layout could not be placed again. A copy now lies in the project, and one button adds it to the library there. A turbine marked as private is not copied: the page says that it stays on your computer. A project from before, whose turbine was a copy of a reference turbine, takes that one again with one button.
- **One name for the turbine in every report.** Some passages spoke of "the program's generic turbine" beside a layout with a turbine of the library, and then corrected themselves.
- **The wake study, the comparison of wake models and the production tables use the power curve of the project's turbine** when it comes from the library, and the first line beside the figures says which curve it is. They used a general curve of the same size. **This can change those figures.**
- **A turbine that is brought in keeps its own name and rotor.** In a project, *Bring in a turbine file* began with the project's name and the rotor of the turbine in use, and both won over what the file says. The lists of screening profiles and of data rights ended in an error there, because the project's name stood in the field for a new entry. These fields now begin empty.
- **The report on the works says why it holds two costs of energy.** *Cash flow* and *What moves the result* can be run with different settings, such as the ageing of the turbines, and each then gives a cost of its own. The first page now names both and the settings that differ.
- **A run that an earlier version worked out in another way is not taken for one of today.** The report on the works of a project made with 0.8.0-dev still held the energy at the grid as that version had worked it out, on a wind that belongs to no project. The report now names such a run, says why it is left out, and *Reports* offers the run again with one click and the same inputs.
- **Compare two wake models opens with two models that come with the program.** It opened with a model of FLORIS, which the setup does not hold, and its own example stopped at once. The list now says which models are not part of the setup, and a comparison of a model with itself says so.
- **A project that lies deep in its folders runs every tool.** *Baseline assessment* stopped with an error of Windows where the project's own path has more than about 100 characters. Its long file names are no longer written there, the folder of a run takes a shorter name where there is little room, and a path that is still too long is said in words, with what to do.
- **The line above the site map says that an estimate is on its way.** The first one after a run takes some seconds, and until then the line went on asking for a turbine to be dragged.
- **A record too short for the long-term methods is told so in words,** not with an error.
- **A project file cut off in the middle of being written** opens from the whole copy beside it.
- **A result file that is open in Excel or Word** is named when a run cannot write it, with what to do.

## [0.8.0-dev] - 2026-12-28

### In short
The environmental and social work in one place, with a register of every restriction. Two new tools for the mast: *Instrument watch* and *Gaps in the record*. Everything new is labelled Experimental.

**Three changes of what the program does by itself.** The first two can move a figure when *Mast data* runs again; the third holds for a new baseline:

1. **Mast data leaves out a cup that does not fit the other heights.** An iced-up or worn cup can read next to nothing in a strong wind for weeks. On 4 of 37 public masts this moved a mean, by up to 6 %. The findings name the records, and a switch turns it off.
2. **A vane that stands still is left out for the whole spell,** also when single records are missing. On 3 of 40 public masts and LiDARs.
3. **Nine categories of the site baseline have no starting distance any more.** Protected areas (500 m until now), nests and other sensitive habitat (500 m), graves (100 m), sacred sites (200 m), heritage sites (100 m), airports (3,000 m), radar (5,000 m), military areas (500 m) and quarries (300 m): in a baseline made from now on their distance is "not known: ask". Their own ground stays ruled out, and the number of distances not known stands beside the land left. **No land comes free in a project you have:** it keeps every distance it had, as its own working value, and a file named `Baseline1` or `Baseline2` is read as before.

**Before you go back to an older version:** 0.7.0-dev opens such a project and does not know its restrictions register. Its layout keeps only the simple stated distances from it, and says nothing about the rest: drawn areas, height limits, areas without any works. It also gives the nine categories their old starting distances again. *Mast data* run there takes the records of a frozen cup in again. Projects made with 0.7.0-dev open here as they are and keep every distance they had.

### Changed
- **Mast data leaves out a cup that does not fit the other heights (Experimental).** Ice or wear can leave a cup turning at a small part of the wind for weeks, and the checks let it pass. Now such records are left out, and the findings say how many, when, and the mean with them and without. **This can change the mean of a mast:** on 4 of 37 public masts it did, by up to 6 %. A switch beside the height to work from turns it off. A result you have stays as it is until *Mast data* runs again.
- **Environmental and social screening is one page in seven parts:** what is there; whom to ask, and what to study; studies; what they rule out; the layout against them; stops and quiet modes; standards, conditions and promises. None has to come before another, and every tool is reached from its part. Fifteen domains, from settlements to effects of several projects together, are the order of the page and of the records, with things to look for in each.
- **The names of the two stages.** "Baseline studies" are the baseline from the desk (`Baseline1A`) and the one checked in the field (`Baseline1B`). "Environmental studies" are the restrictions they lead to. The program writes the new names, and reads the old ones.
- **A desk baseline looks further for two kinds it already asked for:** airfields to 30 km and protected areas to 20 km. They take no land; they are named, so that somebody asks.
- **The tool *Two baselines compared*** has a new name. It was *Baseline and environmental studies compared*.
- **Three figures with one meaning everywhere:** "By itself", "Only this one" and "All together", on the page, in the tools, in the Word record and in the files. "Alone" meant one thing on the baseline page and another in the tool for wildlife stops. In `assessment.csv` the columns are `by_itself_km2` and `only_this_one_km2`.

### Added
- **Published reference values, offered and never applied.** 32 figures from standards and guidelines, each with its place in the text, its kind and how it is measured. Try one as a scenario, or take it as a working value of your own. A reach for asking is never drawn as an area without turbines. `docs/methods/values.md` lists them, and what could not be opened.
- **Your own list of rules for a country,** each with the law, its section, the day you checked it and who is exempt. The program ships none.
- **A restrictions register.** Every restriction the environmental and social process gives has one record: what is limited, by what rule, who set it, on which paper, how firm it is and until when. The layout keeps every active one it can work out. A value nobody knows yet is "not known", never 0. The register is a file of its own that QGIS opens, with a revision for each milestone and every change dated. The distances somebody has stated become records without loss, and an older project gives the same land. How it works: `docs/methods/restrictions-register.md`. Experimental.
- **The register on the page, on the map and in Word.** Enter a restriction in a form that asks only for what its rule needs, draw it on the map, or bring a table. The ground of each stands on the map as a layer, in red where the layout does not keep it. The new report *Restrictions record* holds the register by domain with every paper, whom still to ask, and the conditions with their dates.
- **The stage reviews name what the register leaves open:** distances not known and whom to ask, questions nobody has asked, restrictions in dispute, and approvals past their date or near it.
- **Restrictions measured the way they are written.** From the tower, the foundation, the blade tip in plan or in three dimensions, to the nearest point, the centre, a height or a radio link. A change of rotor or hub works them out again. A height limit above sea level uses the ground height under each turbine, and without one the answer is "not known".
- **Roads, cables, the line, the substation and the crane pads are checked too,** each for the restrictions that hold for it. *Access roads* and *Cables from the turbines to the substation* go round the areas without any works, and name each metre that does not. Noise and shadow flicker limits at a home are checked against the project's own screening.
- **Confidential entries.** A nest, a grave or a shrine can leave the project as an area without its reason, on cells of 1 km, or not at all. It holds for map files, tables, saved maps, Word records, the permitting pack and the command line. Every figure is still worked out with it, and each file says how many entries it does not show.
- **Standards, conditions and promises.** Four published numbers of the World Bank Group beside the layout: kept, not kept or not known, with the homes and turbines named. What a reviewer asks by the eight IFC Performance Standards, in our own words, each answered with its paper. And every condition and promise with its dates. Three lists, and no verdict in any of them.
- **All stops and quiet modes on one clock.** A new tool puts the stops for wildlife, the calendar of flicker stops, the plan of quiet modes and the operating rules of the register together, minute by minute. A turbine that stands for two reasons at once is counted once.
- **The land by domain and by kind of works,** and the energy of one restriction both ways: what it takes by itself, and what comes back when it alone is taken out.
- **The tool *Restrictions register*,** and `bohemian-wind restrictions` on the command line: list it, check what is open in it, write it out.
- **Closed areas can be counted from the blade tip.** The form for an outline asks from where it is counted; the tower stays the starting choice. Where the blades of a turbine reach into closed ground that its tower keeps out of, the page and the Word record name the turbine and the metres.
- **Ask Bohemian knows the restrictions register.** How many entries it holds, which are active, disputed or not known, who set them and on which paper, and the land they take by themselves, alone and all together. Every figure is the register's own or the assessment's. A confidential entry is counted and never named.
- **Ask Bohemian asks back.** Where a question fits two kinds it says "Did you mean … or …?" with two buttons, and answers nothing until you choose. "And T12?" is read with the question before it, for as long as the panel is open; nothing of it is written. *What it can answer* lists the 32 kinds of question. It still needs no language model.
- **No verdict on compliance or approval.** Asked whether something is compliant, approved, permitted or lawful, Ask Bohemian says that this is for the authority to say, and shows what the register holds.
- **Instrument watch (Experimental).** Goes through the logger files as they came in and says what a daily check would have reported, and when. New beside the rules: a cup against its twin at the same height, which shows one that drops out for ten minutes now and again or reads some per cent low, and two vanes against each other. A cup that gives no record for a day raises an alert, also from the first day. When two heights cannot both be right, a third one tells which is wrong, and only that one is named. It suggests, and changes nothing.
- **Gaps in the record (Experimental).** Rebuilds the gaps of a cup from the other cups of the mast. It first hides stretches of your own record, rebuilds them five ways and shows the error of each, and it takes the simplest way that does as well as the others. The measured record stays as it was, every rebuilt record is marked, and data recovery counts measured records only. Every gap is listed with the reason why it was not rebuilt, and one before a cup began or after it ended is rebuilt when you ask, with a mark of its own. Weeks in which a cup read a small part of its neighbours teach nothing. The error is tried with the same cups silent as in the real gaps.
- **Which flow model do your masts speak for?** *Test the flow models on your masts* now answers in one line, and "Evidence insufficient" is one of the answers. The model is chosen with each pair of masts left out in turn and judged on that pair. A model is never preferred for being advanced.
- **The next mast.** *Where to put the mast* can take the masts you have already, and then ranks the candidates by what each adds to them. It says so when none adds much.
- **Do the masts err the same way?** *Correct a wind map with masts* says whether the map has a common error, which a factor can take out, or errs in different ways, where a factor carries the error of some masts to others. No value of the tool changes.
- **The rights register knows three more uses:** learning from several owners' data together, passing on the records, and passing on a trained model. No use carries another. Entries you have stay as they are.
- **For research: instrument checks side by side on measured masts.** Three commands read a published campaign into one form (`python -m bohemian_wind.ai.masts`), list candidate faults for an engineer to confirm (`python -m bohemian_wind.ai.labels`), and set the rules, the physical check and the learned check against the confirmed ones, each using only what was on record at the time (`python -m bohemian_wind.ai.comparison`). A fourth sets the checks on twin cups beside those of today (`python -m bohemian_wind.ai.pair_checks`). Experimental. Nothing in a project uses them.
- **For research: ways to correct a wind map, compared** (`python -m bohemian_wind.ai.map_frame`): the map as it is, one carried from the nearest mast, one factor and a learned relation, each judged at sites whose whole region was left out. With fewer than 65 independent sites in 10 regions it learns nothing and says "not enough sites". Experimental.
- **`bohemian-wind ask --score QUESTIONS.csv`** scores how a file of questions is read, by kind and by language. A file of 419 questions comes with the tests.

### Fixed
- **A vane that stands still is left out for the whole spell, also when single records are missing.** The check wanted six hours without a gap, so a vane that had failed came back into the wind rose after every missing record. No limit changed. On public masts nothing else is touched: three of 40 have such spells. In the demonstration *Adigala* the share of the north sector falls from 5.4 to 4.4 % of the records; the mean wind stays, and the net energy changes by less than 0.1 %. A project you have keeps its results until its mast data are run again.
- **Ask Bohemian reads whole words.** Letters inside another word no longer count as a word, a few other words for the same thing are known, and one slip of the keys in a long word is put right. What you are typing stays when the panel is drawn again.
- **Shadow flicker on sites with more than 500 homes.** The page said "No home was in reach of the screening" beside homes with many hours of flicker, and a limit in hours a year in the register was called kept. Both read the full table now. A screening that holds no hours is "not known".
- **The *Restrictions record* counts the entries it shows without their reason.** It said "0 entries" while one was in force. Now it says how many there are, how the layout stands to them, and draws each with its code on the map. The credit line under that map is no longer cut.
- **The form for a new feature promises no distance the program does not keep.** For graves, nests, protected areas and the six others it says "not known: ask", and whom.
- **The page no longer slides up.** With the guide open, a jump to a form could push the top bar out of the window.
- **The mouse wheel moves the page, not the map.** It zooms the map with Ctrl, or after a click into the map.
- **A tool that was open before the project's data were there** fills in its files when they are.
- **A change on the environmental page no longer seems lost for some seconds.** The window looks now and then whether another program has changed the project. A look that began before a change could bring the old figures back to the screen until the next one. The project itself was right.
- **The land left says what is still to be taken off,** wherever it stands: before slope, wind and the search radius, and what the layout had after them.
- **"Whom to ask, and what to study" begins with whom to ask.**
- **A report, a map file or a pack made with a trial build says so.**
- **The foot line names the background of the maps from the start.** It said "terrain only" until the first map was drawn, also on a computer where streets from the internet were switched on.
- **The guide keeps to the task you chose.** *Worth looking into* gives a question of that task, or nothing: it no longer speaks of homes and shadow flicker while you analyse wind data. "In any order" is said only where there are three modules or more, and a calculation at work is shown as *Being calculated*, not offered again.
- **The overview no longer lists the modules three times.** In the guide they are one line there, and open when you want them.
- **On a narrow map** the list of backgrounds is no longer cut, and the place under the pointer stands above the credit line.
- **The last page of the setup program** names Bohemian Renewables Kenya in full, as the first one does.

## [0.7.0-dev] - 2026-12-25

### In short
A baseline assessment of the site, the same map on every page, and calculations that can be stopped at any moment and never leave half a result. The baseline assessment is labelled Experimental. No default has changed: the demonstrations give the same figures as with 0.6.0-dev.

**Before you go back to an older version:** a project with a baseline made in 0.7.0-dev opens in 0.6.0-dev, but that version cannot run its layout, because it does not know five of the new kinds of feature. Projects made with 0.6.0-dev open here as they are.

### Added
- **Baseline assessment: what is there, and what it rules out.** The first item of *Environmental and social screening*. Start a desk baseline from open data (OpenStreetMap is asked once, when you press the button), bring a baseline file, or add features on the map. The page shows the no-build area, the no-turbine area and the land left, what each category takes and takes alone, and where each distance comes from. It says first that nobody has checked a desk baseline on the ground, and it never shows a bare 0: a category is confirmed present, confirmed absent, none mapped, conflicting or unknown. It takes in what the project knew before (your homes, your zones, the buildings you fetched and your own setback), so no land comes free by starting one. The tool of the same name does it on a boundary file without a project. How it works: `docs/methods/baseline-assessment.md`. Each feature is called by its name or by what it is, with where it is, and every turbine of the present layout that stands outside the project area or in the no-turbine area is named.
- **Distances somebody has stated always hold.** A distance that an authority, an expert or a neighbour has stated for one place, or that you have promised in public, is entered once. The layout keeps it, every scenario is checked against it, and one that the present layout does not keep is the first finding, with the turbines to move or drop.
- **Take one constraint out and see what it frees,** in land and in energy. Nothing in the project changes.
- **Desk, then field.** Mark each feature as seen, changed, new or gone, with a note and a photo. The page shows what the visit changed in the land left and in the homes. *Site baseline record* writes it all in Word, and the map files open in QGIS and Google Earth.
- **The same map on every page.** The module pages, the overview, the wind map, the layout, the noise screening and every tool whose files hold places show the site on one map, each with its own layers on: relief and contour lines from your own terrain, the land that is left, the wind in the colours of the printed map, turbines with their rotors, homes with their noise, parcels, roads, cables and the site baseline with its distances. It needs no connection, and a project that is only looked at stays as it was, to the last byte. One panel holds the layers and the legend. What you choose on a map is chosen in the table, the chart and the right panel as well.
- **A ruler, the place under the pointer** in latitude and longitude and in UTM, and **a picture to keep**: the map as it stands, with its legend, scale, credits and the screening notice.
- **Streets behind the map when you switch them on,** from OpenStreetMap, or **a map source of your own** (XYZ or WMTS), for imagery you hold a licence for. The map says what is sent and to whom, the program fetches only what is on the screen and keeps it for the next look, and a refusal is said in words. Your source's address stays in the settings of the computer, never in a project or a report.
- **CFD: solvers on this computer.** A new tool tries 1, 2, 4 and 8 solvers side by side for a few minutes and keeps the count that moves the most air while the computer can still be worked on. It also gives the memory left free and the megabytes written to the disk a minute. You can also set the count yourself. `bohemian-wind cfd trial` runs a real case for two minutes and stops it, to show how a computer takes it.
- **Ask Bohemian answers everyday questions:** the mean wind, where it comes from, how many turbines, the capacity factor, the nearest home, what is up to date, what a word means and more, each from the completed runs. To "Is this a good site?" it gives no verdict.

### Changed
- **The decision page reads the site baseline.** Homes, protected areas, heritage sites, airfields and towers say what the baseline holds and whether anybody has seen it. A person's "none" against a mapped feature shows as conflicting.
- **The guided workflow follows the twelve modules.** It was a numbered chain from the mast data to the scenarios, and left out the land, the campaign, the baseline, roads and cables, the grid, the costs, the reviews and the reports. It now shows the modules your task touches, under Explore, Measure, Design and Decide. Each asks its question until there is work in it, then says what came out. Nothing has to come first: a calculation that cannot run yet names the one it waits for, and when nothing is missing the guide points to the first open question of your project. *Run workflow* runs what it ran before.
- **The screens use their space.** Cards are as tall as what they hold and fill their row, long lists fold ("Show all 18"), and a module's page lists its tools with what each needs and gives, with the site's map beside them. In a project it also says what you still have to add.
- **The twelve modules are there at once.** They used to wait until every tool was loaded, a quarter of a minute the first time. The latest runs and the list of models fill in afterwards. The list of models names the wake library without loading it, so the first map comes sooner.
- **Nothing is cut at the window's edge,** from a small laptop to a large screen: the top bar and the foot line give up words before they lose a button, and table headings wrap. The notice, its button and "Stop" always stand whole in the foot line, also while something with a long name works.
- **A run calculates and writes no report.** The three Word reports and their PDFs used to be written after every run, which added a minute or more. *Reports* writes the one you ask for, and says when a report there is older than the last run. A run from the command line still leaves them beside the results.
- **The work of a run is shown at the top of the page,** for the calculations and for the tools. "More settings" stays folded unless a value in it was changed.
- **Every calculation can be stopped, the last one of a run too.** "Stop" stands there as long as anything works. The run ends within seconds, also while it waits for the internet or for the converter of a logger's maker. What it had written is put back, your last completed result stays as it was, and what the run had finished before is kept.
- **A choice is said in words.** The forms of the tools showed the program's own codes, such as "srtm" or "iso_1996". *Where to put the mast* can take the terrain the project already holds, and begins with it in a project: it needs no internet then, and speaks of the same ground as the project's energy.
- **The terrain fills the map.** Grey bands stood round it on the Overview and on other pages. The first look now goes closer as long as every turbine stays in it, and where that is not enough the ground's own colour goes on.
- **The time foretold for a CFD run comes from this computer's own last run.** A run writes down the pace it showed. The first line of the next one gives its hours from that pace and names the day of that run. On a laptop that works at half the pace of the computers the figures came from, the first line said 2.5 hours and the third minute said 8. A run on its battery and one on mains power each keep their own pace, and a computer that has made no CFD run is told that its hours come from other computers.
- **No page is half empty.** The settings of the wind map and of the long-term correction use the whole width, the page of the campaign design shows what a mast and its place need, and the page of the reports lists what each report holds.

### Corrected
- **A calculation leaves its whole result or nothing, also when the program or the computer ends in the middle of it.** After a crash, "End task" or a power cut the files of that calculation could be half new while the page still said "up to date": a turbine table, maps and an hourly output of a layout that was never finished. The next time the project is opened, everything is put back as it was before that calculation, and the page says so. A calculation that fails, and one broken off with Ctrl+C on the command line, are put back at once. While one copy of the program works on a project, another does not start a calculation on it. The project file is on the disk before it takes the place of the old one.
- **The outline of the study area drawn round a project area** lay inside it instead of outside, on the map and in the exported files. The calculation always used the right one.
- **The size of the project area is one figure on every page and in every report.** The site baseline took a degree of latitude to be as long as at the equator, so the area came out too small far from it: by 0.2 % at 25 degrees and by 0.8 % at 51.
- **A baseline status written as "unverified" is read as not visited.** It was read as verified.
- **Microsoft's building footprints are named with the licence they have,** the Community Data License Agreement, Permissive 2.0. The demonstrations and the baseline guide still named an older one.
- **What you ask for in the first seconds after the start no longer ends with an error** such as "partially initialized module". Two answers that loaded the same library at the same moment could meet one that was only half there. The parts of the program are now loaded one after the other.
- **A map never stays behind the project.** An answer that came late could leave the map of an earlier state on the page.
- **A click is no longer lost** when an answer arrives and the page is drawn again between the press and the release of a button, or when a short message lies over the place that is clicked.
- **The table of two baselines and the check of a baseline with thousands of buildings** need far less memory.
- **[COMPLIANCE] Ask Bohemian answers "No" first** to any question about banks, loans, lenders, investors or bankability: these are screening estimates, and they must not be used for financing decisions. It used to say that it did not recognise the question.
- **Two windows with two projects can no longer mix them.** Every change and every run carries the project it was made for. When another window has opened a different project, the older window says so, changes nothing, and offers to go back to its own project or to show the new one.
- **A layout without homes says so first,** on the page, among the open points and in the Micrositing report. No screen writes a distance kept from homes when none are loaded. Before turbines are placed, the program asks: get the buildings from open data, run without homes, or do not run.
- **Logger files behind a path longer than Windows opens are read.** Windows opens no path of more than 259 characters by itself, and such files were passed over without a word on the screen.
- **A logger file that cannot be opened is the first finding and an open point,** with its folder, its dates and the reason. The days it covers used to be reported as a gap in the measurements.
- **A CFD run leaves the computer usable.** Its solvers run below the priority of other programs and only a few at a time: one for every four processors and four at most, half of that on a laptop on its battery. Ten at once on a 16-thread laptop were slower than one alone and froze the computer. The memory that is free counts, not the total.
- **A CFD run can always be stopped.** "Stop" stands beside the work on every page and in the foot line, for the wind map and for the tools, and one click ends every solver. Without the page, "Bohemian Wind - stop the CFD run" in the Start menu or `bohemian-wind cfd stop` do it, and a page that gets no answer for ten seconds says so. The last completed result is kept.
- **CFD solvers never outlive the program.** Closed, crashed or ended in Task Manager, it takes its solvers with it. What an earlier copy left is taken away at the next start, and the page says so. No other program is touched.
- **Closing the window during a run asks** whether to stop the run or to keep it running.
- **A window left over from a copy of the program that has ended** says so within seconds, shows nothing as going on, and comes back by itself when you start the program again. It used to go on saying "Working", with a Stop that did nothing.
- **The run's log says what the computer goes through:** free memory and what goes to the disk, and a table of both beside the run.
- **A CFD run says its own pace.** Two minutes in, it gives the time left at the pace of this computer. When the solvers are more than twice slower than estimated (a weak charger, the battery, little free memory), it says so and runs half as many at a time from there on. When the processors at work stay below their rated clock on mains power, it says that too and names what you can check: the power mode of Windows, the maker's own performance setting, heat. Times are said as one says them: "6 minutes", not "0.1 hours".
- **Every run is called by its name.** The working card and the foot line used to show "a tool" or the program's own short name for it.
- **A map keeps the name of the method it was made with.** Choosing CFD without running it used to relabel the linear map.
- **The Reports page and the report count the same open points,** and the contents list names every chapter, the last one included.
- **"Choose file" opens a window that shows files,** and one logger file is accepted wherever a folder of them is.
- **One record that a campaign marked for many sensors is one finding,** and it says what is missing, not eleven findings that say nothing is wrong.
- **A demonstration and an empty site baseline can be made in a deep folder** on Windows, where they stopped with an error.
- **Small things:** the Enter key creates a project, "Switch project" stands beside the project's name, a result says which version made it, a header without a time zone says so, the foot line says "Map background: terrain only" and not "Offline", and what is out of date is named as on the screen.
- **Noise and shadow flicker without homes offers "Get buildings",** and not the same run again. What stopped a run now stands at the top of the page.

## [0.6.0-dev] - 2026-12-23

### In short
Engineering work across all twelve modules, with tests against public measurements beside it: three operating wind farms, 47 met masts, a measured hill and published examples. Every new tool and model is labelled Experimental. No default has changed. The [engineering register](docs/engineering-register.md) lists every tool and model with its method, its limits and its tests.

### Corrected
- **Land marked "unsigned" or "unsecured" no longer counts as secured** in the table of layouts and land. Older tables may change for such files.
- **The reports work on Python 3.10 and 3.11 again.** Two lines that only newer versions read stopped the Word reports and the permitting evidence there. The Windows program was never affected.
- **Points north and south of a site are held by the map far from the equator.** Two factors were exchanged in the tools that work without a project. At 60 degrees north the map reached half as far as it should.
- **A home or a turbine whose place cannot be read stops the file and is named.** Such a row used to be left out without a word, and the noise and flicker were worked out without it.
- **Outlines in a homes file do not count as homes, and the result now says which they are.** A turbine written twice in a file, as WindPRO does, counts once in every tool.
- **CSV files from Excel in any language are read by every tool, and so are Excel workbooks:** semicolons, decimal commas, Unicode text and dates with the day first. Most tools refused them or stopped with a Python error. See [files you bring](docs/files-you-bring.md).
- **An energy that rests on part of the rows says so,** and a check of the cups with hardly any records gives no all-clear.
- **Two wind maps that disagree leave an open point** in the stage reviews and in the wind resource report.
- **The mast's top anemometer and the one worked from are told apart** in the Word reports.
- **Buildings known only from open data are called mapped buildings,** and not homes, on the maps and in the siting rules.
- **OpenStreetMap is asked once for the whole area** before it is asked in parts, which took minutes where few buildings are mapped.
- **Blockage works with the Jensen wake as well,** and a limit of a design class typed with a slip (16 for 0.16) is refused with its range.
- **The privacy page names every service the program can ask,** the new downloads of land cover and tree heights among them. A test now compares the page with the code.
- **The turbine and wake tools find the scatter of the wind in every mast file.** The records of some loggers were kept without it.
- **The time foretold for a CFD run** comes from measured runs. On a small computer it was many times too long.

### Added: land and layouts
- **Take a landowner out of a project, or add one,** and see the turbines that go, those that can be placed again and what a new layout gives: capacity, energy, roads, homes, rent and cost.
- **Land parcels with owners, agreements and rents,** read and checked for double claims and gaps. **A layout on signed land only,** and what the next signature would bring.
- **Search for a layout by the goal you name,** or between two or three goals; see how many turbines are worth it; and choose positions together with quiet modes. On two public sites it gave 0.4 to 1.6 % more energy than the program's placement, by the same wind map and wakes.

### Added: measurements
- **A mast that comes as a plain table is read:** CSV, text or Excel from Windographer, Kintech, Ammonit, a database or a colleague, in any language's decimals and dates. It needs a time and names that hold the height, such as `ws_80m` or `Speed 80 m [m/s]`. The result says how every column was read. A public mast gives the same figures from its table as from its own files. See [files you bring](docs/files-you-bring.md).
- **Your own exclusions and corrections, signed.** A file with one line a decision: sensor, period, reason and who decided. The result shows the mean with and without it. An unsigned line is refused.
- **Sensor health:** the mast's shadow, steps, slow wear, slipped vanes and a wrong clock, found from the records.
- **Long-term methods and references compared** on time they have not seen, with the simplest one the evidence supports. ERA5, ERA5-Land, NASA POWER hourly and a second mast are read as they come. A logger clock changed in mid-campaign is noticed.
- **An uncertainty budget for every cup and height,** and **shear, veer, turbulence and rotor-equivalent wind** in one tool.
- Thirteen ways to carry the wind upwards were compared on 47 public masts. None was shown to be better than the present one.

### Added: wind flow
- **Several masts in one wind map.** A list of masts ties the map to what each of them measured, direction by direction, on shared records. A tool first shows what the masts say of each other and what changes at every turbine. With the turbines of a held-out farm as masts, two joined were 7.5 % closer than the nearer one alone, and three 10 %.
- **Forests with a height.** The roughness model can take a free world map of tree heights, or your own: a forest then lifts the wind as well as slowing it. A choice, off at first. On two hilly farms it changed the error by 1 to 3 %, once each way.
- **The ground does not foretell the shear.** At 41 public masts the land cover upwind explained hardly any of the shear they measured. The program goes on using the measured shear, and the land-cover tool now says why.
- **Test the flow models on your own masts.** Each mast predicts the others; the errors stand beside the simplest guess.
- **A roughness map from land cover,** and the **terrain far around the map** in the linear model. Both are choices, not the default.
- **Where the wind map can be trusted,** and where one more mast would help most.
- **CFD: has it settled, and does it depend on its cells?** A direction that has not settled is no result, and the map says so.
- **WindNinja** can be used when it is installed.

### Added: turbines, wakes and energy
- **What each turbine brings:** the energy it really adds to the farm, the road and cable only it needs, and what each of its MWh costs on your own costs, beside your tariff. Also for all the turbines at the end of one road.
- **Your own turbines:** bring in curve files, checked and kept in a library on your computer, with seven public reference turbines beside them. Curves follow the site's air density.
- **A site beside a turbine's design class,** item by item and never as a verdict.
- **What the wake loss rests on:** neighbouring farms, wind direction, calm and turbulent air, how wakes add up, blockage, and turbines stopped for some directions. It also shows the wake loss by day and by night, from the mast's own records.
- **Every loss in one table,** none counted twice, with those that follow the hours worked out.
- **An uncertainty table you can change and link,** P50 to P99 for one year, several and the long term, worked out in two ways. No P90 over complex terrain or without a mast, as before.
- **Output by month, hour and direction.** A fitted wind against the records themselves. **Repeat a run** and see whether the same figures come out.

### Added: homes, land and nature
- **Noise in octave bands by eight named methods,** CNOSSOS-EU among them, side by side.
- **Limits by wind speed and time of day, with neighbouring farms,** and the quieter modes that keep them.
- **A calendar of flicker stops, a map of where turbines can be seen,** and wildlife stops turned into hours and energy.

### Added: roads, foundations, cables and the grid
- **The electrical losses of a design** go into a loss table you can use, and into the costs if you ask for it.
- **Access roads with a limit on their gradient,** earthworks with the band that the height error gives, foundation sizes, and a bill of quantities at your own rates.
- **Collector cables** in three kinds of layout, sized, with losses. **Connections to the grid side by side,** a line limit that follows the weather, and wind, sun and a battery on one connection.
- **From the layout to its cost in one go:** the eight tools from roads to the cost of energy run one after the other, no figure typed twice, and the electrical loss of the design stands beside the one the layout assumed.

### Added: costs
- **A Word report of the works, the grid and the costs:** roads, soil, foundations, cables, the line, your costs and the cash flow of the present layout in one document, with every assumption in one table. A run older than the layout is named and left out.
- **A cost table item by item, the yearly cash flow, what moves the result, and alternatives side by side.** All on your own costs; the program holds no price list. Tax and a loan are illustrations you ask for.

### Added: Ask Bohemian and other programs
- Ask Bohemian answers on uncertainty, losses, wakes, the quality of the record and your masts' verdict on the flow models, and names the tool that fits a question.
- `bohemian-wind tool list --json` and `tool describe KEY --json` for other programs. An assistant's list of tools always arrives whole.

### Faster
- **Several steps in one go write the Word reports and their PDF copies once,** after the last step, and not again after each.
- A turbine is built once and kept while the program runs.

### Tested against measurements
- **Between the turbines of a hilly farm the default wind map has 41 % less error than taking the wind as the same everywhere** (Hill of Towie, held out). Between masts 5 to 14 km apart it helps with the mean wind and not with its energy. See [flow models](docs/validation/flow-models.md).
- **The whole chain on three operating farms:** with the wind map and the wakes together, the energy of a turbine is 3 to 9 % off on average, against 8 to 14 % with neither. On the held-out farm the total came out 6 % low and missed its 5 % mark. See [farm energy](docs/validation/farm-energy.md).
- **Ten long-term methods on 20 public masts:** none was better than the present one. How well the reference follows the mast matters more than the method. See [long-term methods](docs/validation/long-term-methods.md).
- **The default wake model** passed its mark on gentle ground, narrowly, and missed it in hills. Together with the wind map, on a third farm held out for it, its error is 43 % smaller than alone, and it still misses the first mark in hills. See [wake models](docs/validation/wakes-operating-farms.md).
- **Wakes in calm and in turbulent air:** on three operating farms the default wake model foretells on average how much deeper wakes are in calm air (0.038, measured 0.039). One turbulence for each record did not bring the total loss closer there, so the layout keeps one for the year. See [the same page](docs/validation/wakes-operating-farms.md#calm-air-and-turbulent-air).
- **The sector Weibull** that gives the energy missed its 2 % mark by a little, and by much where calms are frequent. See [ways to energy](docs/validation/energy-methods.md).
- **The published wind directions of the Ethiopian masts stand far off a reanalysis,** by a steady 68 to 173 degrees at the masts used in pairs. The page on public masts says so now, and what it changes in the test.

## [0.5.1-dev] - 2026-12-23

### In short
Engineering corrections: which height of the mast to work from, what a rejected long-term reference still tells, and five faults found by running the program on public masts. Two new tools come with it. Pages, film and other presentation have [a log of their own](docs/page-history.md).

### Corrected: figures that can change
- **A long-term reference that moves against the mast is never applied.** With fewer than twelve calendar months measured its factor was applied all the same, and could put the long-term wind far off. At one public mast in Nepal it added 16 %.
- **A faulty cup no longer passes in its first days.** The check of every cup against the other heights left out days with too few records to judge. They now go with the judged days beside them. At one public mast (Dangibada, Nepal) three days of a cup reading ten times too much had passed: the 80 m mean falls from 3.55 to 3.50 m/s.
- **A dead cup in a calm hour is dead there too, for NRG SymphoniePRO files.** Every other format had this check already.
- **A calendar month counts only when 70 % of it was measured.** A single record in a month was enough for it to count as covered, in the mean of monthly means and in the uncertainty of a campaign without a long-term correction. The Adigala demonstration now says 11 calendar months in place of 12; no other figure of the six demonstrations moves for this reason.
- **The Kagbeni demonstration works from its 60 m cup**, which has the whole year. Its 80 m cup was dead for four months.

### Added: evidence kept and shown
- **The right height to work from, for every kind of data.** The mast check weighs season, completeness, quality and height, says when another height has the better record, by how much the season it kept differs, and what going lower costs. One button works from the other height; nothing switches by itself. It covers every logger format read, archives, LiDARs and monthly summary tables, with a test for each.
- **A rejected reference keeps its evidence**: the correlation and how firmly the months fix it, the factor it would have given, every month with its use, the reason, and what to look at. On the screen, in the Word report and as a CSV file.
- **The campaign's own remarks beside the checks.** Remarks published with World Bank mast data are kept as they are and set against the program's flags, sensor by sensor. Neither changes the other.

### Added: tools
- **A central substation, with a road and a cable to every turbine.** The road and cable tool finds the spot with the easiest ways to all the turbines and links each of them to it over the ground. With your baseline and environmental studies, roads and cables go round nests, sacred sites, wetlands and the like, and the substation stays out of every buffer. It can use the terrain a project already holds, so it works offline.
- **Two turbine prices side by side.** Give the turbine's own price and a second maker's price: the economics show the capital cost and the break-even tariff of both, with everything else unchanged. Both prices are yours: the program holds no price list.

### Fixed: files and commands
- **The fingerprint of a run counts every input.** The header sheet beside a measurement file, the settings and the reference files are listed with their own hash. Changing the mast's elevation in a header sheet left the fingerprint as it was.
- **Result files are strict JSON.** A figure that cannot be given is `null` with its reason, where some files said `NaN`, which other programs refuse.
- **Every model on this site** can be printed from the command line again: it stopped after the calculation, while listing its pictures.
- **Baseline and environmental studies compared** shows the date and revision of each file named in the standard form. It called every file wrongly named.

### Wording on the screens
- **Baseline studies** and **environmental studies** in place of "Baseline 1" and "Baseline 2". The names of the files stay as they were.
- "Environmental and permitting evidence" everywhere, where some screens and documents still said "permitting pack".
- **Micrositing and energy** is the new name of the module "Turbines, layouts and energy".

### Known limits
- No model has been independently reviewed yet, and no wake model has been compared with an operating wind farm's output. The default wind map stays Experimental and is not for steep terrain.
- The Microsoft Store carries an earlier version until its next update.

## [0.5.0-dev] - 2026-12-22

### In short
The whole program is now arranged as twelve modules, from a first look at a place to the hand-over of a project, with three new tools and a safer way of running things again.

### Added
- **Twelve modules are now the frame of the program**, in the four workspaces: site prospecting, land and constraints, campaign design, measurement analysis, wind flow, turbines and energy, environmental screening, roads and cables, grid and storage, project economics, stage reviews, and reporting. The menus, the project panel, the home screen, the overview and a page for each module are all built from the one list. `bohemian-wind modules` prints it, or where a project stands in it.
- **Several sites side by side**: the same site check on every boundary of one file, in one table. Nothing is scored or ranked.
- **Battery beside the wind farm**: hour by hour against a demand or an export limit, with other sizes side by side.
- **Cost of energy and break-even tariff** from your own costs: what moves it, the return a tariff gives, and what each kept scenario costs. Not a financial model.
- **Land and constraints** and **Project economics** have a page of their own: the rules, what each one takes, the buildings, what nobody has checked, and your costs, in one place.
- **A rerun keeps the earlier result.** When the long-term correction, the wind map, the layout or the noise and flicker screening is run again with a different outcome, the earlier result stays in the project (`earlier/`) with its date, files and settings. Each screen lists them, and `bohemian-wind earlier FOLDER` too.

### Changed
- The overview shows one figure for each module, then what to look into next and what is still open. Where each figure comes from is folded below it.
- The maps drawn for print are folded under the live map.
- Once a tool has run, its result comes first and what it ran with folds to one line.
- The company behind the program is named in full in the licence and the citation: Bohemian Renewables Kenya.

### Fixed
- "Try it with invented data" inside a project could be taken for the project's own site check or model comparison, in a workflow and in a report. Example runs are now marked, kept out of the project and never read as yours.
- The list of tools given to an AI assistant was cut short, so the assistant could not read it.

## [0.4.0-dev] - 2026-12-22

### In short
A new program round the same engine: start from the question you have, see how far each figure can be trusted, and make reports that carry your own name.

### Added
- **Start with a task.** Six tasks on the home screen, each a guided workflow that lists what it needs and runs only what is missing or out of date; or choose your own steps. No mast is needed to start.
- **Four workspaces**: Explore, Measure, Design and Decide, with every tool one click away and free to everyone.
- **Five demonstrations on real public measurements**: Sujawal (Pakistan), Mpika (Zambia), Adigala (Ethiopia), Kagbeni (Nepal) and Launakalana (Papua New Guinea), each with a year of World Bank mast records and a CFD wind map, ready to run offline.
- **Site check from a boundary** (KML, KMZ or GeoJSON): the land left after buildings, roads, power lines, protected areas and steep ground, a capacity range with its assumptions, the nearest substation and a wind indication. No mast needed.
- **A site without a mast** can be screened from the Global Wind Atlas or a table of sectors. The energy is then a range with no P90, because nobody measured the wind.
- **Interactive site map**, offline: drag, add or remove a turbine and see a preliminary energy estimate at once; draw a boundary; optional 3D terrain.
- **Scenarios**: keep a layout, try changes from it, compare energy, homes affected, land, lengths and cost, and restore any of them without running it again.
- **Model comparison**: wind maps and wake models side by side on your site, never ranked, with FLORIS and FOXES as optional second wake engines.
- **Ten reports**, each listing the points still open on its first page, from a one-page decision record to a full report that traces every figure to its inputs.
- **Your reports carry your name**: add your name, organisation, logo, number prefix and foot line once, and every report uses them. They stay on your computer.
- **Ask Bohemian**: plain questions answered from your completed runs, offline. It never invents a figure and changes nothing without your approval.
- **An evidence label on every model** (Experimental, Calculation-verified, Measurement-validated, Recommended for a defined use), with what it rests on. A label never limits who may use a model.
- **Every assumption said for what it is**: a provisional starting value, your own value, a rule that applies or a measured value, with its source, on the screen and in the reports.
- **More for measurement**: the World Bank's public masts and LiDAR profiles from eight countries open as they are published; a LiDAR's own data availability is used; a check that finds a cup reading many times its neighbours; an optional learned sensor check (Experimental); a private register of data rights.
- **More for planning**: candidate mast positions compared, road, cable and grid line lengths, generation against a demand profile with an export limit, the farm's output hour by hour for hybrid design tools, and two baselines of a site compared.
- **Correct a wind map with masts**: the Global Wind Atlas or any wind map against your masts, with each correction tested by predicting every mast from the others.
- **For GIS and scripts**: the wind map as a GIS raster, every tool from the command line and from AI assistants, and `bench` to time the program on your own computer.

### Changed
- **Reports belong to the people who make them.** No report names Bohemian Renewables as its preparer, and the sentence against copying is gone from the foot of every page. It no longer applies to reports made with earlier versions either: those belong to the people who made them.
- **No P75 or P90 over complex terrain.** Where a turbine stands on ground too steep for the program's wind models, it gives the P50 alone and says the P75 and P90 need an independent flow study: on every screen, in every report and for every kept scenario.
- **A new look**, light and dark, with the project and its scenarios on the left and what you selected on the right.
- **Calculated is not settled**: the overview counts the calculations that are up to date and, beside them, the points still open, the most serious first.
- Calculations are called by their names on every screen and in every report, not by step numbers.
- The permitting pack is now a report, *Environmental and permitting evidence*, with the same folder and files. It says which site topics nobody has checked yet.
- Homes over a shadow flicker limit are shown beside homes over the noise level, and are an open point of the design.
- The word *Benchmarked* is retired: a calculation check is no longer presented as more than that.
- The README, the privacy page and the page on AI describe the program as it is now.

### Fixed
- A project that is copied, restored from a backup or kept in a synced folder keeps its CFD run, which used to start again for hours. When a new run is needed, the earlier one is kept beside it.
- Reports have their page numbers again, and say how a mast's position is known when it was inferred.
- *Measurements and data quality* says why it cannot be written for a mast known only from summary tables, where it used to stop with an error.
- The first click on a map chooses the turbine or home you clicked. It could be missed, because the page moved under the pointer.
- A cancelled run leaves the last completed result and its files exactly as they were.
- A project run from QGIS or the command line while the window is open is taken as it now is, not written over.
- A PDF copy that is not made says what Word or LibreOffice reported.

## [0.3.10-dev] - 2026-12-17

### Added
- **Terrain in shadow flicker** (step 5, off by default): a minute counts only when the hills leave the sun in view from the window. The line from the eye towards the sun is followed over the terrain to the edge of the grid; a hill between the home and the turbine, or behind the turbine at low sun, hides it. The expected case and the budget follow the same minutes. Each home keeps its hours and verdict without the hills (flicker_at_homes.csv, the pack's table), and the reports, the pack and the log say how many homes the hills take below a limit.
- **The noise map follows the terrain corrections.** With the IOA corrections on, the map walks every path over the terrain and adds the same +3 dB and −2 dB as the homes, on about 200 × 200 points, filled in between; the map and the figures at the homes now agree. Without them the map is as before.
- Three new validation cases with known answers: the IOA corrections in a valley (+3 dB) and behind a ridge that hides the blade tip (−2 dB), and the elevation below which a ridge hides the sun (geometry).

### Fixed
- Switching the noise terrain corrections off again, or opening a project made before they existed, no longer marks step 5 out of date.

## [0.3.9-dev] - 2026-12-17

### Added
- **In the Microsoft Store:** [Bohemian Wind on the Microsoft Store](https://apps.microsoft.com/detail/9N4VQV5V951C), free, installed and updated by Windows with no SmartScreen warning. The Store package (`build.py msix`) is the same program packed as an MSIX, tested on the build server by installing it, starting it from its Start-menu entry and running the demo inside it, then removing it. [Privacy page](docs/privacy.md) for the Store listing.
- **Terrain corrections for noise** (step 5, off by default): the UK Institute of Acoustics' Good Practice Guide corrections, +3 dB for a path across concave ground (mean path height at least 1.5 × |hub − receiver height| / 2) and −2 dB where the ground hides the blade tip from the home. The noise table gains the correction at each home and its counts of concave paths and hidden tips; quiet modes use the same paths.
- **Site baseline in one file.** Step 4 takes a whole site baseline: a zip of shapefiles, a GeoPackage or a KMZ named `YYYYMMDD_CODE_Baseline1_RevNN`, with the project area, the study area round it, and every feature of the site in Point, Line, Polygon and Receptor layers. Each feature has one of 49 categories (homes, schools, boreholes, graves, roads, power lines, rivers, wetlands, protected areas, airstrips and more) with a default buffer in metres or from the turbine's tip height or rotor diameter; the file can give a buffer of its own for any feature, and the project can change the buffer of a category. Each category is a line in the record of siting rules, the turbines stay a rotor radius inside the project area, and buildings from open data count only beyond the study area.
- The file is checked when it is chosen, under ten rules (R1 to R10): file name, layers, complete shapefiles, coordinate system, fields, categories, valid geometry, one receptor per ID. Errors stop it being used; warnings do not. The check list is written to `constraints/baseline_check.md` and shown on the screen.
- Receptors: several points with one ID, or an outline, are one receptor, assessed in step 5 at its point nearest the turbines.
- The permitting pack holds the baseline as the layout used it (shapefiles with each buffer, one point per receptor, the exclusion and buffer areas drawn from the features, and a KMZ), its check list, and the turbine positions as a shapefile in the site's UTM zone.
- `bohemian-wind baseline check | template | example | categories` from the command line; "Make an empty baseline" and "The demo site's example" in step 4. The demo project carries an invented baseline of its site.
- Shapefiles and GeoPackages are read everywhere a constraints file is taken: zipped, or a .shp with its .shx, .dbf and .prj beside it, in WGS 84 or WGS 84 / UTM. Other coordinate systems (Arc 1950, Arc 1960, local grids) are refused with the reason, and GeoJSON or CSV coordinates in metres are refused instead of being placed far from the site.
- The [site baseline guide](docs/site-baseline.md): how to prepare a baseline, from desk study and field check to the one file, with the categories, default buffers, check codes, naming and revisions, and data protection.
- Reads the ESMAP wind measurement CSVs the World Bank publishes on ENERGYDATA.info for its renewable energy mapping campaigns (`..._wb-esmap_qc.csv`). With the header sheet published beside it (`..._header.xlsx`) in the same folder, the sensor heights come from the sheet (a cup named SW41 stands at 40.5 m), and so do the position, elevation and time zone, and the periods the campaign cleaned out are listed in the findings. 9999 is read as a missing value.
- A public comparison with measurements: steps 1 and 2 on the eight 80 m masts of the World Bank's Zambia campaign, set against the campaign's own 24-month report by DNV GL ([`docs/validation/zambia-esmap.md`](docs/validation/zambia-esmap.md)), with the script that repeats it from the public files (`tools/zambia_benchmark/`).
- A reference that follows the mast too loosely no longer corrects it. Step 2 reports how closely the mast's monthly means follow the reference's (r squared); below `longterm.min_r2` (0.8 unless set otherwise) the factor is shown but not applied, the measured mean of monthly means stands for the long term, and the uncertainty is that of a campaign without long-term correction. Every report, the Google Earth file and the permitting pack say so. With fewer than twelve calendar months measured the factor is still applied, with a caution. Found on the Zambia comparison: at Choma, NASA POWER followed the mast at r squared 0.44 and its factor put the long-term mean 4.3 % above the measured one, where the campaign's report applied −0.4 % from ERA5.
- With a second reference, `longterm.carry` can be `best`: the reference whose monthly means follow the mast more closely is carried forward, and the step says which and why. It is the default for new projects; projects made before keep `first`. The application's settings for step 2 offer the choice and the r squared floor.

### Changed
- The setup program shows the Bohemian Wind logo on every page and a panel on its last page, and its details (Properties, Details) name Bohemian Renewables as the company, with the copyright and version.
- The demo project keeps the default settings of step 2 it did not set itself.

## [0.3.8-dev] - 2026-12-08

### Changed
- A new look. The application is light by default: a soft grey background, white cards with soft shadows and no outlines, rounder corners, frosted bars (the side rail, the run bar and the notice line), the current step shown as a soft pill, and one accent colour, Bohemian teal. It follows the computer: set to dark, it shows the dark look it had before. The maps on the screens follow too, light or dark. The application now uses the computer's own typeface; the reports keep Lato.

### Added
- A worked example (`docs/worked-example.md`): the demo site through all six steps, with the figures and numbers each step gives, how to read them, and what a real assessment adds. Written for students and first-time users.

## [0.3.7-dev] - 2026-12-06

### Changed
- The opening window, after an outside design note. On first launch the demo leads, with one sentence on what it shows; Create project and Open project sit beside it. A returning user sees the last project first: a map of the site when there is one, its name, its folder, how many steps are done, and a **Resume project** button that opens it where it was left. Other recent projects follow, each with its progress. The create form appears only when chosen, asks for the name and the folder first, and keeps the coordinates under "Site details". A long folder path is shortened in the middle, with the whole path on hover, instead of running into the next column. Checked at 1366 × 768 with Windows scaling at 125 %.
- A project remembers the screen it was left on, and the side rail gains a **Site map** button: the layout over the wind map, or the wind map until there is a layout.
- Each step's screen puts the results first. A bar at the top says where the step stands (not run yet, waiting for an earlier step, up to date, out of date with the reason, or working) and holds the button that runs it; it stays in view while the page scrolls, so a changed setting and the way to act on it are never a screen away. The settings sit under it, open until the step has run, then folded into one line that says what the results were made with: **Change** opens them. The results take the full width of the window instead of a narrow column beside the settings. On a laptop at 1366 × 768 with 125 % scaling, the run button of step 4 was five and a half screens down; it is now at the top of every step.
- Alternative layouts move from the settings of step 4 to the foot of its results.

### Fixed
- The side rail fits a short window. At 1366 × 768 with 125 % scaling, the project's **Site map** and **Switch project** buttons were hidden behind the notice at the foot of the window; the rail now draws its steps closer together on a short window, and below about 545 pixels drops the second line of every step but the current one.

## [0.3.6-dev] - 2026-12-01

### Fixed
- A permitting pack that lacks a file its results point to now says so. If a noise or flicker table, a map or the Google Earth file has been moved or deleted since the step that made it, or the reports cannot be written, the summary page opens with an **Incomplete pack** notice naming each missing file, where it was expected and why it is missing; the pack folder gets an `INCOMPLETE_PACK.txt`, the log says so, and the screen of step 6 shows it. Before, the file was left out without a word. A screening that was never run is still reported in its own section, as before. Found by an outside review of 0.3.5-dev.
- Noise, shadow flicker and the quiet modes are judged against their limits at full precision, not after rounding for the tables. A home at 35.04 dB(A) against a limit of 35.0 showed as 35.0 and counted as within it; it now counts as over. A home within 0.05 dB of the limit is marked borderline, and the noise table gains its level to two decimals and a `borderline` column. The same holds for worst-case flicker hours and minutes, the flicker budget and the search for quiet modes. Found by the same review.

### Changed
- The Windows build tries a dropped download again, up to five times. One build of 0.3.5-dev failed when the OpenFOAM mirror cut the connection; the published setup program came from a second build of the same commit, which passed.


## [0.3.5-dev] - 2026-11-27

### Added
- Alternative layouts, kept and compared (`bohemian-wind layout ...`). Keep the project's layout under a name, copy its positions, move turbines by metres (or edit the copy in a GIS program: it is a GeoJSON file of points), have step 4 take the copy as given, run steps 4 and 5, keep the result and compare the two. The comparison gives turbines, capacity, gross energy, wake loss, other losses, net P50, P90, cost of energy and homes affected by noise and flicker, each as an amount and a percentage; which turbines moved and how far; and every turbine's free wind, wake loss and net energy in both. It is written as a one-page text and a table in the project's `layouts/` folder.
- The comparison warns when the two layouts did not rest on the same wind, turbine, wake model, losses or wind map method, and when only one was kept with its screening.
- An energy and wake benchmark in the validation set: one turbine, two in line with the wind, two across it, and three rows of three, on flat ground with the generic 4.5 MW turbine. Twelve more cases with answers known from the power curve, from geometry and from symmetry (23 in all), and `docs/validation/wake-benchmark-<version>.json` with the gross energy, energy after wakes and wake loss of every turbine for each of the three wake models, for anyone to set another calculation against.
- The connector for AI assistants gains `list_layouts`, `save_layout` and `compare_layouts`.

- On the screens of the application: an "Alternative layouts" panel in step 4 (keep, copy, move a turbine by metres, use the positions, compare, with the comparison shown and offered as a one-page text and a table), the costs and the aim of the fine-tuning, the sunshine share and flicker budget, and a table for the turbine's quiet modes. Each says whether a value was entered or a default is used; the sunshine share says so in bold. The results show the expected flicker, the cost of keeping to the budget, the quiet modes and the cost of energy.
- The demo project opens with "Start here: ten minutes with the demo": run the steps, find the five planted faults, look at the wind map and layout, change the layout and compare, open a report. After steps 4 and 5 the demo keeps its layout as "Baseline" and puts a copy beside it, "Try a change", with three turbines moved, ready to run and compare. All of it works without the internet.

### Changed
- The setup program stops before changing anything, with the reason, when a wind map is being computed with CFD: the solver programs of the installed copy cannot be replaced while they run. Before, setup could fail half way with a file in use.

### Not in this version
- No map editor: turbines are moved by metres on the screen, by command or in a GIS program.


## [0.3.4-dev] - 2026-11-25

### Fixed
- The wind-rose file of a summary-tables project: a direction outside 0 to 360 degrees is no longer taken modulo 360 and used. A missing-value code such as -999 was read as 81 degrees, so a file with no usable direction gave a tidy one-sector rose. Such readings are now left out and counted (360 is north); a file with none left is refused, and a file with too few left says how many were left out. Found by an outside review of 0.3.3-dev.
- The same file, with readings finer than hourly: every reading now keeps its own direction and weighs one over the number of readings in its hour. Before, each hour got the bearing of its mean wind vector, so an hour of north wind then south wind came out as east. A wind given as components with no speed has no direction and is left out of the rose.

### Who should run a project again
This is a corrective release for 0.3.3-dev. If you have a summary-tables project whose wind-rose file (the `direction` file) holds directions outside 0 to 360 degrees, such as a missing-value code of -999, or readings finer than hourly in which the wind turns within the hour, run step 1 again with this version: the wind rose may change. If that rose fed expected shadow flicker or a flicker budget, run step 5 again as well and write the reports again. The mean wind speed alone does not show whether the rose changed. Projects from logger files are not affected.

## [0.3.3-dev] - 2026-11-25

### Added
- Shadow flicker, expected case. Beside the astronomical worst case, step 5 now gives the expected hours a year at each home: the rotor stands across the wind of each sector of the wind rose instead of always facing the sun, the turbine runs only between cut-in and cut-out, and the sun shines for the share of daylight you enter (`environment.sunshine_share`: one value or twelve, January first; left empty, the sun is taken to shine all day and the result says so). Sun, wind direction and running are taken as independent. Hills, trees and walls are still ignored.
- Shadow flicker budget (`environment.flicker_budget_hours`): the expected hours a year a home may have. Where a home is over it, the turbines that shade it are stopped for the share of their shading time that brings it down to the budget, and the energy this costs is reported, with the hours per turbine.
- Quiet operating modes (`environment.noise_modes`). Enter the turbine's quiet modes as its manufacturer gives them (a sound power level and the energy each yields, as a percentage of the full mode), and step 5 finds which turbines to run in which mode so that every home is within the noise level, and what that costs in energy. No manufacturer data is kept in the program.
- Cost of energy (`layout.costs`): from a capital cost per MW, a running cost per MW and year, a cost per metre of collector cable and access road, a life and a discount rate, step 4 gives a first cost of energy for the layout. Cables and roads follow the shortest tree linking the turbines and, when given, a connection point. With `layout.objective: cost` the fine-tuning keeps a move only when the cost of energy falls. It is a figure for comparing layouts, not a financial model.
- A provenance record, `provenance.json`, written into the project after every step: the program and package versions, each step's status, the settings and the marks of the input files it worked from, the methods and the main figures. `bohemian-wind results FOLDER` prints it.
- A connector for AI assistants: `bohemian-wind mcp` serves five tools over the Model Context Protocol on your own computer (project status, run steps, read results, read the provenance record, make the demo project). The assistant asks for runs and reads results; every figure still comes from the engine. Nothing listens on the network.
- A public validation set: `bohemian-wind validate` runs eleven invented cases whose answers are known from geometry, from the method's formula written out by hand, or from arithmetic. The results of each version are kept in `docs/validation/`.
- `docs/ai-and-data.md`: where AI may and may not be used with this program, and what stays on your computer.

### Changed
- The Word reports, the permitting pack and `flicker_at_homes.csv` carry the expected case, the budget, the quiet modes and the cost of energy when their settings are filled in. A project made before these settings existed is not marked out of date for their sake.
- The noise calculation takes one sound power level per turbine as well as one for all.

### Not in this version
- The new settings are entered in the project file (`project.json`), not yet on the screens of the application.
- CNOSSOS-EU noise: not built. A second noise method must be checked against the published test cases of that method before it is offered, and that check has not been made.
- The layout is fine-tuned for cost of energy; it is not a full optimiser of the number and position of turbines.

## [0.3.2-dev] - 2026-11-23

### Added
- Step 1 from monthly summary tables, for a mast known only from reports. A small file, `wind_summary.json`, holds the mean wind speed per height and month and the valid share of each month; step 1 reads it in place of logger files and the later steps run as usual. The shape of the wind speed distribution is one Weibull shape factor you enter. When the mast has no vane, or the reports give no directions, the wind rose can be taken from an hourly reanalysis file (the same kind of file as the second long-term reference).
- A wind resource analysis report for such a project: what each result rests on, the tables as entered, the long-term correction, shear, the wind map, and what is needed to firm the result up. The sections only ten-minute records can fill are left out. The measurement term of the uncertainty is 4 % of wind speed instead of 2.5 %, because nothing behind the monthly means could be checked.
- Every output of such a project says that it is a first view from summary tables and, where they are used, that the wind directions are a reanalysis's and not the mast's.
- Step 2 can carry the file's reference forward instead of the downloaded one (`longterm.carry: second` in the project file), with the downloaded one set beside it. The default is unchanged.
- `docs/release-checks.md`: the checks a build must pass on a real Windows PC before it is released.

### Fixed
- A reference file of your own (the second long-term reference, and the wind-rose file of a summary-tables project) is now refused when it holds more than one location, or the same time step twice with different wind speeds. Before, the first row of each time step was taken, so the same file gave a different wind by the order of its rows, with no warning. Found by an outside review of 0.3.1-dev.
- Such a file is also refused when a wind speed is negative, infinite or above 75 m/s. The point the file was read at is now named in the result.
- The wind-rose file of a summary-tables project, when it is a zip, must hold one CSV file. With two, the first in the archive was read, so the same two tables gave an east or a west rose by the order they were packed in. Such an archive is now refused before anything in it is read, as the long-term reference already did.
- The wind-rose file is checked for a year of wind by the clock, not by its number of rows. Its times are read as times (a file whose times cannot be read is refused), finer values are averaged into their hour so that every hour counts once, and at least 8,760 different hours are needed, covering 90 % or more of the hours between the first and the last. Before, 8,760 one-minute rows (six days) passed for a year.
- A row repeated exactly is one record, and the same time with different wind is refused, by one rule in both readers of reference files. The rule looks at the time and at everything read of the wind (both components, or speed and direction). Before, the long-term reader took a repeated row and the rose reader refused it, and the long-term reader compared the speeds only, so two winds of the same speed from opposite sides passed as one.
- The compass names beside the wind rose: 45°, 135°, 225° and 315° were shown as ENE, SSE, WSW and NNW, and are now NE, SE, SW and NW.
- The Google Earth files carry their own marker icons for the mast and the turbines, and no longer fetch them from the web, so they show the intended symbols offline.
- A test of unpacking deep archives failed on a PC whose test folder was itself deep: it now builds its own long-path fixture in the form Windows accepts. Unpacking itself was not at fault.

### Changed
- The wind resource analysis is written after every step and now shows how far the analysis has been taken: a table of the five steps with the stage each has reached (done and when, out of date, or not run yet) and its main result, then the wind map once step 3 has run and the layout, energy and screening in short once steps 4 and 5 have. A step that is out of date is said to be so and its results are left out.
- Every step leaves a Google Earth file. Before there is a wind map, steps 1 and 2 write `maps/mast.kmz`: the mast, what is known of its wind, and its energy rose. Step 3 writes `maps/wind_map.kmz` with the classed map as before.
- Step 3 writes the reports again, so the project wind summary carries the wind map as soon as there is one.

## [0.3.1-dev] - 2026-11-21

### Added
- A second long-term reference in step 2: a point time series of another reanalysis from a file of your own (for example the ERA5 hourly time series of the Copernicus Climate Data Store as CSV, with the 100 m wind components; its zip is read as it comes). The correction is made again with it over the same long-term years, and the two long-term means are set side by side. The first reference's mean is still the one carried forward.
- With a second reference, the uncertainty's fixed 3 % line for "one reanalysis, not checked against a second" gives way to half the distance between the two long-term means, and never less than 1 %. Two references that disagree by more than 5 % raise a caution.
- Wind resource analysis report: tower shading by level (the ratio of the two anemometers of a level by wind direction, with the wake seen in the data marked), each measured height against the one below it record by record, and the two references side by side.
- PDF copies beside the Word reports, made by LibreOffice or, on Windows, by Microsoft Word when the computer has one of them. With neither, the step says so and the Word reports stand alone.

## [0.3.0-dev] - 2026-11-21

### Added
- The wind map as a Google Earth file (`.kmz`) from every wind map and every layout: the map laid over the ground in its wind speed classes, with the key to the classes, a sign with the height, the energy rose of the mast, the mast, the edge of the area mapped and, for a layout, the turbines with their figures. Everything is inside the one file.
- Three Word reports in the Bohemian Renewables house template, written again by every step from the results the project holds: a wind resource analysis (setup, data checks, wind statistics, long-term correction, shear, uncertainty, departures from usual practice), a micrositing and energy report (wind map, siting rules, layout, energy by turbine, uncertainty and exceedance levels, screening), and a project wind summary that ties them together. A report whose step has not been run is left out and said so. Needs the `python-docx` package (in `requirements.txt` and in the Windows setup program).
- The permitting pack carries the three reports and the Google Earth file.

### Changed
- Wind maps are drawn in fixed wind speed classes, light blue through green and yellow to red, pink and brown, 0.2 m/s wide between 6 and 11 m/s. The classes are the same on every map and in the Google Earth file, so two sites can be laid side by side. The earlier maps used one hue stretched over each map's own range.

## [0.2.7-dev] - 2026-11-20

### Added
- Logger clock corrections in step 1: for a period when a logger's clock was wrong, the records written between two times are moved by whole minutes before the files are merged. A correction can be limited to the records of one logger program, which tells apart two records the wrong clock gave the same time. Entered on the *Mast data* screen; the findings say how many records moved. Campbell TOA5 files and the text exports.
- CFD: Windows is asked to stay awake while a CFD run goes on. It can still be put to sleep by hand.

### Fixed
- Copies of the same record in files whose headers name different logger programs (an export beside the daily files, say), or that round the 7th significant digit differently, were quarantined as conflicting records. They are merged as the copies they are.

## [0.2.6-dev] - 2026-11-20

### Added
- Setup programs are published as releases, with release notes and a SHA-256 checksum, when a version is tagged.
- A changelog, a citation file, a security policy, a code of conduct, and forms for issues and pull requests.
- CFD: every five minutes the working log says how many directions are done, the iteration the others have reached, and the time left.

### Changed
- CFD: a wind direction ends once the wind round hub height has settled: it moved less than 0.2 % over the last 100 iterations, after at least 500. On steep ground the wind settles well before the residual targets are met, so such runs end sooner.
- CFD: the time estimate comes from a measured run (about 3.1 µs per cell and iteration on a 16-thread laptop, scaled by the processors present), as a likely figure and an upper one.
- The repository's address is `github.com/MugambiD/bohemian-wind`.

## [0.2.5-dev] - 2026-11-19

### Added
- A third wind-map method in step 3: **CFD with OpenFOAM**.
  - Steady RANS (k-epsilon, neutral surface layer) on a terrain-following mesh, one run per wind direction.
  - Quick, standard or fine cells (200, 100 or 50 m).
  - The run is kept in the project, so a new hub height or layout does not repeat it.
  - A button that stops the run.
- The Windows setup program carries OpenCFD's Windows build of OpenFOAM v2606, unchanged, with its licence and complete source code. OpenFOAM runs as separate programs and is not linked with Bohemian Wind, whose own code stays under the MIT licence.
- The build server runs an OpenFOAM case on Windows with the programs inside the setup program.

### Changed
- In complex terrain, the warning names the wind-map method in use, and still asks for an independent flow study.

## [0.2.4-dev] - 2026-11-19

### Changed
- Uncertainty rules set against measured masts:
  - The long-term term follows the campaign: 3 % with twelve calendar months or more, 6 % with six to eleven, 10 % with fewer; more when the campaign is not corrected.
  - A separate 3 % for resting on one reanalysis that is not checked against a second.
  - Vertical extrapolation grows faster when the measured wind profile is not clean.
  - The horizontal term is tripled for turbines in complex terrain, judged by the share of steep ground within 3.5 km.

### Added
- A position check: the mast's barometer against the reanalysis air at the ground of the coordinates entered. More than 10 hPa apart is flagged.
- The share of steep ground round the mast on the map screen, and round each turbine in `turbines.csv`.

## [0.2.3-dev] - 2026-11-19

### Fixed
- Archives holding deep folders unpack on Windows: the archive program now works in the computer's own temporary folder, which has a short path, and working folders that an earlier version left behind are removed.
- Step 1 no longer stops when a barometer worked for only part of the campaign and the site's elevation is not known; the note says the density rests on the records with a valid pressure.

## [0.2.2-dev] - 2026-11-19

### Changed
- Uncertainty follows where each turbine stands: its distance from the mast, its ground height against the mast's and the speed-up the wind map gives it; the vertical term follows the hub's height above the top anemometer. Each turbine's figures are in `turbines.csv`.

### Added
- Given layouts: positions beyond the search radius (8 km by default) are left out of the estimate and listed, instead of stopping the run. A point that stands twice in a file (WindPRO writes each turbine twice) is counted once.

### Fixed
- Shorter paths for unpacked archives on Windows.
- A long folder path no longer widens the start page.

## [0.2.1-dev] - 2026-11-19

### Added
- A folder of ZIP, RAR, 7z or tar archives is read as it is. ZIP and tar are opened with Python's own library, RAR and 7z with the archive program the computer already has; nothing that opens RAR is shipped. An archive that cannot be opened is named with the reason, and the check goes on with the rest.
- The installed program opens at once on a page that says it is starting.

### Changed
- A TOA5 file is opened once on its way into a check instead of five times: on a drive the virus scanner watches, or a network drive, a mast of a few thousand files is read in about half the time.

### Fixed
- A data folder reached through a long path on Windows is no longer reported as missing.

## [0.2.0-dev] - 2026-11-18

### Added
- One application for the whole workflow, in six steps: mast data, long-term correction, wind map, layout and energy, noise and shadow flicker, permitting pack.
- Readers for NRG SymphoniePRO and Symphonie text exports, Campbell Scientific TOA5, SecondWind Nomad2 and WindPRO time series.
- A folder watch and a scheduled morning check for daily data.
- Air density from the reanalysis where the mast measures none.
- Homes from OpenStreetMap and Microsoft's building footprints, merged, with the user's own file on top.
- A layout of the user's own, taken as it is.
- Results that are marked out of date when a setting they rest on changes.
- A Windows setup program with its own Python, offered only after the build server has tested, installed and removed it.

Before 0.2.0-dev, Bohemian Wind was a stand-alone data-check window (`qc_main.py`, still included). Its history is not in this repository.

[Unreleased]: https://github.com/MugambiD/bohemian-wind/commits/main
[0.9.0-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.9.0-dev
[0.8.0-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.8.0-dev
[0.7.0-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.7.0-dev
[0.6.0-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.6.0-dev
[0.5.1-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.5.1-dev
[0.5.0-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.5.0-dev
[0.4.0-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.10-dev...v0.4.0-dev
[0.3.10-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.9-dev...v0.3.10-dev
[0.3.9-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.8-dev...v0.3.9-dev
[0.3.8-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.7-dev...v0.3.8-dev
[0.3.7-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.6-dev...v0.3.7-dev
[0.3.6-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.5-dev...v0.3.6-dev
[0.3.5-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.4-dev...v0.3.5-dev
[0.3.4-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.3-dev...v0.3.4-dev
[0.3.3-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.2-dev...v0.3.3-dev
[0.3.2-dev]: https://github.com/MugambiD/bohemian-wind/compare/v0.3.1-dev...v0.3.2-dev
[0.3.1-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.3.1-dev
[0.3.0-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.3.0-dev
[0.2.7-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.2.7-dev
[0.2.6-dev]: https://github.com/MugambiD/bohemian-wind/releases/tag/v0.2.6-dev
[0.2.5-dev]: https://github.com/MugambiD/bohemian-wind/commit/202dbcc
[0.2.4-dev]: https://github.com/MugambiD/bohemian-wind/commit/099f001
[0.2.3-dev]: https://github.com/MugambiD/bohemian-wind/commit/cf1b75c
[0.2.2-dev]: https://github.com/MugambiD/bohemian-wind/commit/841585f
[0.2.1-dev]: https://github.com/MugambiD/bohemian-wind/commit/2aee60c
[0.2.0-dev]: https://github.com/MugambiD/bohemian-wind/commit/c374fa2
