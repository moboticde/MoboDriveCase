# calibration/traction_calibration.py — MB5U BiSS calibration (ordered DLL config first)
# Retries run_traction_calibration() on failure without crashing.

import ctypes
import time, os, sys
from pathlib import Path


def _resolve_eol_root() -> Path:
    """Return the folder that holds 02_EOL_files, regardless of PyInstaller."""
    if getattr(sys, "frozen", False):
        bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve()))
        candidate = bundle_root / "02_EOL_files"
        if candidate.exists():
            return candidate
        return bundle_root
    return Path(__file__).resolve().parents[1]


# --- Repo import path (so drivers.* are importable when launched as a module) ---
EOL_ROOT = _resolve_eol_root()
if str(EOL_ROOT) not in sys.path:
    sys.path.insert(0, str(EOL_ROOT))

if getattr(sys, "frozen", False):
    os.environ.setdefault("PROJECT_ROOT", str(Path(sys.executable).resolve().parent))
else:
    os.environ.setdefault("PROJECT_ROOT", str(EOL_ROOT.parent))
    os.environ.setdefault("EOL_ROOT", str(EOL_ROOT))

from drivers.driver_arduino import DriverArduino

# --- resolve paths robustly ---
HERE = Path(__file__).resolve().parent
RES = (EOL_ROOT / "resources").resolve()
VENDOR = (RES / "IC-Haus" / "MHM_1SL_interface_4.6.1" / "bin" / "windows" / "x86-64").resolve()
DLL_PATH = (VENDOR / "MHM_1SL_interface_64.dll").resolve()
CFG_PATH = (RES / "MHM_config-BISS_V1.cfg").resolve()

# Ensure Windows can find dependent DLLs in this process
if hasattr(os, "add_dll_directory"):
    if RES.exists():    os.add_dll_directory(str(RES))
    if VENDOR.exists(): os.add_dll_directory(str(VENDOR))

# Sanity checks (fail fast with a clear message)
if not DLL_PATH.exists():
    raise FileNotFoundError(f"Missing DLL at {DLL_PATH}")
if not CFG_PATH.exists():
    raise FileNotFoundError(f"Missing CFG at {CFG_PATH}")

# ---------------- Relay helper (main process only) -----------------
def activate_relays_for_operation(motor_voltage=48, arduino: DriverArduino | None = None) -> bool:
    """Activate required relays using binary mask (q3 always; q7+q8 when 48 V).
    Verifies the state stabilizes before proceeding.
    """
    if arduino is None:
        arduino = DriverArduino()

    Q3 = 1 << 2
    Q7 = 1 << 6
    Q8 = 1 << 7

    required = Q3
    try:
        mv = int(float(motor_voltage))
    except Exception:
        mv = None
    if mv == 48:
        required |= Q7 | Q8

    target = required & 0x0FFF

    def _set_mask(mask: int) -> bool:
        if not arduino._set_relays_bits(mask):
            return False
        stable = 0
        for _ in range(6):
            try:
                cur = arduino.get_relays()
                if (cur & 0x0FFF) == (mask & 0x0FFF):
                    stable += 1
                    if stable >= 3:
                        return True
                else:
                    stable = 0
            except Exception:
                stable = 0
            time.sleep(0.03)
        return False

    if not _set_mask(target):
        print("[ERROR] Failed to activate relays for operation.")
        return False
    return True

# ---------------- IC-Haus / MB5U (child process code path) -----------------

# Load DLL
mhm = ctypes.CDLL(str(DLL_PATH))

# --- DLL Config (Table 10) ---
eCFG_FREQ_SCD   = 7
eCFG_FREQ_AGS   = 8
eCFG_FREQ_SPI   = 9
eCFG_CLKENI     = 10
eCFG_FREQ_SSI   = 17
eCFG_ENABLE_TTL = 22
eCFG_DISABLE_AUTOMATIC_TTL_SWITCH = 24

# --- Device/interface constants ---
eMHM_MB5U = 4
eMHM_WRITE = 1  # Write mode (for MHM_SetParam)
eMHM_E2P_CFG_MHM = 0  # EEPROM block for MHM configuration

