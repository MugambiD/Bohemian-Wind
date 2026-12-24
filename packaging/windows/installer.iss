; Bohemian Wind for Windows: the setup program. Compiled by build.py (python packaging\windows\build.py installer),
; which passes the version, the bundle folder and the output folder. Inno Setup 6.
;
; Installs for the current user, without administrator rights, into %LOCALAPPDATA%\Programs\Bohemian Wind.
; Nothing is written outside that folder except the two Start-menu entries, the optional desktop icon and the entry in
; "Installed apps". Projects and the settings of the application (the folder .bohemian-wind of the user) are never touched.

#ifndef AppVersion
  #error AppVersion is not given: this file is compiled by build.py
#endif
#ifndef NumericVersion
  #define NumericVersion "0.0.0.0"
#endif
#define AppName "Bohemian Wind"
; A trial (build.py bundle --trial) names its commit wherever Windows shows the name: it is not the released version
#ifdef Trial
  #define Shown AppVersion + " (trial " + Trial + ", not a release)"
  #define FileMark AppVersion + "-trial-" + Trial
#else
  #define Shown AppVersion
  #define FileMark AppVersion
#endif
#define AppPublisher "Bohemian Renewables Kenya"
#define AppCopyright "Copyright (C) 2026 Bohemian Renewables Kenya. MIT licence."
#define AppURL "https://github.com/MugambiD/bohemian-wind"
#define Start "-m bohemian_wind desktop"

[Setup]
AppId={{6C0E7B5B-9B7E-4C55-A1B7-4E0F5C6F2D31}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#Shown}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
AppCopyright={#AppCopyright}
; What Windows shows under the setup program's Properties, Details
VersionInfoVersion={#NumericVersion}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#NumericVersion}
VersionInfoProductTextVersion={#AppVersion}
VersionInfoTextVersion={#AppVersion}
VersionInfoDescription={#AppName} setup
VersionInfoCompany={#AppPublisher}
VersionInfoCopyright={#AppCopyright}
DefaultDirName={autopf}\Bohemian Wind
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutDir}
OutputBaseFilename=BohemianWind-{#FileMark}-Setup
SetupIconFile={#Repo}\icon.ico
UninstallDisplayIcon={app}\icon.ico
UninstallDisplayName={#AppName} {#Shown}
WizardStyle=modern
; The logo in the corner of every page, and the panel of the last page (make_images.py); Setup takes the size
; nearest the screen's scaling.
WizardSmallImageFile={#SourcePath}\wizard-small-100.bmp,{#SourcePath}\wizard-small-150.bmp,{#SourcePath}\wizard-small-200.bmp
WizardImageFile={#SourcePath}\wizard-panel-100.bmp,{#SourcePath}\wizard-panel-200.bmp
LicenseFile={#Bundle}\licenses\Bohemian-Wind-LICENSE.txt
InfoBeforeFile={#SourcePath}\before-install.txt
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
; The file times are kept to the second: Python's compiled files (made while the build server ran the tests in the
; bundle) stay valid, so the first start does not have to compile them again.
TimeStampRounding=0
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; An installation over an older one: the old Python and packages go first, so that no file of a package that is
; no longer used stays behind.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\licenses"

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: "{#Start}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Comment: "Free, open-source wind project development"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: "{#Start}"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Comment: "Free, open-source wind project development"; Tasks: desktopicon
; When a CFD run holds the computer so that the page does not answer, this ends it: the program is asked first, and
; its solvers are ended by their own process numbers when it does not answer in ten seconds.
Name: "{autoprograms}\{#AppName} - stop the CFD run"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m bohemian_wind cfd stop --window"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Comment: "Ends a CFD run of Bohemian Wind when its page does not answer"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "{#Start}"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; A copy that is running is asked to stop first; its files could not be removed otherwise.
Filename: "{app}\python\pythonw.exe"; Parameters: "{#Start} --quit"; WorkingDir: "{app}"; RunOnceId: "StopBohemianWind"; Flags: runhidden waituntilterminated

[UninstallDelete]
; Python writes compiled files beside its sources as it runs: they are not on the list of what was installed.
Type: filesandordirs; Name: "{app}\python"

[Code]
// An installation over a running copy: ask it to stop first, so that its files can be replaced. A wind map being
// computed with CFD keeps the solver programs of the installed copy open, and they cannot be replaced while they
// run: setup then says so and stops before changing anything, instead of failing half way with a file in use.
function SolverRunning(): Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec(ExpandConstant('{cmd}'), '/C tasklist /NH | findstr /I "simpleFoam.exe blockMesh.exe"', '', SW_HIDE,
                 ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Pythonw: String;
begin
  Result := '';
  if DirExists(ExpandConstant('{app}\openfoam')) and SolverRunning() then
  begin
    Result := 'A wind map is being computed with CFD (OpenFOAM is running). Its programs belong to the installed copy ' +
              'and cannot be replaced while they run.' + #13#10 + #13#10 +
              'Let the run finish, or stop it, then start this setup again. Nothing has been changed.';
    Exit;
  end;
  Pythonw := ExpandConstant('{app}\python\pythonw.exe');
  if FileExists(Pythonw) then
    Exec(Pythonw, '{#Start} --quit', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
