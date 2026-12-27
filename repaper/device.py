"""Connection with the tablet: reader thread, description request and subscription."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from . import protocol as P
from .transport import Transport, open_transport


class Slate:
    def __init__(
        self,
        transport: Transport | None = None,
        path: str | None = None,
        raw_log: str | None = None,
        check_crc: bool = True,
    ):
        self.t = transport or open_transport(path)
        self.decoder = P.StreamDecoder(check_crc=check_crc)
        self.description: P.Description | None = None
        self.status: P.Status | None = None
        self._listeners: list[Callable[[object, P.Block], None]] = []
        self._raw = open(raw_log, "ab") if raw_log else None
        self._stop = threading.Event()
        self._desc_evt = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.last_rx = 0.0
        self.rx_bytes = 0

    # ------------------------------------------------------------ API
    def on_event(self, cb: Callable[[object, P.Block], None]) -> None:
        self._listeners.append(cb)

    def start(self) -> None:
        self._thread.start()

    def send(self, data: bytes) -> None:
        if self._raw:
            self._raw.write(b">" + len(data).to_bytes(2, "little") + data)
        self.t.write(data)

    def request(self, req: int) -> None:
        self.send(P.cmd_request(req))

    def subscribe(self, mask: int, fmt: str = "auto") -> str:
        """fmt: 'old' (0x33/u16), 'new' (0x3D/u64) or 'auto' (depends on the firmware; if it is
        unknown, both are sent)."""
        if fmt == "auto":
            if self.description is not None:
                fmt = "new" if P.firmware_uses_64bit_subscribe(self.description.firmware) else "old"
            else:
                self.send(P.cmd_subscribe(mask, new_format=False))
                self.send(P.cmd_subscribe(mask, new_format=True))
                return "both"
        self.send(P.cmd_subscribe(mask, new_format=(fmt == "new")))
        return fmt

    def connect(self, mask: int = P.DEFAULT_MASK, fmt: str = "auto", wait: float = 1.5) -> None:
        """Start-up sequence: ask for the description, wait, subscribe, ask for the status."""
        if not self._thread.is_alive():
            self.start()
        self.request(P.REQ_DESCRIPTION)
        self._desc_evt.wait(wait)
        self.subscribe(mask, fmt)
        self.request(P.REQ_STATUS)

    def close(self) -> None:
        self._stop.set()
        try:
            self.send(P.cmd_subscribe(P.AUTO_NONE, new_format=False))
        except OSError:
            pass
        self._thread.join(timeout=1)
        self.t.close()
        if self._raw:
            self._raw.close()

    @property
    def scale(self) -> float:
        return self.description.scale if self.description else 0.01

    # ------------------------------------------------------------ reader thread
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                data = self.t.read(0.2)
            except OSError as e:
                self._emit(e, None)
                return
            if not data:
                continue
            self.last_rx = time.time()
            self.rx_bytes += len(data)
            if self._raw:
                self._raw.write(b"<" + len(data).to_bytes(2, "little") + data)
            for blk in self.decoder.feed(data):
                ev = P.parse_block(blk)
                if isinstance(ev, P.Description):
                    self.description = ev
                    self._desc_evt.set()
                elif isinstance(ev, P.Status):
                    self.status = ev
                self._emit(ev, blk)

    def _emit(self, ev, blk) -> None:
        for cb in list(self._listeners):
            try:
                cb(ev, blk)
            except Exception as e:  # a failure of the UI must not kill the thread
                print("listener error:", e)
