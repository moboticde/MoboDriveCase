# Mobotic End of the Line Test
import os
from pathlib import Path
import sys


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

from drivers.driver_can import DriverCan
from drivers.driver_arduino import DriverArduino, MeasureFromINA
from io_helpers.requirements_doc import ConfigReader
from managers.test_manager import TestRunner
from managers.MCU_manager import MCUManager
from utils.utils import safe_execute
from utils.path_utils import get_products_root
import re

def as_int(x):
    try:
        return int(float(x))
    except Exception:
        return None

def _natural_key(s: str):
    # for human-friendly sorting (e.g., ...-6, ...-12)
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]

def get_products_dir() -> Path:
    products = get_products_root()
    if not products.exists():
        raise FileNotFoundError(f"'01_Products' not found at: {products}")
    return products

def list_unit_options(limit: int = 9):
    products = get_products_dir()
    dirs = [p.name for p in products.iterdir() if p.is_dir() and not p.name.startswith('.')]
    dirs.sort(key=_natural_key)
    return dirs[:limit]

def choose_from_menu(title, options, allow_manual=True):
    print(f"\n{title}")
    if not options:
        if allow_manual:
            print("(No folders found in 01_Products — please type an ID)")
        while True:
            s = input("Type unit ID: ").strip()
            if s:
                return s
    else:
        for i, opt in enumerate(options, 1):
            print(f"{i}. {opt}")
        while True:
            prompt = f"Choose 1–{len(options)}" + (" or type manually: " if allow_manual else ": ")
            s = input(prompt).strip()
            if s.isdigit():
                idx = int(s)
                if 1 <= idx <= len(options):
                    return options[idx - 1]
            if allow_manual and s:
                return s
            print("Invalid choice. Try again.")

# -------------------- DRIVERS --------------------
arduino    = safe_execute(DriverArduino)
multimeter = safe_execute(MeasureFromINA)

print(r"""
╔═══════════════════════════════════════════════════════════════════════════╗
║ _____ ______   ________  ________  ________  _________  ___  ________     ║
║|\   _ \  _   \|\   __  \|\   __  \|\   __  \|\___   ___\\  \|\   ____\    ║
║\ \  \\\__\ \  \ \  \|\  \ \  \|\ /\ \  \|\  \|___ \  \_\ \  \ \  \___|    ║
║ \ \  \\|__| \  \ \  \\\  \ \   __  \ \  \\\  \   \ \  \ \ \  \ \  \       ║
║  \ \  \    \ \  \ \  \\\  \ \  \|\  \ \  \\\  \   \ \  \ \ \  \ \  \____  ║
║   \ \__\    \ \__\ \_______\ \_______\ \_______\   \ \__\ \ \__\ \_______\║
║    \|__|     \|__|\|_______|\|_______|\|_______|    \|__|  \|__|\|_______|║
╚═══════════════════════════════════════════════════════════════════════════╝
""")
print("Welcome to End Of The Line Test!\n")

tester_name = input("Who perform this test: ").strip()

# -------------------- PRODUCT SERIAL NUMBER --------------------

PRODUCT_OPTIONS = list_unit_options(limit=9)
product_serial_number = choose_from_menu("Select PRODUCT serial number (from 01_Products)", PRODUCT_OPTIONS)
print("Product selected:", product_serial_number)

unit_serial_number = input("Enter UNIT number: ").strip()

# -------------------- TEST MODE (fast / full traction) --------------------
print("\nSelect traction test type:")
print("  1. Fast test")
print("  2. Full test")
choice_raw = input("Choose 1 or 2: ").strip().lower()

if choice_raw in ("1", "f", "fast"):
    test_mode = "fast"
else:
    # default and any other input → full test
    test_mode = "full"

full_product_name = product_serial_number + "-" + unit_serial_number

# -------------------- CONFIG --------------------
config = safe_execute(ConfigReader, full_product_name, test_mode=test_mode)
gp = (config.get_product_parameter if config else (lambda *a, **k: None))

