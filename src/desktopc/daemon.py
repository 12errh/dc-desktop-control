from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .caelestia import toast as caelestia_toast
from .camera import Camera
from .config import Config, config_dir
from .gestures import GestureMachine, GestureState, hand_size
from .apps import launch_launcher, launch_terminal
from .hypr import active_workspace, dispatch_workspace_number, kill_active
from .ipc import IpcServer
from .models import ensure_gesture_recognizer
from .recognizer import HandRecognizer

_SCHEME_PATH = Path(
    (os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state"))
) / "caelestia" / "scheme.json"
_palette_lock = threading.Lock()
_palette_cache: tuple[float, dict[str, str]] | None = None


def caelestia_palette() -> dict[str, str]:
    """Caelestia's live Material 3 palette, so the UI blends with the shell."""
    global _palette_cache
    try:
        mtime = _SCHEME_PATH.stat().st_mtime
    except OSError:
        return {}
    with _palette_lock:
        if _palette_cache is not None and _palette_cache[0] == mtime:
            return _palette_cache[1]
        try:
            data = json.loads(_SCHEME_PATH.read_text())
        except (OSError, ValueError):
            return {}
        colours = data.get("colours") or {}
        palette = {}
        for name, value in colours.items():
            if not isinstance(value, str) or not value:
                continue
            palette[name] = value if value.startswith("#") else f"#{value}"
        _palette_cache = (mtime, palette)
        return palette


class Daemon:
    def __init__(self, config: Config | None = None, config_path: Path | None = None):
        self.config_path = config_path or (config_dir() / "config.json")
        self.config = config or Config.load(self.config_path)
        if self.config.privacy.auto_sleep_seconds and not self.config.gestures.auto_sleep_seconds:
            self.config.gestures.auto_sleep_seconds = self.config.privacy.auto_sleep_seconds
        self.machine = GestureMachine(self.config.gestures)
        self.camera = Camera(self.config.camera)
        model_path = ensure_gesture_recognizer()
        self.recognizer = HandRecognizer(str(model_path), self.config)
        self.ipc = IpcServer(self._socket_path(), self.handle_command)
        self.running = False
        self._stopped = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._auto_paused = False
        self._last_status_broadcast = 0.0
        self._last_lock_check = 0.0
        self._last_observation_present = False
        self._last_hands = 0
        self._last_hand_size = 0.0
        self._last_gesture = "none"
        self._last_workspace: int | None = None
        self._cached_workspace: int | None = None
        self._workspace_checked_at = 0.0
        self._last_error: str | None = None
        self._start_time = time.monotonic()

    def _socket_path(self):
        from .config import socket_path

        return socket_path()

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.ipc.start()
        self._thread = threading.Thread(target=self._loop, name="desktopc-daemon", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopped.set()
        self.running = False
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None
        self.camera.stop()
        self.recognizer.close()
        self.ipc.stop()

    def wait(self, timeout: float | None = None) -> bool:
        """Block until stop() is called or the daemon thread exits."""
        return self._stopped.wait(timeout)

    def _loop(self) -> None:
        if not self.camera.start():
            self._last_error = self.camera.error or "camera unavailable"
        try:
            self.recognizer.open()
        except Exception as exc:
            self._last_error = str(exc)

        last_camera_retry = 0.0
        while self.running:
            now = time.monotonic()
            if self.machine.state == GestureState.PAUSED:
                self._lock_check(now)
                if self._auto_paused and not self._is_locked():
                    self._auto_paused = False
                    self.camera.start()
                    self.machine.resume()
                    self._notify_state()
                time.sleep(0.2)
                self._broadcast_status(force=False)
                continue

            frame = self.camera.latest()
            if frame is None:
                if not self.camera.is_running and now - last_camera_retry > 5.0:
                    last_camera_retry = now
                    self.camera.reopen()
                self._last_error = self.camera.error
                time.sleep(0.5 if not self.camera.is_running else 0.1)
                self._broadcast_status(force=False)
                continue

            self._last_error = self.camera.error
            try:
                hands = self.recognizer.process_hands(frame)
            except Exception as exc:
                self._last_error = str(exc)
                hands = []
            observation = hands[0] if hands else None
            self._last_observation_present = observation is not None
            self._last_hands = len(hands)
            self._last_hand_size = round(hand_size(observation), 3) if observation is not None else 0.0

            events = self.machine.update(observation, now, hands=hands)
            for event in events:
                if event.kind == "state_changed":
                    self._notify_state()
                elif event.kind == "terminal":
                    self._handle_terminal()
                elif event.kind == "launcher":
                    self._handle_launcher()
                elif event.kind == "workspace" and event.value is not None:
                    self._handle_workspace_number(int(event.value))
                elif event.kind == "kill":
                    self._handle_kill()
                elif event.kind == "hold_progress":
                    self.ipc.broadcast(
                        {
                            "type": "hold",
                            "gesture": event.gesture,
                            "progress": event.progress,
                        }
                    )

            self._lock_check(now)
            self._broadcast_status(force=False)
            target_fps = self.config.camera.active_fps if self.machine.state == GestureState.ACTIVE else self.config.camera.idle_fps
            target_fps = max(1, target_fps)
            time.sleep(1.0 / target_fps)

        self.camera.stop()

    def _lock_check(self, now: float) -> None:
        if now - self._last_lock_check < 2.0:
            return
        self._last_lock_check = now
        if not self.config.privacy.pause_on_lock:
            return
        locked = self._is_locked()
        if locked and self.machine.state != GestureState.PAUSED:
            self._auto_paused = True
            self.machine.pause()
            self.camera.stop()
            self._notify_state()
        elif (not locked) and self._auto_paused and self.machine.state == GestureState.PAUSED:
            self._auto_paused = False
            self.camera.start()
            self.machine.resume()
            self._notify_state()

    def _is_locked(self) -> bool:
        try:
            result = subprocess.run(["pgrep", "-x", "hyprlock"], capture_output=True, text=True, timeout=1)
            if result.returncode == 0:
                return True
        except Exception:
            pass
        try:
            session = os.environ.get("XDG_SESSION_ID")
            if session:
                result = subprocess.run(
                    ["loginctl", "show-session", session, "-p", "LockedHint", "--value"],
                    capture_output=True,
                    text=True,
                    timeout=1,
                )
                if result.stdout.strip().lower() == "yes":
                    return True
        except Exception:
            pass
        return False

    def _handle_terminal(self) -> None:
        ok, response = launch_terminal(self.config.gestures.terminal_command)
        if not ok:
            self._last_error = f"terminal launch failed: {response}"
            self._last_gesture = "terminal_failed"
        else:
            self._last_gesture = "terminal"
        if self.config.caelestia_toasts:
            title = "Terminal" if ok else "Terminal failed"
            message = "Pinch" if ok else response
            caelestia_toast(title, message, "terminal", "success" if ok else "error")
        self.ipc.broadcast(
            {
                "type": "gesture",
                "name": "terminal",
                "ok": ok,
                "response": response,
            }
        )

    def _handle_launcher(self) -> None:
        ok, response = launch_launcher(self.config.gestures.launcher_command)
        if not ok:
            self._last_error = f"launcher failed: {response}"
            self._last_gesture = "launcher_failed"
        else:
            self._last_gesture = "launcher"
        if self.config.caelestia_toasts:
            title = "App launcher" if ok else "Launcher failed"
            message = "Rock sign" if ok else response
            caelestia_toast(title, message, "apps", "success" if ok else "error")
        self.ipc.broadcast(
            {
                "type": "gesture",
                "name": "launcher",
                "ok": ok,
                "response": response,
            }
        )

    def _handle_workspace_number(self, number: int) -> None:
        ok, response = dispatch_workspace_number(number)
        if not ok:
            self._last_error = f"workspace {number} dispatch failed: {response}"
        self._last_workspace = active_workspace()
        name = f"workspace_{number}"
        self._last_gesture = name
        if self.config.caelestia_toasts:
            title = f"Workspace {number}" if ok else "Workspace switch failed"
            message = f"Showing {number} finger{'s' if number != 1 else ''}" if ok else response
            caelestia_toast(title, message, "looks_" + ("one", "two", "3", "4")[min(number, 4) - 1], "success" if ok else "error")
        self.ipc.broadcast(
            {
                "type": "gesture",
                "name": name,
                "number": number,
                "ok": ok,
                "workspace": self._last_workspace,
                "response": response,
            }
        )

    def _handle_kill(self) -> None:
        ok, response = kill_active()
        if not ok:
            self._last_error = f"kill dispatch failed: {response}"
        self._last_gesture = "kill_app"
        if self.config.caelestia_toasts:
            title = "App closed" if ok else "Close failed"
            message = "Two palms" if ok else response
            caelestia_toast(title, message, "close", "success" if ok else "error")
        self.ipc.broadcast(
            {"type": "gesture", "name": "kill_app", "ok": ok, "response": response}
        )

    def _notify_state(self) -> None:
        state = self.machine.state.value
        if self.config.ui.toast_on_state_change and state in {"active", "idle", "paused"}:
            if state == "active":
                caelestia_toast("Desktopc", "Gesture control on", "pan_tool", "success")
            elif state == "idle":
                caelestia_toast("Desktopc", "Gesture control off", "front_hand", "info")
            elif state == "paused":
                caelestia_toast("Desktopc", "Gesture control paused", "pause", "info")
        self.ipc.broadcast({"type": "state", "state": state})

    def _workspace(self) -> int | None:
        if self._last_workspace is not None:
            return self._last_workspace
        now = time.monotonic()
        if now - self._workspace_checked_at > 2.0:
            self._workspace_checked_at = now
            self._cached_workspace = active_workspace()
        return self._cached_workspace

    def _status_payload(self) -> dict[str, Any]:
        return {
            "type": "status",
            "state": self.machine.state.value,
            "camera": self.camera.is_running,
            "camera_error": self.camera.error,
            "last_error": self._last_error,
            "hand_present": self._last_observation_present,
            "hands": self._last_hands,
            "hand_size": self._last_hand_size,
            "last_gesture": self._last_gesture,
            "workspace": self._workspace(),
            "uptime": time.monotonic() - self._start_time,
            "palette": caelestia_palette(),
            "config": self.config.to_dict(),
        }

    def _broadcast_status(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_status_broadcast < 0.2:
            return
        self._last_status_broadcast = now
        self.ipc.broadcast(self._status_payload())

    def handle_command(self, command: dict[str, Any]) -> dict[str, Any] | None:
        cmd = command.get("cmd")
        if cmd == "status":
            return self._status_payload()
        if cmd == "pause":
            self._auto_paused = False
            self.machine.pause()
            self.camera.stop()
            self._notify_state()
            self._broadcast_status(force=True)
            return {"ok": True, "state": self.machine.state.value}
        if cmd == "resume":
            self._auto_paused = False
            self.camera.start()
            self.machine.resume()
            self._notify_state()
            self._broadcast_status(force=True)
            return {"ok": True, "state": self.machine.state.value}
        if cmd == "settings":
            patch = command.get("patch", {})
            self._update_config(patch)
            self._broadcast_status(force=True)
            return {"ok": True, "config": self.config.to_dict()}
        if cmd == "preview":
            return {
                "ok": True,
                "type": "preview",
                "data": self.camera.encode_jpeg(),
            }
        if cmd == "quit":
            timer = threading.Timer(0.1, self.stop)
            timer.daemon = True
            timer.start()
            return {"ok": True}
        return {"ok": False, "error": f"unknown command {cmd}"}

    def _update_config(self, patch: dict[str, Any]) -> None:
        def deep_update(target, values):
            for key, value in (values or {}).items():
                if isinstance(value, dict) and isinstance(getattr(target, key, None), object) and hasattr(getattr(target, key), "__dataclass_fields__"):
                    deep_update(getattr(target, key), value)
                else:
                    if hasattr(target, key):
                        setattr(target, key, value)

        deep_update(self.config, patch)
        if "privacy" in patch:
            # The machine only knows gestures.auto_sleep_seconds.
            self.config.gestures.auto_sleep_seconds = self.config.privacy.auto_sleep_seconds
        # Rebind mutable config objects.
        self.machine.config = self.config.gestures
        self.camera.config = self.config.camera
        if isinstance(patch, dict) and "camera" in patch:
            self.camera.stop()
            self.camera.start()
        self.config.save(self.config_path)
