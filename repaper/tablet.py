"""Modo tableta gráfica: convierte el lápiz en un dispositivo de entrada del sistema (uinput)."""
from __future__ import annotations

import signal
import threading
import time

from . import protocol as P
from .device import Slate
from .uinput import VirtualKeyboard, VirtualTablet


def make_mapper(d: P.Description, rotate: int):
    """Devuelve (max_x, max_y, f) con f(x, y) -> (X, Y) en unidades crudas.

    rotate = grados que está girada la tableta en sentido horario respecto a su
    posición vertical normal (0, 90, 180, 270).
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
    raise ValueError("rotate debe ser 0, 90, 180 o 270")


def boton(ev) -> int | None:
    """Botón (1 o 2) al que corresponde un evento de hardware; corta y larga hacen lo mismo."""
    return {2: 1, 4: 1, 3: 2, 5: 2}.get(ev.event) if isinstance(ev, P.Hardware) else None


def run(args) -> int:
    slate = Slate(path=args.dev, raw_log=args.raw, check_crc=not args.no_crc)
    slate.connect(mask=args.mask, fmt=args.fmt)
    # Recién enchufada, la tableta puede tardar en contestar: se reintenta.
    for _ in range(10):
        if slate.description is not None:
            break
        slate.request(P.REQ_DESCRIPTION)
        slate._desc_evt.wait(1.0)
    if slate.description is not None:
        slate.subscribe(args.mask, args.fmt)
    d = slate.description
    if d is None or not d.zone_width:
        print("La tableta no envió su descripción; no puedo calcular la zona activa.")
        slate.close()
        return 1
    max_x, max_y, mapxy = make_mapper(d, args.rotate)
    unit_per_mm = round(1 / d.scale)
    hover_raw = int(args.hover_mm * unit_per_mm)
    vt = VirtualTablet(max_x, max_y, unit_per_mm, max_distance=hover_raw)
    atajos = {1: args.boton1, 2: args.boton2}
    teclas = {k for a in atajos.values() for k in a}
    vk = VirtualKeyboard(teclas) if teclas else None
    lock = threading.Lock()
    has_3d = [False]

    def on_event(ev, blk):
        if isinstance(ev, Exception):
            print("ERROR:", ev)
            stop.set()
            return
        b = boton(ev)
        if b and vk and atajos[b]:
            vk.pulsar(atajos[b])
            return
        if not isinstance(ev, P.Pen) or ev.source == 0x11:
            return
        # Si llegan eventos 3D (con altura), se usan solo esos para no duplicar.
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
    print(f"Tableta '{d.name}' activa como tableta gráfica (giro {args.rotate}°, "
          f"zona {max_x * d.scale:.0f}×{max_y * d.scale:.0f} mm). Ctrl+C para salir.")
    try:
        while not stop.is_set():
            time.sleep(0.5)
            with lock:
                # Si se deja de recibir el lápiz, se suelta para no dejar un clic pegado.
                if vt.in_range and time.time() - slate.last_rx > 0.3:
                    vt.leave()
    except KeyboardInterrupt:
        pass
    finally:
        with lock:
            vt.close()
            if vk:
                vk.close()
        slate.close()
    return 0
