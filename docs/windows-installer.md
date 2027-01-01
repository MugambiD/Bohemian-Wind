# The setup program for Windows

`BohemianWind-<version>-Setup.exe` installs Bohemian Wind on Windows 10 or 11 (64-bit) for the person who runs it:
no administrator rights, no Python to install first, no internet needed.

## What it does on the computer

| | |
|---|---|
| Where it installs | `%LOCALAPPDATA%\Programs\Bohemian Wind` (you can choose another folder) |
| What it adds besides | A Start-menu entry, a desktop icon if you tick it, and an entry under *Settings, Apps* |
| What it never touches | Your projects (`Documents\Bohemian Wind` unless you chose otherwise) and the application's own notes in the folder `.bohemian-wind` of your user folder |
| Removing it | *Settings, Apps, Bohemian Wind, Uninstall*. A copy that is running is stopped first; projects stay |
| Installing a newer version | Run the newer setup program over the old one. A copy that is running is asked to stop first |

## How the installed program behaves

- **One click, one window.** The Start-menu entry starts the application without a console window. It opens in a
  window of its own (Microsoft Edge or Google Chrome showing only the application, whichever is your default
  browser first), or in a tab of your default browser where neither is installed.
- **Something to see at once.** The window opens straight away on a page that says the application is starting,
  and fills in by itself. Loading takes a few seconds; the first time after installing it can take up to a minute,
  because the virus scanner reads every new file first.
- **One copy.** Starting it again while it runs, or while it is still starting, opens a window on that copy.
- **It stops when you close it.** A few seconds after its last window is closed the application ends, unless a step
  is still running: then it finishes the step first. Reloading the page does not end it.
- **Its messages** go to `app.log` in the folder `.bohemian-wind` of your user folder. Send that file along when you
  report a problem; it holds no measurements.
- **Long paths.** Windows allows a path 259 characters unless "long paths" are switched on. Where a file cannot be
  reached for that reason, the message says so and gives the length; a data folder kept in the project as steps
  back from the project folder (`..\..\data`) is worked out first, so the detour does not count.
- **Archives.** ZIP, RAR, 7z and tar archives of logger files are opened as they are. For RAR and 7z the archive
  program of Windows itself is used (`tar.exe`, part of Windows 10 and 11); nothing that opens RAR is shipped.
- To have it open in a tab of your normal browser in every case, set the environment variable
  `BOHEMIAN_WIND_WINDOW=browser`.

## What is inside

| | |
|---|---|
| Python | python.org's own build for Windows, with its signature checked when the setup program is built. A file beside it (`python3XX._pth`) makes it look nowhere outside its folder: not at another Python on the computer, not at `PYTHONPATH`, not at packages you installed for yourself |
| Packages | The versions pinned in [`packaging/windows/requirements.txt`](../packaging/windows/requirements.txt): the ones the tests were run with. PyWake and rasterio are in, so both wind-map methods and the energy step work as installed |
| Bohemian Wind | Built from the commit named in `BUILD.txt` of the installation |
| OpenFOAM | For the CFD wind map: `blockMesh.exe`, `simpleFoam.exe` and the libraries they load, unchanged from OpenCFD's own Windows package of OpenFOAM v2606 (pinned by its SHA-256; the serial variant of its communication library, so no MPI is needed), with OpenFOAM's `etc` folder, in the folder `openfoam`. GPL-3.0: run as separate programs, never linked; the complete source code is beside them in `openfoam\source` |
| Licences | The folder `licenses` of the installation: Bohemian Wind's, Python's, every package's own files, and the text for every library inside the packages. `PACKAGES.txt` and `LIBRARIES.txt` are the lists. See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) |

## How it is built, and what must pass before it is offered

The build server ([`.github/workflows/installer.yml`](../.github/workflows/installer.yml)) runs on a Windows machine
for every change to `main`:

1. **The bundle.** `build.py bundle` copies Python, installs the pinned packages (ready-made wheels only, nothing
   is compiled) and Bohemian Wind, and collects the licences. It stops if a package or a library file is not on the
   list in `notices.json`, if the Python programs are not signed by the Python Software Foundation, or if the
   bundle's own Python cannot import everything while being offered another Python's settings.
2. **Every test of the repository, run by the bundle's own Python** (`check.py tests`), some files side by side, then
   the demo project through every calculation and its permitting evidence.
