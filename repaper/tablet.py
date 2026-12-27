"""Graphics tablet mode: turns the pen into a system input device (uinput)."""

from __future__ import annotations

import signal
import threading
import time

from . import protocol as P
from .device import Slate
from .uinput import VirtualKeyboard, VirtualTablet


def make_mapper(d: P.Description, rotate: int):
    """Return (max_x, max_y, f) with f(x, y) -> (X, Y) in raw units.

    rotate = degrees the tablet is turned clockwise from its normal portrait position
    (0, 90, 180, 270).
    """
    W, H = d.zone_width, d.zone_height
    x0, y0 = d.zone_left, d.zone_top
    if rotate == 0:
        return W, H, lambda x, y: (x - x0, y - y0)
    if rotate == 90:
        return H, W, lambda x, y: (H - (y - y0), x - x0)
    if rotate == 180:
        return W, H, lambda x, y: (W - (x - x0), H - (y - y0))
    if rotate == 270:
        return H, W, lambda x, y: (y - y0, W - (x - x0))
    raise ValueError("rotate must be 0, 90, 180 or 270")


def button_of(ev) -> int | None:
    """Button (1 or 2) of a hardware event; short and long presses do the same."""
    return {2: 1, 4: 1, 3: 2, 5: 2}.get(ev.event) if isinstance(ev, P.Hardware) else None


def open_keyboard(keys: set[int]) -> VirtualKeyboard | None:
    """Keyboard for the buttons. Without it, the pen still works."""
    if not keys:
        return None
    try:
        return VirtualKeyboard(keys)
    except OSError as e:
        print(f"The tablet buttons will not work: {e}")
        return None


def run(args) -> int:
    slate = Slate(path=args.dev, raw_log=args.raw, check_crc=not args.no_crc)
    slate.connect(mask=args.mask, fmt=args.fmt)
    # Just plugged in, the tablet may take a while to answer: try again.
    for _ in range(10):
        if slate.description is not None:
            break
        slate.request(P.REQ_DESCRIPTION)
        slate._desc_evt.wait(1.0)
    if slate.description is not None:
        slate.subscribe(args.mask, args.fmt)
    d = slate.description
    if d is None or not d.zone_width:
        print("The tablet did not send its description; the active area is unknown.")
        slate.close()
        return 1
    max_x, max_y, mapxy = make_mapper(d, args.rotate)
    unit_per_mm = round(1 / d.scale)
    hover_raw = int(args.hover_mm * unit_per_mm)
    vt = VirtualTablet(max_x, max_y, unit_per_mm, max_distance=hover_raw)
    shortcuts = {1: args.button1, 2: args.button2}
    keyboard = open_keyboard({key for keys in shortcuts.values() for key in keys})
    lock = threading.Lock()
    has_3d = [False]

    def on_event(ev, blk):
        if isinstance(ev, Exception):
            print("ERROR:", ev)
            stop.set()
            return
        button = button_of(ev)
        if button and keyboard and shortcuts[button]:
            keyboard.press(shortcuts[button])
            return
        if not isinstance(ev, P.Pen) or ev.source == 0x11:
            return
        # If 3D events (with height) arrive, only those are used, to avoid duplicates.
        if ev.source == 0x05:
            has_3d[0] = True
        elif has_3d[0]:
            return
        with lock:
            if ev.z is not None and not ev.contact and ev.z > hover_raw:
                vt.leave()
                return
            X, Y = mapxy(ev.x, ev.y)
            vt.update(X, Y, ev.contact, distance=ev.z)

    stop = threading.Event()
    slate.on_event(on_event)
    signal.signal(signal.SIGTERM, lambda *a: stop.set())
    print(
        f"Tablet '{d.name}' is now a graphics tablet (turned {args.rotate}°, "
        f"area {max_x * d.scale:.0f}×{max_y * d.scale:.0f} mm). Press Ctrl+C to quit."
    )
    try:
        while not stop.is_set():
            time.sleep(0.5)
            with lock:
                # If the pen stops being received, release it so that no click gets stuck.
                if vt.in_range and time.time() - slate.last_rx > 0.3:
                    vt.leave()
    except KeyboardInterrupt:
        pass
    finally:
        with lock:
            vt.close()
            if keyboard:
                keyboard.close()
        slate.close()
    return 0
