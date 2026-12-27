"""Minimal drawing app (Tkinter): shows the pen live, draws the strokes and exports to SVG.

Keys:  c = clear   s = save SVG   r = rotate 90°   h/v = mirror horizontally/vertically
       + / - = width   q = quit
"""

from __future__ import annotations

import queue
import time
import tkinter as tk
from tkinter import filedialog

from . import protocol as P

# Default page size (mm), in case the tablet does not send its active area
DEFAULT_W_MM, DEFAULT_H_MM = 216.0, 280.0


class DrawApp:
    def __init__(self, root: tk.Tk, slate, args):
        self.root, self.slate, self.args = root, slate, args
        self.q: queue.Queue = queue.Queue()
        self.strokes: list[list[tuple[float, float]]] = []
        self.current: list[tuple[float, float]] | None = None
        self.width = 1.5
        self.rot = (getattr(args, "rotate", 0) or 0) // 90
        self.flip_h = self.flip_v = False
        self.page_w, self.page_h = DEFAULT_W_MM, DEFAULT_H_MM
        self.origin = (0.0, 0.0)

        root.title("repaper-linux")
        cw, ch = (1000, 720) if self.rot % 2 else (640, 820)
        self.canvas = tk.Canvas(root, bg="white", width=cw, height=ch, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.status = tk.StringVar(value="Connecting…")
        tk.Label(root, textvariable=self.status, anchor="w", font=("TkFixedFont", 9)).pack(fill="x")
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        for key, fn in {
            "c": self.clear,
            "s": self.save_svg,
            "r": self.rotate,
            "h": self.toggle_h,
            "v": self.toggle_v,
            "plus": lambda: self.set_width(+0.5),
            "minus": lambda: self.set_width(-0.5),
            "q": root.destroy,
        }.items():
            root.bind(f"<KeyPress-{key}>", lambda e, f=fn: f())
        slate.on_event(lambda ev, blk: self.q.put(ev))
        self.cursor = None
        self.last_pen = None
        root.after(15, self.poll)

    # ------------------------------------------------------------ geometry
    def _apply_desc(self, d: P.Description) -> None:
        s = d.scale
        if d.zone_width and d.zone_height:
            self.page_w, self.page_h = d.zone_width * s, d.zone_height * s
            self.origin = (d.zone_left * s, d.zone_top * s)
        self.redraw()

    def to_canvas(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        x, y = x_mm - self.origin[0], y_mm - self.origin[1]
        w, h = self.page_w, self.page_h
        if self.flip_h:
            x = w - x
        if self.flip_v:
            y = h - y
        for _ in range(self.rot):
            x, y, w, h = h - y, x, h, w
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        k = min(cw / w, ch / h)
        ox, oy = (cw - w * k) / 2, (ch - h * k) / 2
        return ox + x * k, oy + y * k

    def _k(self) -> float:
        w, h = (self.page_h, self.page_w) if self.rot % 2 else (self.page_w, self.page_h)
        return min(self.canvas.winfo_width() / w, self.canvas.winfo_height() / h)

    # ------------------------------------------------------------ events
    def poll(self) -> None:
        n = 0
        while n < 500:
            try:
                ev = self.q.get_nowait()
            except queue.Empty:
                break
            n += 1
            self.handle(ev)
        self.update_status()
        self.root.after(15, self.poll)

    def handle(self, ev) -> None:
        if isinstance(ev, P.Description):
            self._apply_desc(ev)
        elif isinstance(ev, P.Pen):
            s = 1.0 if ev.source == 0x11 else self.slate.scale
            x, y = ev.x * s, ev.y * s
            self.last_pen = (x, y, ev)
            if ev.contact:
                if self.current is None:
                    self.current = []
                    self.strokes.append(self.current)
                if self.current:
                    a = self.to_canvas(*self.current[-1])
                    b = self.to_canvas(x, y)
                    self.canvas.create_line(
                        *a,
                        *b,
                        width=max(1, self.width * self._k() / 4),
                        capstyle="round",
                        fill="black",
                        tags="ink",
                    )
                self.current.append((x, y))
            else:
                self.current = None
            self.draw_cursor(x, y, ev.contact)
        elif isinstance(ev, P.Software) and ev.kind == 2:  # the pen left the field
            self.current = None
            self.canvas.delete("cursor")
        elif isinstance(ev, P.Hardware) and ev.event == 2:  # button 1: new page
            self.clear()
        elif isinstance(ev, Exception):
            self.status.set(f"ERROR: {ev}")

    def draw_cursor(self, x, y, contact) -> None:
        self.canvas.delete("cursor")
        cx, cy = self.to_canvas(x, y)
        r = 3 if contact else 6
        self.canvas.create_oval(
            cx - r,
            cy - r,
            cx + r,
            cy + r,
            outline="red" if contact else "#2a7",
            width=2,
            tags="cursor",
        )

    def update_status(self) -> None:
        d, st = self.slate.description, self.slate.status
        parts = []
        if d:
            parts.append(f"{d.name} fw {d.firmware_str}")
        if st:
            parts.append(f"battery {st.battery}%{' ⚡' if st.charging else ''}")
        if self.last_pen:
            x, y, ev = self.last_pen
            z = f" z={ev.z * self.slate.scale:.1f}" if ev.z is not None else ""
            parts.append(f"x={x:6.1f} y={y:6.1f}{z} mm {'✎' if ev.contact else '·'}")
        parts.append(f"strokes {len(self.strokes)}")
        if not self.slate.rx_bytes:
            parts.append("no data yet…")
        self.status.set("  |  ".join(parts))

    # ------------------------------------------------------------ actions
    def redraw(self) -> None:
        self.canvas.delete("all")
        x0, y0 = self.to_canvas(self.origin[0], self.origin[1])
        x1, y1 = self.to_canvas(self.origin[0] + self.page_w, self.origin[1] + self.page_h)
        self.canvas.create_rectangle(
            min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), outline="#ccc", dash=(3, 3)
        )
        w = max(1, self.width * self._k() / 4)
        for s in self.strokes:
            if len(s) > 1:
                pts = [c for p in s for c in self.to_canvas(*p)]
                self.canvas.create_line(
                    *pts, width=w, capstyle="round", joinstyle="round", tags="ink"
                )

    def clear(self) -> None:
        self.strokes.clear()
        self.current = None
        self.redraw()

    def rotate(self) -> None:
        self.rot = (self.rot + 1) % 4
        self.redraw()

    def toggle_h(self) -> None:
        self.flip_h = not self.flip_h
        self.redraw()

    def toggle_v(self) -> None:
        self.flip_v = not self.flip_v
        self.redraw()

    def set_width(self, d: float) -> None:
        self.width = max(0.5, self.width + d)
        self.redraw()

    def save_svg(self) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=".svg",
            filetypes=[("SVG", "*.svg")],
            initialfile=time.strftime("repaper-%Y%m%d-%H%M%S.svg"),
        )
        if path:
            with open(path, "w") as f:
                f.write(
                    strokes_to_svg(
                        self.strokes, self.page_w, self.page_h, self.origin, self.width / 4
                    )
                )


