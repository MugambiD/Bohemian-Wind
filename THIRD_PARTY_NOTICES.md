# Third-party notices

Bohemian Wind is Bohemian Renewables' own code under the MIT licence. It uses these open-source components, each under its own licence. Bohemian Wind's own code contains no GPL-licensed code. Its CFD wind map runs OpenFOAM (GPL-3.0) as separate programs, without linking to it (see below). The Windows setup program passes on Python and the packages as their authors publish them; what is inside those, and under which licences, is set out under "The Windows setup program" below.

## Python packages (installed by `requirements.txt`)

| Component | Licence | Used for | Source |
|---|---|---|---|
| NumPy | BSD-3-Clause | arrays | https://numpy.org |
| pandas | BSD-3-Clause | time series and tables | https://pandas.pydata.org |
| Matplotlib | Matplotlib License (PSF-based) | charts and maps | https://matplotlib.org |
| openpyxl | MIT | Excel output | https://openpyxl.readthedocs.io |
| python-docx | MIT | the Word reports | https://python-docx.readthedocs.io |
| lxml (installed by python-docx) | BSD-3-Clause; libxml2 and libxslt inside it under the MIT licence | reading and writing the Word files | https://lxml.de |
| typing_extensions (installed by python-docx) | PSF-2.0 | required by python-docx | https://github.com/python/typing_extensions |
| SciPy | BSD-3-Clause | required by PyWake | https://scipy.org |
| xarray | Apache-2.0 | wind climate hand-off to PyWake | https://xarray.dev |
| PyWake (DTU Wind and Energy Systems) | MIT | wake models, generic turbines, annual energy | https://gitlab.windenergy.dtu.dk/TOPFARM/PyWake |
| h5py, h5netcdf, netCDF4, autograd and the other packages PyWake installs | BSD-3-Clause or MIT | required by PyWake | see each package |
| rasterio (optional) | BSD-3-Clause | reading Global Wind Atlas GeoTIFF files | https://rasterio.readthedocs.io |
| FLORIS (NREL; optional, not shipped) | BSD-3-Clause | a second wake engine in the model comparison | https://github.com/NREL/floris |
| FOXES (Fraunhofer IWES; optional, not shipped) | MIT | a third wake engine in the model comparison | https://github.com/FraunhoferIWES/foxes |
| scikit-learn, with threadpoolctl (optional, not shipped) | BSD-3-Clause | the learned long-term method in the comparison of long-term methods | https://scikit-learn.org |
| unrar2-cffi (optional, never shipped) | MIT wrapper; UnRAR source under the UnRAR licence (free to use, may not be used to build a RAR archiver) | opening RAR archives of logger files on a computer that has no archive program of its own (see below) | https://github.com/Noiredd/unrar2-cffi |

## Programs of the computer that are used, not shipped

| Program | Licence | Used for |
|---|---|---|
| The archive program of the operating system: `tar.exe` of Windows 10 and 11, `tar` of macOS, `bsdtar` on Linux (all built on libarchive) | BSD-2-Clause (libarchive); part of the operating system | opening RAR and 7z archives of logger files |
| 7-Zip, WinRAR's UnRAR, where the user has installed them | their own licences; the user's own copy | the same, where the program above cannot open an archive |
| OpenFOAM (OpenCFD Ltd) on Linux and macOS, where the user has installed it | GPL-3.0-or-later | the CFD wind map: `blockMesh` and `simpleFoam` run as separate programs (`bohemian_wind/flow/cfd.py`) |

