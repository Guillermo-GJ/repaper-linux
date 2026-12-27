"""Dispositivo de tableta virtual con /dev/uinput (solo biblioteca estándar).

El sistema (libinput: GNOME, KDE, X11 y Wayland) lo ve como una tableta gráfica normal:
la punta mueve el puntero, el contacto hace clic y la tableta se puede configurar en los
ajustes de "Tableta de dibujo".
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
BTN_TOOL_PEN, BTN_TOUCH, BTN_STYLUS, BTN_STYLUS2 = 0x140, 0x14A, 0x14B, 0x14C
INPUT_PROP_POINTER = 0x00
BUS_USB = 0x03

# --- linux/uinput.h
def _IOW(nr: int, size: int) -> int:
    return (1 << 30) | (size << 16) | (ord("U") << 8) | nr

UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
UI_DEV_SETUP = _IOW(3, 92)        # struct uinput_setup
UI_ABS_SETUP = _IOW(4, 28)        # struct uinput_abs_setup
UI_SET_EVBIT = _IOW(100, 4)
UI_SET_KEYBIT = _IOW(101, 4)
UI_SET_ABSBIT = _IOW(103, 4)
UI_SET_PROPBIT = _IOW(110, 4)

PRESSURE_MAX = 1023

# Teclas que se pueden asignar a los botones de la tableta (posición física, teclado QWERTY)
TECLAS = {"ctrl": 29, "shift": 42, "mayus": 42, "alt": 56, "super": 125, "espacio": 57, "intro": 28,
          "esc": 1, "tab": 15, "supr": 111, "retroceso": 14, "repag": 104, "avpag": 109,
          "izquierda": 105, "derecha": 106, "arriba": 103, "abajo": 108,
          **{f"f{i}": 58 + i for i in range(1, 11)}, "f11": 87, "f12": 88,
          **{c: 2 + i for i, c in enumerate("1234567890")},
          **{c: 16 + i for i, c in enumerate("qwertyuiop")},
          **{c: 30 + i for i, c in enumerate("asdfghjkl")},
          **{c: 44 + i for i, c in enumerate("zxcvbnm")}}


def codigos(combinacion: str) -> list[int]:
    """'ctrl+z' -> [29, 44]. 'nada' -> []."""
    c = combinacion.strip().lower()
    if c in ("", "nada"):
        return []
    try:
        return [TECLAS[t.strip()] for t in c.split("+")]
    except KeyError as e:
        raise ValueError(f"tecla desconocida: {e.args[0]}. Valen: {', '.join(TECLAS)}") from None


class VirtualKeyboard:
    """Teclado virtual con el que los botones de la tableta mandan atajos a cualquier programa."""

    def __init__(self, teclas: set[int], name: str = "ISKN Repaper (botones)"):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
        for k in teclas:
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, k)
        fcntl.ioctl(self.fd, UI_DEV_SETUP, struct.pack("<4H80sI", BUS_USB, 0x2C87, 0x0002, 1, name.encode()[:79], 0))
        fcntl.ioctl(self.fd, UI_DEV_CREATE)

    def pulsar(self, teclas: list[int]) -> None:
        for valor, orden in ((1, teclas), (0, teclas[::-1])):
            for k in orden:
                os.write(self.fd, struct.pack("llHHi", 0, 0, EV_KEY, k, valor))
                os.write(self.fd, struct.pack("llHHi", 0, 0, EV_SYN, SYN_REPORT, 0))
            time.sleep(0.01)

    def close(self) -> None:
        try:
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            os.close(self.fd)


class VirtualTablet:
    """Tableta de lápiz. x/y en unidades crudas (0..max_x, 0..max_y); resolution = unidades/mm."""

    def __init__(self, max_x: int, max_y: int, resolution: int, max_distance: int = 0,
                 name: str = "ISKN Repaper (repaper-linux)", vid: int = 0x2C87, pid: int = 0x0001):
        try:
            self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except PermissionError as e:
            raise PermissionError(
                "No hay permiso para /dev/uinput. Instala la regla udev actualizada "
                "(udev/70-repaper.rules) y cierra y vuelve a abrir la sesión.") from e
        ioc = lambda req, val: fcntl.ioctl(self.fd, req, val)
        ioc(UI_SET_PROPBIT, INPUT_PROP_POINTER)
        ioc(UI_SET_EVBIT, EV_KEY)
        ioc(UI_SET_EVBIT, EV_ABS)
        for k in (BTN_TOOL_PEN, BTN_TOUCH, BTN_STYLUS, BTN_STYLUS2):
            ioc(UI_SET_KEYBIT, k)
        axes = [(ABS_X, 0, max_x, resolution), (ABS_Y, 0, max_y, resolution),
                (ABS_PRESSURE, 0, PRESSURE_MAX, 0)]
        if max_distance:
            axes.append((ABS_DISTANCE, 0, max_distance, 0))
        for code, lo, hi, res in axes:
            ioc(UI_SET_ABSBIT, code)
            # struct uinput_abs_setup { __u16 code; struct input_absinfo {value,min,max,fuzz,flat,res} }
            fcntl.ioctl(self.fd, UI_ABS_SETUP, struct.pack("<H2x6i", code, 0, lo, hi, 0, 0, res))
        # struct uinput_setup { struct input_id {bustype,vendor,product,version}; char name[80]; __u32 ff }
        setup = struct.pack("<4H80sI", BUS_USB, vid, pid, 1, name.encode()[:79], 0)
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

    def update(self, x: int, y: int, touching: bool, distance: int | None = None) -> None:
        x = max(0, min(self.max_x, int(x)))
        y = max(0, min(self.max_y, int(y)))
        if not self.in_range:
            self._emit(EV_KEY, BTN_TOOL_PEN, 1)
            self.in_range = True
        self._emit(EV_ABS, ABS_X, x)
        self._emit(EV_ABS, ABS_Y, y)
        if distance is not None:
            self._emit(EV_ABS, ABS_DISTANCE, 0 if touching else max(0, int(distance)))
        if touching != self.touching:
            self._emit(EV_ABS, ABS_PRESSURE, PRESSURE_MAX // 2 if touching else 0)
            self._emit(EV_KEY, BTN_TOUCH, int(touching))
            self.touching = touching
        self._syn()

    def button(self, which: int, pressed: bool) -> None:
        self._emit(EV_KEY, BTN_STYLUS if which == 1 else BTN_STYLUS2, int(pressed))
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

    def close(self) -> None:
        try:
            self.leave()
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            os.close(self.fd)
