from __future__ import print_function

import argparse
import collections
import hashlib
import os
import struct
import sys
import time
import traceback
import warnings

import serial
from serial.tools import list_ports


BITRATE_TO_SLCAN = {
    10000: "S0",
    20000: "S1",
    50000: "S2",
    100000: "S3",
    125000: "S4",
    250000: "S5",
    500000: "S6",
    800000: "S7",
    1000000: "S8",
}

# One-click defaults for the Mobotic EOL case. The script probes the SLCAN
# interface and controller node; these are priorities, not hard-coded ports.
AUTO_CAN_BITRATE = 250000
AUTO_SERIAL_BAUD = 1000000
AUTO_NODE_PRIORITY = (5, 6)
EXPECTED_SLCAN_VERSION = "V0100"


# Python 3 port of miControl mc.bootloader 2.100.00.00 and its S-record/CRC
# helpers. The behavior is regression-tested against the installed Python 2.7
# bytecode using the production F35 firmware image.



def _(text):
    return text


IntTypes = (int,)


class _Sys:
    @staticmethod
    def GetCode():
        return 0

    @staticmethod
    def GetVersion():
        return 0


class _UnconfiguredTransport:
    @staticmethod
    def _missing(*_args, **_kwargs):
        raise RuntimeError("CAN transport has not been configured")

    Open = _missing
    Reopen = _missing
    Close = _missing
    SetBaudrate = _missing
    SdoWr = _missing
    SdoRd = _missing
    PdoWr = _missing


class _Msg:
    @staticmethod
    def Print(text):
        sys.stdout.write(str(text))
        sys.stdout.flush()


class _Util:
    @staticmethod
    def GetYearStampStr():
        return time.strftime("%Y")


class _Pyx:
    @staticmethod
    def clock():
        return time.perf_counter()


class DxError:
    def __init__(self):
        self.error = 0
        self.text = None
        self.exception = None

    def SetAppError(self, err=0, txt=None, exc=None, silent=True):
        del silent
        self.error = err
        self.text = txt
        self.exception = exc

    def GetError(self):
        return self.error

    def IsError(self):
        return bool(self.error)

    def ClearError(self):
        self.error = 0
        self.text = None
        self.exception = None
        return 0

    def GetExceptionText(self):
        return "".join(traceback.format_exception(*sys.exc_info())).strip()


Sys = _Sys()
Can = _UnconfiguredTransport()
Usb = _UnconfiguredTransport()
Msg = _Msg()
util = _Util()
pyx = _Pyx()

LookUpTabCRC4_bissc = []
LookUpTabCRC32_inverse = []
LookUpTabCRC32_std = []

def InitLookUpTabCRC4_bissc(polly):
    for i in range(0, 16):
        accu = i << 4
        for j in range(0, 4):
            if accu & 128:
                accu = (accu << 1 ^ polly) & 255
            else:
                accu <<= 1

        LookUpTabCRC4_bissc.append(accu & 15)


def InitLookUpTabCRC32_inverse(polly):
    for i in range(0, 256):
        accu = i
        for j in range(0, 8):
            if accu & 1:
                accu = (accu >> 1 ^ polly) & 4294967295
            else:
                accu >>= 1

        LookUpTabCRC32_inverse.append(accu)


def InitLookUpTabCRC32_std(polly):
    for i in range(0, 256):
        accu = int(i) << 24
        for j in range(0, 8):
            if accu & 2147483648:
                accu = (accu << 1 ^ polly) & 4294967295
            else:
                accu <<= 1

        LookUpTabCRC32_std.append(accu)


def TwoBitCRC4_bissc(b, init):
    b &= 3
    accu = init
    msb = accu >> 2 & 3
    accu <<= 2
    accu &= 12
    accu ^= LookUpTabCRC4_bissc[(msb ^ b) & 15]
    return accu & 15


def ByteCRC4_bissc(b, init):
    crc = TwoBitCRC4_bissc(b >> 6 & 3, init)
    crc = TwoBitCRC4_bissc(b >> 4 & 3, crc)
    crc = TwoBitCRC4_bissc(b >> 2 & 3, crc)
    crc = TwoBitCRC4_bissc(b >> 0 & 3, crc)
    return crc


def OneBitCrc4(bit1, init):
    CRC4POLY = 19
    if init >> 3 & 1 != bit1:
        return (init << 1 ^ CRC4POLY) & 15
    else:
        return init << 1 & 15


def ByteCRC32_inverse(b, init):
    accu = ~init
    x = accu & 255
    accu >>= 8
    accu &= 16777215
    accu ^= LookUpTabCRC32_inverse[x ^ b]
    return ~accu & 4294967295


def StrCRC32_inverse(s, init):
    crc = init
    for c in s:
        crc = ByteCRC32(ord(c), crc)

    return crc & 4294967295


def BufCRC32_inverse(buf, init):
    crc = init
    for b in buf:
        crc = ByteCRC32_inverse(b, crc)

    return crc & 4294967295


def ByteCRC32_std(b, init):
    accu = init
    msb = accu >> 24 & 255
    accu <<= 8
    accu &= 4294967295
    accu ^= LookUpTabCRC32_std[msb ^ b]
    return accu & 4294967295


def StrCRC32_std(s, init):
    crc = init
    for c in s:
        crc = ByteCRC32_std(ord(c), crc)

    return crc & 4294967295


def BufCRC32_std(buf, init):
    crc = init
    for b in buf:
        crc = ByteCRC32_std(b, crc)

    return crc & 4294967295


def ByteCRC32(b, init, inverse=True):
    if inverse:
        return ByteCRC32_inverse(b, init)
    else:
        return ByteCRC32_std(b, init)


def StrCRC32(s, init, inverse=True):
    if inverse:
        return StrCRC32_inverse(s, init)
    else:
        return StrCRC32_std(s, init)


def BufCRC32(buf, init, inverse=True):
    if inverse:
        return BufCRC32_inverse(buf, init)
    else:
        return BufCRC32_std(buf, init)


def GetIStr():
    __istr = 'miControl(R)'
    si = __istr
    s = __istr
    l = len(si)
    i = 0
    for c in range(0, l):
        s += si[l - 1 - i]
        i += 1

    return s


InitLookUpTabCRC32_inverse(3988292384)
InitLookUpTabCRC32_std(79764919)

OK = 0
ERR_BadRecordType = -1
ERR_BadCheckSum = -2
ERR_BadRecordFormat = -3
ERR_CannotOpenFile = -4
ERR_FileNotOpened = -5
ERR_FileReadError = -6
ERR_ErrorAtProcessRecord = -7
ERR_CommErrorAtProgramming = -8

class SRecord:

    def __init__(self):
        self.File = None
        self.FileName = ''
        self.FileLine = 0
        self.RecordsCount = 0
        self.Error = OK
        return

    def __del__(self):
        self.Close()

    def Open(self, fname, rw=False):
        self.FileName = fname
        try:
            if rw:
                self.File = open(fname, 'w')
            else:
                self.File = open(fname, 'r')
                line_cnt = 0
                s = ''
                while True:
                    try:
                        s = self.File.readline()
                    except:
                        s = ''
                        break

                    if s == '':
                        break
                    else:
                        line_cnt += 1

                self.RecordsCount = line_cnt
                self.File.close()
                self.File = open(fname, 'r')
        except:
            self.Error = ERR_CannotOpenFile
            self.File = None

        return self.Error

    def Close(self):
        if not self.File == None:
            self.File.close()
            self.File = None
        return

    def GetRecordData(self, s):
        addr = 0
        dat = []
        if s[0] == 'S':
            t = int(s[1])
            b = int(s[2:4], 16)
            csum = b
            self.Error = OK
            try:
                for i in range(0, b):
                    csum = csum + int(s[4 + 2 * i:6 + 2 * i], 16) & 255

                csum = 255 - csum & 255
                if not csum == 0:
                    self.Error = ERR_BadCheckSum
            except:
                self.Error = ERR_BadRecordFormat

            if not self.Error:
                dindex = 0
                if t == 1:
                    addr = int(s[4:8], 16)
                    dindex = 8
                    dcount = b - 2 - 1
                elif t == 2:
                    addr = int(s[4:10], 16)
                    dindex = 10
                    dcount = b - 3 - 1
                elif t == 3:
                    addr = int(s[4:12], 16)
                    dindex = 12
                    dcount = b - 4 - 1
                dat = []
                if dindex:
                    for i in range(0, dcount):
                        d = int(s[dindex + 2 * i:dindex + 2 + 2 * i], 16)
                        dat.append(d)

        return (
         addr, dat)

    def DoRecordS1(self, addr, dat):
        slen = 32
        if type(dat) is str:
            dlist = []
            for b in dat:
                dlist.append(ord(b))

        else:
            dlist = dat
        if len(dlist) < slen:
            slen = len(dlist)
        s = 'S1%02X%04X' % (slen + 2 + 1, addr)
        csum = slen + 2 + 1 + (addr >> 8 & 255) + (addr & 255)
        for b in dlist:
            csum = csum + b
            s = s + '%02X' % b

        s = s + '%02X\n' % (255 - csum & 255)
        return s

    def PutRecordS1(self, addr, dat):
        l = len(dat)
        n_rec = l // 32
        n_rem = l % 32
        i = -1
        for i in range(0, n_rec):
            s = self.DoRecordS1(addr, dat[0 + 32 * i:32 + 32 * i])
            self.File.write(s)
            print(s)
            addr = addr + 32

        if n_rem:
            i = i + 1
            s = self.DoRecordS1(addr, dat[0 + 32 * i:n_rem + 32 * i])
            self.File.write(s)
            print(s)

    def PrintRecord(self, rec):
        Msg.Print('Addr=%06X Count=%d Data=' % (rec[0], len(rec[1])))
        for d in rec[1]:
            Msg.Print('%02X' % d)

        Msg.Print('\n')
        return self.Error

    def ProcessRecords(self, loop_func=None):
        self.FileLine = 1
        self.Error = OK
        if self.File == None:
            self.Error = ERR_FileNotOpened
        while not self.Error:
            try:
                s = self.File.readline()
            except:
                s = ''
                self.Error = ERR_FileReadError
                break

            if s == '':
                break
            rec = self.GetRecordData(s)
            if self.Error:
                break
            if len(rec[1]) and not loop_func == None:
                try:
                    if loop_func(rec) != OK:
                        self.Error = ERR_CommErrorAtProgramming
                        break
                except:
                    self.Error = ERR_ErrorAtProcessRecord

            self.FileLine = self.FileLine + 1

        return self.Error

    def GetErrorString(self):
        ret = _('Unknown error: %d') % self.Error
        if self.Error == OK:
            return _('OK')
        if self.Error == ERR_BadRecordType:
            ret = _('Bad S-Record type (Line=%d)') % self.FileLine
        elif self.Error == ERR_BadCheckSum:
            ret = _('Bad S-Record checksum (Line=%d)') % self.FileLine
        elif self.Error == ERR_BadRecordFormat:
            ret = _('Bad S-Record format (Line=%d)') % self.FileLine
        elif self.Error == ERR_FileNotOpened:
            ret = _('File not opened (File="%s")') % self.FileName
        elif self.Error == ERR_CannotOpenFile:
            ret = _('Cannot open the file (File="%s")') % self.FileName
        elif self.Error == ERR_FileReadError:
            ret = _('File read error (File="%s", Line=%d)') % (self.FileName, self.FileLine)
        elif self.Error == ERR_ErrorAtProcessRecord:
            ret = _('Error at processing the S-Record (Line=%d)') % self.FileLine
        elif self.Error == ERR_CommErrorAtProgramming:
            ret = _('Communication error at programming (Line=%d)') % self.FileLine
        return ret


