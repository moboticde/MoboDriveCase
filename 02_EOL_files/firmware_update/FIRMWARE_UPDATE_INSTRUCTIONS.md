# miControl firmware storage and manual update instruction

## 1. Purpose

Use this instruction to:

1. Store an approved firmware release in the correct product folders.
2. Manually select and upload one exact firmware file with the mcTools GUI.
3. Avoid loading the wrong firmware or interrupting the controller during programming.

No PowerShell or Python command is required for this GUI procedure.

## 2. Safety before starting

- Only trained personnel may update a controller.
- Secure the machine so the motor or mechanism cannot move unexpectedly.
- Use a stable power supply. Do not switch off the controller during erasing or programming.
- Connect only the controller that must be updated. Disconnect other CAN controllers when possible.
- Check CAN wiring and termination before starting.
- Close mcTools, mPLC, serial terminals, and other programs that may use the SLCAN COM port.
- Save the existing parameters, calibration, and unit-specific configuration before updating. The firmware loader can invalidate or clear controller parameters.
- Confirm that the firmware is approved for the exact mcDSA-F35 hardware and bootloader variant.

## 3. Store a firmware release correctly

Never overwrite or delete an old approved release. Create a new version folder for every new release.

Use this folder format:

```text
01_Products\<product folder>\<product name>\01_SwConfiguration\Firmware_Vx.xx.xx.xx\
```

Example for the left C-6 product:

```text
01_Products\DDRL50022554SB48-C-6\DD-RL-500-225-54SB-48-C-6\01_SwConfiguration\Firmware_V2.02.00.00\
```

Store the original `.sx` file inside that folder:

```text
mcDSA-F35-XG-RevAF-4BL10k_V2.02.00.00_230908.sx
```

The version in the folder name and the version in the filename must match. Do not rename an old binary to make it look like a new version.

The current products are:

| Product | Expected CAN node | Firmware location below `01_Products` |
|---|---:|---|
| DD-RL-500-225-54SB-48-C-6 | 5 | `DDRL50022554SB48-C-6\DD-RL-500-225-54SB-48-C-6\01_SwConfiguration\Firmware_Vx.xx.xx.xx` |
| DD-RL-500-225-54SB-48-C-12 | 5 | `DDRL50022554SB48-C-12\DD-RL-500-225-54SB-48-C-12\01_SwConfiguration\Firmware_Vx.xx.xx.xx` |
| DD-RR-500-225-54SB-48-C-6 | 6 | `DDRR50022554SB48-C-6\DD-RR-500-225-54SB-48-C-6\01_SwConfiguration\Firmware_Vx.xx.xx.xx` |
| DD-RR-500-225-54SB-48-C-12 | 6 | `DDRR50022554SB48-C-12\DD-RR-500-225-54SB-48-C-12\01_SwConfiguration\Firmware_Vx.xx.xx.xx` |

Copy the same release to more than one product only when Engineering confirms that those products use the identical firmware.

