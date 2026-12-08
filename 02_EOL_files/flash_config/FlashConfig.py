"""
FlashConfigFile.py

Delegate configuration application to ConfigProcessing for consistency.
"""
import os
import sys
import time
import re
import traceback
from pathlib import Path


def _resolve_repo_root() -> Path:
    """Return the folder that holds the project modules (handles PyInstaller)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return Path(__file__).resolve().parent.parent


REPO_ROOT = _resolve_repo_root()
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _detect_project_root() -> Path:
    """
    Try to locate the repository root regardless of whether we are frozen.

    When running from PyInstaller we first look next to the executable and then
    walk up the parents until we find a folder that contains 01_Products (or
    02_EOL_files). This allows shipping the exe while keeping 01_Products in
    the repository root instead of copying it into dist/.
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates = [exe_dir, *exe_dir.parents]
        for candidate in candidates:
            products_marker = candidate / "01_Products"
            modules_marker = candidate / "02_EOL_files"
            if products_marker.exists() or modules_marker.exists():
                return candidate
        return exe_dir
    return REPO_ROOT.parent


default_project_root = _detect_project_root()
os.environ.setdefault("PROJECT_ROOT", str(default_project_root))
if not getattr(sys, "frozen", False):
    os.environ.setdefault("EOL_ROOT", str(REPO_ROOT))

from config_processing import ConfigProcessing, nmt_reset_node_compat
from drivers.driver_arduino import DriverArduino
from drivers.driver_can import DriverCan
from drivers.driver_miControlF35 import MicontrolF35_CAN
from drivers.driver_mc import DSACompat
from utils.path_utils import get_products_root


BASE_OPERATION_RELAYS = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3)  # Q1-Q4
RELAYS_48V = (1 << 6) | (1 << 7)  # Q7-Q8


def _natural_key(s: str):
    # for human-friendly sorting (e.g., ...-6, ...-12)
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]


def get_products_dir() -> Path:
    products = get_products_root()
    if not products.exists():
        raise FileNotFoundError(f"'01_Products' not found at: {products}")
    return products


def list_unit_options(limit: int | None = None):
    products = get_products_dir()
    dirs = [p.name for p in products.iterdir() if p.is_dir() and not p.name.startswith('.')]
    dirs.sort(key=_natural_key)
    return dirs if limit is None else dirs[:limit]


def choose_from_menu(title, options, allow_manual=True):
    print(f"\n{title}")
    if not options:
        if allow_manual:
            print("(No folders found in 01_Products - please type an ID)")
        while True:
            s = input("Type unit ID: ").strip()
            if s:
                return s
    else:
        for i, opt in enumerate(options, 1):
            print(f"{i}. {opt}")
        while True:
            prompt = f"Choose 1-{len(options)}" + (" or type manually: " if allow_manual else ": ")
            s = input(prompt).strip()
            if s.isdigit():
                idx = int(s)
                if 1 <= idx <= len(options):
                    return options[idx - 1]
            if allow_manual and s:
                return s
            print("Invalid choice. Try again.")


def _find_sw_config_dir(product_serial_number: str) -> Path:
    """
    Locate the 01_SwConfiguration folder for the selected product.

    We walk under the product folder to allow for an extra nested product
    directory (e.g., 01_Products/<PID>/<PID-with-dashes>/01_SwConfiguration).
    """
    products_dir = get_products_dir().resolve()
    product_dir = (products_dir / product_serial_number).resolve()
    if product_dir.parent != products_dir:
        raise ValueError(f"Invalid product number: {product_serial_number}")
    if not product_dir.exists():
        raise FileNotFoundError(f"Product folder not found: {product_dir}")

    matches = [p for p in product_dir.rglob("01_SwConfiguration") if p.is_dir()]
    if not matches:
        raise FileNotFoundError(f"'01_SwConfiguration' not found under: {product_dir}")

    # Pick the closest match to the product folder (shortest path).
    matches.sort(key=lambda p: len(p.parts))
    return matches[0]


