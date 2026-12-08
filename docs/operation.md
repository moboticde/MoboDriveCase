# Operation and results

[Back to README](../README.md)

Complete [setup](setup.md) and review the included product files for the intended unit before any hardware operation. The commands below describe source entry points; the full workflows were not exercised on a station during this import.

## End-of-Line testing

From the repository root:

```powershell
.\.venv\Scripts\python.exe 02_EOL_files/main/mobotic_EOL.py
```

The [main module](../02_EOL_files/main/mobotic_EOL.py) initializes Arduino and INA-backed measurements, then asks for the operator's name, a product from the first nine naturally sorted product folders or a manual ID, and the unit number. It joins product and unit with a hyphen.

For traction, `1`, `f`, or `fast` selects fast mode; any other response selects full mode. The loader falls back to the full recipe if the fast recipe is absent. Next come termination measurement, operating relays, CAN/controller setup, metadata, motor/steering routines, brake routines for traction, and report generation.

Traction brake tests currently use +500 and -500 RPM, five-second measurements, brake activation at two seconds, and a two-second gap. These are hard-coded, not recipe inputs. Steering runs position feedback followed by motor velocity feedback. MiControl metadata includes the traction SSI comparison for both roles in this version.

The console error prompt waits for `e` to exit. Normal shutdown closes CAN and commands the Arduino relay mask to zero before closing serial. Error exits can bypass that normal path. An existing output file does not establish that the test completed or passed.

## Results

Outputs are below the selected product directory in `04_EOL_Results`. The initial workbook is `<product>-<unit>_test.xlsx`, followed by ` (copy)`, ` (copy 2)`, and so on when names already exist. The HTML report uses the same basename. The workbook is initialized before measurements, so interrupted runs can leave an `init`-only file.

| Sheet | Contents when produced |
| --- | --- |
| `general_traction`, `general_steering` | MiControl metadata and specification comparison |
| `traction_test`, `steering_test` | Motor feedback and current measurements |
| `steering_app` | Position input/feedback and RMS current |
| `brake_test_forward`, `brake_test_backward` | Brake state, current, and speed |

The [report code](../02_EOL_files/io_helpers/requirements_doc.py) also computes DC-current deviation, uses historical measurements where available, and falls back to the current run where a comparison baseline is unavailable. Some plot-extraction errors are suppressed. Brake sheets are always read during the main report path, which can fail for a steering-only run. Parts of the report load Plotly JavaScript from a CDN, so offline display is not guaranteed. Brake plots pass a fixed voltage argument of 48; scaling and acceptance criteria still need product validation.

## Configuration upload

```powershell
.\.venv\Scripts\python.exe 02_EOL_files/flash_config/FlashConfig.py
```

[ConfigLoader](../02_EOL_files/flash_config/FlashConfig.py) asks for product, unit, and one of exactly two scripts found directly in the nearest `01_SwConfiguration` directory below the product. Supported filename patterns are `ConfigLeft*.py`, `ConfigRight*.py`, and `SteeringScript*.py`; unrelated helpers are excluded.

It imports the selected Python module to inspect it, infers voltage from `SB<number>` in the product ID, and shows configuration/node/rate/relay details. Only an affirmative upload confirmation opens the power/CAN workflow; cancellation before that point opens neither. Product configuration scripts are executable code: their own top-level behavior is outside ConfigLoader's confirmation guarantee, so use approved scripts only.

The loader uses a 250 kbit/s connection by default, verifies consecutive relay readbacks, executes the selected configuration functions, and closes CAN then Arduino in `finally`. A CAN-close exception could still prevent the subsequent Arduino-close call; do not equate that code structure with a validated hardware stop.

## Traction calibration

```powershell
.\.venv\Scripts\python.exe 02_EOL_files/calibration/traction_calibration.py
```

The optional variant is `02_EOL_files/calibration/traction_calibration_option.py`; it asks about SSI protocol and ABZ output. Both require the external IC-Haus DLL and matching case/encoder hardware. They load vendor code at module load time and can energize relays and alter calibration. Building the executable does not validate calibration results.

## Firmware updates

Read the retained [manual mcTools procedure](../02_EOL_files/firmware_update/FIRMWARE_UPDATE_INSTRUCTIONS.md) before programming. Its release table and approval statement are preserved from the local folder. The four included `.sx` copies have identical SHA-256 values matching the checksum printed in that procedure. This checks file identity, not controller compatibility or fresh release approval.

For the Python updater, this command only displays options:

```powershell
.\.venv\Scripts\python.exe 02_EOL_files/firmware_update/firmware_update.py --help
```

With explicit arguments, flashing requires `--execute`. However, **running the updater with no arguments selects hidden `--auto` mode, which sets execution on, searches firmware, probes SLCAN, and may program a controller**. Do not launch it without arguments as a check. `--bitrate` uses bit/s (default 250000), unlike the EOL workbook's kbit/s value. The serial default is 1000000 baud. The product tree includes firmware images; review the exact product/version before use. No firmware update was performed here.
