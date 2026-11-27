"""Gesture state machine.

Only these gestures exist:

- open palm held: start control
- closed fist held: stop control
- pinch held: open a terminal
- 1-4 extended fingers held still: jump to that workspace
- both palms open held still: close the focused window
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from enum import Enum


class GestureState(str, Enum):
    IDLE = "idle"
    ACTIVE = "active"
    PAUSED = "paused"


@dataclass
class Landmark:
    x: float
    y: float
    z: float = 0.0


@dataclass
class HandObservation:
    landmarks: list[Landmark]
    gesture: str = "None"
    score: float = 0.0
    handedness: str = "Unknown"
    timestamp: float = 0.0


@dataclass
class GestureEvent:
    kind: str
    timestamp: float
    direction: int | None = None
    progress: float | None = None
    gesture: str | None = None
    value: float | None = None
    metrics: dict[str, float] | None = None


@dataclass
class GestureConfig:
    start_hold_ms: int = 400
    stop_hold_ms: int = 600
    pinch_hold_ms: int = 250
    number_hold_ms: int = 650
    number_max_drift: float = 0.25  # allowed drift while holding, hand-size units
    mirror_x: bool = True
    min_hand_size: float = 0.07
    control_zone: tuple[float, float, float, float] = (0.08, 0.08, 0.92, 0.92)
    auto_sleep_seconds: int = 0
    terminal_command: str = ""
    launcher_hold_ms: int = 700
    launcher_command: str = ""


_EXTENDED_RATIO = 1.12
_THUMB_EXTENDED_RATIO = 1.18
_FINGERS = ("index", "middle", "ring", "pinky")
_PINCH_MAX_DISTANCE = 0.35  # thumb-index gap in hand-size units
_PINCH_RELEASE_DISTANCE = 0.45  # hysteresis: a noisy gap does not drop the pinch
_OPEN_PALM_CONFIDENCE = 0.55
_FIST_CONFIDENCE = 0.60
_KILL_HOLD_S = 1.0
_KILL_COOLDOWN_S = 2.0
_LAUNCHER_MIN_GAP = 0.6  # thumb/index tips must be apart to avoid a pinch


def _distance(a: Landmark, b: Landmark) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def hand_size(obs: HandObservation) -> float:
    if len(obs.landmarks) < 21:
        return 0.0
    lm = obs.landmarks
    wrist = lm[0]
    middle_mcp = lm[9]
    index_mcp = lm[5]
    pinky_mcp = lm[17]
    return max(_distance(wrist, middle_mcp), _distance(index_mcp, pinky_mcp), 1e-6)


def hand_center(obs: HandObservation) -> tuple[float, float]:
    if len(obs.landmarks) < 21:
        return (0.5, 0.5)
    points = [obs.landmarks[i] for i in (0, 5, 9, 13, 17)]
    return (sum(p.x for p in points) / len(points), sum(p.y for p in points) / len(points))


def in_control_zone(obs: HandObservation, zone: tuple[float, float, float, float]) -> bool:
    x, y = hand_center(obs)
    left, top, right, bottom = zone
    return left <= x <= right and top <= y <= bottom


def finger_ratios(landmarks: list[Landmark]) -> dict[str, float]:
    """Tip-to-wrist distance divided by pip-to-wrist distance per finger."""
    if len(landmarks) != 21:
        return {}
    wrist = landmarks[0]

    def extension_ratio(tip_index: int, pip_index: int) -> float:
        tip_distance = _distance(landmarks[tip_index], wrist)
        pip_distance = _distance(landmarks[pip_index], wrist)
        return tip_distance / max(pip_distance, 1e-6)

    return {
        "thumb": extension_ratio(4, 3),
        "index": extension_ratio(8, 6),
        "middle": extension_ratio(12, 10),
        "ring": extension_ratio(16, 14),
        "pinky": extension_ratio(20, 18),
    }


def finger_count(landmarks: list[Landmark]) -> int:
    """Extended index..pinky count; an extended thumb makes it an open palm (5).

    Workspace numbers are static poses, so this deliberately ignores the
    MediaPipe label and only looks at geometry. The thumb separates a
    four-finger pose from the open palm that starts control.
    """
    ratios = finger_ratios(landmarks)
    if not ratios:
        return 0
    count = sum(1 for name in _FINGERS if ratios.get(name, 0.0) > _EXTENDED_RATIO)
    if count >= 4 and ratios.get("thumb", 0.0) > _THUMB_EXTENDED_RATIO:
        return 5
    return count


def classify_hand_shape(landmarks: list[Landmark]) -> tuple[str, float]:
    """Classify an open palm or closed fist from landmark geometry.

    The thumb is ignored because it is the least stable landmark. Three of
    four fingers is enough for an open palm, which keeps working at low camera
    quality.
    """
    ratios = finger_ratios(landmarks)
    if not ratios:
        return "None", 0.0
    extended = sum(1 for name in _FINGERS if ratios[name] > _EXTENDED_RATIO)
    if extended >= 3:
        return "Open_Palm", min(0.95, 0.62 + extended * 0.08)
    if extended == 0:
        return "Closed_Fist", 0.75
    return "None", 0.0


def is_valid_hand(obs: HandObservation | None, cfg: GestureConfig) -> bool:
    if obs is None or len(obs.landmarks) != 21:
        return False
    if hand_size(obs) < cfg.min_hand_size:
        return False
    return in_control_zone(obs, cfg.control_zone)


def is_open_palm(obs: HandObservation | None, cfg: GestureConfig) -> bool:
    if not is_valid_hand(obs, cfg):
        return False
    assert obs is not None
    if obs.gesture == "Open_Palm" and obs.score >= _OPEN_PALM_CONFIDENCE:
        return True
    geo_gesture, geo_score = classify_hand_shape(obs.landmarks)
    return geo_gesture == "Open_Palm" and geo_score >= _OPEN_PALM_CONFIDENCE


def is_fist(obs: HandObservation | None, cfg: GestureConfig) -> bool:
    if not is_valid_hand(obs, cfg):
        return False
    assert obs is not None
    if obs.gesture == "Closed_Fist" and obs.score >= _FIST_CONFIDENCE:
        return True
    geo_gesture, geo_score = classify_hand_shape(obs.landmarks)
    return geo_gesture == "Closed_Fist" and geo_score >= _FIST_CONFIDENCE


def is_pinched(obs: HandObservation | None, cfg: GestureConfig) -> bool:
    """Thumb tip and index tip close together, normalized by hand size."""
    if not is_valid_hand(obs, cfg):
        return False
    assert obs is not None
    size = hand_size(obs)
    if size <= 0:
        return False
    ratios = finger_ratios(obs.landmarks)
    if sum(1 for name in ("middle", "ring", "pinky") if ratios.get(name, 0.0) > _EXTENDED_RATIO) < 2:
        # A thumb near the index tip with the other fingers curled is a fist,
        # not a pinch. Two extended fingers keep the stop gesture working.
        return False
    return _distance(obs.landmarks[4], obs.landmarks[8]) / size <= _PINCH_MAX_DISTANCE


def _thumb_out(obs: HandObservation) -> bool:
    """Thumb tip is away from the index knuckle: sideways instead of tucked.

    The MediaPipe thumb extension ratio is unreliable for a sideways thumb, so
    this uses the tip-to-index-knuckle distance in hand-size units.
    """
    size = max(hand_size(obs), 1e-6)
    return _distance(obs.landmarks[4], obs.landmarks[5]) / size > 0.45


def is_launcher_pose(obs: HandObservation | None, cfg: GestureConfig) -> bool:
    """L-shape: index up, thumb out sideways, other three fingers curled."""
    if not is_valid_hand(obs, cfg):
        return False
    assert obs is not None
    size = hand_size(obs)
    if size <= 0:
        return False
    ratios = finger_ratios(obs.landmarks)
    if ratios.get("index", 0.0) <= _EXTENDED_RATIO:
        return False
    if any(ratios.get(name, 0.0) > _EXTENDED_RATIO for name in ("middle", "ring", "pinky")):
        return False
    if not _thumb_out(obs):
        return False
    return _distance(obs.landmarks[4], obs.landmarks[8]) / size > _LAUNCHER_MIN_GAP


def _two_open_palms(hands: list[HandObservation], cfg: GestureConfig) -> bool:
    if len(hands) < 2:
        return False
    first, second = hands[0], hands[1]
    return (
        is_valid_hand(first, cfg)
        and is_valid_hand(second, cfg)
        and is_open_palm(first, cfg)
        and is_open_palm(second, cfg)
    )


class GestureMachine:
    def __init__(self, config: GestureConfig):
        self.config = config
        self.state = GestureState.IDLE
        self.open_palm_started: float | None = None
        self.closed_fist_started: float | None = None
        self.no_hand_started: float | None = None
        self._pinch_active = False
        self._pinch_started: float | None = None
        self._pinch_fired = False
        self._number_since: float | None = None
        self._number_anchor: tuple[float, float] | None = None
        self._number_count = 0
        self._number_emitted: int | None = None
        self._number_cooldown_until = 0.0
        self._launcher_started: float | None = None
        self._launcher_anchor: tuple[float, float] | None = None
        self._launcher_emitted = False
        self._kill_started: float | None = None
        self._kill_cooldown_until = 0.0
        self._kill_armed = True

    def _two_palms(self, hands: list[HandObservation]) -> bool:
        return _two_open_palms(hands, self.config)

    def _reset_number(self) -> None:
        self._number_since = None
        self._number_anchor = None
        self._number_count = 0
        self._number_emitted = None

    def reset_pose(self) -> None:
        self._pinch_active = False
        self._pinch_started = None
        self._launcher_started = None
        self._launcher_anchor = None
        self._launcher_emitted = False
        self._reset_number()

    def update(
        self,
        observation: HandObservation | None,
        now: float | None = None,
        hands: list[HandObservation] | None = None,
    ) -> list[GestureEvent]:
        now = now if now is not None else time.monotonic()
        cfg = self.config
        events: list[GestureEvent] = []
        if hands is None:
            hands = [observation] if observation is not None else []

        if self.state == GestureState.PAUSED:
            return events

        if self.state == GestureState.IDLE:
            if len(hands) == 1 and is_open_palm(observation, cfg):
                if self.open_palm_started is None:
                    self.open_palm_started = now
                progress = min(1.0, (now - self.open_palm_started) * 1000.0 / cfg.start_hold_ms)
                events.append(GestureEvent("hold_progress", now, gesture="Open_Palm", progress=progress))
                if progress >= 1.0:
                    self.state = GestureState.ACTIVE
                    self.open_palm_started = None
                    self.closed_fist_started = None
                    self.no_hand_started = None
                    self.reset_pose()
                    events.append(GestureEvent("state_changed", now, gesture="Open_Palm"))
            elif len(hands) > 1:
                self.open_palm_started = None
            elif self.open_palm_started is not None and (now - self.open_palm_started) < 0.25:
                # One or two dropped frames should not cancel the hold.
                pass
            else:
                self.open_palm_started = None
            return events

        # ACTIVE
        if observation is None or not is_valid_hand(observation, cfg):
            self.open_palm_started = None
            self.closed_fist_started = None
            self.reset_pose()
            if cfg.auto_sleep_seconds > 0:
                if self.no_hand_started is None:
                    self.no_hand_started = now
                elif (now - self.no_hand_started) >= cfg.auto_sleep_seconds:
                    self.state = GestureState.PAUSED
                    self.no_hand_started = None
                    events.append(GestureEvent("state_changed", now, gesture="auto_sleep"))
            return events

        self.no_hand_started = None

        # Two open palms held: close the focused window. Consume the frame so
        # palm geometry cannot also trigger pinch, finger counts or fist stop.
        if self._two_palms(hands):
            self.closed_fist_started = None
            self.reset_pose()
            if self._kill_armed:
                if self._kill_started is None:
                    self._kill_started = now
                progress = min(1.0, (now - self._kill_started) / _KILL_HOLD_S)
                events.append(
                    GestureEvent("hold_progress", now, gesture="Two_Palms", progress=progress)
                )
                if progress >= 1.0 and now >= self._kill_cooldown_until:
                    self._kill_armed = False
                    self._kill_started = None
                    self._kill_cooldown_until = now + _KILL_COOLDOWN_S
                    events.append(GestureEvent("kill", now, gesture="Two_Palms", progress=1.0))
            return events
        self._kill_armed = True
        self._kill_started = None

        # An L-shaped hand opens the app launcher. Check it before pinch and
        # finger counts: the index is raised but the other fingers are curled.
        if is_launcher_pose(observation, cfg):
            self.closed_fist_started = None
            self._reset_number()
            self._update_launcher(observation, now, events)
            return events

        self._launcher_started = None
        self._launcher_anchor = None
        self._launcher_emitted = False

        # A pinched thumb and index finger opens a terminal. The pinch is
        # consumed here so a fist-like curl cannot also stop control.
        if self._pinch_active or is_pinched(observation, cfg):
            self.closed_fist_started = None
            self._reset_number()
            self._update_pinch(observation, now, events)
            return events

        self._update_number(observation, now, events)

        if is_fist(observation, cfg):
            if self.closed_fist_started is None:
                self.closed_fist_started = now
            progress = min(1.0, (now - self.closed_fist_started) * 1000.0 / cfg.stop_hold_ms)
            events.append(GestureEvent("hold_progress", now, gesture="Closed_Fist", progress=progress))
            if progress >= 1.0:
                self.state = GestureState.IDLE
                self.closed_fist_started = None
                self.open_palm_started = None
                self.reset_pose()
                events.append(GestureEvent("state_changed", now, gesture="Closed_Fist"))
            self.reset_pose()
            return events

        self.closed_fist_started = None
        return events

    def _update_number(
        self, observation: HandObservation, now: float, emit: list[GestureEvent]
    ) -> None:
        """Static finger-count pose: 1-4 extended fingers select workspace 1-4."""
        cfg = self.config
        if _thumb_out(observation):
            # Thumb-out poses belong to launcher/screenshot-style gestures.
            self._reset_number()
            return
        count = finger_count(observation.landmarks)
        if count < 1 or count > 4:
            self._reset_number()
            return

        cx, cy = hand_center(observation)
        size = max(hand_size(observation), 1e-6)

        if count != self._number_count or self._number_anchor is None:
            self._number_count = count
            self._number_anchor = (cx, cy)
            self._number_since = now
            return

        drift = math.hypot(cx - self._number_anchor[0], cy - self._number_anchor[1]) / size
        if drift > cfg.number_max_drift:
            # Same pose, but the hand is moving: restart the dwell so a moving hand
            # can never be interpreted as a workspace number.
            self._number_anchor = (cx, cy)
            self._number_since = now
            return

        if self._number_since is None or now < self._number_cooldown_until:
            return
        if self._number_emitted == count:
            return
        if (now - self._number_since) * 1000.0 < cfg.number_hold_ms:
            return

        self._number_emitted = count
        self._number_cooldown_until = now + max(0.6, cfg.pinch_hold_ms / 1000.0)
        emit.append(
            GestureEvent(
                "workspace",
                now,
                value=float(count),
                gesture=f"Fingers_{count}",
                progress=1.0,
            )
        )

    def _update_launcher(
        self, observation: HandObservation, now: float, emit: list[GestureEvent]
    ) -> None:
        cfg = self.config
        if self._launcher_emitted:
            return
        cx, cy = hand_center(observation)
        size = max(hand_size(observation), 1e-6)
        if self._launcher_anchor is None or self._launcher_started is None:
            self._launcher_anchor = (cx, cy)
            self._launcher_started = now
            return
        drift = math.hypot(cx - self._launcher_anchor[0], cy - self._launcher_anchor[1]) / size
        if drift > cfg.number_max_drift:
            self._launcher_anchor = (cx, cy)
            self._launcher_started = now
            return
        progress = min(1.0, (now - self._launcher_started) * 1000.0 / cfg.launcher_hold_ms)
        emit.append(GestureEvent("hold_progress", now, gesture="L_Shape", progress=progress))
        if progress >= 1.0:
            self._launcher_emitted = True
            emit.append(GestureEvent("launcher", now, gesture="L_Shape", progress=1.0))

    def _update_pinch(
        self,
        observation: HandObservation,
        now: float,
        emit: list[GestureEvent],
    ) -> None:
        cfg = self.config
        if not is_valid_hand(observation, cfg):
            self._pinch_active = False
            self._pinch_started = None
            return
        landmarks = observation.landmarks
        size = max(hand_size(observation), 1e-6)
        gap = _distance(landmarks[4], landmarks[8]) / size
        limit = _PINCH_RELEASE_DISTANCE if self._pinch_active else _PINCH_MAX_DISTANCE
        if gap > limit:
            self._pinch_active = False
            self._pinch_started = None
            return
        if not self._pinch_active:
            self._pinch_active = True
            self._pinch_started = now
            self._pinch_fired = False
        if self._pinch_fired:
            return
        assert self._pinch_started is not None
        progress = min(1.0, (now - self._pinch_started) * 1000.0 / cfg.pinch_hold_ms)
        emit.append(GestureEvent("hold_progress", now, gesture="Pinch", progress=progress))
        if progress >= 1.0:
            self._pinch_fired = True
            emit.append(GestureEvent("terminal", now, gesture="Pinch", progress=1.0))

    def pause(self) -> None:
        self.state = GestureState.PAUSED
        self.open_palm_started = None
        self.closed_fist_started = None
        self.no_hand_started = None
        self.reset_pose()

    def resume(self) -> None:
        if self.state == GestureState.PAUSED:
            self.state = GestureState.IDLE
        self.open_palm_started = None
        self.closed_fist_started = None
        self.no_hand_started = None
        self.reset_pose()
