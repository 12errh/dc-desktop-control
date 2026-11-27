from __future__ import annotations

import json
import os
import socket
import subprocess
import time
from pathlib import Path

_LUA_CACHE_TTL = 60.0
_lua_cache: tuple[float, bool] | None = None


def _socket_path() -> Path | None:
    explicit = os.environ.get("DESKTOPC_HYPRLAND_SOCKET")
    if explicit:
        return Path(explicit)
    signature = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not signature or not runtime:
        return None
    return Path(runtime) / "hypr" / signature / ".socket.sock"


def _send(command: str, timeout: float = 1.0) -> str:
    path = _socket_path()
    if path is None or not path.exists():
        raise RuntimeError("Hyprland socket is unavailable")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(path))
        sock.sendall(command.encode())
        chunks: list[bytes] = []
        while True:
            try:
                chunk = sock.recv(8192)
            except socket.timeout:
                break
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks).decode(errors="replace")


def is_lua_config() -> bool:
    global _lua_cache
    now = time.monotonic()
    if _lua_cache is not None and now - _lua_cache[0] < _LUA_CACHE_TTL:
        return _lua_cache[1]
    detected = _detect_lua_config()
    _lua_cache = (now, detected)
    return detected


def _detect_lua_config() -> bool:
    try:
        response = _send("j/status")
        data = json.loads(response)
        return data.get("configProvider") == "lua"
    except (OSError, json.JSONDecodeError, RuntimeError):
        # Fall back to hyprctl if the socket shape differs.
        try:
            result = subprocess.run(
                ["hyprctl", "status", "-j"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            data = json.loads(result.stdout)
            return data.get("configProvider") == "lua"
        except Exception:
            return False


def active_workspace() -> int | None:
    try:
        result = subprocess.run(
            ["hyprctl", "activeworkspace", "-j"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        data = json.loads(result.stdout)
        return int(data["id"])
    except Exception:
        return None


def _dispatch_command(selector: str, lua: bool) -> str:
    if lua:
        return f'dispatch hl.dsp.focus({{ workspace = "{selector}" }})'
    return f"dispatch workspace {selector}"


def dispatch_workspace_number(number: int) -> tuple[bool, str]:
    """Jump straight to an absolute numbered workspace."""
    return _dispatch_selector(str(max(1, int(number))))


def toggle_desktop() -> tuple[bool, str]:
    """Toggle the special workspace that shows the desktop."""
    lua = is_lua_config()
    dispatcher = 'hl.dsp.workspace.toggle_special("magic")' if lua else "togglespecialworkspace magic"
    try:
        response = _send(f"dispatch {dispatcher}")
        text = response.strip()
        if text.lower().startswith(("error", "unknown", "invalid")):
            return False, text
        return True, text
    except Exception as exc:
        if lua:
            return False, str(exc)
        try:
            result = subprocess.run(
                ["hyprctl", "dispatch", "togglespecialworkspace", "magic"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            text = (result.stdout or result.stderr).strip()
            return result.returncode == 0, text or str(exc)
        except Exception as fallback_exc:
            return False, str(fallback_exc)


def kill_active() -> tuple[bool, str]:
    """Close the focused window."""
    lua = is_lua_config()
    dispatcher = "hl.dsp.window.close()" if lua else "killactive"
    try:
        response = _send(f"dispatch {dispatcher}")
        text = response.strip()
        if text.lower().startswith(("error", "unknown", "invalid")):
            return False, text
        return True, text
    except Exception as exc:
        try:
            result = subprocess.run(
                ["hyprctl", "dispatch", dispatcher],
                capture_output=True,
                text=True,
                timeout=2,
            )
            text = (result.stdout or result.stderr).strip()
            return result.returncode == 0, text or str(exc)
        except Exception as fallback_exc:
            return False, str(fallback_exc)


def _dispatch_selector(selector: str) -> tuple[bool, str]:
    lua = is_lua_config()
    command = _dispatch_command(selector, lua)
    try:
        response = _send(command)
        text = response.strip()
        if text.lower().startswith(("error", "unknown", "invalid")):
            return False, text
        # Hyprland replies "ok"; some builds reply with an empty string.
        return True, text
    except Exception as exc:
        # Final fallback through hyprctl.
        try:
            result = subprocess.run(
                ["hyprctl", "dispatch", "workspace", selector],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            combined = (result.stdout + result.stderr).strip()
            ok = result.returncode == 0 and not combined.lower().startswith(
                ("error", "unknown", "invalid")
            )
            return ok, combined
        except Exception as fallback_exc:
            return False, f"{exc}; {fallback_exc}"
