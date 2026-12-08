# Script to set Hardware Version
# HW 0 - Standard Brake without Brake current measurement
# HW 100 - Standard Brake with brake current measurement Non Calibrated
# HW 101 - Standard Brake with brake current measurement Calibrated
# HW 200 - Stronger Brake with brake current measurement Non Calibrated
# HW 201 - Stronger Brake with brake current measurement Calibrated

HardwareVersion = 201         #change this value only when there is hardware revision from Mobotic


def SetHW (d):

   #password to access 302E parameters
   d.SdoWr(0x302E, 0, 0x00000000)  # DEV_OemData_Cmd - reset - enter old password
   d.SdoWr(0x302E, 0, 0x00010000)  # DEV_OemData_Cmd - enter password - word0
   d.SdoWr(0x302E, 0, 0x00010000)  # DEV_OemData_Cmd - enter password - word1
   d.SdoWr(0x302E, 0, 0x00010000)  # DEV_OemData_Cmd - enter password - word2
   d.SdoWr(0x302E, 0, 0x00010000)  # DEV_OemData_Cmd - enter password - word3
   #saving HW and SW version numbers
   d.SdoWr(0x302E, 1, HardwareVersion)  # DEV_OemData_D0 - enter data D0
   d.SdoWr(0x302E, 0, 0x00800000)  # DEV_OemData_Cmd - save data and password
   d.SdoWr(0x3000, 0x00, 0x80)        # DEV_Cmd - Store parameters

#main
if __name__ == '__main__':
   from mc.dsa import *
   from mc.pymc import Run

   lu = Dsa(6)

   SetHW(lu)
   print("HW Version is set")
