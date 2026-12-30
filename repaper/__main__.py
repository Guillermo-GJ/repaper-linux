"""
Usage:
  python3 -m repaper list                  # list the ISKN tablets found
  python3 -m repaper sniff [options]       # connect and print the events
  python3 -m repaper draw [options]        # drawing app (Tk); --demo to try it without a tablet
  python3 -m repaper tablet [--rotate 90]  # system graphics tablet (moves the pointer)
  python3 -m repaper replay FILE.bin       # decode a capture made with --raw

Common options:
  --dev /dev/hidrawN|/dev/ttyACMN   use this device (default: detect it)
  --mask 0x..                       subscription mask (default: 0xCF)
  --fmt auto|old|new                subscription format (0x33/u16 or 0x3D/u64)
  --raw capture.bin                 save everything sent and received, for later analysis
  --no-crc                          keep blocks whose CRC is wrong
"""

from __future__ import annotations

import argparse
import sys
import time

from . import protocol as P


def _common(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--dev")
    ap.add_argument("--mask", type=lambda s: int(s, 0), default=P.DEFAULT_MASK)
    ap.add_argument("--fmt", choices=["auto", "old", "new"], default="auto")
    ap.add_argument("--raw")
    ap.add_argument("--no-crc", action="store_true")


def cmd_list(_args) -> int:
    from .transport import find_devices

    devs = find_devices()
    if not devs:
        print("No ISKN tablet (VID 2c87) is connected.")
        return 1
    for d in devs:
        print(f"{d.kind:7s} {d.path:14s} {d.vid:04x}:{d.pid:04x}  {d.info}")
    return 0


def _fmt_event(ev, scale: float) -> str:
    if isinstance(ev, P.Pen):
        s = scale if ev.source != 0x11 else 1.0
        z = f" z={ev.z * scale:7.2f}" if ev.z is not None else ""
        return (
            f"PEN[{ev.source:#04x}] x={ev.x * s:7.2f} y={ev.y * s:7.2f}{z} mm  "
            f"rot=({ev.rx:.0f},{ev.ry:.0f}) {'DOWN' if ev.contact else 'up'}"
        )
    return repr(ev)


def cmd_sniff(args) -> int:
    from .device import Slate

    slate = Slate(path=args.dev, raw_log=args.raw, check_crc=not args.no_crc)
    print(f"Connected to {slate.t.path}")

    def show(ev, blk):
        if isinstance(ev, Exception):
            print("ERROR:", ev)
            return
        if args.only_pen and not isinstance(ev, P.Pen):
            return
        if isinstance(ev, P.Software) and ev.kind == 3 and not args.verbose:
            return
        crc = "" if blk is None or blk.crc_ok else " (BAD CRC)"
        print(f"{time.strftime('%H:%M:%S')} {_fmt_event(ev, slate.scale)}{crc}")

    slate.on_event(show)
    slate.connect(mask=args.mask, fmt=args.fmt)
    if slate.description:
        d = slate.description
        print(
            f"Tablet '{d.name}' firmware {d.firmware_str}  size {d.slate_width}x{d.slate_height}"
            f"  active area {d.zone_width}x{d.zone_height}@({d.zone_left},{d.zone_top})"
            f"  scale {d.scale} mm"
        )
    else:
        print("(No DESCRIPTION block arrived; both subscription formats were sent)")
    try:
        last = 0
        while True:
            time.sleep(1)
            if time.time() - last > 5:
                last = time.time()
                if slate.rx_bytes == 0:
                    print(
                        "... nothing yet. Move the pen over the tablet, "
                        "or try --fmt new / --mask 0xffff"
                    )
    except KeyboardInterrupt:
        pass
    finally:
        print("statistics:", slate.decoder.stats, "bytes:", slate.rx_bytes)
        slate.close()
    return 0


def cmd_replay(args) -> int:
    dec = P.StreamDecoder(check_crc=not args.no_crc)
    with open(args.file, "rb") as f:
        data = f.read()
    i = 0
    while i + 3 <= len(data):
        d = chr(data[i])
        n = int.from_bytes(data[i + 1 : i + 3], "little")
        chunk = data[i + 3 : i + 3 + n]
        i += 3 + n
        if d == ">":
            print(">>", chunk.hex(" "))
            continue
        for blk in dec.feed(chunk):
            print("<<", _fmt_event(P.parse_block(blk), 0.01))
    print("statistics:", dec.stats)
    return 0


def cmd_draw(args) -> int:
    from .gui import main as gui_main

    return gui_main(args)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="repaper", description="Open client for ISKN Repaper/Slate tablets"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    s = sub.add_parser("sniff")
    _common(s)
    s.add_argument("--only-pen", action="store_true")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_sniff)
    d = sub.add_parser("draw")
    _common(d)
    d.add_argument("--demo", action="store_true", help="without a tablet: simulated data")
    d.add_argument(
        "--rotate",
        type=int,
        choices=[0, 90, 180, 270],
        default=0,
        help="degrees the tablet is turned clockwise (0 = portrait)",
    )
    d.set_defaults(fn=cmd_draw)
    t = sub.add_parser("tablet", help="use it as a system graphics tablet")
    _common(t)
    t.add_argument(
        "--rotate",
        type=int,
        choices=[0, 90, 180, 270],
        default=0,
        help="degrees the tablet is turned clockwise (0 = portrait)",
    )
    t.add_argument(
        "--hover-mm",
        type=float,
        default=40.0,
        help="maximum height (mm) at which the pen still moves the pointer",
    )
    from .tablet import parse_screen

    t.add_argument(
        "--pointer",
        choices=["mouse", "tablet"],
        default="mouse",
        help="what the system sees: a mouse (default) or a graphics tablet with its own pointer",
    )
    t.add_argument(
        "--screen",
        type=parse_screen,
        default="0,0,1,1",
        metavar="LEFT,TOP,WIDTH,HEIGHT",
        help="part of the desktop to use, as fractions, if there are several screens",
    )
    t.add_argument("--log", metavar="FILE", help="write what the pen does, to study it")
    from .uinput import parse_shortcut

    def shortcut(s: str) -> list[int]:
        try:
            return parse_shortcut(s)
        except ValueError as e:
            raise argparse.ArgumentTypeError(str(e)) from None

    t.add_argument(
        "--button1",
        type=shortcut,
        default="f9",
        metavar="KEYS",
        help="shortcut sent by button 1 (default: f9, the eraser in Tiza); 'none' turns it off",
    )
    t.add_argument(
        "--button2",
        type=shortcut,
        default="ctrl+z",
        metavar="KEYS",
        help="shortcut sent by button 2 (default: ctrl+z, undo)",
    )
    t.set_defaults(fn=lambda a: __import__("repaper.tablet", fromlist=["run"]).run(a))
    r = sub.add_parser("replay")
    r.add_argument("file")
    r.add_argument("--no-crc", action="store_true")
    r.set_defaults(fn=cmd_replay)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except PermissionError as e:
        print(
            f"No permission to open the device ({e}). Install the udev rule: "
            "sudo cp udev/70-repaper.rules /etc/udev/rules.d/ && sudo udevadm control --reload && "
            "sudo udevadm trigger  (and plug the tablet in again)",
            file=sys.stderr,
        )
        return 2
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