# --- Device parameters for mode/output ---
eMHM_CFG_IOP = 10     # Output selection (ABZ etc.)
eMHM_ENSSI   = 15     # 0=BiSS, 1=SSI
eMHM_BIN_SSI = 13     # Binary SSI enable
eMHM_EXT_SSI = 14     # Extended SSI (unused here)

# --- Calibration enums ---
eMHM_CAL_REF_TYPE  = 3
eMHM_CAL_FREQ_SCD  = 1
eMHM_CAL_FREQ_AGS  = 2
eMHM_CAL_FREQ_SPI  = 0  # SPI cal freq index (per Table 11 usage)
eMHM_CONST_VELOCITY = 0

eMHM_CAL_SINOFF       = 0
eMHM_CAL_COSOFF       = 1
eMHM_CAL_GAINCOSCORR  = 2
eMHM_CAL_HARM4        = 3
eMHM_CAL_RPM          = 4

# --- DLL prototypes we use ---
mhm.MHM_Open.restype = ctypes.c_int
mhm.MHM_Close.restype = ctypes.c_int

mhm.MHM_SetInterface.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_char_p]
mhm.MHM_SetInterface.restype = ctypes.c_int

mhm.MHM_Initialize.argtypes = [ctypes.c_uint32]
mhm.MHM_Initialize.restype = ctypes.c_int

mhm.MHM_ReadParams.argtypes = [ctypes.c_uint32]
mhm.MHM_ReadParams.restype = ctypes.c_int

mhm.MHM_LoadParams.argtypes = [ctypes.c_uint32, ctypes.c_char_p]
mhm.MHM_LoadParams.restype = ctypes.c_int

mhm.MHM_WriteEeprom.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
mhm.MHM_WriteEeprom.restype = ctypes.c_int

mhm.MHM_SetConfig.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
mhm.MHM_SetConfig.restype  = ctypes.c_int


mhm.MHM_GetDLLVersion.argtypes = [ctypes.POINTER(ctypes.c_uint32)]

mhm.MHM_SetParam.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32]
mhm.MHM_SetParam.restype  = ctypes.c_int

mhm.MHM_SetCalCfg.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32]
mhm.MHM_SetCalCfg.restype = ctypes.c_int

mhm.MHM_FullAcquisition.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
mhm.MHM_FullAcquisition.restype = ctypes.c_int

mhm.MHM_FullCalibration.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
mhm.MHM_FullCalibration.restype = ctypes.c_int

mhm.MHM_GetCalParam.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_int32)]
mhm.MHM_GetCalParam.restype = ctypes.c_int

mhm.MHM_SwitchToBiss.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
mhm.MHM_SwitchToBiss.restype  = ctypes.c_int

mhm.MHM_SwitchToBissEx.argtypes = [
    ctypes.c_uint32,
    ctypes.POINTER(ctypes.c_uint32),
    ctypes.POINTER(ctypes.c_uint32),
    ctypes.c_uint32,
    ctypes.c_uint32,
]
mhm.MHM_SwitchToBissEx.restype = ctypes.c_int

E_IGNORE = {26} # eMHM_INVALID_EDS_CHECKSUM per iC-Haus manual 
def _chk(rc: int, name: str): 
    if rc == 0: 
        return 
    if rc in E_IGNORE: 
        print(f"[WARN] {name} -> rc={rc} (eMHM_INVALID_EDS_CHECKSUM). Ignoring and continuing.") 
        return 
    raise RuntimeError(f"{name} failed rc={rc}")
 
def _cfg_ok(rc, name): _chk(rc, f"MHM_SetConfig {name}")

def apply_library_config(handle):
    """Set DLL/library params BEFORE SetInterface/Initialize."""
    _cfg_ok(mhm.MHM_SetConfig(handle, eCFG_CLKENI, 0x00), "CLKENI")
    _cfg_ok(mhm.MHM_SetConfig(handle, eCFG_FREQ_SPI, 0x02), "FREQ_SPI")
    _cfg_ok(mhm.MHM_SetConfig(handle, eCFG_FREQ_SCD, 0x04), "FREQ_SCD")
    _cfg_ok(mhm.MHM_SetConfig(handle, eCFG_FREQ_AGS, 0x85), "FREQ_AGS")
    _cfg_ok(mhm.MHM_SetConfig(handle, eCFG_FREQ_SSI, 0x14), "FREQ_SSI")
    _cfg_ok(mhm.MHM_SetConfig(handle, eCFG_DISABLE_AUTOMATIC_TTL_SWITCH, 0x01),
            "DISABLE_AUTOMATIC_TTL_SWITCH")
    _cfg_ok(mhm.MHM_SetConfig(handle, eCFG_ENABLE_TTL, 0x00), "ENABLE_TTL (manual off)")