product_parameters = {
    "CAN Baudrate":             gp("CAN Baudrate"),
    "CAN Termination":          gp("CAN Termination"),
    "Motor supply voltage":     gp("Motor supply voltage"),
    "SW Configuration":         gp("SW Configuration"),
    "MPU Version Number":       gp("MPU Version Number"),
    "Traction Extended SSI":    gp("Traction Extended SSI"),
    "Communication":            gp("Communication"),
    "Traction Controller Type": gp("Traction Controller Type"),
    "Steering Controller Type": gp("Steering Controller Type"),
    "Traction Node ID":         gp("Traction Node ID"),
    "Steering Node ID":         gp("Steering Node ID"),
}

# -------------------- RECIPES --------------------
traction_test_data = {"setpoint": [], "time": []}
steering_test_data = {"setpoint": [], "time": [], "position": []}

if config:
    traction_recipe       = config.recepies.get("Traction")
    steering_motor_recipe = config.recepies.get("Steering")
    steering_app_recipe   = config.recepies.get("SteeringApp")

    if traction_recipe is not None and not traction_recipe.empty:
        traction_test_data["setpoint"] = safe_execute(lambda: list(traction_recipe.get("setpoint", [])))
        traction_test_data["time"]     = safe_execute(lambda: list(traction_recipe.get("time", [])))

    if steering_motor_recipe is not None and not steering_motor_recipe.empty:
        steering_test_data["setpoint"] = safe_execute(lambda: list(steering_motor_recipe.get("setpoint", [])))
        steering_test_data["time"]     = safe_execute(lambda: list(steering_motor_recipe.get("time", [])))

    if steering_app_recipe is not None and not steering_app_recipe.empty:
        steering_test_data["position"] = safe_execute(lambda: list(steering_app_recipe.get("position", [])))

# -------------------- TEST RUNNER --------------------
perform = safe_execute(lambda: TestRunner(
    arduino=arduino,
    controller=None,
    config=config,
    motor_number=None,
    multimeter=multimeter,
    unit_serial_number=full_product_name,
    tester_name=tester_name
))

# -------------------- PRECHECKS --------------------
termination_result = safe_execute(
    lambda: perform.can_termination(product_parameters["CAN Termination"]) if perform else None,
    spinner_text="Checking CAN termination"
)

safe_execute(
    lambda: perform.activate_relays_for_operation(product_parameters["Motor supply voltage"]) if perform else None,
    spinner_text="Activating relays"
)

# -------------------- BUS --------------------
can = None
network = None
if product_parameters.get("Communication") == "CAN" and product_parameters.get("CAN Baudrate"):
    can = safe_execute(DriverCan, can_bitrate=product_parameters["CAN Baudrate"])
    network = can.can_network if can else None

# -------------------- CONTROLLERS --------------------
controllers_info = []

# Traction
t_type = product_parameters.get("Traction Controller Type")
t_node = as_int(product_parameters.get("Traction Node ID"))
comm   = product_parameters.get("Communication")

if t_type and t_node is not None and comm:
    controller_traction = safe_execute(
        MCUManager.initialize_controller, t_type, comm, network=network, node=t_node, can_driver=can
    )
    if controller_traction:
        controllers_info.append({
            "controller": controller_traction,
            "controller_firmware": t_type,
            "is_steering": False,
            "setpoint": traction_test_data["setpoint"],
            "time": traction_test_data["time"],
            "position": [],
        })

# Steering
s_type = product_parameters.get("Steering Controller Type")
s_node = as_int(product_parameters.get("Steering Node ID"))

if s_type and s_node is not None and comm:
    controller_steering = safe_execute(
        MCUManager.initialize_controller, s_type, comm, network=network, node=s_node, can_driver=can
    )
    if controller_steering:
        controllers_info.append({
            "controller": controller_steering,
            "controller_firmware": s_type,
            "is_steering": True,
            "setpoint": steering_test_data["setpoint"],
            "time": steering_test_data["time"],
            "position": steering_test_data["position"],
        })

# -------------------- RUN --------------------
if perform and controllers_info:
    safe_execute(lambda: perform.run_EOL_test(
        termination_result=termination_result,  # already printed in can_termination()
        controllers_info=controllers_info,
        product_parameters=product_parameters
    ))

# -------------------- TEARDOWN --------------------
safe_execute(lambda: can.close_can() if can else None)
safe_execute(lambda: multimeter.close_multimeter() if multimeter else None)
safe_execute(lambda: arduino.close_arduino() if arduino else None)
