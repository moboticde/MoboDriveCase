
import canopen
import os, time
import yaml
from serial.tools import list_ports

# On Windows, make PyUSB use the libusb DLL shipped by libusb-package.
try:
    import libusb_package
    import usb.backend.libusb1

    _libusb_backend = libusb_package.get_libusb1_backend()
    if _libusb_backend is not None:
        usb.backend.libusb1.get_backend = lambda *args, **kwargs: _libusb_backend
except ImportError:
    pass

# Load VID and PID from config
config_path = os.path.join(os.path.dirname(__file__), "..", "resources", "config.yaml")
with open(config_path, "r") as f:
    config = yaml.safe_load(f)

TARGET_VID = int(config["can"]["VID"])
TARGET_PID = int(config["can"]["PID"])

class DriverCan:
    def __init__(self, can_bitrate):
        self.can_bitrate = can_bitrate * 1000
        self.channel = "PCAN_USBBUS1"
        self.interface = "pcan"
        self._connect_kwargs = {
            "interface": self.interface,
            "channel": self.channel,
            "bitrate": self.can_bitrate,
            "auto_reset": True,
        }
        self.can_network = canopen.Network()

        time.sleep(3)  # Allow time for the CAN interface to stabilize
        self.initialize_canopen()


    def _find_canable_channel(self):
        """Return the CANable serial port configured by VID/PID, if connected."""
        for port in list_ports.comports():
            if port.vid == TARGET_VID and port.pid == TARGET_PID:
                return port.device
        return None

    def _connection_candidates(self):
        """Try the current adapter first, then PCAN and CANable backends."""
        candidates = []
        if self._connect_kwargs:
            candidates.append(self._connect_kwargs)

        pcan = {
            "interface": "pcan",
            "channel": "PCAN_USBBUS1",
            "bitrate": self.can_bitrate,
            "auto_reset": True,
        }
        if pcan not in candidates:
            candidates.append(pcan)

        # CANable running candleLight firmware appears as a USB device rather
        # than a COM port. python-can addresses the first GS-USB device as 0.
        gs_usb = {
            "interface": "gs_usb",
            "channel": 0,
            "bitrate": self.can_bitrate,
        }
        if gs_usb not in candidates:
            candidates.append(gs_usb)

        # Also support CANable units flashed with the serial/SLCAN firmware.
        canable_channel = self._find_canable_channel()
        if canable_channel:
            slcan = {
                "interface": "slcan",
                "channel": canable_channel,
                "bitrate": self.can_bitrate,
            }
            if slcan not in candidates:
                candidates.append(slcan)
        return candidates

    def initialize_canopen(self):
        """Connect to PCAN, falling back to a configured CANable device."""
        errors = []
        try:
            if self.can_network and self.can_network.bus is not None:
                self.can_network.disconnect()
        except Exception:
            pass

        for connect_kwargs in self._connection_candidates():
            self.can_network = canopen.Network()
            try:
                self.can_network.connect(**connect_kwargs)
                self._connect_kwargs = connect_kwargs
                self.interface = connect_kwargs["interface"]
                self.channel = connect_kwargs["channel"]
                return
            except Exception as exc:
                errors.append(f"{connect_kwargs['interface']}: {exc}")
                try:
                    self.can_network.disconnect()
                except Exception:
                    pass

        details = "; ".join(errors) if errors else "CANable was not found"
        print(f"Please check cable connection: {details}")
        raise RuntimeError(f"Could not connect to PCAN or CANable: {details}")

    def reset_bus(self, delay_seconds: float = 0.5) -> bool:
        """Disconnect and reconnect the CAN network after a bus-off event."""
        try:
            if self.can_network:
                self.can_network.disconnect()
        except Exception as e:
            print("Please check the cable connection")

        time.sleep(delay_seconds)
        self.can_network = canopen.Network()
        try:
            self.initialize_canopen()
            return True
        except Exception as e:
            print("Please check the cable connection")
            return False
        
    # Clear Errors on Node
    def clear_errors(self, motor_node, high_voltage):
        """Clears error codes on the specified node."""
        try:
            if high_voltage:
                motor_node.sdo.download(0x3000, 0, b'\x01\x00')
                motor_node.sdo.download(0x6040, 0, b'\x80\x00\x00\x00')
            else:
                motor_node.sdo.download(0x3000, 0, b'\x01\x00')
            #print("[INFO] Error codes cleared.")
        except Exception as e:
            print("Please check the cable connection")

    def close_can(self):
        if self.can_network:
            try:
                self.can_network.disconnect()
                #print("[INFO] CANopen network disconnected.")
            except Exception as e:
                print("Please check the cable connection")