warnings.filterwarnings('ignore')
VERSION = (
 2, 100, 0, 0)
ComServerAppCode = Sys.GetCode()
ComServerAppVersion = Sys.GetVersion()
ERR_SRecord = -100
ERR_NoAnswer = -101
ERR_ProgrammingError = -102
ERR_CommandError = -103
ERR_InternalError = -104
ERR_CommunicationError = -105
ERR_ApplicationNotStarted = -106
ERR_ParametersClearError = -107
ERR_CpuNotSupported = -108
ERR_EraseError = -109
ERR_VerifyError = -110
ERR_BadBlProfile = -111
ERR_ErrorAtProgramming = -112
ERR_NoResponseFromDevice = -113
ERR_BroadcastUpdateNotSupported = -114
ERR_TransmitError = -115
ERR_BadBlCode = -116
ERR_UnvalidAddress = -120
ERR_UnvalidCommonAddress = -121
ERR_UnvalidBankedAddress = -122
ERR_UnvalidPage = -123
ERR_BufCRC32Error = -130
ERR_AppComServerNotSupported = -150
ERR_BadAppComServerVersion = -151
ERR_SrOffset = -200
ERR_BadRecordType = -201
ERR_BadCheckSum = -202
ERR_BadRecordFormat = -203
ERR_CannotOpenFile = -204
ERR_FileNotOpened = -205
ERR_FileReadError = -206
ERR_ErrorAtProcessRecord = -207
ERR_CommErrorAtProgramming = -208
ERR_FileFormatNotSupported = -220
ERR_BadFileFormat = -221
VENDOR_ID_Baumueller = 346
CPUID_LPC2468 = 33685505
DBG_SIMULATION = False

class PageBuf():

    def __init__(self, page, addr):
        self.Page = page
        self.Addr = addr
        self.Data = [255] * 16384
        self.HaveData = False


class DeviceInfo():

    def __init__(self, node_id, bl_node_id=None):
        self.NodeId = node_id
        self.AppNodeId = node_id
        self.BlNodeId = bl_node_id if bl_node_id else node_id
        self.BootloaderActive = False
        self.Error = 0
        self.Ok = False
        self.WaitForResponse = False
        self.DevPresent = 0
        self.DsaPresent = False
        self.VendorId = None
        self.DsaVer = None
        self.CopVer = None
        self.FwRel = None
        return


