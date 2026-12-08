# Import scope and verification

[Back to README](../README.md)

## Review basis

The user identified the local `MoboDrive Diagnostics/Software/eol-mobotic-case` folder as the current version for `moboticde/MoboDriveCase` on 8 December 2026. At inspection, that folder's Git remote still pointed to `EOL-Mobotic`, its HEAD was `f24ac714`, and an unfinished rebase was present. Its working files, including untracked application directories, are the source for this import; its Git ancestry is not imported into MoboDriveCase.

The target repository initially contained only `LICENSE` at commit `436f4df4772980bfaceca743f29378902a01e25a`. That license is preserved. The import is prepared separately so the original remote, staged content, working files, and rebase are not altered.

## Import scope

Included unchanged from the local source, apart from Git line-ending normalization:

- Python application modules, tests, and dependency file under `02_EOL_files`.
- EDS, YAML, calibration configuration, icons, and existing firmware instructions with their image/PDF assets.
- Both Arduino `.ino` sketches under `04_MoboDrive`.
- Root PowerShell build scripts, PyInstaller specifications, Inno Setup definition, and prerequisite batch script.

New files provide repository documentation and Git ignore/line-ending rules. The 67 imported source/support files are checked against the captured local snapshot.

Excluded and left in the original folder:

- `01_Products`: product workbooks, unit data/results, controller configuration scripts, and firmware images. These are required external station inputs, not sample data supplied by this import.
- `03_GUI`: compiled GUI and .NET distribution; no GUI source was present there.
- `portable_python`, the IC-Haus SDK directory and DLL copy, and other bundled third-party installers/libraries.
- `build`, `dist`, `Output`, `02_EOL_files.zip`, editor/cache/history files, and agent tooling.
- Residual root-level Python module directories from the older checkout; the supplied build/launch paths use `02_EOL_files`.
- Vendor INA datasheet PDFs under `04_MoboDrive`.

## Checks performed

- All 73 repository-relative Markdown paths, image links, and heading targets passed checks across seven Markdown files, including the retained firmware procedure.
- All 38 Python files and four PyInstaller specification files parsed without execution. All four PowerShell build scripts parsed without running them.
- The six supplied ConfigLoader unit tests passed with synthetic product filenames and fake hardware. A separate data root required the source flash-config folder on `PYTHONPATH`; the initial attempt without it failed to import `config_processing`.
- The firmware updater's `--help` command completed. No automatic mode, flashing, port probing, or device operation was run.
- The import manifest and Git diff were reviewed to verify the selected source files and retained license, and to exclude generated distributions and external data.

Test results use the available review environment. They do not establish that a clean installation of the recorded dependency versions succeeds. No full station application, Arduino compilation/upload, calibration, configuration upload, report rendering against production data, PyInstaller build, Inno Setup build, or vendor prerequisite installation was performed.

## Source-grounded limits

The guides trace operation to [main](../02_EOL_files/main/mobotic_EOL.py), [CAN fallbacks](../02_EOL_files/drivers/driver_can.py), [Arduino framing](../02_EOL_files/drivers/driver_arduino.py), [workbooks/reports](../02_EOL_files/io_helpers/requirements_doc.py), [relay/test logic](../02_EOL_files/managers/test_manager.py), and [ConfigLoader](../02_EOL_files/flash_config/FlashConfig.py).

The original firmware procedure's approved-version/checksum statements and the updater header's historical regression-test claim are retained source information, not checks repeated here. No referenced firmware image was verified during this import.

Runtime blockers are the external product data, compiled GUI, vendor DLL/backends, and packaging assets described above. Validate adapter choice, firmware/protocol, relay mapping, emergency stop, controller combinations, measurement units/scaling, safe ranges, shutdown/error handling, and complete reports on the real station before declaring this version accepted.
