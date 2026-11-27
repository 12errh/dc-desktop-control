import time

from desktopc.gestures import (
    GestureConfig,
    GestureMachine,
    GestureState,
    HandObservation,
    Landmark,
    finger_count,
)


def make_hand(gesture="Open_Palm", x=0.5, size=0.2):
    landmarks = [Landmark(x, 0.5, 0.0) for _ in range(21)]
    # wrist and middle mcp separated vertically to create size
    landmarks[0] = Landmark(x, 0.7, 0.0)
    landmarks[9] = Landmark(x, 0.5, 0.0)
    landmarks[5] = Landmark(x - size / 2, 0.55, 0.0)
    landmarks[17] = Landmark(x + size / 2, 0.55, 0.0)
    landmarks[6] = Landmark(x, 0.55, 0.0)
    landmarks[8] = Landmark(x, 0.45, 0.0)
    return HandObservation(landmarks=landmarks, gesture=gesture, score=0.9)


def make_fingers(count, thumb=False, x=0.5):
    """Static pose with `count` extended index..pinky fingers."""
    lm = [Landmark(x, 0.5, 0.0) for _ in range(21)]
    lm[0] = Landmark(x, 0.7, 0.0)
    lm[5] = Landmark(x - 0.1, 0.55, 0.0)
    lm[9] = Landmark(x, 0.5, 0.0)
    lm[13] = Landmark(x + 0.05, 0.55, 0.0)
    lm[17] = Landmark(x + 0.1, 0.55, 0.0)
    for slot, (pip, tip, dx) in enumerate(
        ((6, 8, -0.08), (10, 12, 0.0), (14, 16, 0.06), (18, 20, 0.12))
    ):
        extended = slot < count
        lm[pip] = Landmark(x + dx, 0.55, 0.0)
        lm[tip] = Landmark(x + dx, 0.40 if extended else 0.60, 0.0)
    lm[3] = Landmark(x - 0.07, 0.58, 0.0)
    lm[4] = Landmark(x - 0.24, 0.55, 0.0) if thumb else Landmark(x - 0.05, 0.62, 0.0)
    return HandObservation(landmarks=lm, gesture="Open_Palm", score=0.9)


def make_rock(x=0.5):
    """Index and pinky extended, middle and ring curled."""
    obs = make_fingers(4, x=x)
    lm = obs.landmarks
    lm[12] = Landmark(x, 0.60, 0.0)
    lm[16] = Landmark(x + 0.06, 0.60, 0.0)
    return obs


def activate(machine, t=0.0):
    machine.update(make_hand("Open_Palm"), t)
    machine.update(make_hand("Open_Palm"), t + 0.02)
    assert machine.state == GestureState.ACTIVE


def test_finger_count_separates_palm_from_four_fingers():
    assert finger_count(make_fingers(4, thumb=True).landmarks) == 5
    assert finger_count(make_fingers(4).landmarks) == 4
    assert finger_count(make_fingers(2).landmarks) == 2
    assert finger_count(make_fingers(0).landmarks) == 0


def test_finger_pose_selects_workspace_after_hold():
    cfg = GestureConfig(start_hold_ms=1, number_hold_ms=300)
    machine = GestureMachine(cfg)
    activate(machine)
    events = []
    for i in range(6):
        events.extend(machine.update(make_fingers(3), 0.1 + i * 0.1))
    workspaces = [e for e in events if e.kind == "workspace"]
    assert workspaces, events
    assert workspaces[0].value == 3
    # Holding the same pose must not repeat the switch.
    more = machine.update(make_fingers(3), 1.0)
    assert not [e for e in more if e.kind == "workspace"]


def test_open_palm_does_not_select_workspace():
    cfg = GestureConfig(start_hold_ms=1, number_hold_ms=300)
    machine = GestureMachine(cfg)
    activate(machine)
    events = []
    for i in range(8):
        events.extend(machine.update(make_fingers(4, thumb=True), 0.1 + i * 0.1))
    assert not [e for e in events if e.kind == "workspace"]


def test_moving_fingers_do_not_select_workspace():
    cfg = GestureConfig(start_hold_ms=1, number_hold_ms=300)
    machine = GestureMachine(cfg)
    activate(machine)
    events = []
    for i in range(8):
        events.extend(machine.update(make_fingers(2, x=0.4 + i * 0.02), 0.1 + i * 0.1))
    assert not [e for e in events if e.kind == "workspace"]


def test_open_palm_starts():
    cfg = GestureConfig(start_hold_ms=100)
    machine = GestureMachine(cfg)
    t = 0.0
    machine.update(make_hand("Open_Palm"), t)
    events = machine.update(make_hand("Open_Palm"), t + 0.12)
    assert machine.state == GestureState.ACTIVE
    assert any(e.kind == "state_changed" for e in events)


def test_closed_fist_stops():
    cfg = GestureConfig(start_hold_ms=1, stop_hold_ms=100)
    machine = GestureMachine(cfg)
    machine.update(make_hand("Open_Palm"), 0.0)
    machine.update(make_hand("Open_Palm"), 0.02)
    assert machine.state == GestureState.ACTIVE
    t = 1.0
    machine.update(make_hand("Closed_Fist"), t)
    events = machine.update(make_hand("Closed_Fist"), t + 0.12)
    assert machine.state == GestureState.IDLE
    assert any(e.kind == "state_changed" for e in events)


def make_pinch(x=0.5, size=0.2, gap=0.02):
    obs = make_hand("Open_Palm", x=x, size=size)
    half = gap * size / 2
    obs.landmarks[4] = Landmark(x - half, 0.5, 0.0)
    obs.landmarks[8] = Landmark(x + half, 0.5, 0.0)
    # Keep middle, ring and pinky extended: curled fingers with a thumb near
    # the index tip is a fist, not a pinch.
    for tip in (12, 16, 20):
        obs.landmarks[tip] = Landmark(x, 0.35, 0.0)
    return obs


