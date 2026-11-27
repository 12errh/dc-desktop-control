#!/usr/bin/env bash
# DC Desktop Control installer.
#
#   ./scripts/install.sh [--autostart] [--uninstall] [--purge] [--prefix DIR]
#
# Installs to ~/.local/share/dc by default and provides
# the dc command in ~/.local/bin.
set -euo pipefail

NAME="DC Desktop Control"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${DCDC_PREFIX:-${XDG_DATA_HOME:-$HOME/.local/share}/dc}"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
UI_LINK="$CONFIG_HOME/quickshell/desktopc"
UNIT_DIR="$CONFIG_HOME/systemd/user"
WRAPPER="$PREFIX/bin/dc"
AUTOSTART=0
UNINSTALL=0
PURGE=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --autostart) AUTOSTART=1 ;;
        --uninstall) UNINSTALL=1 ;;
        --purge) PURGE=1 ;;
        --prefix) shift; PREFIX="${1:?--prefix needs a directory}" ;;
        -h|--help)
            sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "install.sh: unknown option $1" >&2; exit 2 ;;
    esac
    shift
done

die() { echo "install.sh: $*" >&2; exit 1; }
info() { echo "==> $*"; }

stop_current() {
    if [[ -x "$WRAPPER" ]]; then
        "$WRAPPER" stop || true
    elif [[ -x "$ROOT/scripts/desktopc.sh" && -S "${XDG_RUNTIME_DIR:-/tmp}/desktopc.sock" ]]; then
        "$ROOT/scripts/desktopc.sh" stop || true
    fi
}

remove_units() {
    systemctl --user disable --now dc.service dc-ui.service dc-desktop-control.service dc-desktop-control-ui.service 2>/dev/null || true
    rm -f "$UNIT_DIR/dc.service" "$UNIT_DIR/dc-ui.service" \
          "$UNIT_DIR/dc-desktop-control.service" "$UNIT_DIR/dc-desktop-control-ui.service"
    systemctl --user daemon-reload 2>/dev/null || true
}