def print_library_params_banner():
    print("Setting library parameters succeeded")

def switch_to_biss(handle: ctypes.c_uint32) -> None:
    """Switch the encoder to BiSS protocol mode before initialization."""
    enssi_eep = ctypes.c_uint32(0)

    # Use the DLL's normal SSI-to-BiSS transition. MHM_SetParam requires an
    # initialized device and must not be used as the pre-initialization switch.
    rc = mhm.MHM_SwitchToBiss(handle, ctypes.byref(enssi_eep))
    if rc == 0:
        print(f"Switched to BiSS mode (previous ENSSI={enssi_eep.value}).")
        return

    # Keep the extended API as a compatibility fallback for configurations
    # that also require explicit TTL / RTX_MODE handling.
    rtx_mode_eep = ctypes.c_uint32(0)
    rc_ex = mhm.MHM_SwitchToBissEx(
        handle,
        ctypes.byref(enssi_eep),
        ctypes.byref(rtx_mode_eep),
        ctypes.c_uint32(0),
        ctypes.c_uint32(0),
    )
    if rc_ex != 0:
        raise RuntimeError(
            "SwitchToBiss failed "
            f"(MHM_SwitchToBiss rc={rc}, MHM_SwitchToBissEx rc={rc_ex})"
        )
    print(
        f"Fallback MHM_SwitchToBissEx OK: ENSSI_EEP={enssi_eep.value}, "
        f"RTX_MODE_EEP={rtx_mode_eep.value}"
    )

def run_acquisition_and_calibration(handle, max_attempts: int = 10) -> bool:
    # Load parameters from CFG and save them to EEPROM
    if mhm.MHM_ReadParams(handle) != 0:
        raise RuntimeError("Failed to read parameters")
    if mhm.MHM_LoadParams(handle, str(CFG_PATH).encode("utf-8")) != 0:


        raise RuntimeError(f"Failed to load parameters from {CFG_PATH}")
    if mhm.MHM_WriteEeprom(handle, eMHM_E2P_CFG_MHM) != 0:
        raise RuntimeError("Failed to write EEPROM (cfg)")

    # ---- Calibration settings ----
    mhm.MHM_SetCalCfg(handle, eMHM_CAL_REF_TYPE,  eMHM_CONST_VELOCITY)
    mhm.MHM_SetCalCfg(handle, eMHM_CAL_FREQ_SPI,  0x257)  # ~10 kHz
    mhm.MHM_SetCalCfg(handle, eMHM_CAL_FREQ_SCD,  0x04)   # 2 MHz
    mhm.MHM_SetCalCfg(handle, eMHM_CAL_FREQ_AGS,  0x63)   # 10 kHz

    print("Running Full Acquisition...")
    rc = mhm.MHM_FullAcquisition(handle, 2000)
    if rc != 0:
        raise RuntimeError(f"MHM_FullAcquisition failed rc={rc}")

    # Read params
    sin_off = ctypes.c_int32()
    cos_off = ctypes.c_int32()
    gain_corr = ctypes.c_int32()
    harm4 = ctypes.c_int32()
    rpm = ctypes.c_int32()

    def read_print_cal():
        mhm.MHM_GetCalParam(handle, eMHM_CAL_SINOFF,      ctypes.byref(sin_off))
        mhm.MHM_GetCalParam(handle, eMHM_CAL_COSOFF,      ctypes.byref(cos_off))
        mhm.MHM_GetCalParam(handle, eMHM_CAL_GAINCOSCORR, ctypes.byref(gain_corr))
        mhm.MHM_GetCalParam(handle, eMHM_CAL_HARM4,       ctypes.byref(harm4))
        mhm.MHM_GetCalParam(handle, eMHM_CAL_RPM,         ctypes.byref(rpm))
        print(f"SinOff: {sin_off.value} | CosOff: {cos_off.value} | "
              f"GainC: {gain_corr.value} | Harm4: {harm4.value} | RPM: {rpm.value}")

    print("\nAcquisition Attempt...")
    read_print_cal()

    for attempt in range(1, max_attempts + 1):
        print(f"\nRunning Calibration Attempt {attempt}...")
        rc = mhm.MHM_FullCalibration(handle, 2000)
        if rc != 0:
            print(f"MHM_FullCalibration returned rc={rc}")

        read_print_cal()

        if attempt < max_attempts:
            print("Some parameters are still non-zero. Retrying...")
            time.sleep(1)

    if all(val.value == 0 for val in [sin_off, cos_off, gain_corr, harm4]):
        print("Calibration successful. Parameters are zero after full attempt set.")
        return True

    print("Calibration failed: parameters remained non-zero after full attempt set.")
    return False