After copying, calculate the SHA-256 checksum in PowerShell:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath "C:\full\path\to\firmware.sx"
```

Save the approved checksum in the release record or ticket. Files copied to multiple product folders must have the same checksum.

Current approved V2.02 firmware checksum:

```text
eabc194ac22954fa86df5658c956f0b5b386574c2ec961a2b50098a3b8b29b9d
```

## 4. Connect the controller in mcTools

1. Connect the approved CAN interface and the controller.
2. Power the controller from a stable supply.
3. Start **mcTools** from the Windows desktop shortcut.
4. In the mcTools main window, set **Baudrate** to **250 kbit/s** for the current EOL products. Do not use the mcTools default of 125 kbit/s.
5. Use one of these connection methods:
   - Enter the known address in **Node ID** and click **Connect device**.
   - Or click **Scan devices**, then select the correct unit in the device list.
6. Confirm the selected device under **Device informations**:
   - RL product: expected node 5.
   - RR product: expected node 6.
   - Device type/code must correspond to the mcDSA-F35 unit.
7. If a different or additional device is shown, stop and correct the CAN connection before continuing.

## 5. Select the firmware in the GUI

The normal mcTools Firmware update window looks like this:

![mcTools Firmware update window](mcTools_FirmwareUpdate.png)

1. With the correct device selected, click the **Firmware update** tool/icon in mcTools.
2. In the **Firmware update** window, verify the displayed **Node ID** again.
3. Click **Open** next to **Firmware file**.
4. Browse to the release folder for the exact product. Example:

```text
C:\Users\DaniilYegarmin\AppData\Local\Programs\Python\Python313\Scripts\eol-mobotic-case\01_Products\DDRL50022554SB48-C-6\DD-RL-500-225-54SB-48-C-6\01_SwConfiguration\Firmware_V2.02.00.00\
```

5. Select:

```text
mcDSA-F35-XG-RevAF-4BL10k_V2.02.00.00_230908.sx
```

6. Before starting, verify all three items together:
   - Product and hardware variant.
   - Node ID: 5 for RL or 6 for RR.
   - Firmware folder and filename contain the approved version.

If any item is incorrect or uncertain, close the Firmware update window without pressing **START update**.

## 6. Start the GUI firmware update

1. Make sure only the intended controller is connected.
2. Click **START update** once.
3. Watch the **Messages** field and the **Erasing** and **Programming** progress bars.
4. A normal update shows messages similar to:
   - `Stopping MPU...OK`
   - `Deleting application...OK`
   - `Reseting CPU...OK`
   - `Waiting for bootloader...OK`
   - Bootloader version, current firmware version, and device code
   - `Erasing...OK`
   - `Programming...`
5. Wait for programming to finish successfully. Do not treat a full progress bar alone as confirmation; check the final message for success and make sure no `ERROR` or `Failed` message is present.

During erasing and programming:

- Do not close mcTools.
- Do not disconnect the CAN interface or USB cable.
- Do not switch off controller power.
- Do not start mPLC, another mcTools instance, or another program using the CAN interface.
- Do not move or command the mechanism.

If an error appears, do not immediately power-cycle or repeatedly press **START update**. Photograph or capture the full **Messages** field, record the error, and determine whether the controller is still reachable.

## 7. Recovery through bootloader mode

Use this only when the controller is no longer reachable through the normal mcTools connection.

In recovery mode, mcTools waits for the controller bootloader after **START update**:

![mcTools waiting for bootloader](mcTools_FirmwareUpdateBootloader.png)

1. Ensure the correct baudrate is selected: **250 kbit/s** for the current EOL products.
2. Add a virtual device in mcTools.
3. Open its **Firmware update** tool.
4. Set the correct **Node ID** manually: 5 for RL or 6 for RR.
5. Select the exact approved `.sx` firmware with **Open**.
6. Switch the controller power **off**.
7. Click **START update**. The Messages field must show `Waiting for bootloader...`.
8. Switch the controller power **on** while the updater is waiting.
9. Leave power and CAN connected until erasing and programming finish.

The Node ID and CAN baudrate must be correct before using recovery mode. If the updater does not detect the bootloader, stop and recheck them rather than trying another firmware file.

## 8. Checks and records after programming

1. Confirm the Firmware update window reports success and contains no error.
2. Capture a screenshot of the final **Messages** field and save it with the unit's EOL record.
3. Close the Firmware update window and reconnect or scan the device in mcTools.
4. Under **Device informations**, read back the firmware version and confirm it matches the selected release.
5. Power-cycle the controller only after the update has completely finished.
6. Restore or reapply the approved parameters and unit calibration when required.
7. Run the normal EOL functional and safety tests.
8. Record:
   - Unit serial number and product.
   - Node ID.
   - Firmware folder, filename, and version.
   - SHA-256 checksum.
   - Date and operator.
   - Result and final mcTools screenshot.