def list_config_scripts(product_serial_number: str) -> list[Path]:
    """
    Return only supported controller configuration scripts for a product.

    Helper programs such as MPU_v6.py and SetHW_*.py are deliberately excluded.
    """
    sw_dir = _find_sw_config_dir(product_serial_number)
    patterns = ("ConfigLeft*.py", "ConfigRight*.py", "SteeringScript*.py")
    candidates: dict[Path, Path] = {}
    for pattern in patterns:
        for path in sw_dir.glob(pattern):
            if path.is_file():
                candidates[path.resolve()] = path

    result = sorted(candidates.values(), key=lambda p: _natural_key(p.name))
    if len(result) != 2:
        names = ", ".join(p.name for p in result) or "none"
        raise RuntimeError(
            f"Expected exactly 2 controller configs in {sw_dir}, found {len(result)}: {names}"
        )
    return result


def _select_config_script(product_serial_number: str) -> Path:
    """Ask the operator which of the product's two configs to upload."""
    configs = list_config_scripts(product_serial_number)
    selected_name = choose_from_menu(
        "Select controller configuration",
        [path.name for path in configs],
        allow_manual=False,
    )
    return next(path for path in configs if path.name == selected_name)


def _infer_motor_voltage(product_serial_number: str) -> int:
    """Extract the supply voltage from product IDs such as ``...SB48-C-6``."""
    match = re.search(r"SB(\d+)", product_serial_number, flags=re.IGNORECASE)
    if not match:
        raise RuntimeError(
            f"Could not determine motor supply voltage from product number: {product_serial_number}"
        )
    voltage = int(match.group(1))
    if voltage <= 0:
        raise RuntimeError(f"Invalid motor supply voltage in product number: {product_serial_number}")
    return voltage


def _relay_mask_for_voltage(motor_voltage: int) -> int:
    """Use the same operating relay set as the main EOL workflow."""
    mask = BASE_OPERATION_RELAYS
    if int(motor_voltage) == 48:
        mask |= RELAYS_48V
    return mask & 0x0FFF


def _relay_names(mask: int) -> str:
    return ", ".join(f"Q{index + 1}" for index in range(12) if mask & (1 << index))


def _enable_relays_verified(
    arduino,
    relay_mask: int,
    *,
    attempts: int = 6,
    stable_reads: int = 3,
    sleep_fn=time.sleep,
) -> None:
    """Set an exact relay mask and require consecutive matching readbacks."""
    if not arduino._set_relays_bits(relay_mask):
        raise RuntimeError("Failed to enable controller power relays.")

    stable = 0
    for _ in range(attempts):
        try:
            current = int(arduino.get_relays()) & 0x0FFF
        except Exception:
            stable = 0
        else:
            if current == relay_mask:
                stable += 1
                if stable >= stable_reads:
                    return
            else:
                stable = 0
        sleep_fn(0.05)
    raise RuntimeError("Controller power relays did not reach a stable verified state.")


def _confirm_upload(
    product_serial_number: str,
    unit_serial_number: str,
    script_path: Path,
    summary: dict,
    motor_voltage: int,
    relay_mask: int,
) -> bool:
    params = summary["params"]
    print("\n=== Upload summary ===")
    print(f"Product:          {product_serial_number}")
    print(f"Unit:             {unit_serial_number}")
    print(f"Configuration:    {script_path.name}")
    print(f"Current Node-ID:  {params['current_node_id']}")
    print(f"New Node-ID:      {params['new_node_id']}")
    print(f"CAN connection:   {summary['can_bitrate_kbit']} kbit/s")
    print(f"Configured rate:  {params['baudrate']}")
    print(f"Supply voltage:   {motor_voltage} V")
    print(f"Relays:           {_relay_names(relay_mask)}")

    while True:
        choice = input("Upload this configuration? (y/N): ").strip().lower()
        if choice in {"y", "yes"}:
            return True
        if choice in {"", "n", "no"}:
            return False
        print("Invalid choice. Enter 'y' or 'n'.")


