from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from pathlib import Path

from .config import socket_path
from .daemon import Daemon


def _send(command: dict, timeout: float = 5.0) -> dict:
    path = socket_path()
    if not path.exists():
        raise RuntimeError(f"desktopc daemon socket not found: {path}")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(path))
        sock.sendall((json.dumps(command) + "\n").encode("utf-8"))
        reader = sock.makefile("r", encoding="utf-8")
        line = reader.readline()
        if not line:
            raise RuntimeError("empty response from daemon")
        return json.loads(line)


def _print(payload) -> None:
    print(json.dumps(payload, indent=2))


def cmd_run(args) -> int:
    daemon = Daemon()
    daemon.start()
    print(f"desktopc daemon running; socket={socket_path()}")
    try:
        daemon.wait()
    except KeyboardInterrupt:
        pass
    finally:
        daemon.stop()
    return 0


def cmd_status(args) -> int:
    _print(_send({"cmd": "status"}))
    return 0


def cmd_pause(args) -> int:
    _print(_send({"cmd": "pause"}))
    return 0


def cmd_resume(args) -> int:
    _print(_send({"cmd": "resume"}))
    return 0


def cmd_quit(args) -> int:
    _print(_send({"cmd": "quit"}))
    return 0


def cmd_config(args) -> int:
    from .config import config_dir

    print(config_dir() / "config.json")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="desktopc")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run the gesture daemon in the foreground")
    p_run.set_defaults(func=cmd_run)

    p_status = sub.add_parser("status", help="show daemon status")
    p_status.set_defaults(func=cmd_status)

    p_pause = sub.add_parser("pause", help="pause gesture control")
    p_pause.set_defaults(func=cmd_pause)

    p_resume = sub.add_parser("resume", help="resume gesture control")
    p_resume.set_defaults(func=cmd_resume)

    p_cfg = sub.add_parser("config", help="print config path")
    p_cfg.set_defaults(func=cmd_config)

    p_quit = sub.add_parser("quit", help="stop the daemon cleanly")
    p_quit.set_defaults(func=cmd_quit)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"desktopc: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
