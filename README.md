# DC Desktop Control

Webcam hand gestures for Hyprland. Point, pinch, and hold — no keyboard.

Built to sit quietly beside the Caelestia shell: one small HUD, a settings
window that matches your theme, and five gestures that are hard to trigger by
accident.

---

## Install

```sh
git clone https://github.com/12errh/dc-desktop-control.git dc
cd dc
./scripts/install.sh
dc start
```

The installer creates an isolated Python environment under
`~/.local/share/dc`, fetches the hand-tracking model, and puts `dc` in
`~/.local/bin`.

To start automatically at login:

```sh
./scripts/install.sh --autostart
```

Uninstall:

```sh
./scripts/install.sh --uninstall   # add --purge to delete settings and logs
```

### Requirements

- Hyprland 0.53+ (Lua or legacy config — detected automatically)
- Python 3.12+
- Quickshell 0.3+ (`qs`)
- A V4L2 webcam, usually `/dev/video0`
- Caelestia shell — optional, used for toast feedback

---

## Gestures

Control starts idle. Show an open palm once to arm it; everything below works
from there.

| Gesture | Action | How to perform it |
| --- | --- | --- |
| Open palm | Start control | Hold your palm toward the camera, fingers spread, for **0.4 s** |
| Closed fist | Stop control | Hold a fist for **0.6 s** |
| Pinch | Open a terminal | Touch thumb and index fingertips, hold for **0.25 s** |
| Rock sign | Open the app launcher | Index and pinky extended, middle and ring curled, hold for **0.7 s** |
| 1–4 fingers | Jump to workspace 1–4 | Hold up that many fingers, thumb tucked, for **0.65 s** |
| Both palms | Close focused window | Show both open palms for **1 s** |

**Tips**

- Keep your hand inside the middle of the frame; edges are ignored.
- Hold the pose still. Moving during a hold restarts the timer.
- Keep the hand roughly 40–70 cm from the camera.
- The pinch fires once per pinch — separate your fingers before pinching again.
- One palm starts control; two palms close a window. They do not conflict.

All gestures are read from landmark geometry, not from MediaPipe's gesture
label, so they keep working when the classifier is unsure.

---

## Use

```sh
dc start        # daemon + HUD
dc start --no-ui
dc stop
dc restart
dc status
dc logs         # dc logs daemon | dc logs ui
```

The HUD sits bottom-right. Click the pill to hide it; the arrow on the edge
brings it back. Settings opens from the sliders button and closes the HUD
while it is open.

Autostart uses two systemd user services:

```sh
systemctl --user enable --now dc dc-ui
systemctl --user disable --now dc dc-ui
```

---

## Settings

Open the settings window from the HUD. Changes apply immediately and are saved
to `~/.config/desktopc/config.json`.

| Key | Default | Meaning |
| --- | --- | --- |
| `start_hold_ms` | `400` | Palm hold needed to start control |
| `stop_hold_ms` | `600` | Fist hold needed to stop control |
| `pinch_hold_ms` | `250` | Pinch hold needed to open a terminal |
| `number_hold_ms` | `650` | Finger-pose hold needed to switch workspace |
| `launcher_hold_ms` | `700` | Rock-sign hold needed to open the launcher |
| `launcher_command` | `""` | Launcher to run; auto-detects rofi, wofi, fuzzel, anyrun, tofi, bemenu |
| `number_max_drift` | `0.25` | Allowed hand drift during a hold (hand-size units) |
| `mirror_x` | `true` | Treat the webcam image as mirrored |
| `min_hand_size` | `0.07` | Smallest accepted hand, normalized |
| `terminal_command` | `""` | Terminal to launch; auto-detects `$TERMINAL` or a common terminal |
| `auto_sleep_seconds` | `0` | Pause after no hand is seen; `0` disables |

Camera settings live under `camera` (`device`, `width`, `height`, `fps`,
`fourcc`), and `caelestia_toasts` toggles toast feedback.

---

## Troubleshooting

**No camera** — check `ls /dev/video*` and the `camera.device` value. Another
app may already hold the device.

**Gestures feel delayed** — most webcams cap at 8–10 fps in YUYV. That is the
hardware, not the app; lower `camera.width`/`height` if your camera struggles.

**Pinch opens the wrong terminal** — set `gestures.terminal_command`, e.g.
`"ghostty"` or `"kitty --single-instance"`.

**Workspace switch fails** — the daemon detects Lua vs legacy Hyprland configs.
Restart with `dc restart` after changing your Hyprland config.

**HUD missing** — make sure `~/.config/quickshell/desktopc` points at the
installed UI, then `dc restart`. The UI log is at
`~/.local/share/desktopc/ui.log`.

**Everything is stuck** — `dc stop && dc start`.

---

## Development

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
./scripts/desktopc.sh start     # run from the checkout
.venv/bin/python -m pytest -q
```

Layout:

```
src/desktopc/     camera, recognizer, gesture machine, daemon, Hyprland IPC
ui/quickshell/    HUD and settings window
scripts/          installer, dc command, dev runner
tests/
```

The only gestures in the engine are the six listed above. Pinch, finger
counts and the rock sign are the stable primitives; open palm and fist are
holds used for on/off control. Planned gestures live in
[GESTURES.md](GESTURES.md).
