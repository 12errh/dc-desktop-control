# Gesture roadmap

Static, held poses only. Every gesture fires once per hold and re-arms after
the hand drops the pose.

## Implemented

| Gesture | Action | Pose | Hold | Status |
| --- | --- | --- | --- | --- |
| Open palm | Start control | Palm facing camera, fingers spread | 400 ms | Done |
| Closed fist | Stop control | Fingers curled | 600 ms | Done |
| Pinch | Open terminal | Thumb + index tips together, other fingers extended | 250 ms | Done |
| 1–4 fingers | Workspace 1–4 | Index…pinky extended, thumb tucked | 650 ms | Done |
| Rock sign | App launcher | Index + pinky extended, middle + ring curled | 700 ms | Done |
| Both palms | Close focused window | Two hands, palms open | 1 s | Done |

## Planned

| Gesture | Action | Pose | Hold | Notes |
| --- | --- | --- | --- | --- |
| Finger-gun | Screenshot | Thumb + index + middle extended | 700 ms | Needs thumb-aware exclusion |
| Shaka | Lock screen | Thumb + pinky extended | 800 ms | No conflicts |
| Three + thumb | Notification center | Three fingers plus thumb out | 800 ms | Needs thumb-aware exclusion |
| Both fists | Show desktop | Two hands as fists | 800 ms | Pair must be checked before single-fist stop |
| Palm + fist | Window overview | One palm, one fist | 800 ms | Pair must be checked first |
| Thumbs up | Play / pause | Fist with thumb up | 1 s | Thumb must not count as a fist |
| Thumbs down | Mute | Fist with thumb down | 1 s | Orientation check required |

## Deliberately not planned

- Volume, brightness, scrolling, cursor, resize/move: these need continuous
  motion, not a held static pose.
- Power menu: would collide with the both-fists timing.
- Clipboard/copy/paste: no distinct, reliable pose left without weakening the
  gestures above.

## Engine rules

- Numeric workspaces require contiguous fingers starting at the index; split
  poses (index + pinky, etc.) belong to other actions and never count.
- The launcher deliberately ignores the thumb: MediaPipe thumb detection is
  unreliable when the thumb is held sideways.
- Pinch detection requires at least two of middle/ring/pinky extended, so a
  curled fist is never read as a pinched terminal gesture.
- Two-hand poses must be checked before any single-hand branch that could
  consume the first hand (fist stop, pinch).