def test_pause_resume():
    machine = GestureMachine(GestureConfig())
    machine.pause()
    assert machine.state.value == "paused"
    machine.resume()
    assert machine.state.value == "idle"


def test_pinch_hold_opens_terminal():
    cfg = GestureConfig(start_hold_ms=1, pinch_hold_ms=250)
    machine = GestureMachine(cfg)
    activate(machine)

    events = []
    for t in (0.2, 0.35, 0.5):
        events.extend(machine.update(make_pinch(x=0.4), t))
    terminals = [e for e in events if e.kind == "terminal"]
    assert len(terminals) == 1
    assert terminals[0].gesture == "Pinch"

    # Holding the pinch must not fire again.
    events = []
    for t in (0.6, 0.8, 1.2):
        events.extend(machine.update(make_pinch(x=0.4), t))
    assert not [e for e in events if e.kind == "terminal"]

    # Releasing and pinching again fires a second time.
    machine.update(make_pinch(gap=0.6), 1.3)
    machine.update(make_hand("Open_Palm"), 1.4)
    events = []
    for t in (1.5, 1.8):
        events.extend(machine.update(make_pinch(x=0.4), t))
    assert len([e for e in events if e.kind == "terminal"]) == 1


def test_fist_shape_during_pinch_does_not_stop_control():
    cfg = GestureConfig(start_hold_ms=1, mirror_x=False)
    machine = GestureMachine(cfg)
    machine.update(make_hand("Open_Palm"), 0.0)
    machine.update(make_hand("Open_Palm"), 0.02)

    for i in range(3):
        machine.update(make_pinch(x=0.6, gap=0.03), 0.1 + i * 0.08)
    assert machine._pinch_active

    obs = make_pinch(x=0.6, gap=0.03)
    half = 0.03 * 0.2 / 2
    for tip in (4, 8):
        obs.landmarks[tip] = Landmark(0.6 + (half if tip == 8 else -half), 0.68, 0.0)
    for tip in (12, 16, 20):
        obs.landmarks[tip] = Landmark(0.6, 0.68, 0.0)
    for i in range(20):
        machine.update(obs, 0.35 + i * 0.08)
    assert machine.state == GestureState.ACTIVE


def test_two_palms_hold_closes_focused_app():
    cfg = GestureConfig(start_hold_ms=1)
    machine = GestureMachine(cfg)
    activate(machine)
    hands = [make_hand(x=0.3), make_hand(x=0.7)]
    events = []
    for i in range(12):
        events.extend(machine.update(hands[0], 0.1 + i * 0.1, hands=hands))
    kills = [e for e in events if e.kind == "kill"]
    assert len(kills) == 1
    # Keeping both palms up must not close windows over and over.
    later = machine.update(hands[0], 2.0, hands=hands)
    assert not [e for e in later if e.kind == "kill"]


def test_one_palm_does_not_close_app():
    cfg = GestureConfig(start_hold_ms=1)
    machine = GestureMachine(cfg)
    activate(machine)
    events = []
    for i in range(12):
        events.extend(machine.update(make_hand(), 0.1 + i * 0.1))
    assert not [e for e in events if e.kind == "kill"]


def test_two_palms_do_not_activate_control():
    machine = GestureMachine(GestureConfig(start_hold_ms=50))
    hands = [make_hand(x=0.3), make_hand(x=0.7)]
    for i in range(8):
        machine.update(hands[0], i * 0.1, hands=hands)
    assert machine.state == GestureState.IDLE


def test_two_palms_close_again_after_release():
    cfg = GestureConfig(start_hold_ms=1)
    machine = GestureMachine(cfg)
    activate(machine)
    hands = [make_hand(x=0.3), make_hand(x=0.7)]
    events = []
    for i in range(12):
        events.extend(machine.update(hands[0], 0.1 + i * 0.1, hands=hands))
    assert len([e for e in events if e.kind == "kill"]) == 1
    machine.update(make_hand(), 1.3)
    events = []
    for i in range(12):
        events.extend(machine.update(hands[0], 3.1 + i * 0.1, hands=hands))
    assert len([e for e in events if e.kind == "kill"]) == 1


def test_rock_pose_is_not_a_workspace_number():
    cfg = GestureConfig(start_hold_ms=1, number_hold_ms=100, launcher_hold_ms=1000)
    machine = GestureMachine(cfg)
    activate(machine)
    events = []
    for i in range(8):
        events.extend(machine.update(make_rock(), 0.1 + i * 0.1))
    assert not [e for e in events if e.kind == "workspace"]


def test_rock_sign_opens_launcher_after_hold():
    cfg = GestureConfig(start_hold_ms=1, launcher_hold_ms=300)
    machine = GestureMachine(cfg)
    activate(machine)
    events = []
    for i in range(6):
        events.extend(machine.update(make_rock(), 0.1 + i * 0.1))
    launchers = [e for e in events if e.kind == "launcher"]
    assert len(launchers) == 1, events
    more = machine.update(make_rock(), 1.0)
    assert not [e for e in more if e.kind == "launcher"]


def test_launcher_pose_rearms_after_drop():
    cfg = GestureConfig(start_hold_ms=1, launcher_hold_ms=100, number_hold_ms=1000)
    machine = GestureMachine(cfg)
    activate(machine)
    for i in range(3):
        machine.update(make_rock(), 0.1 + i * 0.1)
    machine.update(make_hand("Open_Palm"), 0.45)
    events = []
    for i in range(3):
        events.extend(machine.update(make_rock(), 0.6 + i * 0.1))
    assert [e for e in events if e.kind == "launcher"]
