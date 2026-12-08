# Building and maintaining MoboDriveCase

[Back to README](../README.md)

## Code flow

`main/mobotic_EOL.py` resolves source or frozen paths, initializes drivers, loads product data, and passes controllers and recipes to `TestRunner`. The manager invokes measurement routines in `logic`, saves workbook sheets through `ConfigReader`, and assembles reports using `DataProcessing` and `PlotGenerator`.

Key files are [the main entry point](../02_EOL_files/main/mobotic_EOL.py), [controller factory](../02_EOL_files/managers/MCU_manager.py), [test manager](../02_EOL_files/managers/test_manager.py), [path helpers](../02_EOL_files/utils/path_utils.py), and [workbook/report reader](../02_EOL_files/io_helpers/requirements_doc.py).

Importing the main entry point starts hardware initialization. Calibration modules load vendor DLLs at import. [test_arduino.py](../02_EOL_files/tests/test_arduino.py) opens hardware at top level; do not run broad test discovery on a live or unprepared station.

The [MoboDriveElectronic Arduino sketch](../04_MoboDrive/MoboDriveElectronic/MoboDriveElectronic.ino) describes an Arduino Due with INA237 sensors, LCD, relay outputs, and an emergency-stop input. Its headers and constants are the source for pin/address details; comments differ in places from implementation. It includes Arduino/Wire, Adafruit_INA237, and LiquidCrystal libraries. The [IN226test sketch](../04_MoboDrive/IN226test/IN226test.ino) is a separate experiment, not evidence of a validated production firmware release. Neither sketch was compiled or uploaded here.

## Build executables

After installing runtime dependencies, use the same interpreter for PyInstaller:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
$env:PATH = (Resolve-Path .\.venv\Scripts).Path + ';' + $env:PATH
.\build_exe.ps1
.\build_flashconfig_exe.ps1
.\build_traction_exe.ps1
.\build_traction_optional_exe.ps1
```

| Script | Entry point | Default executable |
| --- | --- | --- |
| [build_exe.ps1](../build_exe.ps1) | `02_EOL_files/main/mobotic_EOL.py` | `MoboticEOL.exe` |
| [build_flashconfig_exe.ps1](../build_flashconfig_exe.ps1) | `02_EOL_files/flash_config/FlashConfig.py` | `ConfigLoader.exe` |
| [build_traction_exe.ps1](../build_traction_exe.ps1) | `02_EOL_files/calibration/traction_calibration.py` | `TractionCalibration.exe` |
| [build_traction_optional_exe.ps1](../build_traction_optional_exe.ps1) | `02_EOL_files/calibration/traction_calibration_option.py` | `TractionCalibrationOption.exe` |

These commands have not been run during this import. Scripts invoke `python -m PyInstaller`, use one-file builds, add `02_EOL_files` to the import path, and include resources/icons when present. `-Name` changes the executable name and `-SkipClean` omits PyInstaller's clean option. Source-level vendor dependencies must be supplied before claiming a complete calibration bundle.

The retained `.spec` files contain absolute paths from the original workstation. Prefer reviewing the relative-path PowerShell scripts when moving between stations. The scripts do not consistently propagate/check PyInstaller's final native exit code, so inspect its output and resulting `dist` files.

## Installer and GUI

[MoboDrive.iss](../MoboDrive.iss) is an Inno Setup definition with version `1.5`. It references absolute source paths for product files, `03_GUI`, Arduino assets, vendor installers, icons, and executables from `dist`. The optional calibration executable is commented out in this installer. `SetupIconFile` is also an absolute workstation path.

The tracked [03_GUI distribution](../03_GUI/) contains a compiled executable and .NET assemblies; GUI source was not present in the supplied folder. Its [runtime configuration](../03_GUI/FOL_Controller.runtimeconfig.json) requests .NET and Windows Desktop frameworks 9.0.0. Keep the executable, application DLL, JSON files, and dependency folders together.

The product snapshot is also included. The installer still cannot be reproduced from Git alone: obtain the remaining vendor prerequisites and generated `dist` executables, then review the `.iss` paths. No installer, external prerequisite installer, or GUI executable was run here.

## Tests

[test_configloader_flow.py](../02_EOL_files/tests/test_configloader_flow.py) has six unit tests for script selection, 48 V relay mapping/readback, failure cleanup, and a frozen CLI error prompt. With the included product data alongside the source, run this specific file from the repository root:

```powershell
.\.venv\Scripts\python.exe 02_EOL_files/tests/test_configloader_flow.py
```

Two tests depend on product data, including the hard-coded `DDRL50022554SB48-C-6` product and an `HW200` configuration filename. For a separate data root, set `CONFIGLOADER_DATA_REPO` and also put the source `02_EOL_files/flash_config` directory on `PYTHONPATH`, since the test otherwise looks for `config_processing` under the data root.

During this import, all six tests passed using a synthetic product directory with two inert configuration filenames and fake hardware. They do not validate production scripts or physical switching. [check_plots.py](../02_EOL_files/tests/check_plots.py) is a manual workbook/report utility and uses station-specific paths.

After adding `01_Products`, the same six tests also passed against the included product folders and configuration filenames with fake hardware. This checks file discovery and the tested control flow, not actual script upload, the GUI, or motor operation.

## Remaining source issues

The import preserves application source rather than repairing behavior. Review the [configuration differences](configuration.md#relay-and-termination-details) before relying on comment-level relay descriptions. Main precheck returns do not prevent later testing; error exits can bypass normal teardown. Elmo's `enabled(status)` ignores the argument and sends the same enable sequence even for `False`. Report generation still assumes traction brake sheets, and measurement/energy scaling is not validated here.

The supplied product data and compiled GUI distribution are intentionally tracked. Keep future product/GUI updates focused; new result files under `01_Products` are eligible for normal Git staging. New Python caches remain ignored unless explicitly added, while already tracked snapshot files stay tracked. Empty product folders use `.gitkeep` placeholders. Vendor packages and local editor state remain external. Review both source changes and the import boundary in [verification](verification.md).