class Bootloader():
    WREN = 28261
    CMD_None = 0
    CMD_ClearError = 1
    CMD_FlashErase = 2
    CMD_FlashProgram = 3
    CMD_FlashRead = 4
    CMD_CalculateCRC32 = 5
    CMD_SetFlashBankAddrMode = 16
    CMD_SetFlashRealAddrMode = 17
    CMD_StartApp = 39320
    CMD_Reset = 39321
    CMD_mc = 25453
    CMD_bl = 27746
    STATUS_CmdError = 1
    STATUS_PrgError = 2
    STATUS_VerifyError = 4
    STATUS_EraseError = 8

    def __init__(self, node_id, interface=0, bl_node_id=None, use_extd_cobid=True, use_sdo_only=False):
        self.Device = None
        self.Devices = []
        self.IsBroadcast = False
        self.NodeId = None
        self.AppNodeId = None
        self.BlNodeId = None
        if type(node_id) == list:
            for id in node_id:
                self.Devices.append(DeviceInfo(node_id=id, bl_node_id=None))

        else:
            self.Devices.append(DeviceInfo(node_id=node_id, bl_node_id=bl_node_id))
        if len(self.Devices) > 1:
            self.IsBroadcast = True
        else:
            self.NodeId = node_id
        self.Interface = interface
        self.Err = DxError()
        self.Timeout_Wait4Bootloader = 10.0
        self.Timeout_Wait4Application = 5.0
        self.Version = VERSION
        self.McCpuId = 16777984
        self.CanBaudrate = None
        self.BlProfile = 0
        self.BlVersion = 0
        self.BlRelease = 0
        self.Quiet = False
        self.RecordCnt = 0
        self.RecordsCount = 0
        self.Event_OnTxtMessage = self.OnTxtMessage
        self.Event_OnSectorErased = self.OnSectorErased
        self.Event_OnRecordProgrammed = self.OnRecordProgrammed
        self.BlBankedPage = None
        self.BlBankedSize = None
        self.UsePagesBuf = False
        self.FlashPages = []
        self.FlashSectorSize = 512
        self.FlashSegmentSize = 2
        if use_extd_cobid:
            self.BasePdoCobId = 536871424
        else:
            self.BasePdoCobId = 512
        self.PdoCobId = self.BasePdoCobId + self.Devices[0].NodeId
        self.FwBinData = None
        self.HaveCop2000 = False
        self.DatCrc = 0
        self.BootloaderActive = False
        self.Ok = False
        self.IndentLevel = 0
        self.HaveBlu = False
        self.UseSdoOnly = use_sdo_only
        return

    def SetError(self, err, txt=None, exc=None, silent=True):
        self.Err.SetAppError(err=err, txt=txt, exc=exc, silent=silent)

    def GetError(self):
        return self.Err.GetError()

    def IsError(self):
        return self.Err.IsError()

    def ClearError(self):
        return self.Err.ClearError()

    def SetDeviceData(self, dev):
        self.Device = dev
        self.SetError(dev.Error)
        self.NodeId = dev.NodeId
        self.AppNodeId = dev.AppNodeId
        self.BlNodeId = dev.BlNodeId
        self.BootloaderActive = dev.BootloaderActive
        self.Ok = dev.Ok
        self.WaitForResponse = dev.WaitForResponse
        return not self.IsError()

    def GetDeviceData(self, dev):
        dev.NodeId = self.NodeId
        dev.BootloaderActive = self.BootloaderActive
        dev.Error = self.GetError()
        dev.Ok = self.Ok
        dev.WaitForResponse = self.WaitForResponse

    def InternalError(self):
        try:
            from dx_error import DxError
            e = DxError()
        except ImportError:
            try:
                from mc.dx_error import DxError
                e = DxError()
            except ImportError:
                e = None

        err_txt = _('Internal error of mcFirmwareLoader')
        exc_type, exc_value, exc_traceback = sys.exc_info()
        if e is None:
            err_txt = '%s - %s: %s' % (err_txt, str(exc_type), str(exc_value))
        else:
            err_txt = '%s - %s' % (err_txt, e.GetExceptionText())
        self.SetError(err=ERR_InternalError, txt=err_txt)
        return

    def printf_msg(self, format, *args):
        if self.Event_OnTxtMessage is not None:
            try:
                self.Event_OnTxtMessage(format % args)
            except:
                pass

        if not self.Quiet:
            txt = format % args
            if len(txt) == 0 or txt[len(txt) - 1] != '\n':
                txt += ' '
            Msg.Print(txt)
        return

    def SetIndent(self, val):
        self.IndentLevel = val

    def Indent(self, val):
        self.IndentLevel += val
        if self.IndentLevel < 0:
            self.IndentLevel = 0

    def Print(self, txt, indent=False):
        il = 0
        if type(indent) in IntTypes:
            il = indent
        elif indent == True:
            il = self.IndentLevel
        if il > 0:
            txt = ' ' * il + str(txt)
        else:
            txt = str(txt)
        self.printf_msg('%s', txt)

    def Printn(self, txt, indent=False):
        self.Print('%s\n' % str(txt), indent=indent)

    def Printi(self, txt):
        self.Print('%s' % str(txt), indent=True)

    def Printin(self, txt):
        self.Printn('%s' % str(txt), indent=True)

    def PrintResult(self, dev, sr=None):
        if sr is not None:
            if not dev.Error and sr.Error:
                dev.Error = (
                 sr.Error + ERR_SrOffset, sr.GetErrorString())
        if self.IsBroadcast:
            prefix = _('[%d] ') % dev.NodeId
        else:
            prefix = ''
        if dev.Error:
            if type(dev.Error) is tuple:
                self.Printin(prefix + _('ERROR %d: %s') % dev.Error)
            else:
                self.Printin(prefix + _('ERROR %d') % dev.Error)
        else:
            self.Printin(prefix + _('OK'))
        return

    def PrintResults(self):
        if self.IsBroadcast:
            self.Print('\n')
            self.SetIndent(3)
        for dev in self.Devices:
            self.PrintResult(dev)

        if self.IsBroadcast:
            self.SetIndent(0)

    def VersionToString32(self, ver, rel=0):
        if rel:
            txt = '%X.%02X.%02X.%02X_%04X' % (ver >> 24 & 255, ver >> 16 & 255, ver >> 8 & 255, ver & 255, rel)
        else:
            txt = '%X.%02X.%02X.%02X' % (ver >> 24 & 255, ver >> 16 & 255, ver >> 8 & 255, ver & 255)
        return txt

    def SdoWr(self, index, subindex, value, timeout=65535):
        try:
            if self.Interface == 200:
                Usb.SdoWr(self.NodeId, index, subindex, value, timeout)
            else:
                Can.SdoWr(self.NodeId, index, subindex, value, timeout)
        except:
            exc_type, exc_value, exc_traceback = sys.exc_info()
            raise exc_value

    def SdoRd(self, index, subindex, timeout=65535):
        try:
            if self.Interface == 200:
                val = Usb.SdoRd(self.NodeId, index, subindex, timeout)
                return val
            else:
                return Can.SdoRd(self.NodeId, index, subindex, timeout)

        except:
            exc_type, exc_value, exc_traceback = sys.exc_info()
            raise exc_value

    def PdoWr(self, cob_id, dat):
        try:
            if self.Interface == 200:
                err = 0
                if ComServerAppCode == 131073:
                    if ComServerAppVersion < 41418752:
                        err = ERR_BadAppComServerVersion
                else:
                    err = ERR_AppComServerNotSupported
                if not err:
                    Usb.PdoWr(cob_id, dat)
            elif self.UseSdoOnly:
                if len(dat) < 8:
                    dat += [0] * (8 - len(dat))
                val = dat[3] << 24 | dat[2] << 16 | dat[1] << 8 | dat[0] << 0
                self.SdoWr(8200, 22, val)
                val = dat[7] << 24 | dat[6] << 16 | dat[5] << 8 | dat[4] << 0
                self.SdoWr(8200, 22, val)
            else:
                Can.PdoWr(cob_id, dat)
        except Exception as exc:
            exc_type, exc_value, exc_traceback = sys.exc_info()
            self.SetError(err=ERR_TransmitError, txt=str(exc_value))
            if self.Device is not None:
                self.Device.Error = self.GetError()
            raise exc_value

        return

    def IsDevPresent(self):
        fw_rel = 0
        try:
            vendor_id = self.SdoRd(4120, 1)
            cop_ver = self.SdoRd(4120, 3)
            return (
             1, vendor_id, cop_ver, fw_rel)
        except:
            try:
                dev_prof = self.SdoRd(12321, 0)
                if dev_prof == 17:
                    vh = self.SdoRd(12323, 0)
                    vl = self.SdoRd(12323, 1)
                    self.CanBaudrate = self.SdoRd(12341, 0)
                    return (
                     2, 0, vh << 16 | vl, fw_rel)
                if dev_prof == 18:
                    vh = self.SdoRd(12323, 0)
                    vl = self.SdoRd(12323, 1)
                    ver = vh << 16 | vl
                    if ver >= 16842757:
                        self.HaveCop2000 = True
                    return (
                     2, 0, ver, fw_rel)
                return (False, 0, 0, 0)
            except:
                return (
                 False, 0, 0, 0)

    def IsDsaPresent(self):
        dsa_ver = 0
        fw_rel = 0
        dsa_present = False
        try:
            dev_prof = self.SdoRd(12321, 0)
            if dev_prof == 1:
                dsa_present = True
                dsa_ver = self.SdoRd(12323, 0) << 16 | self.SdoRd(12323, 1)
                try:
                    fw_rel = int(self.SdoRd(12323, 2) & 4294967295)
                except:
                    pass

        except:
            pass

        return (
         dsa_present, dsa_ver, fw_rel)

    def WrEn(self):
        self.SdoWr(8200, 1, self.WREN, timeout=50)

    def Cmd(self, cmd):
        self.SdoWr(8200, 2, self.CMD_mc)
        self.SdoWr(8200, 2, cmd)

    def PrintData(self, addr, size):
        self.SdoWr(8200, 3, addr)
        self.Printn('Addr = 0x%04X' % self.SdoRd(8200, 3))
        for i in range(0, size):
            self.Printn('0x%02X' % self.SdoRd(8200, 6))

    def CpuReset(self, delay_ms=150):
        try:
            self.SdoWr(8201, 3, delay_ms)
            self.SdoWr(8201, 1, 1852142199)
            self.SdoWr(8201, 2, 39321, timeout=50)
        except:
            pass

    def StartApp(self):
        self.Cmd(self.CMD_StartApp)

    def Reset(self):
        self.Cmd(self.CMD_Reset)

    def Addr(self, addr):
        self.SdoWr(8200, 3, addr)

    def Prg8(self, dat):
        self.SdoWr(8200, 4, dat)

    def Prg16(self, dat):
        self.SdoWr(8200, 5, dat)

    def Prg32(self, dat):
        self.SdoWr(8200, 6, dat)

    def PrgBuf(self):
        self.SdoWr(8200, 7, 0, timeout=1000)

    def PrgString(self, s):
        for c in s:
            self.Prg8(ord(c))

    def BufCrc(self):
        return self.SdoRd(8200, 24) & 4294967295

    def Status(self):
        return self.SdoRd(8200, 9, timeout=1000)

    def ProfileBootLoader(self):
        return self.SdoRd(8200, 10)

    def VersionBootLoader(self):
        return self.SdoRd(8200, 12, 50)

    def ReleaseBootLoader(self):
        return self.SdoRd(8200, 32, 50)

    def VersionBootLoaderStr(self):
        v = self.SdoRd(8200, 12)
        return '%X.%02X.%02X.%02X' % (v >> 24 & 255, v >> 16 & 255, v >> 8 & 255, v & 255)

    def CpuId(self):
        try:
            cid = self.SdoRd(8200, 17)
        except:
            cid = 16777984

        if cid == 0:
            cid = 16777984
        return cid

    def PartId(self):
        try:
            return self.SdoRd(8200, 18)
        except:
            return 0

    def InitCpuData(self):
        self.BlCode = self.SdoRd(8200, 13)
        if self.BlCode <= 7:
            self.IsBl8k = self.BlCode & 65535 == 1
            self.IsBl16k = self.BlCode & 65535 == 2
            self.IsBl10k = self.BlCode & 65535 == 3
            self.IsBl10k_FE = self.BlCode & 65535 == 4
            self.IsBl8k_0E = self.BlCode & 65535 == 5
            self.IsBl10k_0E = self.BlCode & 65535 == 6
            self.IsBl18k_FE = self.BlCode & 65535 == 7
            if self.IsBl8k:
                self.BlSize = 8192
                self.AppResetVector = 57312
            elif self.IsBl16k:
                self.BlSize = 16384
                self.AppResetVector = 32736
            elif self.IsBl10k_FE:
                self.BlSize = 2048
                self.BlBankedPage = 254
                self.BlBankedSize = 8192
                self.AppResetVector = 63456
            elif self.IsBl8k_0E:
                self.BlSize = 2048
                self.BlBankedPage = 14
                self.BlBankedSize = 6144
                self.AppResetVector = 63456
            elif self.IsBl10k_0E:
                self.BlSize = 2048
                self.BlBankedPage = 14
                self.BlBankedSize = 8192
                self.AppResetVector = 63456
            elif self.IsBl18k_FE:
                self.BlSize = 2048
                self.BlBankedPage = 254
                self.BlBankedSize = 16384
                self.AppResetVector = 63456
            else:
                self.BlSize = 4096
                self.AppResetVector = 61408
        else:
            self.Printn(_('ERROR: Bootloader (BlCode=%02Xh) is not supported. Please update the mcPyLib or mPLC.') % (self.BlCode,))
            self.SetError(ERR_BadBlCode)
        if self.McCpuId == 16777984:
            self.FlashPages = [
             56, 57, 58, 59, 60, 61, 62, 63]
            self.FlashSectorSize = 512
        elif self.McCpuId == 16777729:
            self.FlashPages = [
             60, 61, 62, 63]
            self.FlashSectorSize = 1024
        elif self.McCpuId == 16777985:
            self.FlashPages = [
             56, 57, 58, 59, 60, 61, 62, 63]
            self.FlashSectorSize = 1024
        elif self.McCpuId == 16779778:
            self.FlashPages = [
             10, 11, 12, 13, 14, 15]
            self.FlashSectorSize = 512
            self.FlashSegmentSize = 8
        elif self.McCpuId == 16779779:
            self.FlashPages = [
             8, 9, 10, 11, 12, 13, 14, 15]
            self.FlashSectorSize = 512
            self.FlashSegmentSize = 8
        elif self.McCpuId == 16778240:
            self.FlashPages = [
             48, 49, 50, 51, 52, 53, 54, 55,
             56, 57, 58, 59, 60, 61, 62, 63]
            self.FlashSectorSize = 512
        elif self.McCpuId == 16843776:
            self.FlashPages = list(range(224, 232)) + list(range(248, 256))
            self.FlashSectorSize = 1024
        elif self.McCpuId == 16844032:
            self.FlashPages = list(range(224, 256))
            self.FlashSectorSize = 1024
        elif self.McCpuId == 16847616:
            self.FlashPages = list(range(224, 228)) + list(range(252, 256))
            self.FlashSectorSize = 1024
            self.FlashSegmentSize = 8
        elif self.McCpuId == 16847872:
            self.FlashPages = list(range(224, 232)) + list(range(248, 256))
            self.FlashSectorSize = 1024
            self.FlashSegmentSize = 8
        elif self.McCpuId == 16848128:
            self.FlashPages = list(range(224, 232)) + list(range(240, 256))
            self.FlashSectorSize = 1024
            self.FlashSegmentSize = 8
        elif self.McCpuId == 16848384:
            self.FlashPages = list(range(224, 256))
            self.FlashSectorSize = 1024
            self.FlashSegmentSize = 8
        elif self.McCpuId == 16848640:
            self.FlashPages = list(range(208, 256))
            self.FlashSectorSize = 1024
            self.FlashSegmentSize = 8
        elif self.McCpuId == 16848896:
            self.FlashPages = list(range(192, 256))
            self.FlashSectorSize = 1024
            self.FlashSegmentSize = 8
        elif self.McCpuId == CPUID_LPC2468:
            self.FlashSectors = list(range(3, 28))
            self.FlashSectorSize = 256
            self.FlashSegmentSize = 256
        else:
            self.FlashPages = []
            self.FlashSectors = []
            self.FlashSectorSize = 512
            self.Printn(_('ERROR: CPU is not supported. Please update the mcPyLib or mPLC.'))
            self.SetError(ERR_CpuNotSupported)
            if self.IsBroadcast:
                return
            return self.GetError()
        if self.McCpuId & 268431360 == 16846848 or self.McCpuId & 268435200 == 16779776:
            if self.BlProfile != 2:
                self.Printn(_('ERROR: Bad profile of the bootloader for this CPU.'))
                self.SetError(ERR_BadBlProfile)
                return self.GetError()
        if self.IsBroadcast:
            return
        else:
            return self.GetError()
            return

    def DeleteApplication(self):
        self.SdoWr(8201, 1, 1852142199)
        self.SdoWr(8201, 2, 39319)
        self.SdoWr(8201, 1, 1852142199)
        self.SdoWr(8201, 2, 39320)

    def UnvalidApplication(self):
        self.Cmd(self.CMD_FlashErase)
        self.SdoWr(8200, 3, 16384)
        self.SdoWr(8200, 6, 0)
        self.SdoWr(8200, 3, self.AppResetVector)
        self.SdoWr(8200, 6, 0)

    def ValidApplication(self):
        if self.BlProfile == 2:
            sign_str = 'dPmc Copyright(C) 1997-%s miControl(R). All rights reserved. Author: dariusz Parma <dp@miControl.de> ' % util.GetYearStampStr()
            self.Addr(16384)
            self.SdoWr(8200, 21, 0)
            buf = [
             255] * 8
            i = 0
            for c in sign_str:
                buf[i] = ord(c)
                i += 1
                if i == 8:
                    self.PdoWr(self.PdoCobId, buf)
                    i = 0

            if i:
                self.PdoWr(self.PdoCobId, buf)
            self.PrgBuf()
            status = self.Status()
            if status & 255:
                self.SetError(ERR_ErrorAtProgramming)
        else:
            self.Addr(16388)
            self.PrgString(' Copyright(C) 1997-%s miControl(R). All rights reserved. Author: dariusz Parma <dp@miControl.de> ' % util.GetYearStampStr())
            self.Addr(16384)
            self.Prg32(1668108388)

    def Erasing_LPC24XX(self):
        self.LastEraseProgress = -1
        sectors_count = len(self.FlashSectors)
        cnt = 0
        if not DBG_SIMULATION:
            self.Cmd(self.CMD_FlashErase)
        for s in self.FlashSectors:
            if DBG_SIMULATION:
                print('DBG: Erasing sector = %d' % s)
            else:
                self.SdoWr(8200, 3, s)
                self.SdoWr(8200, 4, 0, timeout=1000)
            cnt += 1
            if self.Event_OnSectorErased is not None:
                progress_oo = float(cnt) / float(sectors_count) * 100.0
                self.Event_OnSectorErased(progress_oo)

        return

    def Erasing_9s12(self):
        for dev in self.Devices:
            if self.SetDeviceData(dev):
                try:
                    self.UnvalidApplication()
                except:
                    self.CheckException()

                self.GetDeviceData(dev)

        self.LastEraseProgress = -1
        pages = self.FlashPages
        sector_size = self.FlashSectorSize
        sectors = 16384 // sector_size * len(pages)
        cnt = 0
        for dev in self.Devices:
            if self.SetDeviceData(dev):
                try:
                    self.Cmd(self.CMD_FlashErase)
                except:
                    self.CheckException()

                self.GetDeviceData(dev)

        for dev in self.Devices:
            if self.SetDeviceData(dev):
                self.Ok = True
                self.WaitForResponse = False
            else:
                self.Ok = False
            self.GetDeviceData(dev)

        wait_time = 0.4
        for p in pages:
            for dev in self.Devices:
                if self.SetDeviceData(dev):
                    try:
                        if not self.IsError():
                            ts = time.time()
                            while 1:
                                if time.time() - ts > wait_time:
                                    self.SetError(ERR_EraseError)
                                    break
                                try:
                                    self.Status()
                                    break
                                except:
                                    time.sleep(0.01)

                            if not self.IsError():
                                self.SdoWr(8200, 3, (p << 16) + 32768)
                    except:
                        self.CheckException()

                    self.GetDeviceData(dev)

            for s in range(0, 16384 // sector_size):
                do_erase = True
                if p == pages[len(pages) - 1] and s >= 16384 // sector_size - self.BlSize // sector_size:
                    do_erase = False
                if self.BlBankedPage is not None:
                    if p == self.BlBankedPage and s >= 16384 // sector_size - self.BlBankedSize // sector_size:
                        do_erase = False
                for dev in self.Devices:
                    if self.SetDeviceData(dev):
                        try:
                            if self.WaitForResponse:
                                self.WaitForResponse = False
                                ts = time.time()
                                while 1:
                                    if time.time() - ts > wait_time:
                                        self.SetError(ERR_EraseError)
                                        break
                                    try:
                                        self.Status()
                                        break
                                    except:
                                        time.sleep(0.1)

                            if not self.IsError():
                                if do_erase:
                                    if self.IsBroadcast:
                                        try:
                                            self.WaitForResponse = True
                                            self.SdoWr(8200, 6, 0, timeout=0)
                                        except:
                                            pass

                                    else:
                                        self.SdoWr(8200, 6, 0)
                                elif self.IsBroadcast:
                                    try:
                                        self.WaitForResponse = True
                                        self.SdoWr(8200, 3, self.SdoRd(8200, 3) + sector_size, timeout=0)
                                    except:
                                        pass

                                else:
                                    self.SdoWr(8200, 3, self.SdoRd(8200, 3) + sector_size)
                        except:
                            self.CheckException()

                        self.GetDeviceData(dev)

                cnt += 1
                if self.Event_OnSectorErased is not None:
                    progress_oo = 0.0
                    if self.RecordsCount != 0:
                        progress_oo = float(cnt) / float(sectors) * 100.0
                    else:
                        progress_oo = 0.0
                    self.Event_OnSectorErased(progress_oo)

        return

    def Erasing(self):
        if self.McCpuId & 4294901760 == CPUID_LPC2468 & 4294901760:
            self.Erasing_LPC24XX()
        else:
            self.Erasing_9s12()

    def OnTxtMessage(self, txt):
        pass

    def OnSectorErased(self, progress_oo):
        progress_oo = int(progress_oo)
        if self.LastEraseProgress != progress_oo:
            if self.IsBroadcast:
                self.Print('\r' + _('[all] Erasing: %d%%') % int(progress_oo))
            else:
                self.Print('\r' + _('Erasing: %d%%') % int(progress_oo))
            self.LastEraseProgress = progress_oo

    def OnRecordProgrammed(self, progress_oo):
        progress_oo = int(progress_oo)
        if self.LastProgrammingProgress != progress_oo:
            if self.IsBroadcast:
                if self.BlProfile == 2:
                    self.Print('\r' + _('[all] Programming: %d%%') % progress_oo)
                else:
                    self.Print('\r' + _('[%d] Programming: %d%%') % (self.NodeId, progress_oo))
            else:
                self.Print('\r' + _('Programming: %d%%') % progress_oo)
            self.LastProgrammingProgress = progress_oo

    def PrgRecord(self, rec):
        addr = rec[0]
        dat = rec[1]
        l = len(dat)
        if l == 0:
            return 0
        else:
            self.Addr(addr)
            l4 = l // 4
            l2 = l % 4 // 2
            l1 = l % 4 % 2
            try:
                di = 0
                for i in range(0, l4):
                    d32 = 0
                    for j in range(0, 4):
                        d32 = d32 | dat[di] << j * 8
                        di = di + 1

                    self.Prg32(d32)

                for i in range(0, l2):
                    d16 = 0
                    for j in range(0, 2):
                        d16 = d16 | dat[di] << j * 8
                        di = di + 1

                    self.Prg16(d16)

                for i in range(0, l1):
                    self.Prg8(dat[di])
                    di = di + 1

                self.RecordCnt += 1
                try:
                    if self.Event_OnRecordProgrammed is not None:
                        progress_oo = 0.0
                        if self.RecordsCount != 0:
                            progress_oo = float(self.RecordCnt) / float(self.RecordsCount) * 100.0
                        else:
                            progress_oo = 0.0
                        self.Event_OnRecordProgrammed(progress_oo)
                except:
                    pass

            except:
                return -1

            return 0

    def AllocPagesBuf(self, pages):
        self.PagesBuf = []
        self.PagesBuf.append(PageBuf(0, 16384))
        self.PagesBuf.append(PageBuf(1, 49152))
        for p in pages:
            self.PagesBuf.append(PageBuf(p, 32768))

    def LoadRecordToPagesBuf(self, rec):
        try:
            addr = rec[0]
            dat = rec[1]
            l = len(dat)
            page = addr >> 16 & 255
            addr = addr & 65535
            if l == 0:
                return 0
            if page == 0:
                if addr >= 16384 and addr <= 32767:
                    a = addr - 16384
                    self.PagesBuf[0].Data[a:(a + l)] = dat
                    self.PagesBuf[0].HaveData = True
                elif addr >= 49152 and addr <= 65535:
                    a = addr - 49152
                    self.PagesBuf[1].Data[a:(a + l)] = dat
                    self.PagesBuf[1].HaveData = True
                else:
                    self.SetError(ERR_UnvalidCommonAddress)
            else:
                page_ok = False
                for p in self.PagesBuf:
                    if p.Page == page:
                        page_ok = True
                        if addr >= 32768 and addr <= 49151:
                            a = addr - 32768
                            p.Data[a:(a + l)] = dat
                            p.HaveData = True
                        else:
                            self.SetError(ERR_UnvalidBankedAddress)
                        break

                if not page_ok:
                    self.SetError(ERR_UnvalidPage)
        except:
            self.InternalError()

        return self.GetError()

    def Debug_WritePagesBuf_to_File(self):
        fo = open('results.txt', 'w')
        for p in self.PagesBuf:
            fo.write('\n\nPage     = %02Xh\n' % p.Page)
            fo.write('Addr     = %04Xh\n' % p.Addr)
            fo.write('HaveData = %04Xh\n' % p.HaveData)
            fo.write('Data = ...\n')
            i = 0
            fo.write('%04X: ' % i)
            for d in p.Data:
                fo.write('%02X ' % d)
                i += 1
                if i % 16 == 0:
                    fo.write('\n%04X: ' % i)

        fo.close()

    def ProgrammingPagesBuf(self):
        for dev in self.Devices:
            if self.SetDeviceData(dev):
                try:
                    if not self.IsError():
                        self.SdoWr(8200, 20, self.PdoCobId)
                except:
                    self.CheckException()

                self.GetDeviceData(dev)

        data_len = 0
        programmed_data_cnt = 0
        for p in self.PagesBuf:
            if p.HaveData:
                data_len += len(p.Data)

        for p in self.PagesBuf:
            if p.HaveData:
                if p.Page in (0, 1):
                    addr = p.Addr
                else:
                    addr = p.Page << 16 | p.Addr
                for dev in self.Devices:
                    if self.SetDeviceData(dev):
                        try:
                            if not self.IsError():
                                self.Addr(addr)
                        except:
                            self.CheckException()

                        self.GetDeviceData(dev)

                sectors = len(p.Data) // self.FlashSectorSize
                for s in range(0, sectors):
                    if p.Page == 1:
                        if s * self.FlashSectorSize >= 16384 - self.BlSize:
                            break
                    elif p.Page == self.BlBankedPage:
                        if s * self.FlashSectorSize >= 16384 - self.BlBankedSize:
                            break
                    sector_dat = p.Data[s * self.FlashSectorSize:s * self.FlashSectorSize + self.FlashSectorSize]
                    programmed_data_cnt += len(sector_dat)
                    for dev in self.Devices:
                        if self.SetDeviceData(dev):
                            try:
                                self.SdoWr(8200, 21, 0)
                            except:
                                self.CheckException()

                            self.GetDeviceData(dev)

                    for i in range(0, self.FlashSectorSize // 8):
                        self.PdoWr(self.PdoCobId, sector_dat[i * 8:i * 8 + 8])

                    dat_crc = BufCRC32(sector_dat, 0, inverse=False)
                    self.DatCrc = dat_crc
                    for dev in self.Devices:
                        if self.SetDeviceData(dev):
                            try:
                                buf_crc = self.BufCrc()
                                if dat_crc == buf_crc:
                                    self.PrgBuf()
                                    status = self.Status()
                                    if status & 255:
                                        self.SetError(err=ERR_ErrorAtProgramming, txt=_('Programming error: Page=%02Xh Addr=%04Xh') % (p.Page, p.Addr))
                                        break
                                else:
                                    self.SetError(err=ERR_BufCRC32Error, txt=_('ERROR: Transmission CRC-error'))
                                    break
                            except:
                                self.CheckException()

                            self.GetDeviceData(dev)

                    try:
                        if self.Event_OnRecordProgrammed is not None:
                            if data_len != 0:
                                progress_oo = float(programmed_data_cnt) / data_len * 100
                                if progress_oo > 100.0:
                                    progress_oo = 100.0
                            else:
                                progress_oo = 0.0
                            self.Event_OnRecordProgrammed(progress_oo)
                    except:
                        pass

        return self.GetError()

    def Programming_LPC24XX(self):
        self.LastProgrammingProgress = -1
        if self.FwBinData is None:
            return self.GetError()
        else:
            data_len = len(self.FwBinData)
            if data_len == 0:
                return self.GetError()
            self.Cmd(self.CMD_FlashProgram)
            self.SdoWr(8200, 3, 12800)
            self.SdoWr(8200, 20, self.PdoCobId)
            self.SdoWr(8200, 21, 0)
            if self.BlVersion >= 65542:
                over_pdo_transfer = True
            else:
                over_pdo_transfer = False
            if over_pdo_transfer:
                cnt = 0
                segments = data_len // self.FlashSegmentSize + 1
                if data_len % self.FlashSegmentSize != 0:
                    self.FwBinData = self.FwBinData + bytes([255]) * (segments * self.FlashSegmentSize - data_len)
                    data_len = len(self.FwBinData)
                for s in range(0, segments):
                    segment_dat = []
                    for c in self.FwBinData[s * self.FlashSegmentSize:s * self.FlashSegmentSize + self.FlashSegmentSize]:
                        segment_dat.append(c if isinstance(c, int) else ord(c))

                    cnt += len(segment_dat)
                    self.SdoWr(8200, 21, 0)
                    for i in range(0, self.FlashSegmentSize // 8):
                        self.PdoWr(self.PdoCobId, segment_dat[i * 8:i * 8 + 8])

                    dat_crc = BufCRC32(segment_dat, 0, inverse=True)
                    self.DatCrc = dat_crc
                    buf_crc = self.BufCrc()
                    if dat_crc == buf_crc:
                        self.PrgBuf()
                        status = self.Status()
                        if status & 255:
                            self.SetError(err=ERR_ErrorAtProgramming, txt=_('Programming error'))
                            break
                    else:
                        self.SetError(err=ERR_BufCRC32Error, txt=_('Transmission CRC-error'))
                        break
                    try:
                        if self.Event_OnRecordProgrammed is not None:
                            if data_len != 0:
                                progress_oo = float(cnt) / data_len * 100
                                if progress_oo > 100.0:
                                    progress_oo = 100.0
                            else:
                                progress_oo = 0.0
                            self.Event_OnRecordProgrammed(progress_oo)
                    except:
                        pass

                    if self.IsError():
                        break

            else:
                i = 0
                j = 0
                dat = 0
                c = 0
                cnt = 0
                for b in self.FwBinData:
                    cnt += 1
                    if not DBG_SIMULATION:
                        if cnt != data_len:
                            if i == 0:
                                dat = b if isinstance(b, int) else ord(b)
                            elif i == 1:
                                dat = dat | (b if isinstance(b, int) else ord(b)) << 8
                            elif i == 2:
                                dat = dat | (b if isinstance(b, int) else ord(b)) << 16
                            elif i == 3:
                                dat = dat | (b if isinstance(b, int) else ord(b)) << 24
                                self.SdoWr(8200, 22, dat)
                                i = -1
                                j += 1
                                if j == 256 // 4:
                                    self.SdoWr(8200, 4, 0, timeout=1000)
                                    self.SdoWr(8200, 21, 0)
                                    status = self.Status()
                                    if status & 255:
                                        self.SetError(ERR_ErrorAtProgramming)
                                    j = 0
                            i += 1
                            c += 1
                        elif j != 0:
                            for k in range(0, self.FlashSegmentSize // 4 - j):
                                self.SdoWr(8200, 22, 4294967295)

                            self.SdoWr(8200, 4, 0, timeout=1000)
                            self.SdoWr(8200, 21, 0)
                            status = self.Status()
                            if status & 255:
                                self.SetError(ERR_ErrorAtProgramming)
                        break
                    try:
                        if self.Event_OnRecordProgrammed is not None:
                            if data_len != 0:
                                progress_oo = float(cnt) / data_len * 100
                                if progress_oo > 100.0:
                                    progress_oo = 100.0
                            else:
                                progress_oo = 0.0
                            self.Event_OnRecordProgrammed(progress_oo)
                    except:
                        pass

                    if self.IsError():
                        break

            if not self.IsError():
                if not DBG_SIMULATION:
                    self.SdoWr(8200, 3, 12288)
                    self.SdoWr(8200, 21, 0)
                    self.SdoWr(8200, 22, 1682992483)
                    for k in range(0, self.FlashSegmentSize // 4 - 1):
                        self.SdoWr(8200, 22, 4294967295)

                    self.SdoWr(8200, 4, 0, timeout=1000)
                    status = self.Status()
                    if status & 255:
                        self.SetError(ERR_ErrorAtProgramming)
                try:
                    if self.Event_OnRecordProgrammed is not None:
                        self.Event_OnRecordProgrammed(100.0)
                except:
                    pass

            if self.IsBroadcast:
                return
            return self.GetError()
            return

    def Programming_9s12(self, sr):
        self.LastProgrammingProgress = -1
        for dev in self.Devices:
            if self.SetDeviceData(dev):
                try:
                    self.Cmd(self.CMD_FlashProgram)
                except:
                    self.CheckException()

                self.GetDeviceData(dev)

        if self.BlProfile == 2:
            self.AllocPagesBuf(self.FlashPages)
            if self.IsBroadcast:
                self.ClearError()
            sr.ProcessRecords(self.LoadRecordToPagesBuf)
            if not sr.Error:
                self.ProgrammingPagesBuf()
        else:
            sr.ProcessRecords(self.PrgRecord)
        if not sr.Error:
            for dev in self.Devices:
                if self.SetDeviceData(dev):
                    self.ValidApplication()
                    try:
                        if self.Event_OnRecordProgrammed is not None:
                            self.Event_OnRecordProgrammed(100.0)
                    except:
                        pass

                    self.GetDeviceData(dev)

        if not self.IsError() and sr.Error:
            self.SetError(sr.Error + ERR_SrOffset)
        return

    def Programming(self, sr):
        if self.McCpuId & 4294901760 == CPUID_LPC2468 & 4294901760:
            self.Programming_LPC24XX()
        else:
            self.Programming_9s12(sr)

    def Wait4Application(self, dev_present):
        self.NodeId = self.AppNodeId
        if not self.IsBroadcast:
            if dev_present == 2:
                time.sleep(1.5)
            else:
                time.sleep(1.0)
        ok = False
        ts = pyx.clock()
        while pyx.clock() - ts < self.Timeout_Wait4Application and not ok:
            try:
                a = self.SdoRd(4096, 0, timeout=200)
                a = self.SdoRd(4097, 0, timeout=200)
                ok = True
            except:
                try:
                    dev_prof = self.SdoRd(12321, 0)
                    dev_prof = self.SdoRd(12321, 0)
                    if dev_prof == 17 and self.CanBaudrate is not None:
                        self.SdoWr(12336, 4, 0)
                        self.SdoWr(12341, 0, self.CanBaudrate)
                        self.SdoWr(12336, 4, 1)
                    ok = True
                except:
                    pass

            time.sleep(0.1)

        return ok

    def StopMpu(self):
        try:
            mpu_ver = self.SdoRd(20515, 0)
            if mpu_ver:
                mpu_status = self.SdoRd(20482, 0)
                if mpu_status & 1:
                    self.Print(_('Stopping MPU...'))
                    self.SdoWr(20480, 0, 3)
                    self.Printn(_('OK'))
        except:
            pass

    def ClearMpu(self):
        try:
            mpu_ver = self.SdoRd(20515, 0)
            if mpu_ver:
                self.SdoWr(20480, 0, 131, timeout=500)
        except:
            pass

    def CheckException(self):
        try:
            status = self.Status()
            if status & self.STATUS_EraseError:
                self.SetError(err=ERR_EraseError, txt=_('Erasing error'))
            elif status & self.STATUS_VerifyError:
                self.SetError(err=ERR_VerifyError, txt=_('Verify error'))
            elif status & self.STATUS_PrgError:
                self.SetError(err=ERR_ProgrammingError, txt=_('Programming error'))
            elif status & self.STATUS_CmdError:
                self.SetError(err=ERR_CommandError, txt=_('Bootloader command error'))
            else:
                self.InternalError()
        except Exception as e:
            self.SetError(err=ERR_CommunicationError, txt=_('Exception [%s]') % str(e))

    def AdjustWhitespaces(self):
        if self.IsBroadcast:
            whitespace_len = 1
            exec('whitespace_len = len("(node id: %d) " % self.NodeId)')
            whitespace = whitespace_len * ' '
        else:
            whitespace = ''
        return whitespace

    def IsAnyDeviceOk(self):
        ok = False
        for dev in self.Devices:
            if not dev.Error:
                ok = True
                break

        return ok

    def GetBluErrorTxt(self, err):
        err_txt = [
         (
          0, _('OK')),
         (
          -10, _('Bad BluData magic number')),
         (
          -11, _('Bad BluData structure version')),
         (
          -12, _('Bad BluData CRC')),
         (
          -13, _('Bad password')),
         (
          -20, _('Not armed for saving')),
         (
          -21, _('BluData erase error')),
         (
          -22, _('BluData save error')),
         (
          -23, _('BluData verify error')),
         (
          -30, _('Firmware not installed')),
         (
          -40, _('Bad DevIdent magic number')),
         (
          -41, _('Bad DevIdent structure version')),
         (
          -42, _('Bad DevIdent-CpuId')),
         (
          -43, _('Bad DevIdent-DevCode')),
         (
          -44, _('Bad DevIdent-DevSubCode')),
         (
          -45, _('Bad DevIdent-DevRevision')),
         (
          -46, _('Bad DevIdent-DevSubRevision')),
         (
          -47, _('Bad DevIdent-SwVersion')),
         (
          -48, _('Bad DevIdent-MinSwVersion')),
         (
          -49, _('Bad DevIdent-DevCustomerCode')),
         (
          -50, _('Bad DevIdent-DevCustomerSwOption')),
         (
          -51, _('Bad DevIdent-DevCustomerHwOption')),
         (
          -52, _('Bad DevIdent-DevFunction')),
         (
          -53, _('Bad DevIdent-Reserve0')),
         (
          -54, _('Bad DevIdent-Reserve1')),
         (
          -90, _('FATAL-ERROR: bad BluData size'))]
        txt = _('ERROR %d') % err
        for et in err_txt:
            if et[0] == err:
                txt = et[1]
                break

        return txt

    def DownloadFirmware(self, fname, auto=True, delete_app=True, get_version_only=False, quiet=False, expand=False, start_app=True, unvalidate_pars=True):
        sr = None
        self.Quiet = quiet
        self.SetIndent(0)
        self.Printn('\n[ mcFirmwareLoader ]  Version %s\n' % ('%X.%02X.%02X.%02X' % self.Version))
        if get_version_only:
            delete_app = False
        self.ClearError()
        self.FwBinData = None
        self.BootloaderActive = False
        if not get_version_only:
            root, ext = os.path.splitext(fname)
            if ext.lower() == '.bin':
                try:
                    f = open(fname, 'rb')
                    try:
                        self.FwBinData = f.read()
                    except:
                        self.Printn(_('ERROR: File read error (File="%s")') % fname)
                        self.SetError(ERR_FileReadError)

                    try:
                        f.close()
                    except:
                        pass

                except:
                    self.Printn(_('ERROR: Cannot open the file (File="%s")') % fname)
                    self.SetError(ERR_CannotOpenFile)

            elif ext.lower() == '.sx':
                sr = SRecord()
                err = sr.Open(fname)
                self.RecordsCount = sr.RecordsCount
                if err:
                    sr.Close()
                    self.Printn(_('ERROR: %s') % sr.GetErrorString())
                    self.SetError(sr.Error + ERR_SrOffset)
            else:
                self.Printn(_('ERROR: Format of file not supported (File="%s")') % fname)
                self.SetError(ERR_FileFormatNotSupported)
        else:
            err = 0
        if self.IsError():
            if self.IsBroadcast:
                return_value = []
                for dev in self.Devices:
                    return_value.append(self.GetError())

            else:
                return_value = self.GetError()
            return return_value
        for dev in self.Devices:
            self.SetDeviceData(dev)
            if self.IsBroadcast:
                self.Printn(_('[%d] Device:') % self.NodeId)
                self.SetIndent(3)
            else:
                self.SetIndent(0)
            try:
                if auto:
                    dev.DevPresent, vendor_id, dev.CopVer, dev.FwRel = self.IsDevPresent()
                    if dev.DevPresent:
                        dev.DsaPresent, dev.DsaVer, dev.FwRel = self.IsDsaPresent()
                        if dev.DsaPresent:
                            self.SdoWr(12292, 0, 0)
                        delay = 0.0
                        self.StopMpu()
                        if (dev.CopVer >= 23658545 or vendor_id == VENDOR_ID_Baumueller or self.HaveCop2000) and delete_app:
                            self.Printi(_('Deleting application...'))
                            self.DeleteApplication()
                            self.Printn(_('OK'))
                            delay = 0.25
                        self.Printi(_('Reseting CPU...'))
                        self.CpuReset()
                        self.Printn(_('OK'))
                        time.sleep(delay)
            except:
                self.CheckException()

            self.Printi(_('Waiting for bootloader...'))
            self.BootloaderActive = True
            self.NodeId = self.BlNodeId
            self.Ok = False
            ts = pyx.clock()
            while pyx.clock() - ts < self.Timeout_Wait4Bootloader:
                try:
                    self.WrEn()
                    self.VersionBootLoader()
                    time.sleep(0.05)
                    self.Ok = True
                    break
                except:
                    time.sleep(0.05)

            if self.Ok:
                self.Printn(_('OK'))
                try:
                    self.BlProfile = self.ProfileBootLoader()
                except:
                    self.BlProfile = 0

                try:
                    self.BlVersion = self.VersionBootLoader()
                except:
                    self.BlVersion = 0

                try:
                    self.BlRelease = self.ReleaseBootLoader()
                except:
                    self.BlRelease = 0

                try:
                    self.Cmd(self.CMD_bl)
                    self.Indent(3)
                    self.Printin(_('Bootloader version: %s') % self.VersionToString32(self.BlVersion, self.BlRelease))
                    if expand:
                        self.Printin(_('Bootloader profile: %04X') % self.BlProfile)
                    try:
                        blu_dev_code = self.SdoRd(8202, 32)
                        self.HaveBlu = True
                    except:
                        blu_dev_code = None
                        self.HaveBlu = False

                    if self.HaveBlu:
                        blu_status = self.SdoRd(8202, 1)
                        blu_error = self.SdoRd(8202, 2)
                        blu_dev_subcode = self.SdoRd(8202, 33)
                        blu_dev_revision = self.SdoRd(8202, 34)
                        blu_dev_subrevision = self.SdoRd(8202, 35)
                        self.Printin(_('BLU status        : %02Xh') % blu_status)
                        if blu_error:
                            self.Printin(_('BLU error         : %d <%s>') % (blu_error, self.GetBluErrorTxt(blu_error)))
                        self.Printin(_('BLU device code   : %04X.%04X') % (blu_dev_code, blu_dev_subcode))
                        if blu_dev_revision or blu_dev_subrevision:
                            self.Printin(_('BLU device rev.   : %04X.%04X') % (blu_dev_revision, blu_dev_subrevision))
                    if dev.CopVer == dev.DsaVer:
                        self.Printin(_('Firmware version  : %s') % self.VersionToString32(dev.CopVer, dev.FwRel))
                    else:
                        if dev.DevPresent == 1:
                            self.Printin(_('CANopen version   : %s') % self.VersionToString32(dev.CopVer, dev.FwRel))
                        elif dev.DevPresent == 2:
                            self.Printin(_('Firmware version  : %s') % self.VersionToString32(dev.CopVer, dev.FwRel))
                        if dev.DsaPresent:
                            self.Printin(_('DSA version       : %s') % self.VersionToString32(dev.DsaVer, dev.FwRel))
                    device_code = self.SdoRd(8200, 11)
                    try:
                        device_rev = self.SdoRd(8200, 38)
                    except:
                        device_rev = 0

                    try:
                        device_subrev = self.SdoRd(8200, 39)
                    except:
                        device_subrev = 0

                    customer_code = self.SdoRd(8200, 14)
                    customer_sw_option = self.SdoRd(8200, 15)
                    cstomer_hw_option = self.SdoRd(8200, 16)
                    self.Printin(_('Device code       : %04X.%04X') % (device_code >> 16 & 65535, device_code & 65535))
                    if device_rev or device_subrev:
                        self.Printin(_('Device revision   : %04X.%04X') % (device_rev, device_subrev))
                    if expand:
                        self.Printin(_('Customer code     : %04X.%04X') % (customer_code >> 16 & 65535, customer_code & 65535))
                        self.Printin(_('Customer sw option: %04X.%04X') % (customer_sw_option >> 16 & 65535, customer_sw_option & 65535))
                        self.Printin(_('Customer hw option: %04X.%04X') % (cstomer_hw_option >> 16 & 65535, cstomer_hw_option & 65535))
                    self.McCpuId = self.CpuId()
                    if expand:
                        cpu_id = self.McCpuId
                        part_id = self.PartId()
                        self.Printin(_('CpuId             : %04X.%04X') % (cpu_id >> 16 & 65535, cpu_id & 65535))
                        self.Printin(_('CpuPartId         : %04X.%04X') % (part_id >> 16 & 65535, part_id & 65535))
                    self.SetIndent(0)
                    dev_code = device_code >> 16 & 65535
                    if dev.DevPresent == 0 and dev_code == 5378:
                        if start_app == True:
                            start_app = False
                    elif dev_code == 41223:
                        self.Timeout_Wait4Application = 20.0
                    if get_version_only:
                        self.Printin(_('INFO: Device no programmed.'))
                    elif self.IsBroadcast and self.BlProfile == 1:
                        self.SetError(ERR_BroadcastUpdateNotSupported)
                    else:
                        self.InitCpuData()
                except:
                    self.CheckException()

            else:
                self.Printin(_('ERROR: No answer'))
                self.SetError(ERR_NoAnswer)
            self.GetDeviceData(dev)

        if not get_version_only:
            if self.IsAnyDeviceOk():
                if self.IsBroadcast:
                    self.Print(_('[all] Erasing...'))
                    self.SetIndent(3)
                else:
                    self.Print(_('Erasing...'))
                    self.SetIndent(0)
                self.Erasing()
                self.PrintResults()
            if self.IsAnyDeviceOk():
                if self.IsBroadcast:
                    self.Print(_('[all] Programming...'))
                    self.SetIndent(3)
                else:
                    self.Print(_('Programming...'))
                    self.SetIndent(0)
                try:
                    self.Programming(sr)
                except:
                    self.CheckException()

                self.PrintResults()
                if not self.IsError():
                    for dev in self.Devices:
                        self.SetDeviceData(dev)
                        try:
                            if not self.IsError():
                                if start_app:
                                    if auto:
                                        if not self.IsBroadcast:
                                            self.Printi(_('Starting application...'))
                                        try:
                                            self.StartApp()
                                        except:
                                            pass

                                else:
                                    try:
                                        self.Reset()
                                    except:
                                        pass

                        except:
                            self.CheckException()

                        self.GetDeviceData(dev)

                    if start_app:
                        for dev in self.Devices:
                            self.SetDeviceData(dev)
                            if self.IsBroadcast:
                                self.Printn(_('[%d] Device:') % self.NodeId)
                                self.SetIndent(3)
                            else:
                                self.SetIndent(0)
                            try:
                                if not self.IsError():
                                    if auto:
                                        if self.IsBroadcast:
                                            self.Printi(_('Starting application...'))
                                        self.Ok = self.Wait4Application(dev.DevPresent)
                                        if self.Ok:
                                            self.Printn(_('OK'))
                                            dev.DevPresent, vendor_id, dev.CopVer, dev.FwRel = self.IsDevPresent()
                                            dev.DsaPresent = False
                                            dev.DsaVer = 0
                                            if dev.DevPresent:
                                                dev.DsaPresent, dev.DsaVer, dev.FwRel = self.IsDsaPresent()
                                                self.Printin(_('New firmware:'))
                                                self.Indent(3)
                                                if dev.DevPresent == 1:
                                                    if dev.CopVer != dev.DsaVer or not dev.DsaPresent:
                                                        self.Printin('CANopen version   : %s' % self.VersionToString32(dev.CopVer, dev.FwRel))
                                                elif dev.DevPresent == 2:
                                                    self.Printin(_('Firmware version  : %s') % self.VersionToString32(dev.CopVer, dev.FwRel))
                                                if dev.DsaPresent:
                                                    if dev.CopVer != dev.DsaVer:
                                                        self.Printin(_('DSA version       : %s') % self.VersionToString32(dev.DsaVer, dev.FwRel))
                                                    else:
                                                        self.Printin(_('Firmware version  : %s') % self.VersionToString32(dev.DsaVer, dev.FwRel))
                                                    self.Indent(-3)
                                                    if (dev.DsaVer < 24183063 or dev.DsaPresent == 2) and unvalidate_pars:
                                                        self.Printi(_('Clearing parameters...'))
                                                        try:
                                                            try:
                                                                self.SdoWr(12288, 0, 1)
                                                            except:
                                                                pass

                                                            self.SdoWr(12288, 0, 131, timeout=5000)
                                                            self.ClearMpu()
                                                            self.Printn(_('OK'))
                                                        except:
                                                            self.Printn(_('ERROR: Clear of parameters failed'))
                                                            self.SetError(ERR_ParametersClearError)

                                            if dev.DevPresent == 1 and unvalidate_pars:
                                                self.Printi(_('Unvalidate all parameters...'))
                                                try:
                                                    self.SdoWr(4113, 1, 1684107116, timeout=1000)
                                                    self.ClearMpu()
                                                    self.Printn(_('OK'))
                                                    self.Printi(_('Reseting CPU...'))
                                                    self.CpuReset()
                                                    self.Printn(_('OK'))
                                                except:
                                                    self.Printn(_('ERROR: Unvalidate of parameters failed'))
                                                    self.SetError(ERR_ParametersClearError)

                                        else:
                                            self.printf_msg(_('ERROR: Application not started'))
                                            blu_error = 0
                                            if self.HaveBlu:
                                                try:
                                                    blu_error = self.SdoRd(8202, 2)
                                                except:
                                                    pass

                                            if blu_error:
                                                self.printf_msg(_(' [BLU error: %d <%s>]') % (blu_error, self.GetBluErrorTxt(blu_error)))
                                            self.printf_msg('\n')
                                            self.SetError(ERR_ApplicationNotStarted)
                            except:
                                self.CheckException()

                            self.GetDeviceData(dev)

                        for dev in self.Devices:
                            if self.SetDeviceData(dev):
                                try:
                                    if auto:
                                        if self.Ok:
                                            if dev.DevPresent == 1 and unvalidate_pars:
                                                if self.IsBroadcast:
                                                    self.printf_msg(_('[%d] Waiting for device...'), self.NodeId)
                                                else:
                                                    self.printf_msg(_('Waiting for device...'))
                                                self.Ok = self.Wait4Application(dev.DevPresent)
                                                if self.Ok:
                                                    self.printf_msg(_('OK') + '\n')
                                                else:
                                                    self.printf_msg(_('ERROR: No response from device') + '\n')
                                                    self.SetError(ERR_NoResponseFromDevice)
                                except:
                                    self.CheckException()

                                self.GetDeviceData(dev)

                    else:
                        try:
                            self.Reset()
                        except:
                            pass

            if sr:
                sr.Close()
            for dev in self.Devices:
                self.SetDeviceData(dev)
                if not self.IsError():
                    if self.IsBroadcast:
                        self.printf_msg(_('[%d] Done.') + '\n', self.NodeId)
                    else:
                        self.printf_msg(_('Done.') + '\n')
                elif self.IsBroadcast:
                    self.printf_msg(_('[%d] Failed.') + '\n', self.NodeId)
                else:
                    self.printf_msg(_('Failed.') + '\n')
                self.GetDeviceData(dev)

        if self.IsBroadcast:
            return_value = []
            for dev in self.Devices:
                return_value.append(dev.Error)

        else:
            return_value = self.GetError()
        return return_value


class SlcanError(Exception):
    pass


class SlcanTimeout(SlcanError):
    pass


class SdoAbort(SlcanError):
    def __init__(self, node_id, index, subindex, abort_code):
        self.node_id = node_id
        self.index = index
        self.subindex = subindex
        self.abort_code = abort_code
        SlcanError.__init__(
            self,
            "SDO abort from node %d at %04X:%02X, code 0x%08X"
            % (node_id, index, subindex, abort_code),
        )


class TeeStream(object):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, value):
        for stream in self.streams:
            stream.write(value)
            stream.flush()

    def flush(self):
        for stream in self.streams:
            stream.flush()


def _script_directory():
    return os.path.dirname(os.path.abspath(__file__))


def _project_root():
    # firmware_update.py lives in 02_EOL_files/firmware_update.
    return os.path.dirname(os.path.dirname(_script_directory()))


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as firmware_file:
        while True:
            block = firmware_file.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def discover_firmware():
    local_files = []
    for name in os.listdir(_script_directory()):
        path = os.path.join(_script_directory(), name)
        if os.path.isfile(path) and os.path.splitext(name)[1].lower() in (".sx", ".bin"):
            local_files.append(path)

    candidates = local_files
    if not candidates:
        products_root = os.path.join(_project_root(), "01_Products")
        for root, _dirs, files in os.walk(products_root):
            for name in files:
                if os.path.splitext(name)[1].lower() in (".sx", ".bin"):
                    candidates.append(os.path.join(root, name))

    if not candidates:
        raise RuntimeError(
            "No .sx or .bin firmware was found. Put the required firmware "
            "next to this script."
        )

    by_hash = {}
    for path in sorted(candidates):
        checksum = _file_sha256(path)
        by_hash.setdefault(checksum, []).append(path)

    if len(by_hash) != 1:
        details = []
        for checksum, paths in sorted(by_hash.items()):
            details.append("  %s  %s" % (checksum, paths[0]))
        raise RuntimeError(
            "Several different firmware images were found. Put only the "
            "required image next to this script:\n%s" % "\n".join(details)
        )

    checksum, paths = list(by_hash.items())[0]
    path = paths[0]
    print("Automatically selected firmware: %s" % path)
    print("Firmware SHA-256: %s" % checksum)
    return path


def _probe_slcan_port(port_name, serial_baud):
    connection = None
    try:
        connection = serial.Serial(
            port=port_name,
            baudrate=serial_baud,
            timeout=0.05,
            write_timeout=0.5,
        )
        # Native USB normally does not reset. The longer window also supports
        # bridges whose serial open toggles reset.
        time.sleep(0.25)
        connection.reset_input_buffer()
        connection.write(b"V\r")
        connection.flush()

        deadline = time.time() + 2.5
        line = bytearray()
        while time.time() < deadline:
            value = connection.read(1)
            if not value:
                continue
            if value == b"\r":
                text = bytes(line).decode("ascii", "replace")
                if text.startswith("V"):
                    return text
                line = bytearray()
            elif value != b"\a":
                line.extend(value)
        return None
    except (OSError, serial.SerialException):
        return None
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def discover_slcan_port(serial_baud):
    detected = []
    ports = list(list_ports.comports())
    if not ports:
        raise RuntimeError("No COM ports were detected.")

    for port in ports:
        description = (port.description or "").lower()
        if "active management" in description or "intel" in description:
            continue
        print("Probing %s (%s)..." % (port.device, port.description))
        version = _probe_slcan_port(port.device, serial_baud)
        if version:
            detected.append((port.device, version, port.description))

    if not detected:
        available = ", ".join(port.device for port in ports)
        raise RuntimeError(
            "The Mobotic SLCAN USB interface was not found. Available ports: %s"
            % (available or "none")
        )
    if len(detected) > 1:
        raise RuntimeError(
            "More than one SLCAN interface responded: %s"
            % ", ".join(item[0] for item in detected)
        )

    port_name, version, description = detected[0]
    print(
        "Automatically connected to %s (%s, SLCAN %s)"
        % (port_name, description, version)
    )
    return port_name


class SlcanSerialBus(object):
    def __init__(self, port, bitrate, serial_baud=1000000, command_timeout=1.0):
        if bitrate not in BITRATE_TO_SLCAN:
            raise ValueError("Unsupported SLCAN bitrate: %d" % bitrate)
        self.port = port
        self.bitrate = bitrate
        self.serial_baud = serial_baud
        self.command_timeout = command_timeout
        self.serial = None
        self.frames = collections.deque()

    def open(self):
        if self.serial is not None and self.serial.is_open:
            return

        self.serial = serial.Serial(
            port=self.port,
            baudrate=self.serial_baud,
            timeout=0.05,
            write_timeout=2.0,
        )
        time.sleep(0.2)
        self.serial.reset_input_buffer()
        self.serial.reset_output_buffer()

        # The bridge starts CAN automatically, but close/set/open makes the
        # bitrate deterministic for unattended operation.
        self._command("C", allow_missing_ack=True)
        self._command(BITRATE_TO_SLCAN[self.bitrate])
        self._command("O")

    def close(self):
        if self.serial is None:
            return
        try:
            if self.serial.is_open:
                try:
                    self._command("C", allow_missing_ack=True)
                finally:
                    self.serial.close()
        finally:
            self.serial = None

    def set_bitrate(self, bitrate):
        if bitrate not in BITRATE_TO_SLCAN:
            raise ValueError("Unsupported SLCAN bitrate: %d" % bitrate)
        self.bitrate = bitrate
        if self.serial is not None and self.serial.is_open:
            self._command("C", allow_missing_ack=True)
            self._command(BITRATE_TO_SLCAN[bitrate])
            self._command("O")

    def send_frame(self, can_id, data):
        if self.serial is None or not self.serial.is_open:
            self.open()

        data = [int(value) & 0xFF for value in data]
        if len(data) > 8:
            raise ValueError("Classic CAN frame cannot contain more than 8 bytes")

        if can_id <= 0x7FF:
            command = "t%03X%X%s" % (
                can_id,
                len(data),
                "".join("%02X" % value for value in data),
            )
        elif can_id <= 0x1FFFFFFF:
            command = "T%08X%X%s" % (
                can_id,
                len(data),
                "".join("%02X" % value for value in data),
            )
        else:
            raise ValueError("CAN identifier is out of range: 0x%X" % can_id)

        self._command(command)

    def receive_frame(self, expected_id=None, timeout=0.5):
        deadline = time.time() + timeout

        while True:
            queued = self._take_queued(expected_id)
            if queued is not None:
                return queued

            remaining = deadline - time.time()
            if remaining <= 0:
                if expected_id is None:
                    raise SlcanTimeout("Timed out waiting for a CAN frame")
                raise SlcanTimeout(
                    "Timed out waiting for CAN identifier 0x%X" % expected_id
                )

            record = self._read_record(min(remaining, 0.1))
            if record is None or record == "":
                continue
            if record == "\a":
                raise SlcanError("SLCAN bridge reported an error")

            frame = self._parse_frame(record)
            if frame is None:
                continue
            if expected_id is None or frame[0] == expected_id:
                return frame
            self.frames.append(frame)

    def _command(self, command, allow_missing_ack=False):
        if self.serial is None or not self.serial.is_open:
            if command in ("C",):
                return
            raise SlcanError("SLCAN serial port is not open")

        payload = (command + "\r").encode("ascii")
        self.serial.write(payload)
        self.serial.flush()

        deadline = time.time() + self.command_timeout
        while time.time() < deadline:
            record = self._read_record(min(deadline - time.time(), 0.1))
            if record is None:
                continue
            if record == "":
                return
            if record == "\a":
                raise SlcanError("SLCAN command failed: %s" % command)
            frame = self._parse_frame(record)
            if frame is not None:
                self.frames.append(frame)

        if not allow_missing_ack:
            raise SlcanTimeout("No acknowledgement for SLCAN command: %s" % command)

    def _read_record(self, timeout):
        deadline = time.time() + max(0.0, timeout)
        chars = []

        while time.time() < deadline:
            raw = self.serial.read(1)
            if not raw:
                continue
            if not isinstance(raw, str):
                raw = raw.decode("ascii", "replace")
            if raw == "\a":
                return "\a"
            if raw == "\r":
                return "".join(chars)
            chars.append(raw)
        return None

    def _take_queued(self, expected_id):
        if not self.frames:
            return None
        if expected_id is None:
            return self.frames.popleft()

        kept = collections.deque()
        result = None
        while self.frames:
            frame = self.frames.popleft()
            if result is None and frame[0] == expected_id:
                result = frame
            else:
                kept.append(frame)
        self.frames = kept
        return result

    @staticmethod
    def _parse_frame(record):
        if not record or record[0] not in ("t", "T", "r", "R"):
            return None

        extended = record[0] in ("T", "R")
        remote = record[0] in ("r", "R")
        id_width = 8 if extended else 3
        minimum = 1 + id_width + 1
        if len(record) < minimum:
            raise SlcanError("Malformed SLCAN frame: %r" % record)

        can_id = int(record[1 : 1 + id_width], 16)
        dlc = int(record[1 + id_width], 16)
        data_text = record[minimum:]
        if remote:
            data = []
        else:
            if len(data_text) < 2 * dlc:
                raise SlcanError("Short SLCAN frame: %r" % record)
            data = [
                int(data_text[offset : offset + 2], 16)
                for offset in range(0, 2 * dlc, 2)
            ]
        return can_id, data, extended, remote


class CanopenBackend(object):
    def __init__(self, bus):
        self.bus = bus

    @staticmethod
    def _timeout_seconds(timeout_ms):
        if timeout_ms in (None, 0xFFFF):
            return 0.5
        return max(0.05, float(timeout_ms) / 1000.0)

    def sdo_write(
        self,
        node_id,
        index,
        subindex,
        value,
        timeout=0xFFFF,
        tx_cob_id=0xFFFFFFFF,
        rx_cob_id=0xFFFFFFFF,
    ):
        del tx_cob_id, rx_cob_id
        request_id = 0x600 + int(node_id)
        response_id = 0x580 + int(node_id)
        value = int(value) & 0xFFFFFFFF
        data = [
            0x23,
            index & 0xFF,
            (index >> 8) & 0xFF,
            subindex & 0xFF,
        ] + list(bytearray(struct.pack("<I", value)))
        self.bus.send_frame(request_id, data)
        self._wait_sdo_response(
            response_id,
            node_id,
            index,
            subindex,
            self._timeout_seconds(timeout),
            expected_command=0x60,
        )

    def sdo_read(
        self,
        node_id,
        index,
        subindex,
        timeout=0xFFFF,
        tx_cob_id=0xFFFFFFFF,
        rx_cob_id=0xFFFFFFFF,
    ):
        del tx_cob_id, rx_cob_id
        request_id = 0x600 + int(node_id)
        response_id = 0x580 + int(node_id)
        self.bus.send_frame(
            request_id,
            [0x40, index & 0xFF, (index >> 8) & 0xFF, subindex & 0xFF, 0, 0, 0, 0],
        )
        response = self._wait_sdo_response(
            response_id,
            node_id,
            index,
            subindex,
            self._timeout_seconds(timeout),
        )

        command = response[0]
        expedited = bool(command & 0x02)
        size_indicated = bool(command & 0x01)
        if not expedited:
            raise SlcanError(
                "Segmented SDO upload is not supported for %04X:%02X"
                % (index, subindex)
            )
        unused = (command >> 2) & 0x03 if size_indicated else 0
        length = 4 - unused
        payload = response[4 : 4 + length]
        while len(payload) < 4:
            payload.append(0)
        return struct.unpack("<I", bytes(bytearray(payload[:4])))[0]

    def pdo_write(self, cob_id, data):
        self.bus.send_frame(int(cob_id), data)

    def _wait_sdo_response(
        self,
        response_id,
        node_id,
        index,
        subindex,
        timeout,
        expected_command=None,
    ):
        deadline = time.time() + timeout
        while time.time() < deadline:
            frame = self.bus.receive_frame(
                expected_id=response_id,
                timeout=max(0.01, deadline - time.time()),
            )
            data = list(frame[1])
            if len(data) < 8:
                continue
            response_index = data[1] | (data[2] << 8)
            response_subindex = data[3]
            if response_index != index or response_subindex != subindex:
                continue
            if data[0] == 0x80:
                abort_code = struct.unpack("<I", bytes(bytearray(data[4:8])))[0]
                raise SdoAbort(node_id, index, subindex, abort_code)
            if expected_command is not None and data[0] != expected_command:
                raise SlcanError(
                    "Unexpected SDO response 0x%02X for %04X:%02X"
                    % (data[0], index, subindex)
                )
            return data
        raise SlcanTimeout(
            "Timed out waiting for SDO response at %04X:%02X" % (index, subindex)
        )


def discover_controller_node(backend):
    priority = list(AUTO_NODE_PRIORITY)
    candidates = priority + [node for node in range(1, 128) if node not in priority]
    detected = []

    print("Scanning CANopen nodes (checking 5 and 6 first)...")
    for node_id in candidates:
        mode = None
        device_code = None
        try:
            device_code = backend.sdo_read(node_id, 0x3020, 0, timeout=40)
            mode = "application"
        except Exception:
            try:
                # AN5000: in bootloader mode the combined device/sub-device
                # code is available at 0x2008:11.
                device_code = backend.sdo_read(node_id, 0x2008, 0x11, timeout=40)
                mode = "bootloader"
            except Exception:
                continue

        detected.append((node_id, device_code, mode))
        print(
            "Detected node %d, device code 0x%08X (%s mode)"
            % (node_id, device_code, mode)
        )

    if not detected:
        raise RuntimeError(
            "No miControl CANopen controller responded at 250 kbit/s."
        )
    if len(detected) > 1:
        raise RuntimeError(
            "More than one CANopen controller responded (%s). Disconnect all "
            "but the controller that must be updated."
            % ", ".join(str(item[0]) for item in detected)
        )
    return detected[0][0]


def patch_vendor_can(bootloader_module, backend):
    can_module = bootloader_module.Can
    can_module.Open = backend.bus.open
    can_module.Reopen = backend.bus.open
    can_module.Close = backend.bus.close
    can_module.IsOpened = lambda: (
        backend.bus.serial is not None and backend.bus.serial.is_open
    )
    can_module.SetBaudrate = backend.bus.set_bitrate
    can_module.SdoWr = backend.sdo_write
    can_module.SdoRd = backend.sdo_read
    can_module.PdoWr = backend.pdo_write


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Update miControl firmware through a Lawicel/SLCAN COM port "
            "without launching the mPLC runtime."
        )
    )
    parser.add_argument("--port", help="SLCAN serial port, for example COM8")
    parser.add_argument("--node-id", type=int, help="CANopen node ID (1..127)")
    parser.add_argument("--firmware", help="miControl .sx or .bin firmware file")
    parser.add_argument("--bitrate", type=int, default=AUTO_CAN_BITRATE)
    parser.add_argument("--serial-baud", type=int, default=AUTO_SERIAL_BAUD)
    parser.add_argument("--bootloader-node-id", type=int)
    parser.add_argument(
        "--standard-cob-id",
        action="store_true",
        help="Use standard instead of extended bootloader PDO identifiers",
    )
    parser.add_argument(
        "--sdo-only",
        action="store_true",
        help="Transfer firmware data through SDO instead of PDO frames",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually flash the controller; otherwise only validate inputs",
    )
    parser.add_argument(
        "--list-ports",
        action="store_true",
        help="List detected serial ports and exit",
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser


def list_serial_ports():
    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports detected.")
        return
    for port in ports:
        print("%s  %s  %s" % (port.device, port.description, port.hwid))


def validate_args(parser, args):
    if args.list_ports:
        return
    if not args.port:
        parser.error("--port is required")
    if args.node_id is not None and not 1 <= args.node_id <= 127:
        parser.error("--node-id must be between 1 and 127")
    if args.bootloader_node_id is not None and not 1 <= args.bootloader_node_id <= 127:
        parser.error("--bootloader-node-id must be between 1 and 127")
    if not args.firmware:
        parser.error("--firmware is required")
    args.firmware = os.path.abspath(args.firmware)
    if not os.path.isfile(args.firmware):
        parser.error("firmware file not found: %s" % args.firmware)
    if os.path.splitext(args.firmware)[1].lower() not in (".sx", ".bin"):
        parser.error("firmware must have an .sx or .bin extension")
    if args.bitrate not in BITRATE_TO_SLCAN:
        parser.error(
            "--bitrate must be one of: %s"
            % ", ".join(str(value) for value in sorted(BITRATE_TO_SLCAN))
        )


def enable_log():
    log_name = "firmware_update_%s.log" % time.strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(_script_directory(), log_name)
    log_file = open(log_path, "a")
    sys.stdout = TeeStream(sys.__stdout__, log_file)
    sys.stderr = TeeStream(sys.__stderr__, log_file)
    print("Log: %s" % log_path)
    return log_file


def main():
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] or ["--auto"])

    if args.list_ports:
        list_serial_ports()
        return 0

    log_file = None
    bus = None
    try:
        if args.auto:
            log_file = enable_log()
            print("One-click automatic firmware update")
            print("-----------------------------------")
            args.execute = True
            if not args.firmware:
                args.firmware = discover_firmware()
            if not args.port:
                args.port = discover_slcan_port(args.serial_baud)

        validate_args(parser, args)

        print("Firmware: %s" % args.firmware)
        print("SLCAN port: %s" % args.port)
        print("CAN bitrate: %d" % args.bitrate)
        print(
            "CANopen node ID: %s"
            % (args.node_id if args.node_id is not None else "automatic scan")
        )
        print(
            "Bootloader node ID: %s"
            % (
                args.bootloader_node_id
                if args.bootloader_node_id is not None
                else "automatic"
            )
        )
        print("Mode: %s" % ("FLASH" if args.execute else "VALIDATE ONLY"))

        if not args.execute:
            print("Validation passed. Add --execute to perform the firmware update.")
            return 0

        bus = SlcanSerialBus(
            port=args.port,
            bitrate=args.bitrate,
            serial_baud=args.serial_baud,
        )
        backend = CanopenBackend(bus)

        # Connect the embedded Python 3 bootloader port to the detected SLCAN bus.
        bootloader_module = sys.modules[__name__]
        patch_vendor_can(bootloader_module, backend)
        bus.open()

        if args.node_id is None:
            args.node_id = discover_controller_node(backend)
            print("Automatically selected CANopen node %d" % args.node_id)

        loader = bootloader_module.Bootloader(
            args.node_id,
            interface=0,
            bl_node_id=args.bootloader_node_id,
            use_extd_cobid=not args.standard_cob_id,
            use_sdo_only=args.sdo_only,
        )
        result = loader.DownloadFirmware(
            args.firmware,
            get_version_only=False,
            quiet=False,
            expand=False,
        )
        if isinstance(result, (list, tuple)):
            failures = [int(value) for value in result if int(value) != 0]
            result = failures[0] if failures else 0
        result = int(result)
        if result:
            print("Firmware update failed with miControl loader code %d." % result)
            return 1
        print("Firmware update completed successfully.")
        return 0
    except Exception as exc:
        print("Firmware update failed: %s" % exc, file=sys.stderr)
        return 1
    finally:
        if bus is not None:
            bus.close()
        if log_file is not None:
            log_file.flush()


if __name__ == "__main__":
    sys.exit(main())
