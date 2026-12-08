import serial, time
from drivers.driver_arduino import DriverArduino, MeasureFromINA

da = DriverArduino()
mu = MeasureFromINA()
volt = mu.measure_resistance()
print(f"Measured res: {volt} R")



