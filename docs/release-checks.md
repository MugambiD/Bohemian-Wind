# Windows release checks

The checks a person makes on a real Windows PC, beside the automated ones. The automated tests on GitHub run on clean
Windows and Linux machines; they do not show what happens on a user's PC
with an ordinary account, an earlier version installed, antivirus software and Microsoft Word.

> [!IMPORTANT]
> **[COMPLIANCE]** Passing these checks says the program installs and runs. It says nothing about the accuracy of
> its results: they stay screening estimates, not an accredited or bankable assessment, and not for financing decisions.

## What to record for each build

| Item | Value |
|---|---|
| Version and commit | |
| Setup program: file size and SHA-256 | |
| Windows edition and build number | |
| Account type (standard user or administrator) | |
| Date, and who made the checks | |

## The checks

Two installations, each with its setup log kept (`Setup.exe /LOG="setup.log"`):

| # | Check | Passes when | Result |
|---|---|---|---|
| 1 | Fresh installation as a standard user, on a PC that never had the program | setup ends with code 0; the log shows no rollback | |
| 2 | Upgrade from the previous version, as a standard user | setup ends with code 0; the earlier projects open unchanged | |
| 3 | The version that starts | the window opens and shows the new version number (both installations) | |

Then, in the installed window (not from the source code):

| # | Check | Passes when | Result |
|---|---|---|---|
| 4 | Create a project, close the program, open it again | the project reopens from Recent projects; a name with accents survives | |
| 5 | A demonstration, Run workflow | every calculation ends "Up to date" and the Google Earth files are written; Reports then creates the three Word reports | |
| 6 | Both solver programs start | `blockMesh.exe -help` and `simpleFoam.exe -help` in the installed `openfoam` folder print their help | |
| 7 | Wind map with CFD on flat ground | the run ends and the wind is the same everywhere within the test's tolerance | |
| 8 | Word report to PDF | each PDF opens and matches the Word report created with it | |
| 9 | A Google Earth file opened with no connection | the mast and turbine symbols show | |
| 10 | Uninstall | the program is removed; the project folders are still there | |

## Where they stand

These checks need a person at a real PC. They have not been recorded for 0.6.0-dev yet, nor for any earlier version;
the automated checks on GitHub's Windows machines pass for each version offered. If you make them, open an
[issue](https://github.com/MugambiD/bohemian-wind/issues) with the table filled in.
