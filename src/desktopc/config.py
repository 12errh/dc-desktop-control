from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .gestures import GestureConfig


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "desktopc"


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / "desktopc"


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        return Path(base)
    return Path("/tmp")


def socket_path() -> Path:
    return runtime_dir() / "desktopc.sock"


def log_path() -> Path:
    return data_dir() / "desktopc.log"


@dataclass
class CameraConfig:
    device: str = "/dev/video0"
    width: int = 640
    height: int = 480
    fps: int = 30
    buffer_size: int = 1
    fourcc: str = "YUYV"
    idle_fps: int = 10
    active_fps: int = 18


@dataclass
class WorkspaceConfig:
    mode: str = "occupied"  # occupied | numeric
    max_workspaces: int = 10


@dataclass
class UiConfig:
    hud_enabled: bool = True
    hud_position: str = "bottom-right"
    show_camera_indicator: bool = True
    preview_in_settings: bool = True
    toast_on_state_change: bool = True


@dataclass
class PrivacyConfig:
    auto_sleep_seconds: int = 0
    pause_on_lock: bool = True
    indicator_always_visible: bool = True


@dataclass
class Config:
    camera: CameraConfig = field(default_factory=CameraConfig)
    gestures: GestureConfig = field(default_factory=GestureConfig)
    workspaces: WorkspaceConfig = field(default_factory=WorkspaceConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    privacy: PrivacyConfig = field(default_factory=PrivacyConfig)
    hyprland_socket: str = ""
    caelestia_toasts: bool = True

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        path = path or (config_dir() / "config.json")
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return cls()
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Config":
        def merge(dc, values):
            if not isinstance(values, dict):
                return dc
            for key, value in values.items():
                if hasattr(dc, key):
                    current = getattr(dc, key)
                    if isinstance(current, (CameraConfig, GestureConfig, WorkspaceConfig, UiConfig, PrivacyConfig)):
                        setattr(dc, key, merge(current, value))
                    else:
                        setattr(dc, key, value)
            return dc

        cfg = cls()
        return merge(cfg, raw)

    def save(self, path: Path | None = None) -> None:
        path = path or (config_dir() / "config.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n")
        with tmp.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(tmp, path)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