def run_traction_calibration(protocol_mode: str = "extended", enable_abz_output: bool = False) -> bool:
    """Run one full calibration pass.

    protocol_mode: "standard" or "extended" for SSI protocol variant.
    enable_abz_output: True to enable Incremental Quadrature (ABZ) outputs.
    Returns True on success, False on any error. Always attempts to close the device handle.
    """
    protocol_mode = protocol_mode.lower()
    if protocol_mode not in {"standard", "extended"}:
        print(f"[WARN] Unknown protocol_mode '{protocol_mode}', defaulting to extended.")
        protocol_mode = "extended"
    # Get DLL version (informational)
    version_array = (ctypes.c_uint32 * 2)()
    mhm.MHM_GetDLLVersion(version_array)
    print("DLL Version:", version_array[1], ".", version_array[0])

    handle = ctypes.c_uint32(0)
    try:
        rc = mhm.MHM_Open(ctypes.byref(handle))
        if rc != 0 or handle.value == 0:
            raise RuntimeError(f"MHM_Open failed rc={rc}")
        print("Handle after open:", handle.value)
        

        apply_library_config(handle)
        print_library_params_banner()

        # Interface + init
        rc = mhm.MHM_SetInterface(handle, eMHM_MB5U, b"")
        if rc != 0:
            raise RuntimeError(f"MHM_SetInterface failed rc={rc}")
        
        switch_to_biss(handle)

        rc = mhm.MHM_Initialize(handle)
        if rc != 0:
            _chk(rc, "MHM_Initialize")
            raise RuntimeError(f"MHM_Initialize failed rc={rc}")





        # ---- Acquisition + Calibration ----
        if not run_acquisition_and_calibration(handle):
            raise RuntimeError("Calibration parameters remained non-zero after 10 attempts")

        # ---- Restore preferred outputs ----
        time.sleep(0.5)

        # Back to SSI
        rc = mhm.MHM_SetParam(handle, eMHM_ENSSI, 1, eMHM_WRITE)
        if rc != 0:
            raise RuntimeError("Failed to set Protocol SSI format")
        else:
            print("Successfully set to SSI mode")

        if enable_abz_output:
            if mhm.MHM_SetParam(handle, eMHM_CFG_IOP, 2, eMHM_WRITE) != 0:
                raise RuntimeError("Failed to set Incremental Quadrature (ABZ) Outputs")
            else:
                print("Successfully set Incremental Quadrature (ABZ) Outputs")

        # Standard vs Extended SSI
        ext_val = 1 if protocol_mode == "extended" else 0
        if mhm.MHM_SetParam(handle, eMHM_EXT_SSI, ext_val, eMHM_WRITE) != 0:
            raise RuntimeError("Failed to set SSI protocol mode")
        else:
            mode_label = "Extended" if ext_val else "Standard"
            print(f"Successfully set Protocol to {mode_label} SSI format")

        # Set to BIN_SSI
        if mhm.MHM_SetParam(handle, eMHM_BIN_SSI, 1, eMHM_WRITE) != 0:
            raise RuntimeError("Failed to set SSI Numeric Format to Binary Coded")
        else:
            print("Successfully set Format to Binary Coded")

        # Persist to EEPROM
        rc = mhm.MHM_WriteEeprom(handle, eMHM_E2P_CFG_MHM)
        if rc != 0:
            raise RuntimeError("Failed to write EEPROM")
        else:
            print("Saved to EEPROM")

        time.sleep(0.5)
        print("Calibration flow finished OK.")
        return True

    except Exception as e:
        msg = str(e)
        if any(key in msg for key in ("MHM_SetInterface", "SwitchToBiss", "MHM_Initialize")):
            print("Check Master-Traction Cable connection")
        print(f"[ERROR] run_traction_calibration failed: {e}")
        return False

    finally:
        if handle.value != 0:
            try:
                mhm.MHM_Close(handle)
                print("Device closed.")
            except Exception as _e:
                print(f"[WARN] Error during MHM_Close: {_e}")


