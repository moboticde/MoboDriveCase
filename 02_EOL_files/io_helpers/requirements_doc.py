# io_helpers/requirements_doc.py
import math
import os
import html
import pandas as pd
import numpy as np
from io_helpers.find_product_folder import find_config
from openpyxl import load_workbook
import zipfile
import warnings  
warnings.filterwarnings("ignore", message="Data Validation extension is not supported and will be removed")  


def is_valid_xlsx(path):
    try:
        with zipfile.ZipFile(path, 'r') as zipf:
            return "[Content_Types].xml" in zipf.namelist()
    except zipfile.BadZipFile:
        return False


class ConfigReader:
    """Reads and stores configuration parameters and recepies from Excel files dynamically."""

    def __init__(self, full_product_name, test_mode="full"):
        self.path = find_config(full_product_name)  # Find the correct folder dynamically
        if not self.path:
            raise FileNotFoundError(f"[ERROR] No matching folder found for full product name: {full_product_name}")

        # Dynamically set base path for this full product name
        self.BASE_PATH = self.path
        self.RECEPIES_FOLDER = os.path.join(self.BASE_PATH, "02_EOL_Recepies")
        self.PRODUCT_SPEC_V2 = os.path.join(self.BASE_PATH, "ProductSpecifications_V2.xlsx")
        self.PRODUCT_SPEC = os.path.join(self.BASE_PATH, "ProductSpecifications.xlsx")
        self.STEERING_APP_TEST_FILE = os.path.join(self.RECEPIES_FOLDER, "SteeringAppRecepie.xlsx")
        self.STEERING_MOTOR_TEST_FILE = os.path.join(self.RECEPIES_FOLDER, "SteeringMotorRecepie.xlsx")
        
        base_traction = os.path.join(self.RECEPIES_FOLDER, "TractionRecepie.xlsx")
        fast_traction = os.path.join(self.RECEPIES_FOLDER, "TractionRecepie_fast.xlsx")
        
        # Default to the full traction recipe; override only when a fast recipe is explicitly requested and available
        
        if test_mode == "fast" and os.path.exists(fast_traction):
            self.TRACTION_TEST_FILE = fast_traction
        else:
            self.TRACTION_TEST_FILE = base_traction
        
        self.SAVE_RESULTS_PATH = os.path.join(self.BASE_PATH, "04_EOL_Results")
        os.makedirs(self.SAVE_RESULTS_PATH, exist_ok=True)

        # Generate unique filename
        excel_name = f"{full_product_name}_test.xlsx"
        excel_path = os.path.join(self.SAVE_RESULTS_PATH, excel_name)

        attempt = 0
        final_path = excel_path
        while os.path.exists(final_path):
            attempt += 1
            suffix = f" (copy{'' if attempt == 1 else f' {attempt}'})"
            final_name = f"{full_product_name}_test{suffix}.xlsx"
            final_path = os.path.join(self.SAVE_RESULTS_PATH, final_name)

        self.results_excel_path = final_path

        if not os.path.exists(self.results_excel_path):
            with pd.ExcelWriter(self.results_excel_path, engine='openpyxl', mode='w') as writer:
                pd.DataFrame({'info': ['initialized']}).to_excel(writer, sheet_name='init', index=False)

        # Load config
        self.parameters = {}
        self.recepies = {}
        self.load_config()
        self.load_recepies()

    def load_config(self):
        """Loads configuration from the available Excel file dynamically."""
        if os.path.exists(self.PRODUCT_SPEC_V2):
            self._read_spec(self.PRODUCT_SPEC_V2)
        else:
            raise FileNotFoundError("No valid product specification file found.")

    def _read_spec(self, filepath):
        xls = pd.ExcelFile(filepath, engine="openpyxl")
        for sheet in xls.sheet_names:
            df = pd.read_excel(filepath, sheet_name=sheet, engine="openpyxl")

            # 1) Pick up header-level pairs 
            cols = [("" if c is None else str(c).strip()) for c in df.columns]
            for i in range(len(cols) - 1):
                k, v = cols[i], cols[i+1]
                # store only if k looks like a parameter name and v looks non-empty
                if k and v not in ("", None, "Value"):
                    # optional: coerce numbers
                    try:
                        v_num = float(v)
                        v = v_num
                    except Exception:
                        pass
                    self.parameters[k] = v

            # 2) Existing row-based extraction
            for _, row in df.iterrows():
                if len(row) == 0: 
                    continue
                key = str(row.iloc[0]).strip()
                if not key:
                    continue
                value = row.iloc[1] if len(row) > 1 else None
                self.parameters[key] = value

    def get_product_parameter(self, name, default=None):
        v = self.parameters.get(name)

        _EMPTY_STR = {"", "nan", "none", "null", "0", "0.0", "-", "—"}
        
        if v is None:
            return default
        if isinstance(v, float) and math.isnan(v):
            return default
        if v == 0 or v == 0.0:
            return default
        if isinstance(v, str) and v.strip().lower() in _EMPTY_STR:
            return default
        return v

    def load_recepies(self):
        """Loads recepies from additional Excel files."""
        for file_path, key in [
            (self.STEERING_APP_TEST_FILE, "SteeringApp"),
            (self.STEERING_MOTOR_TEST_FILE, "Steering"),
            (self.TRACTION_TEST_FILE, "Traction")
        ]:
            if os.path.exists(file_path):
                self.recepies[key] = self._read_recepies(file_path)

    def _read_recepies(self, filepath):
        """Reads only 'Sheet1' from the recepie file and stores it as a DataFrame."""
        try:
            df = pd.read_excel(filepath, sheet_name="Sheet1", engine="openpyxl")
            return df
        except ValueError:
            print(f"[ERROR] Recepies not found in {filepath}")
            return None

    # Save the results
    def save_results_to_excel(self, results, sheet_name):
        # Step 1: Save the new results first
        with pd.ExcelWriter(self.results_excel_path, engine='openpyxl', mode='a', if_sheet_exists='replace') as writer:
            results.to_excel(writer, sheet_name=sheet_name, index=False)

        # Step 2: Remove 'init' sheet if it still exists
        book = load_workbook(self.results_excel_path)
        if 'init' in book.sheetnames and sheet_name != 'init':
            del book['init']
            book.save(self.results_excel_path)


    def extract_brake_feedback(self, dp, pg, brake_torque):
        fragments = []
        for idx, sheet_name in enumerate(["brake_test_forward", "brake_test_backward"]):
            actual_df = pd.read_excel(self.results_excel_path, sheet_name=sheet_name)
            fig_parts = []

            include_js = 'cdn' if idx == 0 else False

            # Braking current (only when brake is active)
            brake_current = actual_df.loc[actual_df["brake activated"] == 1, "RMS current"]
            avg_current = brake_current.mean()
            Kt_estimated = brake_torque / avg_current if avg_current != 0 else 0.1

            # --- RMS Current + Brake Activation ---
            fig_current = pg.plot_current_with_brake(
                time_list=actual_df['time(S)'].values,
                current=actual_df['RMS current'].values,
                brake_signal=actual_df['brake activated'].astype(int).values,
                title=f"{sheet_name.replace('_', ' ').title()} - Current"
            )
            fig_parts.append(fig_current.to_html(full_html=False, include_plotlyjs=include_js))

            # --- Traction Feedback + Brake Activation ---
            fig_speed = pg.plot_speed_with_brake(
                time_list=actual_df['time(S)'].values,
                speed=actual_df['Traction feedback'].values,
                brake_signal=actual_df['brake activated'].astype(int).values,
                title=f"{sheet_name.replace('_', ' ').title()} - Speed"
            )
            fig_parts.append(fig_speed.to_html(full_html=False, include_plotlyjs=include_js))

            # --- Brake Energy ---
            fig_energy = pg.plot_energy_comparison(
                time_list=actual_df["time(S)"].values,
                current_list=actual_df["RMS current"].values,
                speed_rpm_list=actual_df["Traction feedback"].values,
                voltage=48,
                kt=Kt_estimated,
                title=f"{sheet_name.replace('_', ' ').title()} - Energy Comparison"
            )
            fig_parts.append(fig_energy.to_html(full_html=False, include_plotlyjs=include_js))

            fragments.append({
                "title": sheet_name.replace("_", " ").title(),
                "figs": fig_parts
            })
        return fragments

    def extract_motor_combined_feedback(self, dp, pg):
        result_sections = []

        motor_tests = [
            {
                "title": "Traction",
                "sheet": "traction_test",
                "csv_pattern": "*_traction_motor_test.csv",
                "rename": {},
                "type": "feedback",  # with setpoints
            },
            {
                "title": "Steering",
                "sheet": "steering_test",
                "csv_pattern": "*_steering_motor_test.csv",
                "rename": {
                    'speed_p': 'set point',
                    'feedback_speed': 'Traction feedback'
                },
                "type": "feedback",  # with setpoints
            },
            {
                "title": "Steering App",
                "sheet": "steering_app",
                "csv_pattern": "*_steering_app_test.csv",
                "rename": {},
                "type": "position",  # no setpoints
            }
        ]

        for test in motor_tests:
            title      = test["title"]
            sheet      = test["sheet"]
            csv_pattern = test["csv_pattern"]
            rename_map = test["rename"]
            test_type  = test["type"]

            try:
                # ---- actual data from *current* Excel ----
                actual_df = pd.read_excel(self.results_excel_path, sheet_name=sheet)
                if rename_map:
                    actual_df = actual_df.rename(columns=rename_map)

                # ---- try to collect historical data for comparison ----
                baseline_available = True
                try:
                    all_df, avg_df = dp.all_files(
                        self.SAVE_RESULTS_PATH,
                        csv_pattern,
                        sheet,
                        os.path.basename(self.results_excel_path)
                    )
                    if rename_map:
                        avg_df = avg_df.rename(columns=rename_map)
                except ValueError as e:
                    # Typical case: no other *_test*.xlsx / CSV yet → use only current run
                    #print(f"[INFO] No comparison data for {title}: {e}. Using current run as baseline.")
                    baseline_available = False
                    all_df, avg_df = None, None

                fig_parts = []

                if test_type == "feedback":
                    # Raw values (current run)
                    raw_current = actual_df[['time(S)', 'current A']].values.tolist()
                    raw_temp = (
                        actual_df[['time(S)', 'temperature']].values.tolist()
                        if 'temperature' in actual_df.columns
                        else [[t, None] for t in actual_df['time(S)']]
                    )
                    raw_rms_current = actual_df[['time(S)', 'RMS current']].values.tolist()
                    raw_speed = actual_df[['time(S)', 'Traction feedback']].values.tolist()

                    # Statistics (current run)
                    actual_current = dp.min_max_avg(actual_df, 'current A')
                    actual_temp = (
                        dp.min_max_avg(actual_df, 'temperature')
                        if 'temperature' in actual_df.columns
                        else actual_current * 0
                    )
                    actual_rms_current = dp.min_max_avg(actual_df, 'RMS current')
                    actual_speed = dp.min_max_avg(actual_df, 'Traction feedback')

                    if baseline_available and all_df is not None and avg_df is not None:
                        # General (historical) raw
                        gen_raw_current = all_df[['time(S)', 'current A']].values.tolist()
                        gen_raw_temp = (
                            all_df[['time(S)', 'temperature']].values.tolist()
                            if 'temperature' in all_df.columns
                            else [[t, None] for t in all_df['time(S)']]
                        )
                        gen_raw_rms_current = all_df[['time(S)', 'RMS current']].values.tolist()
                        gen_raw_speed = all_df[['time(S)', 'Traction feedback']].values.tolist()

                        # General stats
                        general_current = dp.min_max_avg(avg_df, 'current A')
                        general_temp = (
                            dp.min_max_avg(avg_df, 'temperature')
                            if 'temperature' in avg_df.columns
                            else general_current * 0
                        )
                        general_rms_current = dp.min_max_avg(avg_df, 'RMS current')
                        general_speed = dp.min_max_avg(avg_df, 'Traction feedback')
                    else:
                        # No historical data: use current run as "general"
                        gen_raw_current = raw_current
                        gen_raw_temp = raw_temp
                        gen_raw_rms_current = raw_rms_current
                        gen_raw_speed = raw_speed
                        general_current = actual_current
                        general_temp = actual_temp
                        general_rms_current = actual_rms_current
                        general_speed = actual_speed

                    data_dict = {
                        "DC Motor Current": (raw_current, actual_current, gen_raw_current, general_current),
                        "RMS Current":      (raw_rms_current, actual_rms_current, gen_raw_rms_current, general_rms_current),
                        "Speed RPM":        (raw_speed, actual_speed, gen_raw_speed, general_speed),
                        "Temperature":      (raw_temp, actual_temp, gen_raw_temp, general_temp),
                    }

                    for j, (param_name, data) in enumerate(data_dict.items()):
                        fig = pg.plot_motor_feedback(param_name, data)
                        fig_parts.append(
                            fig.to_html(full_html=False, include_plotlyjs='cdn' if j == 0 else False)
                        )

                elif test_type == "position":
                    # Actual signals
                    raw_pos_input = actual_df[['time(S)', 'position input']].values.tolist()
                    raw_pos_feedback = actual_df[['time(S)', 'position feedback']].values.tolist()
                    raw_rms_current = actual_df[['time(S)', 'RMS current']].values.tolist()

                    if baseline_available and avg_df is not None:
                        gen_pos_input = avg_df[['time(S)', 'position input']].values.tolist()
                        gen_pos_feedback = avg_df[['time(S)', 'position feedback']].values.tolist()
                        gen_rms_current = avg_df[['time(S)', 'RMS current']].values.tolist()
                    else:
                        # No historical data: use current run as "general"
                        gen_pos_input = raw_pos_input
                        gen_pos_feedback = raw_pos_feedback
                        gen_rms_current = raw_rms_current

                    fig_parts.append(
                        pg.plot_motor_app_feedback(
                            "Position Feedback",
                            raw_pos_feedback,
                            gen_pos_feedback,
                            raw_input=raw_pos_input
                        ).to_html(full_html=False, include_plotlyjs=False)
                    )

                    fig_parts.append(
                        pg.plot_motor_app_feedback(
                            "RMS Current",
                            raw_rms_current,
                            gen_rms_current,
                            raw_input=raw_pos_input
                        ).to_html(full_html=False, include_plotlyjs=False)
                    )

                # Only add section if we actually built some figs
                if fig_parts:
                    result_sections.append({"title": title, "figs": fig_parts})

            except Exception as e:
                print(f"")

        return result_sections
  
   
    def check_calibration_status(self, dp, threshold=None):
        actual_df = pd.read_excel(self.results_excel_path, sheet_name='traction_test')
        actual_stats = dp.min_max_avg(actual_df, 'current A')
        df = pd.DataFrame(actual_stats, columns=['setpoint', 'min', 'max', 'avg']).dropna(subset=['min', 'max'])

        if df.empty:
            return "N/A (no valid min/max)", None, None

        if threshold is None:
            return "N/A (no threshold provided)", None, None

        max_diff = (df['max'] - df['min']).max()
        ok = max_diff < threshold  # treat boundary as not calibrated
        status_label = "OK" if ok else "Not calibrated"
        return f"{max_diff:.6f} {status_label} ({threshold})", ok, max_diff


    def upsert_dc_current_deviation(self, dp):
        """
        Compute DC current deviation from the traction test and persist it into the
        general_traction sheet so it is stored alongside other parameters.
        """
        try:
            raw_thr = self.get_product_parameter("DC current max deviation", default="0.2")
            thr = float(str(raw_thr).replace(',', '.')) if raw_thr is not None else None
        except Exception:
            thr = None

        try:
            status, ok, diff_val = self.check_calibration_status(dp, thr)
        except Exception:
            return  # if traction data is missing, leave the sheet unchanged

        if diff_val is None:
            return

        spec_val = "" if thr is None else str(thr)
        ctrl_val = f"{diff_val:.6f}"
        match_val = ok
        if match_val is None and thr is not None:
            try:
                match_val = float(diff_val) < float(thr)
            except Exception:
                match_val = None

        new_row = {
            "Parameters": "DC current max deviation",
            "Controller": ctrl_val,
            "Specification": spec_val,
            "Match": match_val if match_val is not None else ""
        }

        try:
            df = pd.read_excel(self.results_excel_path, sheet_name='general_traction', engine='openpyxl')
            if 'Parameters' not in df.columns:
                raise ValueError("Missing Parameters column")
        except Exception:
            df = pd.DataFrame(columns=["Parameters", "Controller", "Specification", "Match"])

        mask = df['Parameters'].astype(str).str.strip().str.lower() == "dc current max deviation"
        if mask.any():
            df.loc[mask, ["Controller", "Specification", "Match"]] = [
                new_row["Controller"],
                new_row["Specification"],
                "OK" if new_row["Match"] is True else ("Not OK" if new_row["Match"] is False else "")
            ]
        else:
            # Normalize Match value to human-readable text
            if new_row["Match"] is True:
                new_row["Match"] = "OK"
            elif new_row["Match"] is False:
                new_row["Match"] = "Not OK"
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)

        self.save_results_to_excel(df, 'general_traction')


    # Get metadata
    def get_metadata(self, dp):

        meta = {'traction': [], 'steering': []}

        def parse_match(val):
            """Normalize truthy/falsy/empty cells from Excel into real booleans."""
            if pd.isna(val):
                return None
            if isinstance(val, (bool, np.bool_)):
                return bool(val)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if val == 1:
                    return True
                if val == 0:
                    return False
                return None
            if isinstance(val, str):
                norm = val.strip().lower()
                if not norm:
                    return None
                truthy = {"true", "yes", "y", "1", "ok", "match", "matched", "pass", "passed"}
                falsy = {"false", "no", "n", "0", "mismatch", "fail", "failed", "not ok", "not_ok"}
                if norm in truthy:
                    return True
                if norm in falsy:
                    return False
            return None

        def to_text(val):
            """Convert cell value to trimmed string; empty string if NaN/None."""
            if pd.isna(val):
                return ""
            return str(val).strip()

        for sheet, key in [('general_traction', 'traction'), ('general_steering', 'steering')]:
            try:
                df = pd.read_excel(self.results_excel_path, sheet_name=sheet, engine='openpyxl')

                if 'Parameters' in df.columns:  # new format
                    for _, row in df.iterrows():
                        p = str(row.get('Parameters', '')).strip()
                        ctrl = to_text(row.get('Controller', ''))
                        spec_val = to_text(row.get('Specification', ''))
                        match_val = parse_match(row.get('Match', None))
                        if not p:
                            continue
                        if not ctrl and not spec_val and match_val is None:
                            continue
                        meta[key].append({
                            "parameter": p,
                            "controller": ctrl,
                            "specification": spec_val,
                            "match": match_val
                        })

                else:  # legacy format ('Parameter'/'Value')
                    for _, row in df.iterrows():
                        p = str(row.get('Parameter', '')).strip()
                        v = to_text(row.get('Value', ''))
                        if p and v:
                            meta[key].append({
                                "parameter": p,
                                "controller": v,
                                "specification": "",
                                "match": None
                            })

            except Exception:
                # sheet missing or unreadable — just skip
                continue

        # Keep your calibration line if you want it in the box
        param_label = "DC current max deviation"
        existing_idx = next(
            (i for i, row in enumerate(meta["traction"])
             if str(row.get("parameter", "")).strip().lower() == param_label.lower()),
            None
        )

        dc_row = None
        try:
            raw_thr = self.get_product_parameter(param_label, default="0.2")
            spec_display = "" if raw_thr is None else str(raw_thr)
            try:
                thr = float(str(raw_thr).replace(',', '.')) if raw_thr is not None else None
            except Exception:
                thr = None

            status, ok, diff_val = self.check_calibration_status(dp, thr)
            ctrl_display = ""
            if diff_val is not None:
                ctrl_display = f"{diff_val:.6f}"
            elif status:
                ctrl_display = status

            match_val = ok
            if match_val is None and diff_val is not None and thr is not None:
                try:
                    match_val = float(diff_val) < float(thr)
                except Exception:
                    match_val = None

            match_display = ""
            if isinstance(match_val, (bool, np.bool_)):
                match_val = bool(match_val)
                match_display = "OK" if match_val else "Not OK"
            elif match_val is True:
                match_display = "OK"
            elif match_val is False:
                match_display = "Not OK"

            dc_row = {
                "parameter": param_label,
                "controller": ctrl_display,
                "specification": spec_display,
                "match": match_display if match_display else match_val
            }
        except Exception:
            pass

        if dc_row:
            if existing_idx is None:
                meta["traction"].append(dc_row)
            else:
                meta["traction"][existing_idx] = dc_row

        return meta

    @staticmethod
    def get_unique_filename(filepath):
        """
        If filepath exists, append _copy, _copy2, etc. before the extension.
        """
        base, ext = os.path.splitext(filepath)
        counter = 1
        new_filepath = filepath
        while os.path.exists(new_filepath):
            new_filepath = f"{base}_copy{counter}{ext}"
            counter += 1
        return new_filepath

        
    # Rendering plots in HTML tabs
    def render_tabs_html(self, sections, metadata):
        """
        Renders plot sections into an HTML report with tabs.
        HTML filename matches the Excel filename (same basename, .html extension).
        """
        # Use same basename as the Excel results file
        excel_base = os.path.splitext(os.path.basename(self.results_excel_path))[0]
        plot_name = f"{excel_base}.html"
        plot_path = os.path.join(self.SAVE_RESULTS_PATH, plot_name)

        def _render_meta_table(meta_rows):
            if not meta_rows:
                return ''

            def esc(val):
                if val is None:
                    return ""
                try:
                    if isinstance(val, float) and math.isnan(val):
                        return ""
                except Exception:
                    pass
                return html.escape(str(val))

            def normalize_match(val):
                """Convert various truthy/falsy representations into a real bool."""
                if isinstance(val, (bool, np.bool_)):
                    return bool(val)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    if val == 1:
                        return True
                    if val == 0:
                        return False
                    return None
                if isinstance(val, str):
                    norm = val.strip().lower()
                    if not norm:
                        return None
                    truthy = {"ok", "pass", "passed", "match", "matched", "true", "yes", "y", "1"}
                    falsy = {"not ok", "fail", "failed", "mismatch", "not matched", "false", "no", "n", "0"}
                    if norm in truthy:
                        return True
                    if norm in falsy:
                        return False
                return None

            rows_html = ['<table class="metadata-table">']
            rows_html.append('<thead><tr><th>Parameter</th><th>Controller</th><th>Specification</th><th>Match</th></tr></thead>')
            rows_html.append('<tbody>')
            for row in meta_rows:
                match_val = normalize_match(row.get("match", None))
                match_class = ""
                match_text = ""

                if match_val is True:
                    match_class = "match-true"
                    match_text = "OK"
                elif match_val is False:
                    match_class = "match-false"
                    match_text = "Not OK"

                match_attr = f' class="{match_class}"' if match_class else ""
                rows_html.append(
                    "<tr>"
                    f"<td>{esc(row.get('parameter', ''))}</td>"
                    f"<td>{esc(row.get('controller', ''))}</td>"
                    f"<td>{esc(row.get('specification', ''))}</td>"
                    f"<td{match_attr}>{match_text}</td>"
                    "</tr>"
                )
            rows_html.append('</tbody></table>')
            return '\n'.join(rows_html)

        traction_meta = metadata.get('traction', [])
        steering_meta = metadata.get('steering', [])

        with open(plot_path, 'w', encoding='utf-8') as f:
            f.write("<html><head><title>Test Report</title>")
            f.write("""
            <style>
                .metadata-container { display: flex; flex-wrap: wrap; gap: 24px; align-items: flex-start; }
                .metadata-box { flex: 1; min-width: 360px; }
                .metadata-table { width: 100%; border-collapse: collapse; }
                .metadata-table th, .metadata-table td { border: 1px solid #ddd; padding: 6px 8px; text-align: left; }
                .metadata-table th { background: #f4f6f8; font-weight: 600; }
                .metadata-table tr:nth-child(even) { background: #fafbfc; }
                .metadata-table td.match-true { color: #1b9e2e; font-weight: 600; }
                .metadata-table td.match-false { color: #c62828; font-weight: 600; }
                .tab { display: none; }
                .tab.active { display: block; }
                .nav { margin-bottom: 10px; }
                .nav button { margin-right: 5px; padding: 6px 12px; }
            </style>
            <script>
                function showTab(id) {
                    document.querySelectorAll('.tab').forEach(el => el.classList.remove('active'));
                    document.getElementById(id)?.classList.add('active');
                }
                window.onload = function() { showTab('tab0'); };
            </script>
            """)
            f.write("</head><body>")
            # ---- CHANGED: title uses the Excel basename for consistency ----
            f.write(f"<h1>EOL Report: {excel_base}</h1>")

            f.write("<div class='metadata-container'>")
            f.write("<div class='metadata-box'><h2>Traction Metadata</h2>")
            f.write(_render_meta_table(traction_meta))
            f.write("</div>")
            if steering_meta:
                f.write("<div class='metadata-box'><h2>Steering Metadata</h2>")
                f.write(_render_meta_table(steering_meta))
                f.write("</div>")
            f.write("</div><hr>")

            f.write("<div class='nav'>")
            valid = []
            for idx, sec in enumerate(sections):
                if sec and sec.get('title') and sec.get('figs'):
                    valid.append(sec)
                    f.write(f"<button onclick=\"showTab('tab{idx}')\">{sec['title']}</button>")
            f.write("</div>")

            for idx, sec in enumerate(valid):
                f.write(f"<div id='tab{idx}' class='tab'>")
                for fig in sec['figs']:
                    if fig:
                        f.write(fig + '<hr>')
                f.write("</div>")

            f.write("</body></html>")

        # Try to open the report automatically on Windows; ignore failures elsewhere
        try:
            os.startfile(plot_path)
        except Exception:
            pass

        return plot_path
