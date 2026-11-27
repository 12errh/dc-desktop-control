from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path
from typing import Any, Callable


class IpcServer:
    def __init__(self, path: Path, handler: Callable[[dict[str, Any]], dict[str, Any] | None]):
        self.path = path
        self.handler = handler
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._clients: set[socket.socket] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.path))
        self._server.listen(16)
        self._server.settimeout(1.0)
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="desktopc-ipc", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        assert self._server is not None
        while self._running:
            try:
                conn, _ = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            conn.settimeout(None)
            with self._lock:
                self._clients.add(conn)
            thread = threading.Thread(target=self._client, args=(conn,), daemon=True)
            thread.start()

    def _client(self, conn: socket.socket) -> None:
        buffer = ""
        try:
            reader = conn.makefile("r", encoding="utf-8")
            while self._running:
                line = reader.readline()
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    command = json.loads(line)
                except json.JSONDecodeError:
                    self._send(conn, {"ok": False, "error": "invalid json"})
                    continue
                response = self.handler(command)
                if response is not None:
                    self._send(conn, response)
        except (OSError, ValueError):
            pass
        finally:
            with self._lock:
                self._clients.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _send(self, conn: socket.socket, payload: dict[str, Any]) -> None:
        try:
            conn.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        except OSError:
            pass

    def broadcast(self, payload: dict[str, Any]) -> None:
        data = (json.dumps(payload) + "\n").encode("utf-8")
        dead: list[socket.socket] = []
        with self._lock:
            clients = list(self._clients)
        for conn in clients:
            try:
                conn.sendall(data)
            except OSError:
                dead.append(conn)
        for conn in dead:
            with self._lock:
                self._clients.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def stop(self) -> None:
        self._running = False
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None
        with self._lock:
            for conn in list(self._clients):
                try:
                    conn.close()
                except OSError:
                    pass
            self._clients.clear()
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
