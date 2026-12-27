import ctypes
import os
import random
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from repaper import protocol as P  # noqa: E402

# Path to libISKN_APId.so from the official SDK (repo github.com/ISKN/Pulse), to
# compare our implementation with ISKN's. Optional.
ISKN_LIB = os.environ.get("ISKN_LIB")


class TestCRC(unittest.TestCase):
    def test_known_vector(self):
        # CRC-16/XMODEM("123456789") = 0x31C3
        self.assertEqual(P.crc16_ccitt(b"123456789"), 0x31C3)

    def test_empty(self):
        self.assertEqual(P.crc16_ccitt(b""), 0)


class TestEncode(unittest.TestCase):
    def test_request_description(self):
        b = P.cmd_request(P.REQ_DESCRIPTION)
        self.assertEqual(b[:4], bytes.fromhex("b3a5e134"))
        self.assertEqual(b[4], 2)
        self.assertEqual(struct.unpack("<H", b[5:7])[0], P.crc16_ccitt(b"\x02"))
        self.assertEqual(len(b), 7)  # BlockRequest::Size() = 5 + 2

    def test_subscribe_old(self):
        b = P.cmd_subscribe(0x00C3, new_format=False)
        self.assertEqual(b[:4], bytes.fromhex("b3a5e133"))
        self.assertEqual(b[4:6], b"\xc3\x00")
        self.assertEqual(len(b), 8)  # BlockAutoRegister::Size() = 6 + 2

    def test_subscribe_new(self):
        b = P.cmd_subscribe(0xC3, new_format=True)
        self.assertEqual(b[3], 0x3D)
        self.assertEqual(len(b), 4 + 8 + 2)

    def test_firmware_gate(self):
        self.assertTrue(P.firmware_uses_64bit_subscribe(bytes([7, 0, 5, 0])))
        self.assertFalse(P.firmware_uses_64bit_subscribe(bytes([7, 0, 4, 0])))
        self.assertTrue(P.firmware_uses_64bit_subscribe(bytes([4, 0, 0x19, 0])))
        self.assertFalse(P.firmware_uses_64bit_subscribe(bytes([2, 9, 99, 0])))


class TestDecoder(unittest.TestCase):
    def test_pen2d_roundtrip_fragmented(self):
        blocks = [P.encode_block(0x04, struct.pack("<4hB", i, -i, 3, 4, i & 1)) for i in range(200)]
        stream = b"\0\0garbage" + b"".join(blocks) + b"\0" * 10
        dec = P.StreamDecoder()
        got = []
        rnd = random.Random(1)
        i = 0
        while i < len(stream):
            n = rnd.randint(1, 63)
            got += list(dec.feed(stream[i : i + n]))
            i += n
        self.assertEqual(len(got), 200)
        pens = [P.parse_block(b) for b in got]
        self.assertEqual(pens[57].x, 57)
        self.assertEqual(pens[57].y, -57)
        self.assertTrue(pens[57].contact)

    def test_bad_crc_is_dropped_and_resyncs(self):
        good = P.encode_block(0x01, b"\x50\x01")
        bad = bytearray(P.encode_block(0x01, b"\x10\x00"))
        bad[-1] ^= 0xFF
        dec = P.StreamDecoder()
        got = list(dec.feed(bytes(bad) + good))
        self.assertEqual(len(got), 1)
        self.assertEqual(P.parse_block(got[0]), P.Status(0x50, True))
        self.assertEqual(dec.stats["bad_crc"], 1)

    def test_description(self):
        pay = (
            struct.pack("<6H", 21600, 28000, 21000, 27000, 300, 500)
            + b"Mi Repaper".ljust(20, b"\0")
            + bytes([7, 1, 5, 2])
        )
        d = P.parse_block(next(P.StreamDecoder().feed(P.encode_block(0x02, pay))))
        self.assertEqual(d.name, "Mi Repaper")
        self.assertEqual(d.firmware_str, "7.1.5.2")
        self.assertEqual(d.scale, 0.01)

    def test_pen_float(self):
        pay = struct.pack("<2f2hB", 12.5, 99.25, 1, 2, 1)
        e = P.parse_block(P.Block(0x11, pay))
        self.assertAlmostEqual(e.x, 12.5)
        self.assertTrue(e.contact)