def strokes_to_svg(strokes, w_mm, h_mm, origin=(0.0, 0.0), stroke_mm=0.4) -> str:
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_mm:.1f}mm" height="{h_mm:.1f}mm" '
        f'viewBox="0 0 {w_mm:.2f} {h_mm:.2f}">',
        f'<g fill="none" stroke="black" stroke-width="{stroke_mm:.2f}" stroke-linecap="round" '
        f'stroke-linejoin="round">',
    ]
    for s in strokes:
        if len(s) > 1:
            pts = " ".join(f"{x - origin[0]:.2f},{y - origin[1]:.2f}" for x, y in s)
            out.append(f'<polyline points="{pts}"/>')
    out.append("</g></svg>\n")
    return "\n".join(out)


def main(args) -> int:
    from .device import Slate

    if getattr(args, "demo", False):
        from .demo import DemoTransport

        slate = Slate(transport=DemoTransport())
    else:
        slate = Slate(path=args.dev, raw_log=args.raw, check_crc=not args.no_crc)
    root = tk.Tk()
    DrawApp(root, slate, args)
    import threading

    threading.Thread(
        target=slate.connect, kwargs=dict(mask=args.mask, fmt=args.fmt), daemon=True
    ).start()
    try:
        root.mainloop()
    finally:
        slate.close()
    return 0
