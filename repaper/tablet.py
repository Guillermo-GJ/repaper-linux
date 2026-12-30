"""Graphics tablet mode: the pen moves the pointer of the system (uinput)."""

from __future__ import annotations

import json
import signal
import threading
import time

from . import protocol as P
from .device import Slate
from .uinput import VirtualKeyboard, VirtualMouse, VirtualTablet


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


def parse_screen(text: str) -> tuple[float, float, float, float]:
    """'0.5,0,0.5,1' -> the right half of the desktop."""
    left, top, width, height = map(float, text.split(","))
    fits = left >= 0 and top >= 0 and left + width <= 1.001 and top + height <= 1.001
    if not fits or width <= 0 or height <= 0:
        raise ValueError("four fractions of the desktop: left,top,width,height")
    return left, top, width, height


def make_screen_mapper(screen: tuple[float, float, float, float], max_x: int, max_y: int):
    """Return f(x, y) that puts the tablet on a part of the desktop, like one of its screens."""
    left, top, width, height = screen

    def on_screen(x: float, y: float) -> tuple[float, float]:
        x, y = max(0, min(max_x, x)), max(0, min(max_y, y))
        return left * max_x + x * width, top * max_y + y * height

    return on_screen


MARGIN_MM = 1  # how far out of the active area the pen can go before it is released…
WRITING_MARGIN_MM = 10  # …and while it is writing
STILL_MM = 1  # less than this is noise, not a movement
STILL_SECONDS = 3
SILENCE_SECONDS = 0.3


class PenTracker:
    """Tells when the pen is in use.

    The tablet keeps sending positions while it senses the pen, even if it was left beside it.
    Without this, the system would show a second pointer stuck in a corner.
    """

    def __init__(self, mapper, unit_per_mm: int, hover_mm: float):
        self.max_x, self.max_y, self.map = mapper
        self.hover = hover_mm * unit_per_mm
        self.unit_per_mm = unit_per_mm
        self.still = STILL_MM * unit_per_mm
        self.last_position = None  # where it last moved to…
        self.last_movement = 0.0  # …and when
        self.last_event = 0.0

    def update(self, ev: P.Pen, now: float) -> tuple[float, float] | None:
        """Position of the pen on the virtual tablet, or None if it is not in use."""
        self.last_event = now
        x, y = self.map(ev.x, ev.y)
        margin = (WRITING_MARGIN_MM if ev.contact else MARGIN_MM) * self.unit_per_mm
        outside = not (-margin <= x <= self.max_x + margin and -margin <= y <= self.max_y + margin)
        # Depending on the model, the height is positive or negative.
        too_high = not ev.contact and ev.z is not None and abs(ev.z) > self.hover
        moved = (
            self.last_position is None
            or max(abs(x - self.last_position[0]), abs(y - self.last_position[1])) > self.still
        )
        if moved or ev.contact:
            self.last_position, self.last_movement = (x, y), now
        abandoned = now - self.last_movement > STILL_SECONDS
        return None if outside or too_high or abandoned else (x, y)

    def is_silent(self, now: float) -> bool:
        return now - self.last_event > SILENCE_SECONDS


class ButtonReader:
    """Tells which button was pressed.

    There are events for complete presses, short or long, and others for a button going down. If
    the tablet sends both, only the second ones count, so that a press is not repeated.
    """

    PRESSES = {2: 1, 4: 1, 3: 2, 5: 2}
    DOWN = {0x0A: 1, 0x0B: 2}

    def __init__(self):
        self.has_down = False

    def pressed(self, ev) -> int | None:
        """Button (1 or 2) that was pressed, or None if the event is something else."""
        if not isinstance(ev, P.Hardware):
            return None
        if ev.event in self.DOWN:
            self.has_down = True
            return self.DOWN[ev.event]
        return None if self.has_down else self.PRESSES.get(ev.event)


def open_keyboard(keys: set[int]) -> VirtualKeyboard | None:
    """Keyboard for the buttons. Without it, the pen still works."""
    if not keys:
        return None
    try:
        return VirtualKeyboard(keys)
    except OSError as e:
        print(f"The tablet buttons will not work: {e}")
        return None


class Log:
    """Writes what the pen does and what is made of it, one JSON per line, to study it later."""

    def __init__(self, path: str | None):
        self._file = open(path, "a", encoding="utf-8") if path else None
        self._start = time.monotonic()

    def write(self, **values) -> None:
        if self._file:
            values = {"t": round(time.monotonic() - self._start, 4), **values}
            self._file.write(json.dumps(values) + "\n")

    def close(self) -> None:
        if self._file:
            self._file.close()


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
    mapper = max_x, max_y, _ = make_mapper(d, args.rotate)
    unit_per_mm = round(1 / d.scale)
    tracker = PenTracker(mapper, unit_per_mm, args.hover_mm)
    log = Log(args.log)
    log.write(description=vars(d) | {"firmware": d.firmware_str}, rotate=args.rotate)
    device = {"mouse": VirtualMouse, "tablet": VirtualTablet}[args.pointer]
    vt = device(max_x, max_y, unit_per_mm, max_distance=int(tracker.hover))
    on_screen = make_screen_mapper(args.screen, max_x, max_y)
    shortcuts = {1: args.button1, 2: args.button2}
    keyboard = open_keyboard({key for keys in shortcuts.values() for key in keys})
    buttons = ButtonReader()
    lock = threading.Lock()
    has_3d = [False]

    def on_event(ev, blk):
        if isinstance(ev, Exception):
            print("ERROR:", ev)
            stop.set()
            return
        if not isinstance(ev, P.Pen):
            log.write(event=repr(ev))
        button = buttons.pressed(ev)
        if button and keyboard and shortcuts[button]:
            keyboard.press(shortcuts[button])
            return
        if isinstance(ev, P.Software) and ev.kind == 2:  # the pen left the field
            with lock:
                vt.leave()
            return
        if not isinstance(ev, P.Pen) or ev.source == 0x11:
            return
        # If 3D events (with height) arrive, only those are used, to avoid duplicates.
        if ev.source == 0x05:
            has_3d[0] = True
        elif has_3d[0]:
            return
        with lock:
            position = tracker.update(ev, time.time())
            used = position is not None
            log.write(x=ev.x, y=ev.y, z=ev.z, contact=ev.contact, source=ev.source, used=used)
            if position is None:
                return vt.leave()
            distance = None if ev.z is None else abs(ev.z)
            vt.update(*on_screen(*position), ev.contact, distance=distance)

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
                if vt.in_range and tracker.is_silent(time.time()):
                    log.write(silent=True)
                    vt.leave()
    except KeyboardInterrupt:
        pass
    finally:
        with lock:
            vt.close()
            if keyboard:
                keyboard.close()
        slate.close()
        log.close()
    return 0
