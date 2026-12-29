[Setup]
AppId=WORLDSEED.Windows.Stable
AppName=WORLDSEED
AppVersion={#GameVersion}
VersionInfoVersion={#GameVersion}.0
AppPublisher=ReleMai
AppPublisherURL=https://github.com/ReleMai/WORLDSEED
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={localappdata}\Programs\WORLDSEED
DefaultGroupName=WORLDSEED
DisableDirPage=no
DisableProgramGroupPage=yes
AllowNoIcons=yes
WizardStyle=modern
OutputBaseFilename=WORLDSEED-Setup-{#GameVersion}
SetupIconFile=..\..\worldseed\assets\worldseed.ico
UninstallDisplayIcon={app}\WORLDSEED Launcher.exe
Compression=zip/1
SolidCompression=no
CloseApplications=no
RestartApplications=no
AppMutex=Local\WorldseedGameRunning
SetupMutex=Local\WorldseedSetupRunning

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{#GameDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[INI]
Filename: "{app}\installed.ini"; Section: "Windows"; Key: "Version"; String: "{#GameVersion}"

[UninstallDelete]
Type: files; Name: "{app}\installed.ini"

[Icons]
Name: "{group}\WORLDSEED"; Filename: "{app}\WORLDSEED Launcher.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\WORLDSEED"; Filename: "{app}\WORLDSEED Launcher.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\WORLDSEED Launcher.exe"; Description: "Launch WORLDSEED"; Flags: nowait postinstall skipifsilent
Filename: "{app}\WORLDSEED Launcher.exe"; Flags: nowait; Check: Updating

[Code]
function Updating: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:UPDATE|0}') = '1');
end;

function InitializeSetup: Boolean;
var
  Attempts: Integer;
begin
  Attempts := 0;
  while Updating and CheckForMutexes('Local\WorldseedLauncherRunning') and (Attempts < 100) do
  begin
    Sleep(100);
    Attempts := Attempts + 1;
  end;
  Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if CheckForMutexes('Local\WorldseedLauncherRunning') then
    Result := 'Close the WORLDSEED launcher, then try again.'
  else if Updating and not FileExists(ExpandConstant('{app}\installed.ini')) then
    Result := 'This folder does not contain a WORLDSEED installation.';
end;
