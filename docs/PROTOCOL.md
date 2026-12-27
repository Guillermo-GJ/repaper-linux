# ISKN Repaper / Slate protocol: reverse engineering notes

Status: rebuilt by **static analysis** of two binaries, and then **confirmed with a real tablet**
(Slate29, firmware 4.0.25, over USB `hidraw`) for the pen, the description and the battery. The
codes of the buttons come from the analysis and have not been checked with the tablet yet.

## Sources

| Source | What it provides |
|---|---|
| `RepaperStudio.exe` (Windows, C++/Qt 5.x, 32-bit MinGW) | HID transport, the full table of block types and the subscription logic |
| The official **ISKN_API** SDK (2015), included in [github.com/ISKN/Pulse](https://github.com/ISKN/Pulse) (`Pulse/src/Slate/ISKN_API/x64_Linux_GCC`) | Headers with the structures of the events. The debug library, `libISKN_APId.so`, keeps the internal names of its functions (`BlockManager::DecodeBlock`, `crc16_ccitt`…) |

## USB transport

* **VID `0x2C87`, PID `0x0001`.** RepaperStudio calls `hid_enumerate(0x2C87, 1)` at `0x575018` (hidapi, statically linked).
* **HID**, with **64-byte** reports. Functions `SlateHID::sendData` (`0x57C2B0`) and `SlateHIDReader` (`0x5A6C20`).
  * Output: `0x04` (Report ID) + 63 bytes of data, padded with zeros. Anything over 63 bytes is split into several reports.
  * Input: `hid_read` of 64 bytes; the first byte (Report ID) is dropped and the other 63 are joined into a continuous stream.
* **CDC-ACM serial port** (`/dev/ttyACM*`): what the old SDK uses on Linux (`IUSBLayer`, raw mode). The stream of blocks is the same.
* **Bluetooth LE**: service `0x5454` (UUID `00005454-0000-1000-8000-00805f9b34fb`). Not implemented yet.

## Format of a block (in both directions)

```
B3 A5 E1 | type:u8 | data[N(type)] | crc16:u16 LE
```

* The CRC is **CRC-16/CCITT-XMODEM** (polynomial 0x1021, initial value 0, not reflected), computed **over the data only**.
* `N` is fixed for each type. The table is at `RepaperStudio.exe:0x647A40`, and the one of the SDK in `BlockManager::InitDataBlockSize`.
* When an unknown type arrives, the receiver drops it and looks for the signature again.

Comparing bytes, without running anything, the CRC tables of the SDK, of RepaperStudio and of this project are identical, and the size tables match.

## Computer → tablet

| Type | Data | Meaning |
|---|---|---|
| `0x34` | `u8 req` | REQUEST: 1 status, 2 description, 3 object status, 4 pen2D, 5 pen3D, 6 object 3D, 7 accelerometer, 9 disk, 10 directory, 11 new page |
| `0x33` | `u16 mask` | SUBSCRIBE, old firmware |
| `0x3D` | `u64 mask` | SUBSCRIBE, new firmware (see below) |

Bits of the mask: 0 status, 1 software events, 2 pen2D, 3 pen3D, 4 object 3D, 5 accelerometer, 6 hardware, 7 disk, 8 error.
When it connects, RepaperStudio sends **`0xC3`** (`CoreSlateController::sendSubscribeCommandToTheDiscoveredSlate`, `0x4C788D`). It turns the bits of the pen on later.

How `0x3D` is chosen (`0x565430`), with `fw[]` being the bytes of the firmware version:
- If `fw[0] > 6 && fw[2] > 4`.
- Also if `3 <= fw[0] <= 6 && fw[2] > 0x18`.
- Otherwise, `0x33` is used.

## Tablet → computer

The dispatcher of incoming blocks is at `0x55D3B0` (jump table at `0x1803D40`).

| Type | Size | Contents |
|---|---|---|
| `0x01` | 2 | battery %, charging |
| `0x02` | 36 | `u16` width, height, active area width, active area height, left, top · name[20] · firmware[4] |
| `0x03` | 2 | objectID, kind (1 in, 2 out, 3 handshake every second) |
| `0x04` | 9 | Pen2D: `s16` X, Y, Rx, Ry · `u8` contact |
| `0x05` | 13 | Pen3D: `s16` X, Y, Z, ZPaper, Rx, Ry · `u8` contact (Repaper negates Z if it is > 0) |
| `0x06` | 10 | Object 3D: `s16` X, Y, Z, Rx, Ry |
| `0x07` | 13 | Accelerometer: `f32` Ax, Ay, Az · `u8` |
| `0x08` | 1 | Hardware (jump table at `0x1803ED8`): 2 and 3 short press of buttons 1 and 2, 4 and 5 long press, 6 and 7 SD card, `0x0A`–`0x0E` a button (1 to 5) goes down, `0x0F`–`0x13` it goes up. In the 2015 SDK (original Slate), 4 and 5 were the SD card |
| `0x09` | 7 | Disk: `u8` state, `u32` free space, `u16` number of files |
| `0x0D` | 5 | Error: `u8` code, `s32` parameter |
| `0x11` | 13 | **Floating point Pen2D** (Repaper): `f32` X, Y · `s16` Rx, Ry · `u8` contact |
| the rest | see `protocol.py` | Not identified yet (`0x0F`, `0x13`, `0x14`, `0x2D`–`0x3C`, `0x60`–`0x66`) |

**Units.** Coordinate in mm = raw value × scale. The scale is 0.01 if the width of the tablet is > 9999, and 0.1 otherwise (`EventDescription::computeScalingFactor`).

## Pending

1. Check the codes of the buttons with the tablet.
2. Find out which bit turns the `0x11` blocks on.
3. Identify the new blocks: the files on the SD card (Repaper Only mode) and the pressure (`pen3DPressure`).
4. Bluetooth LE.
