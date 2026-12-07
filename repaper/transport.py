"""
Transportes USB para Linux, sin dependencias externas.

* HidrawTransport: /dev/hidrawN (lo que usa RepaperStudio en Windows vía hidapi:
  VID 0x2C87, PID 0x0001, informes de 64 bytes con Report ID 0x04).
* SerialTransport: /dev/ttyACMN (lo que usa el SDK ISKN_API antiguo en Linux).
"""
from __future__ import annotations

import glob
import os
import select
import termios
import tty
from dataclasses import dataclass
from typing import List, Optional

ISKN_VID = 0x2C87
REPAPER_PID = 0x0001
HID_REPORT_ID = 0x04
HID_REPORT_SIZE = 64


@dataclass
class Candidate:
    kind: str        # "hidraw" | "serial"
    path: str
    vid: int
    pid: int
    info: str = ""


# ---------------------------------------------------------------- detección
def _read(path: str) -> str:
    try:
        with open(path, "r", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _hid_descriptor(node: str) -> bytes:
    try:
        with open(f"/sys/class/hidraw/{node}/device/report_descriptor", "rb") as f:
            return f.read()
    except OSError:
        return b""


def _descriptor_report_ids(desc: bytes) -> bool:
    """¿Usa el descriptor Report IDs (item 0x85)? Recorre los items cortos."""
    i = 0
    while i < len(desc):
        b = desc[i]
        if b == 0xFE:  # item largo
            if i + 1 >= len(desc):
                break
            i += 3 + desc[i + 1]
            continue
        size = (0, 1, 2, 4)[b & 3]
        if (b & 0xFC) == 0x84:
            return True
        i += 1 + size
    return False


def _descriptor_vendor_page(desc: bytes) -> bool:
    # Usage Page (Vendor Defined 0xFF00-0xFFFF): 06 xx FF
    for i in range(len(desc) - 2):
        if desc[i] == 0x06 and desc[i + 2] == 0xFF:
            return True
    return False


def find_devices(vid: int = ISKN_VID, pid: Optional[int] = None) -> List[Candidate]:
    out: List[Candidate] = []
    for p in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        node = os.path.basename(p)
        ue = _read(f"{p}/device/uevent")
        hid_id = name = ""
        for line in ue.splitlines():
            if line.startswith("HID_ID="):
                hid_id = line[7:]
            elif line.startswith("HID_NAME="):
                name = line[9:]
        try:
            _bus, v, d = hid_id.split(":")
            v, d = int(v, 16), int(d, 16)
        except ValueError:
            continue
        if v != vid or (pid is not None and d != pid):
            continue
        desc = _hid_descriptor(node)
        flags = []
        if _descriptor_vendor_page(desc):
            flags.append("vendor")
        if _descriptor_report_ids(desc):
            flags.append("report-ids")
        out.append(Candidate("hidraw", f"/dev/{node}", v, d, f"{name} [{','.join(flags)}]"))
    for p in sorted(glob.glob("/sys/class/tty/ttyACM*")):
        dev = os.path.realpath(f"{p}/device")
        usbdev = os.path.dirname(dev)
        try:
            v = int(_read(f"{usbdev}/idVendor").strip(), 16)
            d = int(_read(f"{usbdev}/idProduct").strip(), 16)
        except ValueError:
            continue
        if v != vid or (pid is not None and d != pid):
            continue
        prod = _read(f"{usbdev}/product").strip()
        out.append(Candidate("serial", f"/dev/{os.path.basename(p)}", v, d, prod))
    # Preferimos la interfaz HID vendor (la que usa RepaperStudio)
    out.sort(key=lambda c: (c.kind != "hidraw", "vendor" not in c.info))
    return out


# ---------------------------------------------------------------- transportes
class Transport:
    def read(self, timeout: float = 0.5) -> bytes: ...
    def write(self, data: bytes) -> None: ...
    def close(self) -> None: ...


class HidrawTransport(Transport):
    def __init__(self, path: str, report_id: int = HID_REPORT_ID,
                 strip_report_id: Optional[bool] = None):
        self.path = path
        self.report_id = report_id
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        if strip_report_id is None:
            node = os.path.basename(path)
            desc = _hid_descriptor(node)
            # Sin descriptor legible asumimos Report IDs (como en Windows)
            strip_report_id = _descriptor_report_ids(desc) if desc else True
        self.strip = strip_report_id

    def read(self, timeout: float = 0.5) -> bytes:
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return b""
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return b""
        # RepaperStudio descarta el primer byte (Report ID) y usa los 63 restantes
        return data[1:] if self.strip and data else data

    def write(self, data: bytes) -> None:
        # Réplica de SlateHID::sendData (0x57C2B0): Report ID 0x04 + 63 bytes,
        # relleno con ceros hasta 64.
        chunk = HID_REPORT_SIZE - 1
        for i in range(0, max(len(data), 1), chunk):
            part = data[i : i + chunk]
            report = bytes([self.report_id]) + part + b"\0" * (chunk - len(part))
            os.write(self.fd, report)

    def close(self) -> None:
        os.close(self.fd)


class SerialTransport(Transport):
    def __init__(self, path: str):
        self.path = path
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(self.fd)
        attrs = termios.tcgetattr(self.fd)
        attrs[4] = attrs[5] = termios.B115200  # irrelevante en CDC-ACM
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)

    def read(self, timeout: float = 0.5) -> bytes:
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return b""
        try:
            return os.read(self.fd, 4096)
        except BlockingIOError:
            return b""

    def write(self, data: bytes) -> None:
        os.write(self.fd, data)

    def close(self) -> None:
        os.close(self.fd)


def open_transport(path: Optional[str] = None) -> Transport:
    if path is None:
        devs = find_devices()
        if not devs:
            raise FileNotFoundError(
                "No se encontró ninguna tableta ISKN (VID 2c87). ¿Está conectada por USB? "
                "Ejecuta `python3 -m repaper list` y `lsusb`.")
        path = devs[0].path
    if "hidraw" in path:
        return HidrawTransport(path)
    return SerialTransport(path)