def run_calibration_with_retries(protocol_mode: str = "extended", enable_abz_output: bool = False, max_runs: int = 2) -> bool:
    """Run the calibration with retries and exponential backoff."""
    backoff_s = 2.0
    for i in range(1, max_runs + 1):
        print(f"[INFO] IC-Haus calibration run {i} of {max_runs}...")
        ok = run_traction_calibration(protocol_mode=protocol_mode, enable_abz_output=enable_abz_output)
        if ok:
            print("[OK] Calibration completed successfully.")
            return True
        if i < max_runs:
            print(f"[WARN] Attempt {i} failed - retrying in {backoff_s:.1f}s...")
            time.sleep(backoff_s)
            backoff_s = min(backoff_s * 1.5, 10.0)
        else:
            print("[FATAL] All attempts failed.")
    return False


def prompt_ssi_protocol() -> str:
    """Prompt operator for SSI protocol mode."""
    while True:
        choice = input("Select SSI Protocol (S=Standard, E=Extended): ").strip().lower()
        if choice in {"s", "standard"}:
            return "standard"
        if choice in {"e", "extended"}:
            return "extended"
        print("Invalid choice. Please enter 'S' for Standard or 'E' for Extended.")


def prompt_enable_abz_output() -> bool:
    """Prompt operator if Incremental ABZ outputs should be enabled."""
    while True:
        choice = input("Set to Incremental ABZ Output? (y/n): ").strip().lower()
        if choice in {"y", "yes"}:
            return True
        if choice in {"n", "no"}:
            return False
        print("Invalid choice. Please enter 'y' or 'n'.")


def prompt_user_for_repeat(success: bool) -> bool:
    """Show the calibration result and ask the operator what to do next."""
    outcome = "SUCCESS" if success else "FAILED"
    print("\n=== Calibration Result ===")
    print(f"Outcome: {outcome}")
    print("Type 'r' to repeat calibration or 'e' to exit.")

    while True:
        choice = input("Repeat calibration? (r=repeat / e=exit): ").strip().lower()
        if choice in {"r", "repeat", "y"}:
            return True
        if choice in {"e", "exit", "q", "n"}:
            return False
        print("Invalid choice. Please enter 'r' to repeat or 'e' to exit.")

if __name__ == "__main__":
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
    print("Welcome to Traction Calibration!\n")
    protocol_mode = prompt_ssi_protocol()
    enable_abz_output = prompt_enable_abz_output()
    print(f"Selected SSI Protocol: {protocol_mode.title()} | Incremental ABZ Output: {'Enabled' if enable_abz_output else 'Disabled'}\n")
    
    while True:
        input("Press Enter to start calibration. Attention: The motor will spin!\n").strip()
        arduino = DriverArduino()
        try:
            if not activate_relays_for_operation(motor_voltage=48, arduino=arduino):
                print("[ERROR] Failed to set relays for calibration.")
                success = False
            else:
                success = run_calibration_with_retries(protocol_mode=protocol_mode, enable_abz_output=enable_abz_output)
        finally:
            try:
                arduino.set_relay_state("q7=0")
                time.sleep(0.5)
                arduino.close_arduino()
            except Exception as e:
                print(f"[WARN] close_arduino: {e}")

        if not prompt_user_for_repeat(success):
            print("Exiting calibration utility.")
            break

        print("\n[INFO] Preparing for another calibration run...\n")
