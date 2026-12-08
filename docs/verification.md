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

The original import added documentation and Git ignore/line-ending rules and verified 67 source/support files. A follow-up imports the complete `01_Products` and `03_GUI` snapshots: 53 product files and 31 GUI files, totaling 6,871,776 bytes. This includes specification/serial-number workbooks, recipes, configuration scripts, MPU binaries, four firmware images, existing results, the two existing product Python cache files, and the complete compiled GUI distribution.

Both added folder trees use `-text` Git attributes so their bytes, including firmware checksums and GUI assets, are preserved exactly. Product result files are eligible for normal Git staging; new cache files remain ignored by default. The supplied snapshot files are explicitly tracked.

Excluded and left in the original folder:

- `portable_python`, the IC-Haus SDK directory and DLL copy, and other bundled third-party installers/libraries.
- `build`, `dist`, `Output`, `02_EOL_files.zip`, editor/cache/history files, and agent tooling.
- Residual root-level Python module directories from the older checkout; the supplied build/launch paths use `02_EOL_files`.
- Vendor INA datasheet PDFs under `04_MoboDrive`.

## Directory structure correction

The file-only import missed four empty directories. Git records files, so they now contain empty `.gitkeep` placeholders: both local `03_AssemblyDocumentation` folders and the left/right C-12 `04_EOL_Results` folders. The actual result-folder name in this version is `04_EOL_Results`, not `04_Results`. All six existing result files were already committed.

The correction checks all 27 local product subdirectories and all 53 supplied product files against the repository. The product tree now contains those 53 files plus four placeholders. No existing product file is removed or changed. Product result paths are explicitly allowed through the general generated-report ignore rule.

## Checks performed

- The initial source import checked 73 repository-relative Markdown/image links across seven Markdown files. The follow-up passes all 78 updated links, including the folder and runtime-configuration links.
- The initial source import parsed 38 Python files and four PyInstaller specifications; all four PowerShell build scripts parsed without execution. The follow-up also parses the 16 included product Python scripts, for 54 Python files in total.
- The six supplied ConfigLoader unit tests passed with synthetic product filenames and fake hardware. A separate data root required the source flash-config folder on `PYTHONPATH`; the initial attempt without it failed to import `config_processing`.
- All six ConfigLoader tests also passed against the included product folders and configuration filenames. Hardware operations remained faked; no product configuration script was uploaded.
- The firmware updater's `--help` command completed. No automatic mode, flashing, port probing, or device operation was run.
- The initial manifest verified source/support files and the retained license. The follow-up checks all 84 added files against the local folder snapshot and verifies their committed blob hashes. No file exceeds 1 MB, so no Git LFS configuration is needed.

Test results use the available review environment. They do not establish that a clean installation of the recorded dependency versions succeeds. No full station application, Arduino compilation/upload, calibration, configuration upload, report rendering against production data, PyInstaller build, Inno Setup build, or vendor prerequisite installation was performed.

## Source-grounded limits

The guides trace operation to [main](../02_EOL_files/main/mobotic_EOL.py), [CAN fallbacks](../02_EOL_files/drivers/driver_can.py), [Arduino framing](../02_EOL_files/drivers/driver_arduino.py), [workbooks/reports](../02_EOL_files/io_helpers/requirements_doc.py), [relay/test logic](../02_EOL_files/managers/test_manager.py), and [ConfigLoader](../02_EOL_files/flash_config/FlashConfig.py).

The original firmware procedure's release-approval statement and the updater header's historical regression-test claim remain source information, not checks repeated here. In the follow-up, all four included firmware copies have SHA-256 `eabc194ac22954fa86df5658c956f0b5b386574c2ec961a2b50098a3b8b29b9d`, matching the retained procedure. This establishes file identity only; no firmware was flashed or approved anew.

Remaining runtime/build blockers are vendor DLL/backends, installed .NET frameworks for the GUI, external prerequisite installers, generated executables, and station-specific packaging paths. Product data and the compiled GUI are now included, but their operation has not been validated on hardware. Validate adapter choice, firmware/protocol, relay mapping, emergency stop, controller combinations, measurement units/scaling, safe ranges, shutdown/error handling, and complete reports on the real station before declaring this version accepted.
