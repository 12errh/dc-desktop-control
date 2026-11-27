from __future__ import annotations

import base64
import threading
import time
from typing import Optional

import cv2
import numpy as np


class Camera:
    def __init__(self, config):
        self.config = config
        self._cap: cv2.VideoCapture | None = None
        self._frame: np.ndarray | None = None
        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None
        self._opened_at: float | None = None
        self._error: str | None = None

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def is_open(self) -> bool:
        return self._cap is not None

    @property
    def is_running(self) -> bool:
        return self._running and self._cap is not None

    def open(self) -> bool:
        self._error = None
        device = self.config.device
        if isinstance(device, str):
            if device.isdigit():
                device = int(device)
            elif device.startswith("/dev/video") and device[10:].isdigit():
                device = int(device[10:])
        cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
        if not cap.isOpened():
            # Some devices need the default backend.
            cap.release()
            cap = cv2.VideoCapture(device)
        if not cap.isOpened():
            self._error = f"could not open camera {self.config.device}"
            return False
        fourcc = cv2.VideoWriter_fourcc(*self.config.fourcc)
        cap.set(cv2.CAP_PROP_FOURCC, fourcc)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.height)
        cap.set(cv2.CAP_PROP_FPS, self.config.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, self.config.buffer_size)
        self._cap = cap
        self._opened_at = time.monotonic()
        return True

    def start(self) -> bool:
        if self._running:
            return True
        if self._cap is None and not self.open():
            return False
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="desktopc-camera", daemon=True)
        self._thread.start()
        return True

    def _loop(self) -> None:
        fails = 0
        while self._running:
            if self._cap is None:
                if not self.open():
                    time.sleep(1.0)
                    continue
                fails = 0
            ok, frame = self._cap.read()
            if not ok or frame is None:
                fails += 1
                self._error = "camera read failed"
                if fails >= 25:
                    # Flaky laptop cameras can drop out; reopen from scratch.
                    cap = self._cap
                    self._cap = None
                    try:
                        cap.release()
                    except Exception:
                        pass
                    if self.open():
                        fails = 0
                    else:
                        time.sleep(1.0)
                    continue
                time.sleep(0.05)
                continue
            fails = 0
            self._error = None
            with self._lock:
                self._frame = frame

    def latest(self) -> np.ndarray | None:
        with self._lock:
            if self._frame is None:
                return None
            return self._frame.copy()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        with self._lock:
            self._frame = None

    def encode_jpeg(self, frame: np.ndarray | None = None, quality: int = 72) -> str | None:
        frame = frame if frame is not None else self.latest()
        if frame is None:
            return None
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            return None
        return base64.b64encode(encoded.tobytes()).decode("ascii")

    def reopen(self) -> bool:
        self.stop()
        return self.start()