3. **The setup program** (`build.py installer`, Inno Setup).
4. **Install it, use it, remove it** (`check.py installer`): a silent installation; the demo project through every
   calculation from the installed copy; the installed start, as the Start-menu entry runs it; a second start; a stop on
   request; an end by itself after its last window is closed; then the removal, which must leave no file, no
   Start-menu entry and no entry under *Apps*.
5. **The same by an ordinary user** (`check.py standard-user`): a Windows user made for the check, in the group
   *Users* only and with no administrator rights, installs where Setup proposes
   (`AppData\Local\Programs\Bohemian Wind`), asks the installed copy for its version, runs the demo through every
   calculation and removes the program; the user is removed again. New in December 2026: this step reports and does not yet
   stop a build. The workflow *standard-user install* runs the same on a released setup program. On the 0.3.10-dev
   setup program (19 December 2026, GitHub's Windows Server 2022 and 2025 machines) the installation took 48 and 35
   seconds and the demo 42 and 31 seconds, with nothing left behind. These are servers, not Windows 10 or 11 PCs:
   a check on a real PC is still worth making ([release checks](release-checks.md)).

Only then is the setup program kept, as the artifact *BohemianWind-Setup* of the run, with its SHA-256.

**Releases.** When a version is tagged (`v` and the version in `bohemian_wind/__init__.py`, for example
`v0.2.6-dev`), the same run goes on to publish that setup program and its `.sha256` file under
[Releases](https://github.com/MugambiD/bohemian-wind/releases), as a pre-release while the version ends in `-dev`. The
notes open with the compliance notice, take the version's part of `CHANGELOG.md`, and say how to check the download
(`packaging/release_notes.py`). A tag that does not name the version in the code stops the run before anything is
built. Without a tag, a manual run of *windows installer* with *publish* ticked does the same for the version on
`main`.

## Build it yourself

On 64-bit Windows with Python 3.14 from python.org (with tcl/tk, the default) and
[Inno Setup 6](https://jrsoftware.org/isdl.php):

```
python packaging\windows\build.py bundle
python packaging\windows\check.py tests build\windows
python packaging\windows\build.py installer
python packaging\windows\check.py installer dist
```

## The Microsoft Store package

Published: [Bohemian Wind on the Microsoft Store](https://apps.microsoft.com/detail/9N4VQV5V951C) (publisher Danson Mugambi; Store version 1.3.8.0 = 0.3.8-dev, from 16 December 2026).

The same folder is also packed for the Microsoft Store (`build.py msix`, MakeAppx of the Windows SDK):
`BohemianWind-<version>.msix`. Windows installs a Store app into its own read-only folder and starts the same command
as the Start-menu entry of the setup program. The Python files are compiled once more for it, to be used as they are,
because that folder cannot be written. The build stops if a path inside the package would pass 259 characters there.

On the build server, after the setup program has been checked and kept, the package is signed with a certificate
made for the check, installed by Windows, started from its Start-menu entry (in the package's context), checked to
answer as the right version from the package's folder, asked to stop, given the demo project to run through every
calculation inside the package's context, and removed. Only then is it kept, as `BohemianWind-MSIX`.

The package is not signed: the Store signs what it publishes, and Store installs show no SmartScreen warning. It
carries the identity Partner Center reserved for the app (Product identity), kept in
`packaging/windows/msix/identity.json`; a copy of the repository without that file builds with a test identity. The Store refuses a package
with any other identity, and each submission needs a higher version than the one before. The Store takes no version
that starts with 0, so the package's version is the application's with one added to its first number: 0.3.9 is
package 1.3.9.0, and 1.0.0 will be 2.0.0.0.

Privacy policy for the Store listing: [privacy.md](privacy.md).

## Not signed

The setup program carries no publisher's signature, so Windows SmartScreen shows "Windows protected your PC" the
first time: choose *More info*, then *Run anyway*. Check the file against the SHA-256 published with it first. The
Microsoft Store package is the way to install without that warning.

## Moving to newer packages

Resolve the versions again (the command is at the top of `requirements.txt`), read the licence of anything new and
add it to `notices.json`, and push: the build server runs every test inside the new bundle. `py_wake` is held at
2.6.19 because the next version asks for packages that have no Windows wheels or come under licences this project
does not pass on.
