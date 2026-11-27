from __future__ import annotations

import shutil
import subprocess


def available() -> bool:
    return shutil.which("caelestia") is not None


def toast(title: str, message: str, icon: str = "info", level: str = "info") -> bool:
    if not available():
        return False
    level = level if level in {"info", "success", "warn", "error"} else "info"
    try:
        subprocess.run(
            ["caelestia", "shell", "toaster", level, title, message, icon],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return True
    except Exception:
        return False
