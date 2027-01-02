# Inside the program

For those who want to change something, or to know how it holds together.

## The parts

| Part | Where | What it does |
|---|---|---|
| The screens | `app/static/` | Plain JavaScript and CSS, no framework, no build. They ask the program for its state and draw it |
| The local server | `app/server.py` | Answers the screens on your own computer. Runs one calculation at a time and can stop it |
| The project | `project.py` | Opens and saves the folder, runs the five calculations, knows what is out of date |
| The toolbox | `toolbox/` | {{count.tools}} tools. Each has named inputs, saves its run and works on its own |
| The engines | `flow/`, `energy/`, `longterm/`, `environment/`, `civil/`, `electrical/`, `economics/`, `optimise/`, `turbines/` | The calculations themselves. They know nothing of screens or projects |
| The models | `models.py` | One door for every model, also for yours |
| The reports | `reporting.py`, `reports/`, `report.py` | Read what is there and write it. They calculate nothing new |
| The command line | `__main__.py` | Everything without a screen |
| The assistant's door | `mcp.py` | {{count.assistant}} tools for an AI assistant on your computer. It can ask for a run and read it. It cannot write a number into a result |

The rule that holds it together: **an engine never knows who asks.** The screen, the command line, the assistant and a report all call the same function.

## A click, followed to the end

1. You drag turbine T07. `app/static/map.js` asks for an estimate.
2. `preview.py` works it out from the saved wind map, in a fraction of a second. Nothing is saved.
3. You press *Run updated layout*. `Project.run_layout` calls `energy.assess.design` with the new places.
4. The result goes into `project.json`, with a mark of everything it was made from.
5. `standing.Now` compares the marks of every other result with what is there now. Noise, roads and costs no longer match, so they are named.
6. *Bring them up to date* calls `standing.update`. It runs them in the order in which one rests on the other. The longest one, *From the layout to its cost*, is given to a second copy of the program where that saves time (`aside.py`): the same calculation, and a *Stop* ends both.
7. A report reads the results. If one is out of date, it says so or holds back.

## The files of a project

A project is a folder. You can copy it, keep it in a cloud folder or put it into a ZIP.

| In the folder | What it is |
|---|---|
| `project.json` | The settings, and the latest result of each calculation |
| `provenance.json` | Versions, settings, marks of the input files, methods and main figures |
| `runs/` | Each check of the mast data, with its report and tables |
| `longterm/` | The reference series and the correction |
| `terrain/`, `maps/` | The heights, and the wind maps as pictures, GeoTIFF and KMZ |
| `constraints/` | Boundary, homes, baseline and restrictions |
| `layout/`, `layouts/` | The present layout, and each one you kept, with its own files |
| `environment/` | Noise and flicker at the homes |
| `tools/` | Every run of a tool, in a folder with its inputs and its result (`run.json`) |
| `reports/` | What you asked to be written |
| `earlier/` | What a calculation had found before it was run again |

A calculation leaves its whole result or nothing. If the computer stops in the middle, the project is put back at the next opening.

## Start it from the code

```
git clone https://github.com/MugambiD/Bohemian-Wind.git
cd Bohemian-Wind
pip install -r requirements.txt
python main.py
```

`python main.py validate` works through cases with known answers. `python -m pytest -m "not screen"` runs the tests that need no browser, and `python -m pytest -m screen` those that do.

## Rules for a change

1. **A fault gets a test first,** one that fails before the repair.
2. **Never change a reference to pass a test.** If a known answer moves, find out why.
3. **A quantity has one definition.** Look in `definitions.py` before you add a setting.
4. **A result says where it comes from:** inputs, settings, versions, model.
5. **A new model is Experimental,** whatever its tests show. It stands beside the others and replaces none.
6. **"Not known" is a result.** Never fill it with zero.
7. **A list comes from the code.** After a change to a tool, a task or a definition run the four list programs: `python -m bohemian_wind.toolbox.listed`, `python tools/engineering_register.py`, `python tools/settings_list.py`, `python tools/task_list.py`. Tests fail when a page is behind.

## Add a model

One new file, one call of `add`. The model then stands on the screens, on the command line, for the assistant and in the reports. [Adding a model](../methods/adding-a-model.md) shows a whole one.

## Add a tool

A tool is a function that takes a dictionary of inputs and gives back a dictionary with a headline, rows, files and cautions. It is registered with a `Tool(...)` in one of the files of `toolbox/`. Take `toolbox/storage.py` as a pattern. Then give it a place in `modules.py`, `tasks.py` and `toolbox/listed.py`, say in `standing.READS` what it takes from a project, and write its test.

## Speed

`python tools/speed.py PROJECT` measures the calculations, the screens, the reports and the memory on your computer. For each part it says how many runs were expected, completed and failed. A figure with a run missing is marked as incomplete and is not one to compare. The program works out nothing twice where the inputs are the same. A tool that finds an earlier run with the same question takes it over and says so.

## This handbook

`python tools/handbook.py` builds it as one page that works without the internet. The chapters stand in `docs/handbook/`, the methods in `docs/methods/`. The lists of tasks, tools, models, settings and reports come from the program itself.