class TestButtons(unittest.TestCase):
    def test_shortcuts(self):
        from repaper.uinput import parse_shortcut

        self.assertEqual(parse_shortcut("Ctrl+Z"), [29, 44])
        self.assertEqual(parse_shortcut("F9"), [67])
        self.assertEqual(parse_shortcut("none"), [])
        with self.assertRaises(ValueError):
            parse_shortcut("ctrl+ñ")

    def test_which_button_it_is(self):
        from repaper.tablet import button_of

        ev = [P.parse_block(P.Block(0x08, bytes([n]))) for n in range(8)]
        self.assertEqual([button_of(e) for e in ev], [None, None, 1, 2, 1, 2, None, None])
        self.assertIsNone(button_of(P.Status(50, False)))


@unittest.skipUnless(ISKN_LIB and os.path.exists(ISKN_LIB), "set ISKN_LIB=/path/to/libISKN_APId.so")
class TestAgainstOfficialSDK(unittest.TestCase):
    """Compares with ISKN's own code (official SDK for Linux x64)."""

    @classmethod
    def setUpClass(cls):
        cls.lib = ctypes.CDLL(ISKN_LIB)
        cls.crc = cls.lib._Z11crc16_ccittPKci
        cls.crc.restype = ctypes.c_ushort
        cls.crc.argtypes = [ctypes.c_char_p, ctypes.c_int]
        cls.lib._ZN12BlockManager17InitDataBlockSizeEv()
        cls.decode = cls.lib._ZN12BlockManager11DecodeBlockEPhiPPN8ISKN_API5EventERibbRb
        cls.decode.restype = ctypes.c_bool
        cls.decode.argtypes = [
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_int),
            ctypes.c_bool,
            ctypes.c_bool,
            ctypes.POINTER(ctypes.c_bool),
        ]
        cls.bsize = cls.lib._ZN12BlockManager9BlockSizeEN8ISKN_API9EventTypeE
        cls.bsize.argtypes = [ctypes.c_ubyte]

    def test_crc_random(self):
        rnd = random.Random(7)
        for _ in range(2000):
            data = bytes(rnd.randrange(256) for _ in range(rnd.randint(0, 80)))
            self.assertEqual(self.crc(data, len(data)), P.crc16_ccitt(data), data.hex())

    def test_block_sizes_match_sdk(self):
        for t in range(1, 15):
            sdk = self.bsize(t)
            if sdk:
                self.assertEqual(P.BLOCK_SIZES[t], sdk, f"type {t}")

    def test_decode_matches_sdk(self):
        rnd = random.Random(3)
        for t in (0x01, 0x02, 0x03, 0x04, 0x05, 0x08, 0x09, 0x0D):
            pay = bytes(rnd.randrange(256) for _ in range(P.BLOCK_SIZES[t]))
            frame = b"\x00\x11" + P.encode_block(t, pay) + b"\x00" * 8
            buf = ctypes.create_string_buffer(frame, len(frame))
            ev = ctypes.c_void_p()
            used = ctypes.c_int()
            crc_err = ctypes.c_bool()
            ok = self.decode(
                buf,
                len(frame),
                ctypes.byref(ev),
                ctypes.byref(used),
                True,
                True,
                ctypes.byref(crc_err),
            )
            self.assertTrue(ok, f"the SDK rejects blocks of type {t}")
            self.assertFalse(crc_err.value)
            # The SDK's Event* points at the type byte, followed by the data
            raw = ctypes.string_at(ev.value, 1 + len(pay))
            self.assertEqual(raw, bytes([t]) + pay)
            self.assertEqual(used.value, 2 + 4 + len(pay) + 2)
            ours = list(P.StreamDecoder().feed(frame))
            self.assertEqual((ours[0].type, ours[0].payload), (t, pay))

    def test_sdk_detects_our_bad_crc(self):
        frame = bytearray(P.encode_block(0x04, b"\x01" * 9))
        frame[-2] ^= 1
        buf = ctypes.create_string_buffer(bytes(frame), len(frame))
        ev = ctypes.c_void_p()
        used = ctypes.c_int()
        crc_err = ctypes.c_bool()
        self.assertFalse(
            self.decode(
                buf,
                len(frame),
                ctypes.byref(ev),
                ctypes.byref(used),
                True,
                True,
                ctypes.byref(crc_err),
            )
        )
        self.assertTrue(crc_err.value)


if __name__ == "__main__":
    unittest.main()
