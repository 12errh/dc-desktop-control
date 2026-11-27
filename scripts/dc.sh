#!/usr/bin/env bash
# DC Desktop Control — webcam hand-gesture control for Hyprland.
#
#   dc start [--no-ui]
#   dc stop
#   dc restart [--no-ui]
#   dc status
#   dc logs [daemon|ui]
#   dc version
set -euo pipefail

SELF="$(readlink -f "${BASH_SOURCE[0]}")"
HERE="$(dirname "$SELF")"

# Installed layout: <prefix>/bin/dc + <prefix>/venv.
# Repository layout: <repo>/scripts/dc.sh + <repo>/.venv.
if [[ -x "$HERE/../venv/bin/desktopc" ]]; then
    PREFIX="$(cd "$HERE/.." && pwd)"
    DESKTOPC="$PREFIX/venv/bin/desktopc"
    UI_SOURCE="$PREFIX/ui/quickshell"
    APP_DIR="$PREFIX/app"
elif [[ -x "$HERE/../.venv/bin/desktopc" ]]; then
    PREFIX="$(cd "$HERE/.." && pwd)"
    DESKTOPC="$PREFIX/.venv/bin/desktopc"
    UI_SOURCE="$PREFIX/ui/quickshell"
    APP_DIR="$PREFIX"
else
    echo "dc: installation is broken (no venv next to $SELF)" >&2
    exit 1
fi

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
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$APP_DIR/pyproject.toml" 2>/dev/null | head -1)"
VERSION="${VERSION:-unknown}"

die() { echo "dc: $*" >&2; exit 1; }

pid_of() {
    [[ -f "$1" ]] || return 1
    local pid
    pid="$(cat "$1" 2>/dev/null || true)"
    [[ -n "$pid" ]] || return 1
    kill -0 "$pid" 2>/dev/null || return 1
    printf '%s' "$pid"
}

ensure_dirs() { mkdir -p "$STATE" "$DATA"; }

daemon_responds() {
    [[ -S "$SOCK" ]] && "$DESKTOPC" status >/dev/null 2>&1
}

start_daemon() {
    local pid
    if pid="$(pid_of "$DAEMON_PID")"; then
        echo "daemon already running (pid $pid)"
        return 0
    fi
    if daemon_responds; then
        echo "daemon already running (started outside dc)"
        return 0
    fi
    [[ -x "$DESKTOPC" ]] || die "missing $DESKTOPC; reinstall with install.sh"
    ensure_dirs
    nohup "$DESKTOPC" run >>"$DAEMON_LOG" 2>&1 &
    pid=$!
    echo "$pid" >"$DAEMON_PID"

    local i
    for i in $(seq 1 $((START_TIMEOUT * 5))); do
        if daemon_responds; then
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
    if [[ ! -e "$UI_CONFIG" && ! -L "$UI_CONFIG" ]]; then
        ln -s "$UI_SOURCE" "$UI_CONFIG"
    elif [[ "$(readlink -f "$UI_CONFIG" 2>/dev/null || true)" != "$UI_SOURCE" ]]; then
        echo "ui: $UI_CONFIG points elsewhere; run install.sh to relink" >&2
        return 1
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

stop_pid() {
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

show_status() {
    echo "DC Desktop Control $VERSION"
    local pid
    if pid="$(pid_of "$DAEMON_PID")"; then echo "daemon: running (pid $pid)"; else echo "daemon: stopped"; fi
    if pid="$(pid_of "$UI_PID")"; then echo "ui: running (pid $pid)"; else echo "ui: stopped"; fi
    if daemon_responds; then
        "$DESKTOPC" status
    else
        echo "state: daemon not reachable (socket $SOCK)"
        return 1
    fi
}

case "${1:-help}" in
    start)
        if [[ "${2:-}" == "--no-ui" ]]; then start_daemon; else start_daemon; start_ui; fi
        ;;
    stop)
        stop_pid "$UI_PID" ui
        stop_pid "$DAEMON_PID" daemon
        rm -f "$SOCK"
        ;;
    restart)
        "$SELF" stop
        "$SELF" start "${2:-}"
        ;;
    status) show_status ;;
    logs)
        ensure_dirs
        case "${2:-}" in
            daemon) touch "$DAEMON_LOG"; tail -n 100 -f "$DAEMON_LOG" ;;
            ui) touch "$UI_LOG"; tail -n 100 -f "$UI_LOG" ;;
            *) touch "$DAEMON_LOG" "$UI_LOG"; tail -n 100 -f "$DAEMON_LOG" "$UI_LOG" ;;
        esac
        ;;
    version) echo "DC Desktop Control $VERSION" ;;
    help|-h|--help)
        sed -n '2,9p' "$SELF" | sed 's/^# \{0,1\}//'
        ;;
    *)
        echo "dc: unknown command '$1'" >&2
        echo "Try: dc help" >&2
        exit 1
        ;;
esac
