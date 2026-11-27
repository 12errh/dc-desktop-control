from __future__ import annotations

import os
import shlex
import shutil
import subprocess

_CANDIDATES = ("kitty", "foot", "ghostty", "alacritty", "wezterm", "konsole", "gnome-terminal", "xterm")
_LAUNCHERS = (
    ("rofi", ["rofi", "-show", "drun"]),
    ("wofi", ["wofi", "--show", "drun"]),
    ("fuzzel", ["fuzzel"]),
    ("anyrun", ["anyrun"]),
    ("tofi-drun", ["tofi-drun"]),
    ("bemenu-run", ["bemenu-run"]),
)


def terminal_command(configured: str = "") -> list[str] | None:
    if configured.strip():
        return shlex.split(configured)
    env = os.environ.get("TERMINAL", "").strip()
    if env:
        candidates = [env]
    else:
        candidates = _CANDIDATES
    for name in candidates:
        path = shutil.which(name)
        if path:
            if name == "wezterm":
                return [path, "start"]
            if name == "gnome-terminal":
                return [path]
            return [path]
    return None


def launch_terminal(configured: str = "") -> tuple[bool, str]:
    command = terminal_command(configured)
    if command is None:
        return False, "no terminal emulator found"
    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        return False, str(exc)
    return True, command[0]


def launcher_command(configured: str = "") -> list[str] | None:
    if configured.strip():
        return shlex.split(configured)
    for name, command in _LAUNCHERS:
        path = shutil.which(name)
        if path:
            return [path, *command[1:]]
    return None


def launch_launcher(configured: str = "") -> tuple[bool, str]:
    command = launcher_command(configured)
    if command is None:
        return False, "no app launcher found"
    try:
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        return False, str(exc)
    return True, command[0]
