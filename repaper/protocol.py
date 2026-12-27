"""
ISKN block protocol (Slate / Repaper), rebuilt by reverse engineering.

Sources:
  * The official ISKN_API SDK for Linux x64 (libISKN_APId.so, repo github.com/ISKN/Pulse):
    BlockManager::FindSignature / DecodeBlock / InitDataBlockSize, crc16_ccitt,
    ComputerToDeviceBlock, BlockRequest, BlockAutoRegister.
  * RepaperStudio.exe (Windows, Qt5/MinGW): size table at 0x647A40, signature at 0x647AA9,
    serializer at 0x5650A0, dispatcher at 0x55D3B0.

Format of a block (in both directions):

    B3 A5 E1 | type (u8) | data (fixed length for each type) | CRC16 (LE)

The CRC is CRC-16/CCITT (XMODEM: poly 0x1021, init 0x0000, not reflected), computed over the
data ONLY (neither the signature nor the type). Multi-byte fields are little-endian and
structures are packed.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field

SIGNATURE = b"\xb3\xa5\xe1"

# --------------------------------------------------------------------------
# CRC-16/CCITT (same as crc16_ccitt() in libISKN_API: table 0x0000,0x1021,...)
# --------------------------------------------------------------------------
_CRC_TABLE = []
for _i in range(256):
    _c = _i << 8
    for _ in range(8):
        _c = ((_c << 1) ^ 0x1021) if _c & 0x8000 else (_c << 1)
    _CRC_TABLE.append(_c & 0xFFFF)


def crc16_ccitt(data: bytes) -> int:
    crc = 0
    for b in data:
        crc = ((crc << 8) & 0xFFFF) ^ _CRC_TABLE[((crc >> 8) ^ b) & 0xFF]
    return crc


# --------------------------------------------------------------------------
# Block types and data sizes.
# 1..13 match the public SDK (ISKN_API::EventType).
# The rest come from the table in RepaperStudio.exe (0x647A40);
# their names are provisional unless stated otherwise.
# --------------------------------------------------------------------------
BLOCK_SIZES = {
    0x01: 2,  # STATUS            battery %, charging
    0x02: 36,  # DESCRIPTION       size, active area, name, firmware
    0x03: 2,  # SOFTWARE          objectID, kind (1 IN, 2 OUT, 3 HANDSHAKE)
    0x04: 9,  # PEN_2D            X,Y,Rx,Ry (s16), contact (u8)
    0x05: 13,  # PEN_3D            X,Y,Z,ZPaper,Rx,Ry (s16), contact (u8)
    0x06: 10,  # OBJECT_3D         X,Y,Z,Rx,Ry (s16)
    0x07: 13,  # ACCELEROMETER     Ax,Ay,Az (f32), operation (u8)
    0x08: 1,  # HARDWARE          event (2 button1, 3 button2, 4 and 5 long, see Hardware)
    0x09: 7,  # DISK_STATUS       state (u8), free space (u32), files (u16)
    0x0A: 13,  # FILE_DESCRIPTOR
    0x0B: 77,  # FILE_CONTENT
    0x0C: 9,  # OPERATION_STATUS
    0x0D: 5,  # ERROR             code (u8), parameter (s32)
    0x0E: 9,
    0x0F: 12,  # (Repaper) 12 bytes copied as they are into a QByteArray
    0x11: 13,  # PEN_2D_FLOAT      X,Y (f32), Rx,Ry (s16), contact (u8)  [Repaper]
    0x13: 36,
    0x14: 68,
    0x17: 33,
    0x18: 14,
    0x2D: 72,
    0x2E: 5,
    0x2F: 34,
    0x30: 15,
    0x31: 24,
    0x32: 9,
    0x33: 2,  # (computer→tablet) SUBSCRIBE  u16 mask  (old firmware)
    0x34: 1,  # (computer→tablet) REQUEST    kind of request
    0x35: 15,
    0x36: 14,
    0x37: 4,
    0x38: 20,
    0x39: 58,
    0x3C: 50,
    0x3D: 8,  # (computer→tablet) SUBSCRIBE  u64 mask  (new firmware)
    0x60: 50,
    0x61: 14,
    0x62: 1,
    0x63: 1,
    0x65: 17,
    0x66: 18,
}

# Commands, computer -> tablet
CMD_SUBSCRIBE_16 = 0x33
CMD_REQUEST = 0x34
CMD_SUBSCRIBE_64 = 0x3D

# Requests (ISKN_API::SingleRequestBlockType)
REQ_STATUS = 1
REQ_DESCRIPTION = 2
REQ_OBJECT_STATUS = 3
REQ_PEN_2D = 4
REQ_PEN_3D = 5
REQ_OBJECT_3D = 6
REQ_ACCELEROMETER = 7
REQ_DISK_STATUS = 9
REQ_DIRECTORY = 10
REQ_NEW_PAGE = 11

# Subscription mask (ISKN_API::AutoBlockType)
AUTO_NONE = 0
AUTO_STATUS = 1 << 0
AUTO_SOFTWARE_EVENTS = 1 << 1
AUTO_PEN_2D = 1 << 2
AUTO_PEN_3D = 1 << 3
AUTO_OBJECT_3D = 1 << 4
AUTO_ACCELEROMETER = 1 << 5
AUTO_HARDWARE_EVENTS = 1 << 6
AUTO_DISK_STATUS = 1 << 7
AUTO_ERROR = 1 << 8
AUTO_ALL = 0xFFFF

#: Base mask sent by RepaperStudio when it connects (CoreSlateController,
#: 0x4C788D): STATUS | SOFTWARE | HARDWARE | DISK_STATUS.
REPAPER_STUDIO_BASE_MASK = 0xC3
#: What we use by default: the above + 2D pen + 3D pen.
DEFAULT_MASK = REPAPER_STUDIO_BASE_MASK | AUTO_PEN_2D | AUTO_PEN_3D


# --------------------------------------------------------------------------
# Encoding commands
# --------------------------------------------------------------------------
def encode_block(block_type: int, payload: bytes = b"") -> bytes:
    crc = crc16_ccitt(payload)
    return SIGNATURE + bytes([block_type]) + payload + struct.pack("<H", crc)


def cmd_request(req: int) -> bytes:
    return encode_block(CMD_REQUEST, bytes([req]))


def cmd_subscribe(mask: int, new_format: bool) -> bytes:
    if new_format:
        return encode_block(CMD_SUBSCRIBE_64, struct.pack("<Q", mask & 0xFFFFFFFFFFFFFFFF))
    return encode_block(CMD_SUBSCRIBE_16, struct.pack("<H", mask & 0xFFFF))


def firmware_uses_64bit_subscribe(fw: bytes) -> bool:
    """Same logic as RepaperStudio (0x565430)."""
    if len(fw) < 3:
        return False
    major, third = fw[0], fw[2]
    if major > 6:
        return third > 4
    if major >= 3:
        return third > 0x18
    return False


# --------------------------------------------------------------------------
# Decoded events
# --------------------------------------------------------------------------
@dataclass
class Block:
    type: int
    payload: bytes
    crc_ok: bool = True


@dataclass
class Status:
    battery: int
    charging: bool


@dataclass
class Description:
    slate_width: int
    slate_height: int
    zone_width: int
    zone_height: int
    zone_left: int
    zone_top: int
    name: str
    firmware: bytes

    @property
    def scale(self) -> float:
        """mm per raw unit (EventDescription::computeScalingFactor)."""
        return 0.01 if self.slate_width > 9999 else 0.1

    @property
    def firmware_str(self) -> str:
        return ".".join(str(b) for b in self.firmware)


@dataclass
class Software:
    object_id: int
    kind: int  # 1 OBJECT_IN, 2 OBJECT_OUT, 3 HANDSHAKE

    @property
    def kind_name(self) -> str:
        return {1: "OBJECT_IN", 2: "OBJECT_OUT", 3: "HANDSHAKE"}.get(self.kind, f"?{self.kind}")


@dataclass
class Pen:
    """Pen position. x, y, z in raw units (see Description.scale)."""

    x: float
    y: float
    rx: float
    ry: float
    contact: bool
    z: float | None = None
    z_paper: float | None = None
    source: int = 0x04


@dataclass
class Hardware:
    event: int

    @property
    def name(self) -> str:
        # From the dispatcher of RepaperStudio (jump table at 0x1803ED8). In the 2015 SDK,
        # for the original Slate, 4 and 5 were the SD card.
        return {
            2: "BUTTON1",
            3: "BUTTON2",
            4: "BUTTON1_LONG",
            5: "BUTTON2_LONG",
            6: "SDCARD",
            7: "SDCARD",
            0x0A: "BUTTON1_DOWN",
            0x0B: "BUTTON2_DOWN",
            0x0F: "BUTTON1_UP",
            0x10: "BUTTON2_UP",
        }.get(self.event, f"?{self.event}")


@dataclass
class DiskStatus:
    state: int
    free_space: int
    files: int


@dataclass
class Error:
    code: int
    parameter: int


@dataclass
class Unknown:
    type: int
    payload: bytes = field(repr=False)

    def __repr__(self) -> str:
        return f"Unknown(type=0x{self.type:02x}, payload={self.payload.hex(' ')})"


def parse_block(b: Block):
    t, p = b.type, b.payload
    try:
        if t == 0x01:
            return Status(p[0], bool(p[1]))
        if t == 0x02:
            w, h, zw, zh, zl, zt = struct.unpack_from("<6H", p, 0)
            name = p[12:32].split(b"\0", 1)[0].decode("latin-1", "replace")
            return Description(w, h, zw, zh, zl, zt, name, bytes(p[32:36]))
        if t == 0x03:
            return Software(p[0], p[1])
        if t == 0x04:
            x, y, rx, ry, c = struct.unpack("<4hB", p)
            return Pen(x, y, rx, ry, bool(c), source=t)
        if t == 0x05:
            x, y, z, zp, rx, ry, c = struct.unpack("<6hB", p)
            return Pen(x, y, rx, ry, bool(c), z=z, z_paper=zp, source=t)
        if t == 0x11:
            x, y, rx, ry, c = struct.unpack("<2f2hB", p)
            return Pen(x, y, rx, ry, bool(c), source=t)
        if t == 0x08:
            return Hardware(p[0])
        if t == 0x09:
            st, free, files = struct.unpack("<BIH", p)
            return DiskStatus(st, free, files)
        if t == 0x0D:
            code, param = struct.unpack("<Bi", p)
            return Error(code, param)
    except (struct.error, IndexError):
        pass
    return Unknown(t, p)


# --------------------------------------------------------------------------
# Stream decoder
# --------------------------------------------------------------------------
class StreamDecoder:
    """Accumulates bytes and returns whole blocks.

    Like RepaperStudio: it looks for the signature, reads the type and looks up its size. If the
    type is unknown, it drops it and looks for the signature again.
    """

    def __init__(self, check_crc: bool = True, keep_bad_crc: bool = False):
        self.buf = bytearray()
        self.check_crc = check_crc
        self.keep_bad_crc = keep_bad_crc
        self.stats = {"blocks": 0, "bad_crc": 0, "unknown_type": 0, "skipped_bytes": 0}

    def feed(self, data: bytes) -> Iterator[Block]:
        self.buf += data
        while True:
            i = self.buf.find(SIGNATURE)
            if i < 0:
                # keep the last 2 bytes, in case the signature arrives split
                keep = 2
                self.stats["skipped_bytes"] += max(0, len(self.buf) - keep)
                del self.buf[: max(0, len(self.buf) - keep)]
                return
            if i:
                self.stats["skipped_bytes"] += i
                del self.buf[:i]
            if len(self.buf) < 4:
                return
            t = self.buf[3]
            size = BLOCK_SIZES.get(t)
            if size is None:
                self.stats["unknown_type"] += 1
                del self.buf[:3]
                continue
            need = 4 + size + 2
            if len(self.buf) < need:
                return
            payload = bytes(self.buf[4 : 4 + size])
            (crc,) = struct.unpack_from("<H", self.buf, 4 + size)
            ok = crc == crc16_ccitt(payload)
            if not ok and self.check_crc:
                self.stats["bad_crc"] += 1
                del self.buf[:3]  # resynchronize
                if not self.keep_bad_crc:
                    continue
                yield Block(t, payload, False)
                continue
            del self.buf[:need]
            self.stats["blocks"] += 1
            yield Block(t, payload, ok)