def _apply_configuration(cp, dsa, nmt, *, sleep_fn=time.sleep) -> None:
    """Execute the selected configuration functions against the CAN controller."""
    params = cp.params
    if cp.kind == "steering":
        print("[INFO] Running InitPar(d) from SteeringScript...")
        cp.funcs["InitPar"](dsa)
    else:
        for function_name in (
            "TractionLeftPar",
            "TractionLeftCommPar",
            "TractionRightPar",
            "TractionRightCommPar",
        ):
            function = cp.funcs.get(function_name)
            if function is not None:
                function(dsa)

        if "Baudrate" in cp.funcs:
            cp.funcs["Baudrate"](dsa)

    if params.get("new_node_id") is not None:
        try:
            dsa.SdoRd(0x2000, 0x02)
        except Exception as exc:
            print(f"[WARN] Could not read back Node-ID: {exc}")
        if nmt_reset_node_compat(nmt):
            sleep_fn(1.5)
            print(f"[INFO] Device should now respond on Node-ID {params['new_node_id']}.")
        else:
            print("[WARN] Power-cycle may be required to finalize Node-ID change.")


def upload_with_power(
    cp,
    relay_mask: int,
    *,
    arduino_factory=DriverArduino,
    can_factory=DriverCan,
    controller_factory=MicontrolF35_CAN,
    sleep_fn=time.sleep,
) -> None:
    """Power the controller, upload one config, and always shut everything down."""
    arduino = None
    can = None
    try:
        print(f"[INFO] Enabling relays: {_relay_names(relay_mask)}")
        arduino = arduino_factory()
        _enable_relays_verified(arduino, relay_mask, sleep_fn=sleep_fn)
        sleep_fn(1.0)

        node = int(cp.params["current_node_id"])
        print(f"[INFO] Opening CAN at {cp.can_bitrate_kbit} kbit/s, current Node-ID={node}")
        can = can_factory(can_bitrate=cp.can_bitrate_kbit)
        mic = controller_factory(can=can.can_network, node=node)
        if not mic.added_node:
            raise RuntimeError("Could not add CAN node (no SDO response).")

        dsa = DSACompat(mic.added_node)
        _apply_configuration(cp, dsa, mic.added_node.nmt, sleep_fn=sleep_fn)
        print("[SUCCESS] Configuration upload completed.")
    finally:
        if can is not None:
            can.close_can()
            print("[INFO] CAN closed.")
        if arduino is not None:
            arduino.close_arduino()
            print("[INFO] Relays switched off and Arduino closed.")


def main():

    print("Welcome to ConfigLoader!\n")
    print("\n")
    PRODUCT_OPTIONS = list_unit_options()
    product_serial_number = choose_from_menu("Select PRODUCT serial number (from 01_Products)", PRODUCT_OPTIONS)
    print("Product selected:", product_serial_number)

    while True:
        unit_serial_number = input("Enter UNIT number: ").strip()
        if unit_serial_number:
            break
        print("UNIT number cannot be empty.")

    script_path = _select_config_script(product_serial_number)
    print(f"[INFO] Using config script: {script_path}")

    # Let ConfigProcessing discover type (steering vs left/right),
    # extract parameters, open CAN and apply the configuration.
    cp = ConfigProcessing(script_path=str(script_path), can_bitrate_kbit=250)
    info = cp.summary()
    motor_voltage = _infer_motor_voltage(product_serial_number)
    relay_mask = _relay_mask_for_voltage(motor_voltage)

    if not _confirm_upload(
        product_serial_number,
        unit_serial_number,
        script_path,
        info,
        motor_voltage,
        relay_mask,
    ):
        print("[INFO] Upload cancelled. No relays or CAN connection were opened.")
        return

    upload_with_power(cp, relay_mask)


def run_cli(*, main_fn=main, input_fn=input, frozen: bool | None = None) -> int:
    """Run the CLI and keep a frozen console visible when an error occurs."""
    try:
        main_fn()
        return 0
    except KeyboardInterrupt:
        print("\n[ERROR] Upload interrupted by the operator.", file=sys.stderr)
    except Exception as exc:
        print(f"\n[ERROR] ConfigLoader failed: {exc}", file=sys.stderr)
        traceback.print_exc()

    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if is_frozen:
        try:
            input_fn("\nPress Enter to close ConfigLoader...")
        except EOFError:
            pass
    return 1


if __name__ == "__main__":
    raise SystemExit(run_cli())
