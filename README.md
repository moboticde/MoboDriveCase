# MoboDriveCase

MoboDriveCase contains the Windows software and Arduino sketches for Mobotic's portable motor-controller diagnostics case. The Python tools run End-of-Line (EOL) measurements, load product configurations, calibrate traction encoders, and support miControl firmware updates.

This import captures the current source from the local `eol-mobotic-case` folder. It is separate from the `EOL-Mobotic` workstation repository: the case uses Arduino/INA measurements, product menus, and PCAN/CANable connection fallbacks.

## Start here

- [Prepare a workstation](docs/setup.md)
- [Configure devices and product files](docs/configuration.md)
- [Run tests, load configurations, and find results](docs/operation.md)
- [Build executables and understand the code](docs/development.md)
- [Review import scope, checks, and remaining gaps](docs/verification.md)
- [Existing manual miControl firmware procedure](02_EOL_files/firmware_update/FIRMWARE_UPDATE_INSTRUCTIONS.md)

The software switches relays, commands motors, and can write controller settings or firmware. Use a prepared fixture and approved product files before running an operational command. A source checkout alone is not a complete station installation.

## Source setup and launch

From the repository root on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r 02_EOL_files/requirements.txt
```

The supplied `01_Products` tree is included. Review its product settings and prepare the device backends as described in [setup](docs/setup.md), then start the EOL application:

```powershell
.\.venv\Scripts\python.exe 02_EOL_files/main/mobotic_EOL.py
```

The entry point initializes hardware at module load time. Do not import it as a harmless readiness check. Installation and a full station run have not been verified during this import.

## Repository map

| Location | Purpose |
| --- | --- |
| [01_Products/](01_Products/) | Product specifications, recipes, controller configurations, firmware, serial-number workbooks, and existing results |
| [03_GUI/](03_GUI/) | Supplied compiled GUI and its .NET dependency/native-library files |
| [02_EOL_files/main/](02_EOL_files/main/) | Interactive EOL application |
| [02_EOL_files/drivers/](02_EOL_files/drivers/) | Arduino binary protocol, CAN adapters, controller access |
| [02_EOL_files/managers/](02_EOL_files/managers/) | Controller selection and test orchestration |
| [02_EOL_files/logic/](02_EOL_files/logic/) | Traction, steering, and brake sampling |
| [02_EOL_files/io_helpers/](02_EOL_files/io_helpers/) | Product lookup, Excel input/output, reports |
| [02_EOL_files/processing/](02_EOL_files/processing/) | Measurement aggregation and plots |
| [02_EOL_files/flash_config/](02_EOL_files/flash_config/) | ConfigLoader and host-side configuration helpers |
| [02_EOL_files/calibration/](02_EOL_files/calibration/) | IC-Haus traction calibration tools |
| [02_EOL_files/firmware_update/](02_EOL_files/firmware_update/) | SLCAN firmware updater and existing instructions |
| [02_EOL_files/resources/](02_EOL_files/resources/) | USB settings, EDS files, calibration configuration |
| [02_EOL_files/tests/](02_EOL_files/tests/) | ConfigLoader unit tests and manual hardware/report scripts |
| [04_MoboDrive/](04_MoboDrive/) | Arduino case firmware and an INA test sketch |

The complete supplied `01_Products` and `03_GUI` folders are included, including existing result files and the two product-side Python cache files. Their contents are preserved byte-for-byte. Empty local product directories, including assembly documentation and results folders, are retained with `.gitkeep` files. Generated installers, bundled Python, and vendor SDKs remain external. See [verification](docs/verification.md#import-scope) for the exact boundary.

## License

The repository's existing [MIT license](LICENSE), including its copyright notice, is preserved. Third-party components, including the GUI dependencies, retain their own licenses. Vendor SDKs and installers remain external; the repository license does not relicense those components.
