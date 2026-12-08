# test_manager.py
import time
import pandas as pd
import math
from operator import methodcaller
from datetime import datetime
from processing.data_processing import DataProcessing
from processing.plot_generator import PlotGenerator
from logic.traction import traction_feedback, update_timeteration
from logic.TractionHC import traction_feedback_HC
from logic.brake import measure_braking
from logic.steering_app import steering_feedback, update_sttimeite

from utils.utils import safe_execute, error_prompt



class TestRunner:
    def __init__(self, arduino, controller=None, config=None, motor_number=None, multimeter=None, unit_serial_number=None, tester_name=None):
        """
        Initialize TestRunner with Arduino and commonly used test parameters.
        """
        self.arduino = arduino
        self.controller = controller
        self.config = config
        self.motor_number = motor_number
        self.multimeter = multimeter
        self.unit_serial_number = unit_serial_number
        self.dp = DataProcessing()
        self.pg = PlotGenerator()
        self.tester_name = tester_name

    def _ensure_controller_ready(self, label="controller"):
        if not self.controller:
            raise RuntimeError(f"No {label} controller is initialized.")
        if getattr(self.controller, "added_node", None):
            return
        error_prompt(f"{label.title()} controller is not responding on CAN. Verify power, termination, and bitrate before continuing.")
        raise RuntimeError(f"{label.title()} controller is missing a CAN node.")

    def can_termination(self, termination, max_attempts=3):
        """
        Use binary relay mask (q9/q10) + single-value resistance read.
        q9 -> bit 8, q10 -> bit 9
        """
        import time

        Q6  = 1 << 5
        DESIRED = Q6

        def _set_mask(mask: int) -> bool:
            # Send mask and check echoed mask via GET_RELAYS
            if not self.arduino._set_relays_bits(mask):
                return False
            # require a few consecutive confirmations for stability
            stable = 0
            for _ in range(5):
                try:
                    cur = self.arduino.get_relays()
                    if (cur & 0x0FFF) == (mask & 0x0FFF):
                        stable += 1
                        if stable >= 3:
                            return True
                    else:
                        stable = 0
                except Exception:
                    stable = 0
                time.sleep(0.02)
            return False

        # 1) Known baseline: all relays OFF
        if not _set_mask(0):
            print("[ERROR] Failed to clear all relays before termination test.")
            return {"resistance": None, "status": "Termination failed"}

        # 2) Enable q9 & q10 only
        if not _set_mask(DESIRED):
            print("[ERROR] Failed to enable relays q9 & q10.")
            return {"resistance": None, "status": "Termination failed"}

        # 3) Read resistance (single-value endpoint; fallback handled by driver)
        resistance = None
        for _ in range(max_attempts):
            try:
                r = self.arduino.get_resistance()
                if r is not None and not (isinstance(r, float) and (r != r)):  # not NaN
                    resistance = float(r)
                    break
            except Exception:
                pass
            time.sleep(0.05)

        # 4) Turn q9 & q10 OFF again
        _set_mask(0)

        if resistance is None:
            print("[ERROR] Failed to read resistance.")
            return {"resistance": None, "status": "Error: Failed to Read Resistance"}

        # 5) Validate against expected configuration
        term_upper = str(termination).strip().upper() if termination is not None else None

        if termination in [120] or term_upper == "YES":
            # 120 Ω ±30% window (84–156 Ω)
            if 84.0 <= resistance <= 156.0:
                print("CAN Termination - success")
                return {"resistance": resistance, "status": "CAN Termination - Confirmed"}
            else:
                return {"resistance": resistance, "status": "Termination failed"}

        if termination in [0, None] or term_upper == "NO":
            if resistance < 10.0:
                print("No Termination - success")
                return {"resistance": resistance, "status": "No Termination - Confirmed"}
            else:
                return {"resistance": resistance, "status": "Termination failed"}

        print("[ERROR] Termination configuration unclear.")
        return {"resistance": resistance, "status": "Termination failed"}

    def activate_relays_for_operation(self, motor_voltage):
        """
        Activate required relays using binary mask.
        Keeps any other relays in their current state (ORs the bits).
        q1 -> bit0, q2 -> bit1, q3 -> bit2, q6 -> bit5, q7 -> bit6
        """
        import time

        # Relay bit mapping (qN -> bit N-1)
        Q1  = 1 << 0
        Q2  = 1 << 1
        Q3  = 1 << 2
        Q4  = 1 << 3
        Q7  = 1 << 6
        Q8  = 1 << 7

        # Base set required for operation
        required = Q1 | Q2 | Q3 | Q4
        # Robust check for "48"
        try:
            mv = int(float(motor_voltage))
        except Exception:
            mv = None
        if mv == 48:
            required |= Q8 | Q7

        # Helper: set exact mask and confirm stability
        def _set_mask(mask: int) -> bool:
            if not self.arduino._set_relays_bits(mask):
                return False
            stable = 0
            for _ in range(5):
                try:
                    cur = self.arduino.get_relays()
                    if (cur & 0x0FFF) == (mask & 0x0FFF):
                        stable += 1
                        if stable >= 3:
                            return True
                    else:
                        stable = 0
                except Exception:
                    stable = 0
                time.sleep(0.02)
            return False

        # Read current, OR in required bits so we don't disturb unrelated relays
        try:
            current = self.arduino.get_relays()
        except Exception:
            print("[ERROR] Failed to read current relay mask.")
            return False

        target = (required) & 0x0FFF
        if not _set_mask(target):
            print("[ERROR] Failed to activate relays for operation.")
            return False

        # Success
        # print("[INFO] Relays successfully activated for operation.")
        return True

    
    # For MiControl
    def motor_test_tr(self, setpoint_list, time_values_list):
        test_data = pd.DataFrame()
        self._ensure_controller_ready("traction")
        self.controller.set_velocity_mode_tr()
        self.controller.enabled(True)

        print("Running Motor Feedback Test")
        for setpoint, time_value in zip(setpoint_list, time_values_list):
            data = traction_feedback(self.controller, setpoint, time_value, self.multimeter)
            test_data = pd.concat([test_data, data], ignore_index=True)

        self.controller.enabled(False)
        update_timeteration(0)
        return test_data
    
    # For Elmo
    def motor_test_tr_hc(self, setpoint_list, time_values_list):
        test_data = pd.DataFrame()
        self._ensure_controller_ready("traction")
        self.controller.set_velocity_mode_tr()
        self.controller.enabled(True)

        print("Running Motor Feedback Test")
        for setpoint, time_value in zip(setpoint_list, time_values_list):
            data = traction_feedback_HC(self.controller, setpoint, time_value, self.multimeter)
            test_data = pd.concat([test_data, data], ignore_index=True)

        self.controller.enabled(False)
        update_timeteration(0)
        return test_data
    
    def motor_test_st(self, setpoint_list, time_values_list):
        test_data = pd.DataFrame()
        self._ensure_controller_ready("steering")
        self.controller.set_velocity_mode_st()
        self.controller.enabled(True)

        print("Running Motor Feedback Test")
        for setpoint, time_value in zip(setpoint_list, time_values_list):
            data = traction_feedback(self.controller, setpoint, time_value, self.multimeter)
            test_data = pd.concat([test_data, data], ignore_index=True)

        self.controller.enabled(False)
        update_timeteration(0)
        return test_data

    def steering_app_test(self, position_list):
        test_data = pd.DataFrame()
        self.controller.set_position_zero()
        self.controller.enabled(True)
        self.controller.set_device_mode_position()

        for position in position_list:
            data = steering_feedback(self.controller,1000, position, 0.1 )
            test_data = pd.concat([test_data, data], ignore_index=False)

        self.controller.enabled(False)
        update_sttimeite(0)
        return test_data

    def collect_general_info(self, termination_result):
        """Create one 'general' sheet: Parameters | Controller | Specification | Match (bool for 4 keys)."""

        rows, mismatches = [], []  # <-- define before append

        now = datetime.now()
        rows.append({"Parameters": "Test date",       "Controller": now.strftime("%Y-%m-%d"), "Specification": "", "Match": ""})
        rows.append({"Parameters": "Test time",       "Controller": now.strftime("%H:%M:%S"), "Specification": "", "Match": ""})
        who = (self.tester_name or "").strip()
        rows.append({"Parameters": "Test provided by","Controller": who, "Specification": "", "Match": ""})

        # ---- compare only these ----
        compare_keys = ["SW Configuration", "MPU Version Number", "Traction Extended SSI"]
        # ---- append (no compare) ----
        extra_keys   = ["Controller Serial Number","HW Version", "CAN Termination", "Motor Serial Number",
                        "Brake Count", "Running Seconds"]

        # -- tiny helpers --
        def get_or(fn, default=None):
            try: return fn()
            except: return default

        def txt(x):  # for display
            return "" if x is None else str(x)

        empty_set = {"", "none", "nan", "null", "false", "0","0.0", "—", "-"}
        def empty(x):
            return ("" if x is None else str(x).strip().lower()) in empty_set

        def simple_match(a, b):
            # treat empty-ish as equal; else numeric equal if possible; else case-insensitive string equal
            if empty(a) and empty(b): return True
            try: return float(a) == float(b)
            except: return str(a).strip().lower() == str(b).strip().lower()

        # -- controller values --
        calls = {
            "SW Configuration":         methodcaller("get_SW_version"),
            "HW Version":               methodcaller("get_HW_version"),
            "MPU Version Number":       methodcaller("get_MPU_version"),
            "Traction Extended SSI":    methodcaller("get_extended_ssi"),
            "Controller Serial Number": methodcaller("get_Serial_number"),
            "Brake Count":              methodcaller("get_Brake_count"),
            "Running Seconds":          methodcaller("get_Running_seconds"),
        }
        ctrl = {k: get_or(lambda c=calls[k]: c(self.controller)) for k in calls}
        ctrl["CAN Termination"]     = termination_result
        ctrl["Motor Serial Number"] = self.motor_number

        # -- specs only for compare_keys --
        params_dict = getattr(self.config, "parameters", {}) or {}
        spec = {k: (params_dict.get(k) if k in params_dict
                    else get_or(lambda k=k: self.config.get_product_parameter(k, default=None)))
                for k in compare_keys}

        # -- rows + mismatches --
        for k in compare_keys:
            cv, sv = ctrl.get(k), spec.get(k)
            m = simple_match(cv, sv)
            rows.append({
                "Parameters": k,
                "Controller": txt(cv),
                "Specification": txt(sv),
                "Match": "OK" if m else "Not OK"
            })
            if not m:
                mismatches.append(f"{k} mismatch: Controller={txt(cv)}, Expected={txt(sv)}")

        for k in extra_keys:
            rows.append({"Parameters": k, "Controller": txt(ctrl.get(k)), "Specification": "", "Match": ""})

        if mismatches:
            error_prompt("Parameter mismatches found:\n  - " + "\n  - ".join(mismatches))

        df = pd.DataFrame(rows, columns=["Parameters", "Controller", "Specification", "Match"])
        return df

    def run_brake_test(self, max_rpm, total_measure_time, brake_activation_time):
        self._ensure_controller_ready("traction")
        self.controller.set_velocity_mode_tr()
        self.controller.enabled(True)

        self.controller.set_RPM(max_rpm)

        test_data = measure_braking(
            max_rpm, total_measure_time, brake_activation_time, 0.01,
            self.arduino, self.controller, self.multimeter
        )

        # Set RPM to 0 and disable brake
        self.controller.set_RPM(0)
        self.arduino.set_relay_state('q3=1')

        self.controller.enabled(False)

        return test_data


    def run_EOL_test(self, termination_result, controllers_info, product_parameters):
        """
        Executes EOL testing for multiple controllers (e.g., traction and steering) in one call.

        Parameters:
        - termination_result: dict result of CAN termination test
        - controllers_info: list of dicts, each with keys:
            'controller', 'is_steering', 'setpoint', 'time', 'position'
        - product_parameters: expected parameters for comparison

        This function runs all tests and generates a single combined HTML report.
        """
        plot_sections = []  # Holds plot fragments for final report

        for info in controllers_info:
            self.controller = info["controller"]  # Switch controller context
            label = "steering" if info["is_steering"] else "traction"
            controller_firmware = str(info.get("controller_firmware"))
            
            if "MiControlF35" in controller_firmware:  
                # --- STEP 1: Device metadata and config checks ---
                results = safe_execute(
                self.collect_general_info,
                termination_result,
                spinner_text=f"Reading {label} parameters"
            )

                self.config.save_results_to_excel(results, f"general_{label}")

            # --- STEP 2: Run specific tests based on controller role ---
            if info["is_steering"]:
                # Steering APP test: position control feedback
                app_results = self.steering_app_test(info["position"])
                self.config.save_results_to_excel(app_results, "steering_app")

                # Steering motor test: velocity control
                motor_results = self.motor_test_st(info["setpoint"], info["time"])
                self.config.save_results_to_excel(motor_results, "steering_test")

            else:

                if "Elmo" in controller_firmware:
                    # Traction motor test for Elmo
                    motor_results = self.motor_test_tr_hc(info["setpoint"], info["time"])
                    self.config.save_results_to_excel(motor_results, "traction_test")
                else:
                    # Traction motor test for MiControl
                    motor_results = self.motor_test_tr(info["setpoint"], info["time"])
                    self.config.save_results_to_excel(motor_results, "traction_test")

                # Persist DC current deviation into the general traction sheet
                try:
                    self.config.upsert_dc_current_deviation(self.dp)
                except Exception:
                    pass

                # Brake test - forward
                brake_fwd = self.run_brake_test(500, 5, 2)
                self.config.save_results_to_excel(brake_fwd, "brake_test_forward")
                time.sleep(2)
                # Brake test - backward
                brake_bwd = self.run_brake_test(-500, 5, 2)
                self.config.save_results_to_excel(brake_bwd, "brake_test_backward")

        # --- STEP 3: Final report ---
        metadata = self.config.get_metadata(self.dp)
    
        plot_sections = []
        # Combined motor & steering app sections from Excel
        plot_sections.extend(self.config.extract_motor_combined_feedback(self.dp, self.pg))
        # Brake sections from Excel
        torque = self.config.get_product_parameter("Nominal Brake Torque", default=11)
        plot_sections.extend(self.config.extract_brake_feedback(self.dp, self.pg, brake_torque=torque))

        self.config.render_tabs_html(plot_sections, metadata)

