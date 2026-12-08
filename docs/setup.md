# Workstation setup

[Back to README](../README.md)

## What you need

The application targets a Windows diagnostics station. Error prompts use `msvcrt`, calibration uses Windows DLL loading, and the installer describes a Windows deployment. The source does not declare a tested Python/Windows compatibility matrix. Some build files contain Python 3.13 installation paths; these paths do not establish supported versions.

Prepare:

- A Python environment compatible with [requirements.txt](../02_EOL_files/requirements.txt).
- The Arduino case with matching firmware, CAN wiring, controller, supply, and fixture.
- A PCAN adapter with its backend, or a supported CANable device using candleLight/GS-USB or SLCAN firmware. The installed USB driver must match the selected backend.
- Review the included `01_Products` tree, including specification, recipe, and configuration files, against the intended unit and station.
- For calibration, the IC-Haus MB5U setup and the vendor's 64-bit MHM library at the path described below.

The case measurement interface is [DriverArduino and MeasureFromINA](../02_EOL_files/drivers/driver_arduino.py). The EOL entry point uses this interface rather than a Rigol/VISA multimeter or barcode-scanner workflow.

## Install Python dependencies

```powershell
git clone https://github.com/moboticde/MoboDriveCase.git
cd MoboDriveCase
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r 02_EOL_files/requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

The dependency file mixes pinned versions with ranges for NumPy, `gs_usb`, and `libusb-package`. A clean installation was not performed for this import. `pip check` checks installed-package consistency, not hardware readiness. PyInstaller is an additional build dependency, described in [development](development.md#build-executables).

## Product files and external station components

The supplied [01_Products tree](../01_Products/) is included beside `02_EOL_files`, so the default source launch finds it without relocation. If using a different product-data directory, set `PROJECT_ROOT` to a directory containing `01_Products`. In PowerShell, for example:

```powershell
$env:PROJECT_ROOT = 'C:\MoboDriveStation'
```

That example expects `C:\MoboDriveStation\01_Products`; populate it separately if overriding the included tree. The command itself does not copy files. See [configuration](configuration.md#directory-resolution) for environment-variable precedence.

Calibration checks for this exact external DLL:

```text
02_EOL_files/resources/IC-Haus/MHM_1SL_interface_4.6.1/bin/windows/x86-64/MHM_1SL_interface_64.dll
```

Obtain it and any dependent components through the station's vendor package. The imported [MHM configuration](../02_EOL_files/resources/MHM_config-BISS_V1.cfg) is retained. The source also searches the resources directory for DLL dependencies. The vendor package and top-level DLL copy from the original folder are excluded from Git.

The supplied [prerequisite installer script](../install_prereqs.bat) references packages below `portable_python/drivers` and requests administrator privileges. Those installers are not included. It treats missing packages as skipped successfully, so its completion message alone does not establish that prerequisites were installed. This script was inspected, not run.

## Included GUI

The complete supplied `03_GUI` distribution is tracked, including `EOL_GUI.exe`, its application DLL, runtime configuration, and dependency/native-library folders. Its runtime configuration requests `Microsoft.NETCore.App` and `Microsoft.WindowsDesktop.App` 9.0.0; the installed frameworks and station integration still need checking. The included dependency folders are not a full .NET framework installation. The GUI was not launched during this update.

## Troubleshooting

| Problem | Check |
| --- | --- |
| Arduino not detected or port busy | Confirm YAML VID/PID, matching firmware, baud rate, and exclusive serial-port access. |
| CAN connection fails | Check adapter firmware/backend and cable. The driver tries PCAN, GS-USB, and an identified SLCAN port; see [configuration](configuration.md#can-connection). |
| `01_Products` not found | Check `PROJECT_ROOT` and product-tree placement. |
| Product specification missing | Check folder matching and the exact `ProductSpecifications_V2.xlsx` filename. |
| Calibration reports a missing DLL | Install the vendor library at the exact path above; copying only the configuration file is insufficient. |
| Report incomplete or plots absent | Check saved sheets, console errors, workbook locks, and Plotly CDN access. |
| ConfigLoader cannot find two configurations | Supply exactly two supported configuration scripts for that product. |

Normal EOL teardown is at the bottom of the main module rather than an enclosing `finally` block. An error exit may skip it. Follow the station procedure to stop and secure the hardware; do not infer its state from a closed console.
