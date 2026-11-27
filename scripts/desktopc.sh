#!/usr/bin/env bash
# Start/stop the desktopc gesture daemon and its Quickshell UI.
#
#   ./scripts/desktopc.sh start [--no-ui]
#   ./scripts/desktopc.sh stop
#   ./scripts/desktopc.sh restart [--no-ui]
#   ./scripts/desktopc.sh status
#   ./scripts/desktopc.sh logs [daemon|ui]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DESKTOPC="$ROOT/.venv/bin/desktopc"
RUNTIME="${XDG_RUNTIME_DIR:-/tmp}"
SOCK="$RUNTIME/desktopc.sock"
STATE="$RUNTIME/desktopc"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/desktopc"
DAEMON_PID="$STATE/daemon.pid"
UI_PID="$STATE/ui.pid"
DAEMON_LOG="$DATA/daemon.log"
UI_LOG="$DATA/ui.log"
UI_CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/desktopc"
START_TIMEOUT=20

die() { echo "desktopc: $*" >&2; exit 1; }

pid_of() { # pid_of <pidfile>
    [[ -f "$1" ]] || return 1
    local pid
    pid="$(cat "$1" 2>/dev/null || true)"
    [[ -n "$pid" ]] || return 1
    kill -0 "$pid" 2>/dev/null || return 1
    printf '%s' "$pid"
}

ensure_socket_dir() {
    mkdir -p "$STATE" "$DATA"
}

start_daemon() {
    local pid
    if pid="$(pid_of "$DAEMON_PID")"; then
        echo "daemon already running (pid $pid)"
        return 0
    fi
    [[ -x "$DESKTOPC" ]] || die "missing $DESKTOPC; install with: uv venv .venv && uv pip install -e ."
    ensure_socket_dir
    nohup "$DESKTOPC" run >>"$DAEMON_LOG" 2>&1 &
    pid=$!
    echo "$pid" >"$DAEMON_PID"

    local i
    for i in $(seq 1 $((START_TIMEOUT * 5))); do
        if [[ -S "$SOCK" ]] && "$DESKTOPC" status >/dev/null 2>&1; then
            echo "daemon running (pid $pid, socket $SOCK)"
            return 0
        fi
        if ! kill -0 "$pid" 2>/dev/null; then
            rm -f "$DAEMON_PID"
            echo "daemon exited during startup; last log lines:" >&2
            tail -n 20 "$DAEMON_LOG" >&2 || true
            return 1
        fi
        sleep 0.2
    done
    echo "daemon started (pid $pid) but socket $SOCK did not respond" >&2
    return 1
}

start_ui() {
    local pid
    if pid="$(pid_of "$UI_PID")"; then
        echo "ui already running (pid $pid)"
        return 0
    fi
    command -v qs >/dev/null 2>&1 || { echo "ui: qs not found, skipping"; return 0; }
    mkdir -p "$(dirname "$UI_CONFIG")"
    if [[ ! -e "$UI_CONFIG" ]]; then
        ln -s "$ROOT/ui/quickshell" "$UI_CONFIG"
        echo "linked $UI_CONFIG -> $ROOT/ui/quickshell"
    fi
    nohup qs -c desktopc >>"$UI_LOG" 2>&1 &
    pid=$!
    echo "$pid" >"$UI_PID"
    sleep 1
    if kill -0 "$pid" 2>/dev/null; then
        echo "ui running (pid $pid)"
    else
        rm -f "$UI_PID"
        echo "ui exited during startup; last log lines:" >&2
        tail -n 20 "$UI_LOG" >&2 || true
        return 1
    fi
}

stop_pid() { # stop_pid <pidfile> <label>
    local pid
    if ! pid="$(pid_of "$1")"; then
        rm -f "$1"
        echo "$2 not running"
        return 0
    fi
    kill "$pid" 2>/dev/null || true
    local i
    for i in $(seq 1 50); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.1
    done
    if kill -0 "$pid" 2>/dev/null; then
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$1"
    echo "$2 stopped (pid $pid)"
}

case "${1:-}" in
    start)
        if [[ "${2:-}" == "--no-ui" ]]; then
            start_daemon
        else
            start_daemon
            start_ui
        fi
        ;;
    stop)
        stop_pid "$UI_PID" ui
        stop_pid "$DAEMON_PID" daemon
        rm -f "$SOCK"
        ;;
    restart)
        "$0" stop
        "$0" start "${2:-}"
        ;;
    status)
        if pid="$(pid_of "$DAEMON_PID")"; then echo "daemon: running (pid $pid)"; else echo "daemon: stopped"; fi
        if pid="$(pid_of "$UI_PID")"; then echo "ui: running (pid $pid)"; else echo "ui: stopped"; fi
        if [[ -S "$SOCK" ]]; then
            [[ -x "$DESKTOPC" ]] && "$DESKTOPC" status 2>&1 || true
        fi
        ;;
    logs)
        ensure_socket_dir
        case "${2:-}" in
            daemon) touch "$DAEMON_LOG"; tail -n 100 -f "$DAEMON_LOG" ;;
            ui) touch "$UI_LOG"; tail -n 100 -f "$UI_LOG" ;;
            *) touch "$DAEMON_LOG" "$UI_LOG"; tail -n 100 -f "$DAEMON_LOG" "$UI_LOG" ;;
        esac
        ;;
    *)
        sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
        exit 1
        ;;
esac
