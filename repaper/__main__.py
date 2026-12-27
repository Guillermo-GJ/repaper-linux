"""
Uso:
  python3 -m repaper list                 # lista tabletas ISKN detectadas
  python3 -m repaper sniff [opciones]     # conecta y muestra los eventos
  python3 -m repaper draw  [opciones]     # app de dibujo (Tk); --demo para probar sin tableta
  python3 -m repaper tablet [--rotate 90] # tableta gráfica del sistema (mueve el puntero)
  python3 -m repaper replay FICHERO.bin  # decodifica una captura hecha con --raw

Opciones comunes:
  --dev /dev/hidrawN|/dev/ttyACMN   dispositivo concreto (por defecto: autodetección)
  --mask 0x..                       máscara de suscripción (por defecto 0xCF)
  --fmt auto|old|new                formato de suscripción (0x33/u16 o 0x3D/u64)
  --raw captura.bin                 guarda todo lo enviado/recibido (para analizar)
  --no-crc                          no descartar bloques con CRC incorrecto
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
        print("No hay ninguna tableta ISKN (VID 2c87) conectada.")
        return 1
    for d in devs:
        print(f"{d.kind:7s} {d.path:14s} {d.vid:04x}:{d.pid:04x}  {d.info}")
    return 0


def _fmt_event(ev, scale: float) -> str:
    if isinstance(ev, P.Pen):
        s = scale if ev.source != 0x11 else 1.0
        z = f" z={ev.z * scale:7.2f}" if ev.z is not None else ""
        return (f"PEN[{ev.source:#04x}] x={ev.x * s:7.2f} y={ev.y * s:7.2f}{z} mm  "
                f"rot=({ev.rx:.0f},{ev.ry:.0f}) {'TOCA' if ev.contact else 'aire'}")
    return repr(ev)


def cmd_sniff(args) -> int:
    from .device import Slate
    slate = Slate(path=args.dev, raw_log=args.raw, check_crc=not args.no_crc)
    print(f"Conectado a {slate.t.path}")

    def show(ev, blk):
        if isinstance(ev, Exception):
            print("ERROR:", ev)
            return
        if args.only_pen and not isinstance(ev, P.Pen):
            return
        if isinstance(ev, P.Software) and ev.kind == 3 and not args.verbose:
            return
        crc = "" if blk is None or blk.crc_ok else " (CRC MAL)"
        print(f"{time.strftime('%H:%M:%S')} {_fmt_event(ev, slate.scale)}{crc}")

    slate.on_event(show)
    slate.connect(mask=args.mask, fmt=args.fmt)
    if slate.description:
        d = slate.description
        print(f"Tableta '{d.name}' firmware {d.firmware_str}  tamaño {d.slate_width}x{d.slate_height}"
              f"  zona activa {d.zone_width}x{d.zone_height}@({d.zone_left},{d.zone_top})  escala {d.scale} mm")
    else:
        print("(No llegó el bloque DESCRIPTION; se enviaron ambos formatos de suscripción)")
    try:
        last = 0
        while True:
            time.sleep(1)
            if time.time() - last > 5:
                last = time.time()
                if slate.rx_bytes == 0:
                    print("... aún no llega nada. Mueve el lápiz sobre la tableta o prueba --fmt new / --mask 0xffff")
    except KeyboardInterrupt:
        pass
    finally:
        print("estadísticas:", slate.decoder.stats, "bytes:", slate.rx_bytes)
        slate.close()
    return 0


def cmd_replay(args) -> int:
    dec = P.StreamDecoder(check_crc=not args.no_crc)
    with open(args.file, "rb") as f:
        data = f.read()
    i = 0
    while i + 3 <= len(data):
        d = chr(data[i]); n = int.from_bytes(data[i + 1:i + 3], "little")
        chunk = data[i + 3:i + 3 + n]; i += 3 + n
        if d == ">":
            print(">>", chunk.hex(" "))
            continue
        for blk in dec.feed(chunk):
            print("<<", _fmt_event(P.parse_block(blk), 0.01))
    print("estadísticas:", dec.stats)
    return 0


def cmd_draw(args) -> int:
    from .gui import main as gui_main
    return gui_main(args)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="repaper", description="Cliente libre para tabletas ISKN Repaper/Slate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    s = sub.add_parser("sniff"); _common(s)
    s.add_argument("--only-pen", action="store_true")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_sniff)
    d = sub.add_parser("draw"); _common(d)
    d.add_argument("--demo", action="store_true", help="sin tableta: datos simulados")
    d.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0,
                   help="grados que está girada la tableta en sentido horario (0 = vertical)")
    d.set_defaults(fn=cmd_draw)
    t = sub.add_parser("tablet", help="usar como tableta gráfica del sistema"); _common(t)
    t.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], default=0,
                   help="grados que está girada la tableta en sentido horario (0 = vertical)")
    t.add_argument("--hover-mm", type=float, default=20.0,
                   help="altura máxima (mm) a la que el lápiz aún mueve el puntero")
    from .uinput import codigos

    def atajo(s: str) -> list[int]:
        try:
            return codigos(s)
        except ValueError as e:
            raise argparse.ArgumentTypeError(str(e)) from None
    t.add_argument("--boton1", type=atajo, default="f9", metavar="TECLAS",
                   help="atajo que manda el botón 1 (por defecto f9: goma en la pizarra); «nada» lo desactiva")
    t.add_argument("--boton2", type=atajo, default="ctrl+z", metavar="TECLAS",
                   help="atajo que manda el botón 2 (por defecto ctrl+z: deshacer)")
    t.set_defaults(fn=lambda a: __import__("repaper.tablet", fromlist=["run"]).run(a))
    r = sub.add_parser("replay"); r.add_argument("file"); r.add_argument("--no-crc", action="store_true")
    r.set_defaults(fn=cmd_replay)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except PermissionError as e:
        print(f"Sin permiso para abrir el dispositivo ({e}). Instala la regla udev: "
              "sudo cp udev/70-repaper.rules /etc/udev/rules.d/ && sudo udevadm control --reload && "
              "sudo udevadm trigger  (y reconecta la tableta)", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
