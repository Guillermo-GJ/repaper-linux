"""Virtual mouse, tablet and keyboard on /dev/uinput (standard library only).

The pen can be seen by the system (libinput: GNOME, KDE, X11 and Wayland) in two ways:

* VirtualMouse, a mouse that points at exact positions, like the one of virtual machines. There is
  a single pointer, the usual one, and it works the same in every program.
* VirtualTablet, a graphics tablet. It could have pressure and it appears in the settings, but
  Wayland gives it a pointer of its own: GNOME 50 leaves it on the corner of the screen when the pen
  is away, and Qt does not change its shape unless the mouse is also over the window.
"""

from __future__ import annotations

import fcntl
import os
import struct
import time

# --- linux/input-event-codes.h
EV_SYN, EV_KEY, EV_ABS = 0x00, 0x01, 0x03
SYN_REPORT = 0
ABS_X, ABS_Y, ABS_PRESSURE, ABS_DISTANCE = 0x00, 0x01, 0x18, 0x19
BTN_LEFT, BTN_RIGHT, BTN_MIDDLE = 0x110, 0x111, 0x112
BTN_TOOL_PEN, BTN_TOUCH, BTN_STYLUS, BTN_STYLUS2 = 0x140, 0x14A, 0x14B, 0x14C
INPUT_PROP_POINTER = 0x00
BUS_USB = 0x03


# --- linux/uinput.h
def _IOW(nr: int, size: int) -> int:
    return (1 << 30) | (size << 16) | (ord("U") << 8) | nr


UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UI_DEV_SETUP = _IOW(3, 92)  # struct uinput_setup
UI_ABS_SETUP = _IOW(4, 28)  # struct uinput_abs_setup
UI_SET_EVBIT = _IOW(100, 4)
UI_SET_KEYBIT = _IOW(101, 4)
UI_SET_ABSBIT = _IOW(103, 4)
UI_SET_PROPBIT = _IOW(110, 4)

PRESSURE_MAX = 1023

# Keys that can be assigned to the tablet buttons (physical position, QWERTY keyboard)
KEYS = {
    "ctrl": 29,
    "shift": 42,
    "alt": 56,
    "super": 125,
    "space": 57,
    "enter": 28,
    "esc": 1,
    "tab": 15,
    "delete": 111,
    "backspace": 14,
    "pageup": 104,
    "pagedown": 109,
    "left": 105,
    "right": 106,
    "up": 103,
    "down": 108,
    **{f"f{i}": 58 + i for i in range(1, 11)},
    "f11": 87,
    "f12": 88,
    **{c: 2 + i for i, c in enumerate("1234567890")},
    **{c: 16 + i for i, c in enumerate("qwertyuiop")},
    **{c: 30 + i for i, c in enumerate("asdfghjkl")},
    **{c: 44 + i for i, c in enumerate("zxcvbnm")},
}


def parse_shortcut(text: str) -> list[int]:
    """'ctrl+z' -> [29, 44]. 'none' -> []."""
    text = text.strip().lower()
    if text in ("", "none"):
        return []
    try:
        return [KEYS[key.strip()] for key in text.split("+")]
    except KeyError as e:
        raise ValueError(f"unknown key: {e.args[0]}. Valid keys: {', '.join(KEYS)}") from None


class VirtualKeyboard:
    """Virtual keyboard: the tablet buttons send shortcuts to any program with it."""

    def __init__(self, keys: set[int], name: str = "ISKN Repaper (buttons)"):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
        for k in keys:
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, k)
        fcntl.ioctl(
            self.fd,
            UI_DEV_SETUP,
            struct.pack("<4H80sI", BUS_USB, 0x2C87, 0x0002, 1, name.encode()[:79], 0),
        )
        fcntl.ioctl(self.fd, UI_DEV_CREATE)

    def press(self, keys: list[int]) -> None:
        for value, order in ((1, keys), (0, keys[::-1])):
            for k in order:
                os.write(self.fd, struct.pack("llHHi", 0, 0, EV_KEY, k, value))
                os.write(self.fd, struct.pack("llHHi", 0, 0, EV_SYN, SYN_REPORT, 0))
            time.sleep(0.01)

    def close(self) -> None:
        try:
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            os.close(self.fd)


