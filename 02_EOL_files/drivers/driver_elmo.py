import time
import os

try:
    from can.interfaces.pcan.pcan import PcanCanOperationError
except ImportError:  # Fallback if PCAN backend is not available during import
    class PcanCanOperationError(Exception):
        pass


class Elmo_CAN: 
    def __init__(self, can, node, can_driver=None):
        """
        Initialize Elmo CAN driver.
        Automatically adds nodes and clears errors.
        :param can: The CAN network instance.
        :param node: The node ID for the CAN network.
        """
        self.can = can
        self.can_driver = can_driver
        if self.can_driver:
            self.can = self.can_driver.can_network
        self.node_id = node  # Store node ID separately
        self.eds = os.path.join(os.path.dirname(__file__), "..", "resources", "CANedsGoldV005_0.eds")
        self.added_node = self.add_nodes()  # Automatically add node

        #print("[INFO] Initializing Elmo...")

        # Automatically clear errors
        self.clear_errors()

    def _refresh_network(self):
        if self.can_driver:
            self.can = self.can_driver.can_network

    def _recover_from_busoff(self):
        if not self.can_driver:
            return False
        print("[WARN] CAN bus-off detected. Attempting to reset interface...")
        if not self.can_driver.reset_bus():
            return False
        self._refresh_network()
        self.added_node = self.add_nodes()
        return self.added_node is not None

    def _execute_with_recovery(self, action, description):
        try:
            action()
        except PcanCanOperationError as exc:
            if "bus" not in str(exc).lower():
                raise
            if not self._recover_from_busoff():
                raise
            action()

    def add_nodes(self):
        """Automatically adds nodes for MiControl CAN when the class is initialized."""
        if self.node_id is not None:
            node_value = int(self.node_id)  # Convert to int
            try:
                network = self.can_driver.can_network if self.can_driver else self.can
                added_node = network.add_node(node_value, self.eds)
                
                # Verify node is responding
                if added_node.sdo.upload(0x1000, 0):  # Attempting to read device type (0x1000)
                    #print(f"[INFO] MiControlF35 - Successfully added and verified Node {node_value} with EDS {self.eds}")
                    return added_node
                else:
                    print(f"[ERROR] Node {node_value} did not respond to SDO request.")
                    return None
            except Exception as e:
                print(f"[ERROR] Failed to add node {node_value}: {e}")
                return None
        return None

    def clear_errors(self):
        """Automatically clears errors for MiControl CAN when the class is initialized."""
        if self.added_node:
            try:
                self.added_node.sdo.download(0x6040, 0, b'\x80\x00')
                self.added_node.sdo.download(0x6040, 0, b'\x80\x00')
                #print(f"[INFO] MiControlF35 - Cleared errors for node {self.node_id}")
            except Exception as e:
                print(f"[ERROR] Elmo - Failed to clear errors on node {self.node_id}: {e}")
    
    def get_extended_ssi(self):
        if not self.added_node:
            return False

        # Reset any latched faults before checking
        self.clear_errors()
        node = self.added_node

        def read_err():
            try:
                raw = node.sdo.upload(0x3001, 0)
                return int.from_bytes(raw, "little", signed=True)
            except Exception:
                return None

        try:
            node.sdo.download(0x3971, 0x02, b"\x0c\x00\x00\x00")  # force standard SSI
        except Exception:
            return False

        time.sleep(0.5)
        err = read_err()

        try:
            node.sdo.download(0x3971, 0x02, b"\x0f\x00\x00\x00")  # switch to extended
        except Exception:
            return False

        time.sleep(0.5)
        try:
            self.clear_errors()  # clear test error
        except Exception:
            pass

        try:
            mode = int.from_bytes(node.sdo.upload(0x3971, 0x02), "little")
        except Exception:
            mode = None

        return err == -1092 and mode == 0x0F



    def get_SW_version(self):
        """Retrieve Software Version."""
        if not self.added_node:
            return None
        script_version = self.added_node.sdo.upload(0x302E,0x02)
        sv = int.from_bytes(script_version, byteorder='little', signed=True)
        return sv/100 

    def get_Serial_number(self):
        """Retrieve Controller Serial Number"""
        if not self.added_node:
            return None
        controller_serial_number = self.added_node.sdo.upload(0x302D, 0x02)
        csn = int.from_bytes(controller_serial_number, byteorder='little', signed=True)
        return csn


    def get_HW_version(self):
        """Retrieve Hardware Version."""
        if not self.added_node:
            return None
        controller_HW = self.added_node.sdo.upload(0x302E, 0x01)
        return int.from_bytes(controller_HW, byteorder='little', signed=True)
    
    def get_Brake_count(self):
        """Retrieve Brake Count."""
        if not self.added_node:
            return None
        brake_count = self.added_node.sdo.upload(0x302F, 0x01)
        return int.from_bytes(brake_count, byteorder='little', signed=True)
    
    def get_Running_seconds(self):
        """Retrieve Running Seconds."""
        if not self.added_node:
            return None
        running_seconds = self.added_node.sdo.upload(0x302F, 0x02)
        return int.from_bytes(running_seconds, byteorder='little', signed=True)

    def get_MPU_version(self):
        """Retrieve MPU Version."""
        if not self.added_node:
            return None
        controller_MPUNr = self.added_node.sdo.upload(0x5101, 0x02)
        return int.from_bytes(controller_MPUNr, byteorder='little', signed=True)

    def set_velocity_mode_tr(self):
        if not self.added_node:
            print(f"[ERROR] Node {self.node_id} is not available for velocity mode.")
            return

        def _write_velocity_mode():
            self.added_node.sdo.download(0x6060, 0, b'\x03\x00\x00\x00')

        try:
            self._execute_with_recovery(_write_velocity_mode, f"Set velocity mode (traction) for node {self.node_id}")
        except Exception as e:
            print(f"[ERROR] Failed to set velocity mode for node {self.node_id}: {e}") 
    
    def set_velocity_mode_st(self):
        if not self.added_node:
            print(f"[ERROR] Node {self.node_id} is not available for velocity mode.")
            return

        def _write_velocity_mode():
            self.added_node.sdo.download(0x3003, 0, b'\x05\x00\x00\x00')

        try:
            self._execute_with_recovery(_write_velocity_mode, f"Set velocity mode (steering) for node {self.node_id}")
        except Exception as e:
            print(f"[ERROR] Failed to set velocity mode for node {self.node_id}: {e}")
    

    def get_temperature(self):
        """Retrieve temperature from the controller."""
        if not self.added_node:
            return None
        temp_fb = self.added_node.sdo.upload(0x300D, 0x01)
        return int.from_bytes(temp_fb, byteorder='little', signed=True)

    def get_velocity(self):
        """Retrieve velocity from the controller."""
        if not self.added_node:
            return None
        velocity_fb = self.added_node.sdo.upload(0x606C, 0x01)
        return int.from_bytes(velocity_fb, byteorder='little', signed=True)
    
    def get_steering_pos(self):
        """Retrieve position from the controller."""
        if not self.added_node:
            return None
        position_fb = self.added_node.sdo.upload(0x3762, 0)
        return int.from_bytes(position_fb, byteorder='little', signed=True)


    def get_rms_current(self):
        """Retrieve RMS current from the controller."""
        if not self.added_node:
            return None
        rmscurrent_fb = self.added_node.sdo.upload(0x30D3, 0x00)
        return int.from_bytes(rmscurrent_fb, byteorder='little', signed=True)
    
    def get_rms_current_steering(self):
        """Retrieve RMS current from the steering controller."""
        if not self.added_node:
            return None
        rmscurrent_fb = self.added_node.sdo.upload(0x3262, 0x01)
        return int.from_bytes(rmscurrent_fb, byteorder='little', signed=True)

    def enabled(self, status):
        """Enable or disable the device input."""
        if self.added_node:
            self.added_node.sdo.download(0x6040, 0, b'\x06\x00')
            self.added_node.sdo.download(0x6040, 0, b'\x07\x00')
            self.added_node.sdo.download(0x6040, 0, b'\x0F\x00')

    def set_position_zero(self):
        """Set position to zero."""
        if self.added_node:
            self.added_node.sdo.download(0x3762, 0, b'\x00\x00\x00\x00')
            #print(f"[INFO] Node {self.node_id} - Position set to zero")

    def set_device_mode_position(self):
        """Set device mode to position."""
        if self.added_node:
            self.added_node.sdo.download(0x3003, 0, b'\x07\x00\x00\x00')
            #print(f"[INFO] Node {self.node_id} - Device mode set to position")

    def set_RPM(self,value):
        rpm_byte = int.to_bytes(int(value), 4, byteorder='little', signed=True)
        if self.added_node:
            self.added_node.sdo.download(0x60FF, 0, rpm_byte)
    
    def set_steering_RPM(self, value):
        rpm_byte = int.to_bytes(int(value), 4, byteorder='little', signed=True)
        if self.added_node:
            self.added_node.sdo.download(0x3300, 0, rpm_byte)
    
    def set_steering_pos(self, value):
        position_byte = int.to_bytes(int(value), 4, byteorder='little', signed=True)
        if self.added_node:
            self.added_node.sdo.download(0x3790, 0, position_byte)
