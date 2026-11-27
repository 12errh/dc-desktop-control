from __future__ import annotations

import os
import urllib.request
from pathlib import Path

GESTURE_RECOGNIZER_URL = (
    "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/"
    "gesture_recognizer/float16/1/gesture_recognizer.task"
)


def model_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / "desktopc" / "models"


def gesture_recognizer_path() -> Path:
    return model_dir() / "gesture_recognizer.task"


def ensure_gesture_recognizer() -> Path:
    path = gesture_recognizer_path()
    if path.exists() and path.stat().st_size > 1_000_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(GESTURE_RECOGNIZER_URL, path)
    return path
