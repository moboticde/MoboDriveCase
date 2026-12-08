; =========================
; MoboDrive - Inno Setup
; =========================

#define MyAppName "MoboDrive"
#define MyAppVersion "1.5"
#define MyAppPublisher "Mobotic GmbH"
#define MyAppExeName "MoboticEOL.exe"
#define TractionExeName "TractionCalibration.exe"
;#define TractionOptExeName "TractionCalibrationOption.exe"
#define ConfigLoaderExeName "ConfigLoader.exe"
#define GuiExeName "EOL_GUI.exe"
#define MyAppAssocName MyAppName + " File"
#define MyAppAssocExt ".myp"
#define MyAppAssocKey StringChange(MyAppAssocName, " ", "") + MyAppAssocExt

[Setup]
AppId={{9136B5D0-0606-4458-8B9E-D60957FA026B}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={userappdata}\{#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousTasks=yes
OutputBaseFilename=MoboDriveDiagnotic_v1.5
SetupIconFile=C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\02_EOL_files\icons\Drivers.ico
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
; Optional desktop shortcuts for main executables
Name: "desktopicon_main";  Description: "{cm:CreateDesktopIcon} (MoboDrive)";                 GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "desktopicon_trac";  Description: "{cm:CreateDesktopIcon} (Traction Calibration)";      GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
;Name: "desktopicon_trac2"; Description: "{cm:CreateDesktopIcon} (Traction Calibration Opt.)"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "desktopicon_cfg";   Description: "{cm:CreateDesktopIcon} (Config Loader)";             GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "desktopicon_gui";   Description: "{cm:CreateDesktopIcon} (EOL GUI)";                   GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

; Driver installers (optional)
Name: "driver_dotnet9"; Description: "Install .NET 9 SDK (recommended)"; GroupDescription: "Driver installers:"; Flags: checkedonce
Name: "driver_mb5u"; Description: "Install IC-Haus MB5U USB driver (recommended)"; GroupDescription: "Driver installers:"; Flags: checkedonce
Name: "driver_mhm_gui"; Description: "Install IC-Haus MHM GUI (recommended)"; GroupDescription: "Driver installers:"; Flags: checkedonce
Name: "driver_pcan"; Description: "Install PEAK PCAN drivers (recommended)"; GroupDescription: "Driver installers:"; Flags: checkedonce
Name: "driver_mplc"; Description: "Install miControl mPLC suite (recommended)"; GroupDescription: "Driver installers:"; Flags: checkedonce

[Files]
; Keep top-level folders required for runtime
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\01_Products\*";  DestDir: "{app}\01_Products";  Flags: ignoreversion recursesubdirs createallsubdirs
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\03_GUI\*";       DestDir: "{app}\03_GUI";       Flags: ignoreversion recursesubdirs createallsubdirs
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\04_MoboDrive\*"; DestDir: "{app}\04_MoboDrive"; Flags: ignoreversion recursesubdirs createallsubdirs

; Drivers only
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\portable_python\drivers\*"; DestDir: "{app}\drivers"; Flags: ignoreversion recursesubdirs createallsubdirs

; Calibration config needed by TractionCalibration.exe (IC-Haus MB5U)  ; CHANGED
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\02_EOL_files\resources\MHM_config-BISS_V1.cfg"; \
    DestDir: "{app}\02_EOL_files\resources"; Flags: ignoreversion

; Required icons for shortcuts
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\02_EOL_files\icons\MoboticEOL.ico";    DestDir: "{app}\icons"; Flags: ignoreversion
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\02_EOL_files\icons\EOL_GUI.ico";      DestDir: "{app}\icons"; Flags: ignoreversion
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\02_EOL_files\icons\Calibration.ico"; DestDir: "{app}\icons"; Flags: ignoreversion
;Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\02_EOL_files\icons\CalibrationOpt.ico"; DestDir: "{app}\icons"; Flags: ignoreversion
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\02_EOL_files\icons\ConfigLoader.ico"; DestDir: "{app}\icons"; Flags: ignoreversion

; Executables from dist
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\dist\{#MyAppExeName}";           DestDir: "{app}"; Flags: ignoreversion
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\dist\{#TractionExeName}";        DestDir: "{app}"; Flags: ignoreversion
;Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\dist\{#TractionOptExeName}";    DestDir: "{app}"; Flags: ignoreversion
Source: "C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\dist\{#ConfigLoaderExeName}";    DestDir: "{app}"; Flags: ignoreversion


[Icons]
; Start Menu
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}";                 Filename: "{app}\{#MyAppExeName}";             IconFilename: "{app}\icons\MoboticEOL.ico"
Name: "{autoprograms}\{#MyAppName}\Traction Calibration";         Filename: "{app}\{#TractionExeName}";          IconFilename: "{app}\icons\Calibration.ico"
;Name: "{autoprograms}\{#MyAppName}\Traction Calibration Option";  Filename: "{app}\{#TractionOptExeName}";       IconFilename: "{app}\icons\CalibrationOpt.ico"
Name: "{autoprograms}\{#MyAppName}\Config Loader";                Filename: "{app}\{#ConfigLoaderExeName}";      IconFilename: "{app}\icons\ConfigLoader.ico"
Name: "{autoprograms}\{#MyAppName}\EOL GUI";                      Filename: "{app}\03_GUI\{#GuiExeName}";        IconFilename: "{app}\icons\EOL_GUI.ico"

; Desktop (optional via tasks)
Name: "{autodesktop}\{#MyAppName}";                 Filename: "{app}\{#MyAppExeName}";          IconFilename: "{app}\icons\MoboticEOL.ico";    Tasks: desktopicon_main
Name: "{autodesktop}\Traction Calibration";         Filename: "{app}\{#TractionExeName}";       IconFilename: "{app}\icons\Calibration.ico";    Tasks: desktopicon_trac
;Name: "{autodesktop}\Traction Calibration Option";  Filename: "{app}\{#TractionOptExeName}";    IconFilename: "{app}\icons\CalibrationOpt.ico";    Tasks: desktopicon_trac2
Name: "{autodesktop}\Config Loader";                Filename: "{app}\{#ConfigLoaderExeName}";   IconFilename: "{app}\icons\ConfigLoader.ico";   Tasks: desktopicon_cfg
Name: "{autodesktop}\EOL GUI";                      Filename: "{app}\03_GUI\{#GuiExeName}";     IconFilename: "{app}\icons\EOL_GUI.ico";        Tasks: desktopicon_gui

[Run]
; Launch main app after install (optional, runs on Finish page)
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

; === Third-party driver installers (INTERACTIVE) ===
; They run sequentially (waituntilterminated) when their task is selected.
; No silent parameters; user sees each installer UI.

; .NET 9 SDK
Filename: "{app}\drivers\.NET\dotnet-sdk-9.0.306-win-x64.exe"; \
  WorkingDir: "{app}\drivers\.NET"; \
  Flags: waituntilterminated skipifdoesntexist; \
  Tasks: driver_dotnet9; \
  StatusMsg: "Launching .NET 9 SDK installer..."

; IC-Haus MB5U USB driver
Filename: "{app}\drivers\IC-Haus\MB5U Driver-6.3.0_libusb1.0.21.exe"; \
  WorkingDir: "{app}\drivers\IC-Haus"; \
  Flags: waituntilterminated skipifdoesntexist; \
  Tasks: driver_mb5u; \
  StatusMsg: "Launching IC-Haus MB5U driver installer..."

; IC-Haus MHM GUI
Filename: "{app}\drivers\IC-Haus\MHM_1SO_gui_D11rte\setup.exe"; \
  WorkingDir: "{app}\drivers\IC-Haus\MHM_1SO_gui_D11rte"; \
  Flags: waituntilterminated skipifdoesntexist; \
  Tasks: driver_mhm_gui; \
  StatusMsg: "Launching IC-Haus MHM GUI installer..."

; PEAK PCAN drivers
Filename: "{app}\drivers\PCAN\PeakOemDrv.exe"; \
  WorkingDir: "{app}\drivers\PCAN"; \
  Flags: waituntilterminated skipifdoesntexist; \
  Tasks: driver_pcan; \
  StatusMsg: "Launching PEAK PCAN driver installer..."

; miControl mPLC suite
Filename: "{app}\drivers\miControl\mPLC-V3.00.02.00-1.16.00.00-Setup.exe"; \
  WorkingDir: "{app}\drivers\miControl"; \
  Flags: waituntilterminated skipifdoesntexist; \
  Tasks: driver_mplc; \
  StatusMsg: "Launching miControl mPLC installer..."
