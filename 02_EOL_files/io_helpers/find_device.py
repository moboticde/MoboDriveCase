import serial
from serial.tools import list_ports
from utils.utils import error_prompt

DEVICE_NOT_CONNECTED_MSG = "Device is not connected, check USB cable "

def find_due_port(prefer='native'):
    VENDORS = {0x2341, 0x2A03}   # Arduino LLC / Arduino.org
    PID_NATIVE = {0x003E}        # SerialUSB (Native)
    #PID_PROG   = {0x003D}        # Programming

    natives, progs = [], []
    for p in list_ports.comports():
        if p.vid is None or p.pid is None:
            continue
        if p.vid in VENDORS and p.pid in PID_NATIVE:
            natives.append(p)

    key = (lambda x: x.device)   # pick highest COM if multiple
    if prefer == 'native' and natives:   return sorted(natives, key=key)[-1].device
    if prefer == 'programming' and progs:return sorted(progs, key=key)[-1].device
    if natives:                         return sorted(natives, key=key)[-1].device
    if progs:                           return sorted(progs, key=key)[-1].device
    error_prompt(DEVICE_NOT_CONNECTED_MSG)
    raise RuntimeError(DEVICE_NOT_CONNECTED_MSG)

def find_serial_port(target_vid, target_pid):
    ports = []
    for p in serial.tools.list_ports.comports():
        if p.vid == target_vid and p.pid == target_pid:
            ports.append((p.device, (p.description or ""), (p.hwid or "")))
    if not ports:
        error_prompt(DEVICE_NOT_CONNECTED_MSG)
    return ports