if [[ "$UNINSTALL" == 1 ]]; then
    [[ -d "$PREFIX" ]] || { echo "$NAME is not installed at $PREFIX"; exit 0; }
    info "Stopping $NAME"
    stop_current
    info "Removing user services"
    remove_units
    info "Removing launchers"
    rm -f "$BIN_DIR/dc" "$BIN_DIR/dcd"
    if [[ -L "$UI_LINK" ]]; then
        case "$(readlink -f "$UI_LINK" 2>/dev/null || true)" in
            "$PREFIX"/*) rm -f "$UI_LINK" ;;
        esac
    fi
    info "Removing $PREFIX"
    rm -rf "$PREFIX"
    if [[ "$PURGE" == 1 ]]; then
        rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/desktopc" \
               "${XDG_DATA_HOME:-$HOME/.local/share}/desktopc"
    fi
    echo "$NAME uninstalled."
    exit 0
fi

# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
command -v python3 >/dev/null 2>&1 || die "python3 is required"
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)'; then
    die "Python 3.12+ is required (found $(python3 -c 'import sys; print(sys.version.split()[0])'))"
fi
if ! command -v qs >/dev/null 2>&1; then
    echo "warning: quickshell (qs) not found; the HUD/settings window will be unavailable" >&2
fi
if ! command -v hyprctl >/dev/null 2>&1; then
    echo "warning: hyprctl not found; workspace/window actions need Hyprland" >&2
fi

info "Stopping any running copy"
stop_current

LEGACY="${XDG_DATA_HOME:-$HOME/.local/share}/dc-desktop-control"
if [[ -d "$LEGACY" && "$LEGACY" != "$PREFIX" ]]; then
    info "Removing old installation at $LEGACY"
    if [[ -x "$LEGACY/bin/dc" ]]; then
        "$LEGACY/bin/dc" stop || true
    elif [[ -x "$LEGACY/bin/dc-desktop-control" ]]; then
        "$LEGACY/bin/dc-desktop-control" stop || true
    fi
    rm -rf "$LEGACY"
    rm -f "$BIN_DIR/dc-desktop-control" "$BIN_DIR/dcd"
fi

# ---------------------------------------------------------------------------
# Application files
# ---------------------------------------------------------------------------
info "Installing application files to $PREFIX"
mkdir -p "$PREFIX/bin" "$PREFIX/ui"
rm -rf "$PREFIX/app.new"
mkdir -p "$PREFIX/app.new"
cp -a "$ROOT/src" "$ROOT/pyproject.toml" "$ROOT/README.md" "$PREFIX/app.new/"
rm -rf "$PREFIX/app"
mv "$PREFIX/app.new" "$PREFIX/app"
rm -rf "$PREFIX/ui/quickshell"
cp -a "$ROOT/ui/quickshell" "$PREFIX/ui/quickshell"
install -m 755 "$ROOT/scripts/dc.sh" "$WRAPPER"

# ---------------------------------------------------------------------------
# Python environment
# ---------------------------------------------------------------------------
if [[ ! -x "$PREFIX/venv/bin/python" ]]; then
    info "Creating Python virtual environment"
    python3 -m venv "$PREFIX/venv"
fi
info "Installing Python dependencies (downloads mediapipe/opencv on first run)"
"$PREFIX/venv/bin/pip" install --quiet --upgrade pip wheel
"$PREFIX/venv/bin/pip" install --quiet "$PREFIX/app"

info "Fetching the hand-tracking model if needed"
"$PREFIX/venv/bin/python" - <<'PY' || echo "warning: model download failed; the daemon will retry on first start" >&2
from desktopc.models import ensure_gesture_recognizer
print(ensure_gesture_recognizer())
PY

# ---------------------------------------------------------------------------
# Launchers and UI link
# ---------------------------------------------------------------------------
mkdir -p "$BIN_DIR"
rm -f "$BIN_DIR/dcd" "$BIN_DIR/dc-desktop-control"
ln -sf "$WRAPPER" "$BIN_DIR/dc"

mkdir -p "$(dirname "$UI_LINK")"
if [[ -L "$UI_LINK" || ! -e "$UI_LINK" ]]; then
    rm -f "$UI_LINK"
    ln -s "$PREFIX/ui/quickshell" "$UI_LINK"
elif [[ -d "$UI_LINK" ]]; then
    echo "warning: $UI_LINK is a real directory; leaving it untouched (Quickshell will not use the installed UI)" >&2
fi

# ---------------------------------------------------------------------------
# systemd user units (optional autostart)
# ---------------------------------------------------------------------------
mkdir -p "$UNIT_DIR"
rm -f "$UNIT_DIR/dc-desktop-control.service" "$UNIT_DIR/dc-desktop-control-ui.service"
cat >"$UNIT_DIR/dc.service" <<EOF
[Unit]
Description=$NAME daemon
After=graphical-session.target

[Service]
Type=simple
WorkingDirectory=$PREFIX/app
Environment=PYTHONUNBUFFERED=1
ExecStart=$PREFIX/venv/bin/desktopc run
Restart=on-failure
RestartSec=2

[Install]
WantedBy=graphical-session.target
EOF

cat >"$UNIT_DIR/dc-ui.service" <<EOF
[Unit]
Description=$NAME Quickshell UI
After=graphical-session.target dc.service
Wants=dc.service

[Service]
Type=simple
Environment=QT_QPA_PLATFORM=wayland
ExecStart=$(command -v qs || echo qs) -c desktopc
Restart=on-failure
RestartSec=2

[Install]
WantedBy=graphical-session.target
EOF

systemctl --user daemon-reload 2>/dev/null || true

if [[ "$AUTOSTART" == 1 ]]; then
    info "Enabling autostart"
    systemctl --user enable --now dc.service dc-ui.service 2>/dev/null || \
        echo "warning: could not enable systemd user services" >&2
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo
echo "$NAME installed."
echo "  command:  dc"
echo "  config:   $CONFIG_HOME/desktopc/config.json"
echo "  logs:     ${XDG_DATA_HOME:-$HOME/.local/share}/desktopc/"
echo
echo "  dc start      # daemon + HUD"
echo "  dc stop"
echo "  dc restart"
echo "  dc status"
echo
if [[ "$AUTOSTART" == 1 ]]; then
    echo "Autostart enabled (systemd user services)."
else
    echo "Autostart is off. Enable it with:"
    echo "  systemctl --user enable --now dc dc-ui"
fi
if ! command -v dc >/dev/null 2>&1; then
    echo
    echo "Note: $BIN_DIR is not in PATH; add it or call $BIN_DIR/dc"
fi
