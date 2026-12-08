import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


SOURCE_REPO = Path(__file__).resolve().parents[2]
DATA_REPO = Path(os.environ.get("CONFIGLOADER_DATA_REPO", SOURCE_REPO))
FLASH_CONFIG = (
    SOURCE_REPO
    / "02_EOL_files"
    / "flash_config"
    / "FlashConfig.py"
)

os.environ["PROJECT_ROOT"] = str(DATA_REPO)
sys.path.insert(0, str(DATA_REPO / "02_EOL_files" / "flash_config"))
sys.path.insert(0, str(DATA_REPO / "02_EOL_files"))

spec = importlib.util.spec_from_file_location("flash_config_under_test", FLASH_CONFIG)
flash = importlib.util.module_from_spec(spec)
spec.loader.exec_module(flash)


class FakeArduino:
    def __init__(self, relay_reads=None):
        self.relay_reads = list(relay_reads or [])
        self.set_masks = []
        self.closed = False

    def _set_relays_bits(self, mask):
        self.set_masks.append(mask)
        return True

    def get_relays(self):
        return self.relay_reads.pop(0)

    def close_arduino(self):
        self.closed = True


class FakeCan:
    def __init__(self, can_bitrate):
        self.can_bitrate = can_bitrate
        self.can_network = object()
        self.closed = False

    def close_can(self):
        self.closed = True


class FakeNode:
    def __init__(self):
        self.nmt = object()
        self.sdo = object()


class FakeController:
    def __init__(self, can, node):
        self.can = can
        self.node = node
        self.added_node = FakeNode()


class FakeConfigProcessing:
    kind = "lr"
    can_bitrate_kbit = 250

    def __init__(self, action):
        self.params = {"current_node_id": 5, "new_node_id": None, "baudrate": 3}
        self.funcs = {"TractionLeftPar": action}


class ConfigLoaderFlowTests(unittest.TestCase):
    def test_each_product_exposes_exactly_two_configs(self):
        for product in flash.list_unit_options():
            configs = flash.list_config_scripts(product)
            self.assertEqual(2, len(configs), product)
            self.assertTrue(all(path.name.startswith(("ConfigLeft", "ConfigRight")) for path in configs))

    def test_operator_selects_config_instead_of_automatic_latest(self):
        product = "DDRL50022554SB48-C-6"
        with patch("builtins.input", return_value="1"):
            selected = flash._select_config_script(product)
        self.assertIn("HW200", selected.name)

    def test_48_volt_relay_mask_matches_main_eol_flow(self):
        mask = flash._relay_mask_for_voltage(48)
        self.assertEqual(0x0CF, mask)
        self.assertEqual("Q1, Q2, Q3, Q4, Q7, Q8", flash._relay_names(mask))

    def test_relay_enable_requires_three_stable_readbacks(self):
        mask = flash._relay_mask_for_voltage(48)
        arduino = FakeArduino([0, mask, mask, mask])
        flash._enable_relays_verified(arduino, mask, sleep_fn=lambda _: None)
        self.assertEqual([mask], arduino.set_masks)

    def test_upload_always_closes_can_and_relays_after_config_failure(self):
        mask = flash._relay_mask_for_voltage(48)
        arduino = FakeArduino([mask, mask, mask])
        can_instances = []

        def can_factory(can_bitrate):
            instance = FakeCan(can_bitrate)
            can_instances.append(instance)
            return instance

        def fail(_dsa):
            raise RuntimeError("simulated upload failure")

        with self.assertRaisesRegex(RuntimeError, "simulated upload failure"):
            flash.upload_with_power(
                FakeConfigProcessing(fail),
                mask,
                arduino_factory=lambda: arduino,
                can_factory=can_factory,
                controller_factory=FakeController,
                sleep_fn=lambda _: None,
            )

        self.assertTrue(arduino.closed)
        self.assertEqual(1, len(can_instances))
        self.assertTrue(can_instances[0].closed)

    def test_frozen_cli_keeps_window_open_after_error(self):
        close_prompt = Mock(return_value="")

        def fail():
            raise RuntimeError("packaged runtime failure")

        with patch.object(flash.traceback, "print_exc") as print_exc:
            exit_code = flash.run_cli(main_fn=fail, input_fn=close_prompt, frozen=True)

        self.assertEqual(1, exit_code)
        print_exc.assert_called_once_with()
        close_prompt.assert_called_once_with("\nPress Enter to close ConfigLoader...")


if __name__ == "__main__":
    unittest.main()
