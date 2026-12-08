# Device and product configuration

[Back to README](../README.md)

## Device identifiers

[resources/config.yaml](../02_EOL_files/resources/config.yaml) currently contains:

| Setting | Value |
| --- | --- |
| `arduino.VID` / `arduino.PID` | `0x2341` / `0x003E` |
| `arduino.BITRATE` | `115200` serial baud |
| `can.VID` / `can.PID` | `0x0008` / `0x08D8` |

Match these to the station. The Arduino driver prefers a detected port whose description contains `native`, shares its serial connection, and probes the modern two-byte and legacy one-byte length framing. The protocol header is `AA 55`; commands include relay masks and voltage/current/resistance/power measurements. This is different from the earlier text-command Arduino interface.

## CAN connection

[DriverCan](../02_EOL_files/drivers/driver_can.py) converts the product's `CAN Baudrate` from kbit/s to bit/s by multiplying by 1,000. Its connection candidates are the last successful adapter settings, PCAN on `PCAN_USBBUS1`, GS-USB channel `0`, then SLCAN on a serial port matching the configured CAN VID/PID if one is found. The code attempts to use `libusb-package` for PyUSB on Windows.

These are implemented fallback paths, not a record that every adapter was tested during this import. YAML USB IDs identify the SLCAN serial candidate; they do not choose the fixed PCAN or GS-USB channel.

[MCUManager](../02_EOL_files/managers/MCU_manager.py) registers `MiControlF35` and `Elmo` with communication `CAN`. It does not register MiControlF37 or EtherCAT. EDS paths point to [mcDSA-Exx.eds](../02_EOL_files/resources/mcDSA-Exx.eds) and [CANedsGoldV005_0.eds](../02_EOL_files/resources/CANedsGoldV005_0.eds).

## Directory resolution

[path_utils.py](../02_EOL_files/utils/path_utils.py) resolves the module root from `EOL_ROOT`, then `PROJECT_ROOT/02_EOL_files`, then the source or frozen-bundle location. The project root prefers `PROJECT_ROOT`; product files are always under its `01_Products` directory. Environment paths are accepted even when they do not yet exist.

The main and ConfigLoader entry points set default environment values when none are supplied. Do not leave an unrelated `EOL_ROOT` from another checkout set in the station environment.

[find_config()](../02_EOL_files/io_helpers/find_product_folder.py) normalizes hyphens and searches two product-folder levels using prefix rules for D, S, ST, and STO names. It selects the longest first-level match; when no second-level match is found it returns the first-level directory. It changes the working directory while searching. Preserve approved naming rather than assuming any arbitrary folder structure will match.

## Workbooks and recipes

The included `01_Products` snapshot contains four product families: left/right C-6 and C-12 variants. It includes specification/serial-number workbooks, traction recipes, controller configuration helpers, compiled MPU files, firmware images, and existing results. Treat the current files as the supplied station snapshot; inclusion is not a new approval for a particular unit.

Under the selected product folder, [ConfigReader](../02_EOL_files/io_helpers/requirements_doc.py) expects:

```text
ProductSpecifications_V2.xlsx
02_EOL_Recepies/
  TractionRecepie.xlsx
  TractionRecepie_fast.xlsx       # optional fast variant
  SteeringMotorRecepie.xlsx
  SteeringAppRecepie.xlsx
03_AssemblyDocumentation/        # retained with .gitkeep when present and empty
04_EOL_Results/                  # retained when empty; receives test outputs
```

The unusual `Recepie` spellings are required by the source. Only `ProductSpecifications_V2.xlsx` is loaded: an older filename is defined but is not a fallback. The specification reader extracts adjacent header pairs and first/second-column data pairs from each sheet; later duplicate parameter assignments overwrite earlier ones.

Recipes use `Sheet1`. Traction and steering motor recipes supply `setpoint` and `time`; the steering application recipe supplies `position`. Fast mode selects `TractionRecepie_fast.xlsx` only if it exists, otherwise the full traction recipe is used. Missing recipe files are skipped, and velocity loops zip setpoints and times to the shorter list.

| Product parameter | Use |
| --- | --- |
| `Communication`, `CAN Baudrate` | Network selection and rate |
| `Traction Controller Type`, `Steering Controller Type` | Exact registered factory names |
| `Traction Node ID`, `Steering Node ID` | Controller node selection |
| `CAN Termination` | Expected termination behavior |
| `Motor supply voltage` | Operating relay mask |
| `SW Configuration`, `MPU Version Number`, `Traction Extended SSI` | MiControl metadata comparisons |
| `Nominal Brake Torque` | Brake report calculation; default `11` |
| `DC current max deviation` | Calibration comparison; default `0.2` |

Zero, missing/NaN, and several empty-like strings are treated as absent by `get_product_parameter()`. Metadata additionally records hardware version and controller counters; hardware version is not in the comparison-key list in this version. No validated product ranges or unit-conversion guarantees are supplied by this import.

## Relay and termination details

[TestRunner](../02_EOL_files/managers/test_manager.py) sets an exact operating mask of Q1–Q4, adding Q7–Q8 for numeric-convertible 48 V (`0x0CF`). Despite comments describing an OR operation, the implementation does not preserve unrelated relay bits.

The termination routine's comments mention Q9/Q10, but its actual `DESIRED` mask is Q6 (`1 << 5`). It accepts 84–156 ohms for 120/YES termination and less than 10 ohms for NO/zero/missing termination. These source facts need confirmation against the actual fixture; they are not wiring instructions. The main entry point does not use a failed precheck's return value to prevent later steps.

The Arduino case [sketch](../04_MoboDrive/MoboDriveElectronic/MoboDriveElectronic.ino) defines 13 relay channels while the Python relay masks use 12 bits. Verify that difference and emergency-stop behavior on the station.
