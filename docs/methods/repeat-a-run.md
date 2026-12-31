# Repeat a run

**What it does.** Runs an earlier tool run again from its own record and says *same*, or lists every figure, text and file that did not come out again.

> **[COMPLIANCE]** The same figures twice say that a calculation can be repeated, not that it is right. Not an accredited or bankable assessment, and not for financing decisions.

| | |
|---|---|
| Tool | Repeat a run (`bohemian-wind tool run repeat_run --run FOLDER`), module *Reporting and handover* |
| Label | Experimental |
| Code | `bohemian_wind/toolbox/repeat.py` |

## Method

Every tool run leaves `run.json`: its inputs, the SHA-256 of every input file, the versions of the program and its packages, and the result.

1. The input files are marked again. One that is gone stops the repeat; one with another content is named. What the run took from its project is looked at too: a layout, a wind map or a turbine that is not what it was is named.
2. The tool runs with the same inputs into a new folder, `again`. The first run is not touched.
3. Every value of the result is set against the first. Figures apart by less than a billionth are counted as rounding. The files are compared byte for byte; a text file that differs only in the time of its run counts as the same.
4. If something differs, the inputs and versions that changed are named as the reason. If nothing changed, it is called a fault.

When the run was made, how long it took and its folder are left out.

## Limits

- Workbooks and documents (`.xlsx`, `.docx`, `.pdf`) hold the time they were made: they cannot be compared, and the result says so.
- It works on tool runs, not on the calculations of a project.
- Another processor or another build of a package can change the last digits of a figure, and with them a file.
- A folder given as an input is marked by the names, sizes and dates of its files: a copy counts as changed.

## How it was tested

`tests/test_repeat_run.py`: six tools come out the same, figure by figure and byte by byte; a figure changed by 0.1 % in the record is found and named, and one changed by a millionth of a millionth is counted as rounding; a changed input, a missing one, another version and a folder with no record are each said. The examples of 16 tools were also run twice: 15 came out the same. The decision record did not: its first run writes into the project it reads, so the second finds one open point less, and the tool names the project as the input that changed.