[COMPLIANCE] Nothing that opens RAR archives is part of Bohemian Wind or of its setup program. The RAR method is not open (UnRAR's licence forbids using its source to build a RAR archiver), so it is left to programs the computer already has. ZIP and tar archives are opened with Python's own library.

## Shipped with the program

| Component | Licence | Where |
|---|---|---|
| Lato font (Łukasz Dziedzic), latin subset from Fontsource | SIL Open Font License 1.1 | `bohemian_wind/app/static/fonts/`, licence text in `OFL-Lato.txt` |
| Inter font (The Inter Project Authors), variable weight, latin and latin-ext subsets from Fontsource 5.3.2: the interface's typeface | SIL Open Font License 1.1 | `bohemian_wind/app/static/fonts/`, licence text in `OFL-Inter.txt` |
| Leaflet 1.9.4 (Volodymyr Agafonkin and contributors): the interactive site map | BSD 2-Clause | `bohemian_wind/app/static/vendor/leaflet/`, licence text in `LICENSE` there |
| MapLibre GL JS 4.7.1 (MapLibre contributors, Mapbox): the optional 3D view of the site map, loaded only when it is switched on | BSD 3-Clause | `bohemian_wind/app/static/vendor/maplibre/`, licence text in `LICENSE.txt` there |
| Seven public reference turbines (NREL 5 MW and 6 MW, NREL Annual Technology Baseline 4, 5.5 and 7 MW, IEA Wind 3.4 MW and 15 MW): power and, for four of them, thrust curves, from turbine-models 0.2.2 (Alliance for Sustainable Energy, LLC) and IEA Wind Task 37 | BSD 3-Clause (turbine-models); Apache 2.0 (IEA Wind Task 37) | `bohemian_wind/turbines/shipped/`, sources and changes in `SOURCES.md`, licence texts beside it |
| Five demonstrations on public data: World Bank / ESMAP wind measurement campaigns (cut to twelve months), NASA POWER, SRTM terrain, OpenStreetMap and Microsoft building footprints | CC BY 4.0 (mast data), public domain (NASA POWER, SRTM), ODbL 1.0 and CDLA Permissive 2.0 (buildings) | `bohemian_wind/demo_sites/`, sources and changes in `SOURCES.md` there |

## The Windows setup program

The setup program (`packaging/windows/`, built by the build server) installs a private copy of Python (PSF licence, python.org's own signed build), the packages pinned in `packaging/windows/requirements.txt` at the versions that were tested together, and Bohemian Wind. Every one of them is passed on unchanged.

- **Packages.** `packaging/windows/notices.json` lists each package with its licence: MIT, BSD, Apache 2.0, PSF-style, CC0 and, for certifi and part of tqdm, MPL 2.0. Each package's own licence files are copied into the folder `licenses\packages` of the installation, and `licenses\PACKAGES.txt` lists them.
- **Libraries inside the packages.** Several packages carry compiled libraries (about 100 `.dll` files of 45 libraries). `notices.json` names each library, its licence and where its source is; the licence texts are in `packaging/windows/licenses/` and are installed into `licenses\libraries`, with the list in `licenses\LIBRARIES.txt`. Most are under MIT, BSD, Apache 2.0, zlib-style or public-domain terms.
- **Three kinds ask more than keeping the notice.** (1) The GCC runtime library inside OpenBLAS, which numpy and scipy carry: GPL 3 or later with the GCC Runtime Library Exception, which allows passing it on as part of a program built with GCC. (2) GNU libiconv (in netCDF4 and rasterio) and GEOS (in rasterio): LGPL 2.1 or later; they are separate files, unchanged, and can be replaced by the user. (3) SpatiaLite and FreeXL (in rasterio): a choice of MPL 1.1, GPL 2 or later, or LGPL 2.1 or later, taken here under MPL 1.1. Their sources are at the addresses given in `notices.json`.
- **OpenFOAM, for the CFD wind map.** The setup program carries `blockMesh.exe`, `simpleFoam.exe` and the libraries they load, unchanged from OpenCFD's own Windows package of OpenFOAM v2606 (pinned by its SHA-256), with OpenFOAM's `etc` folder, in the folder `openfoam` of the installation. OpenFOAM is under the GNU General Public License v3 or later. Bohemian Wind starts these programs as separate processes and exchanges files with them; it contains none of OpenFOAM's code and is not linked with it, so its own code stays under the MIT licence. The complete source code of OpenFOAM v2606 travels with the programs (`openfoam\source\OpenFOAM-v2606.tgz`), with the licence text and a README. Its GCC runtime libraries carry the GCC Runtime Library Exception; `libwinpthread-1.dll` is MinGW-w64's (MIT-style); `libz.dll` is zlib. OpenFOAM® is a registered trade mark of OpenCFD Ltd; Bohemian Wind is not approved or endorsed by OpenCFD Ltd.
- **The build stops** when the bundle holds a package or a library file that the list does not name, or a package that declares a GPL licence the list does not expect. Nothing is passed on unread.
- **Inno Setup** (Jordan Russell and Martijn Laan, Inno Setup licence) makes the setup program; its small start-up and removal code is part of every setup program it makes.

**[COMPLIANCE]** The same packages reach every user who starts from the source, fetched from PyPI by `pip`; the setup program differs in that Bohemian Renewables passes them on itself. Whoever publishes a setup program for others to download should have read this section and be content with it. This is a description of the licences, not legal advice.

## Windows build of the data checks (`BohemianWindQC.exe`, optional)

Built with PyInstaller (GPL-2.0 with the bootloader exception, which permits distributing the built program under any licence) and bundling Python (PSF License), Tcl/Tk (BSD-style) and the pinned packages in `packaging/qc-exe/requirements-exe.txt` (built by `packaging/qc-exe/build_exe.bat`).

## Not bundled

- **NRG SymphoniePRO Desktop** converts RLD files. Install it separately from NRG Systems; it is used under NRG's own licence. The command-line call follows NRG's open-source nrgpy library (MIT).
- **Test data.** Some tests build a synthetic mast from brightwind's demo dataset (MIT) and read NRG's sample exports from nrgpy's tests (MIT). Neither ships with the program or is kept in this repository. The automatic test runs take brightwind's file from its published wheel each time; on a computer without the files those tests are skipped.

## Data sources the program can download or read

Credit these wherever a result that uses them is published.

- **NASA POWER** (long-term reference): "These data were obtained from the NASA Langley Research Center (LaRC) POWER Project funded through the NASA Earth Science/Applied Science Program." Wind speed at 50 m from MERRA-2.
- **SRTM terrain**, via Terrain Tiles on AWS (Mapzen/Tilezen): SRTM data courtesy of the U.S. Geological Survey.
- **OpenStreetMap buildings**, through the public Overpass API servers: © OpenStreetMap contributors, Open Database License 1.0 (https://www.openstreetmap.org/copyright). The licence asks for this credit wherever the data are shown, and for the same licence on a database made from them that is passed on.
- **Microsoft Global ML Building Footprints** (https://github.com/microsoft/GlobalMLBuildingFootprints): licensed by Microsoft under the Community Data License Agreement – Permissive 2.0 (https://cdla.dev/permissive-2-0/). Anyone who passes the data on makes the text of that agreement available with them.
  The application prints both notices in the project and in the permitting pack whenever buildings from these sources are used. No building data are shipped with the program.
- **Global Wind Atlas** (optional map method): "Data obtained from the Global Wind Atlas 4.0, a free, web-based application developed, owned and operated by the Technical University of Denmark (DTU). The Global Wind Atlas 4.0 is released in partnership with the World Bank Group, utilizing data provided by Vortex, using funding provided by the Energy Sector Management Assistance Program (ESMAP)." Licence CC BY 4.0. The program scales the atlas to the mast: say that the data were changed.

## Methods

- Linear flow model: Jackson and Hunt (1975), Hunt, Leibovich and Richards (1988). Own implementation.
- Sun position: the algorithm of NOAA's solar calculator, after Meeus, *Astronomical Algorithms*. Own implementation.
- Noise: a simplified calculation following the method of ISO 9613-2. No text of the standard is reproduced.

Each component's full licence text is available from its source above.
