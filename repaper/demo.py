"""Simulated transport: it answers like a tablet (description, status and a spiral stroke),
encoding everything with the real protocol. For trying the app without hardware."""

from __future__ import annotations

import math
import struct
import time

from . import protocol as P


class DemoTransport:
    path = "demo"

    def __init__(self):
        self.out = bytearray()
        self.t0 = None
        self.subscribed = False

    def write(self, data: bytes) -> None:
        if data[3] == P.CMD_REQUEST and data[4] == P.REQ_DESCRIPTION:
            name = b"Repaper demo".ljust(20, b"\0")
            pay = (
                struct.pack("<6H", 21600, 28000, 21000, 27000, 300, 500)
                + name
                + bytes([7, 0, 5, 1])
            )
            self.out += P.encode_block(0x02, pay)
        elif data[3] == P.CMD_REQUEST and data[4] == P.REQ_STATUS:
            self.out += P.encode_block(0x01, bytes([87, 0]))
        elif data[3] in (P.CMD_SUBSCRIBE_16, P.CMD_SUBSCRIBE_64):
            self.subscribed = True
            self.t0 = time.time()

    def read(self, timeout: float = 0.5) -> bytes:
        time.sleep(0.01)
        if self.subscribed:
            t = time.time() - self.t0
            r = 2000 + 600 * t
            x, y = 10800 + r * math.cos(t * 3), 14000 + r * math.sin(t * 3)
            contact = int(t % 4 < 3)
            # split into 63-byte chunks, as HID does, to exercise the decoder
            self.out += P.encode_block(0x04, struct.pack("<4hB", int(x), int(y), 0, 0, contact))
            if int(t * 100) % 100 == 0:
                self.out += P.encode_block(0x03, bytes([0, 3]))  # handshake
        chunk, self.out = bytes(self.out[:63]), self.out[63:]
        return chunk

    def close(self) -> None:
        pass