class PointingDevice:
    """Device with absolute positions: x/y in raw units (0..max_x, 0..max_y)."""

    def __init__(
        self,
        name: str,
        product: int,
        keys: tuple[int, ...],
        axes: list[tuple[int, int, int]],  # code, maximum and units/mm
        max_x: int,
        max_y: int,
    ):
        try:
            self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except PermissionError as e:
            raise PermissionError(
                "No permission for /dev/uinput. Install the current udev rule "
                "(udev/70-repaper.rules) and log out and in again."
            ) from e

        def ioc(req: int, val: int) -> None:
            fcntl.ioctl(self.fd, req, val)

        ioc(UI_SET_PROPBIT, INPUT_PROP_POINTER)
        ioc(UI_SET_EVBIT, EV_KEY)
        ioc(UI_SET_EVBIT, EV_ABS)
        for key in keys:
            ioc(UI_SET_KEYBIT, key)
        for code, maximum, resolution in axes:
            ioc(UI_SET_ABSBIT, code)
            # struct uinput_abs_setup
            #   { __u16 code; struct input_absinfo {value,min,max,fuzz,flat,res} }
            info = struct.pack("<H2x6i", code, 0, 0, maximum, 0, 0, resolution)
            fcntl.ioctl(self.fd, UI_ABS_SETUP, info)
        # struct uinput_setup
        #   { struct input_id {bustype,vendor,product,version}; char name[80]; __u32 ff }
        setup = struct.pack("<4H80sI", BUS_USB, 0x2C87, product, 1, name.encode()[:79], 0)
        fcntl.ioctl(self.fd, UI_DEV_SETUP, setup)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)
        self.max_x, self.max_y = max_x, max_y
        self.in_range = False
        self.touching = False

    def _emit(self, etype: int, code: int, value: int) -> None:
        t = time.time()
        os.write(self.fd, struct.pack("llHHi", int(t), int((t % 1) * 1e6), etype, code, value))

    def _syn(self) -> None:
        self._emit(EV_SYN, SYN_REPORT, 0)

    def _move(self, x: float, y: float) -> None:
        self._emit(EV_ABS, ABS_X, max(0, min(self.max_x, int(x))))
        self._emit(EV_ABS, ABS_Y, max(0, min(self.max_y, int(y))))

    def update(self, x: float, y: float, touching: bool, distance: int | None = None) -> None:
        """The pen is at a position, touching the paper or at a distance from it."""
        raise NotImplementedError

    def leave(self) -> None:
        """The pen is not in use."""
        raise NotImplementedError

    def close(self) -> None:
        try:
            self.leave()
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            os.close(self.fd)


class VirtualMouse(PointingDevice):
    def __init__(self, max_x: int, max_y: int, resolution: int, max_distance: int = 0):
        super().__init__(
            "ISKN Repaper (pen)",
            0x0003,
            (BTN_LEFT, BTN_RIGHT, BTN_MIDDLE),
            [(ABS_X, max_x, resolution), (ABS_Y, max_y, resolution)],
            max_x,
            max_y,
        )

    def update(self, x: float, y: float, touching: bool, distance: int | None = None) -> None:
        self.in_range = True
        self._move(x, y)
        self._syn()
        if touching != self.touching:  # once it is there
            self._emit(EV_KEY, BTN_LEFT, int(touching))
            self._syn()
            self.touching = touching

    def leave(self) -> None:
        if self.touching:
            self._emit(EV_KEY, BTN_LEFT, 0)
            self._syn()
        self.in_range = self.touching = False


class VirtualTablet(PointingDevice):
    def __init__(self, max_x: int, max_y: int, resolution: int, max_distance: int = 0):
        super().__init__(
            "ISKN Repaper (repaper-linux)",  # libinput/local-overrides.quirks uses this name
            0x0001,
            (BTN_TOOL_PEN, BTN_TOUCH, BTN_STYLUS, BTN_STYLUS2),
            [
                (ABS_X, max_x, resolution),
                (ABS_Y, max_y, resolution),
                (ABS_PRESSURE, PRESSURE_MAX, 0),
                *([(ABS_DISTANCE, max_distance, 0)] if max_distance else []),
            ],
            max_x,
            max_y,
        )

    def update(self, x: float, y: float, touching: bool, distance: int | None = None) -> None:
        if not self.in_range:
            self._emit(EV_KEY, BTN_TOOL_PEN, 1)
            self.in_range = True
        self._move(x, y)
        if distance is not None:
            self._emit(EV_ABS, ABS_DISTANCE, 0 if touching else max(0, int(distance)))
        if touching != self.touching:
            self._emit(EV_ABS, ABS_PRESSURE, PRESSURE_MAX // 2 if touching else 0)
            self._emit(EV_KEY, BTN_TOUCH, int(touching))
            self.touching = touching
        self._syn()

    def leave(self) -> None:
        if self.touching:
            self._emit(EV_ABS, ABS_PRESSURE, 0)
            self._emit(EV_KEY, BTN_TOUCH, 0)
            self.touching = False
        if self.in_range:
            self._emit(EV_KEY, BTN_TOOL_PEN, 0)
            self.in_range = False
            self._syn()
