"""Typing motion (reach/dip), mouse clicks, grip curl."""

from nerdatrack.capture import KeyEvent, MouseButton
from nerdatrack.config import Config
from nerdatrack.fingermap import K1, ENTER, A, KP9
from nerdatrack.main import Tracker


class Clock:
    def __init__(self):
        self.t = 50.0

    def __call__(self):
        return self.t


def _tr():
    tr = Tracker(Config(burst_filter=False))
    clk = Clock()
    tr.hands.clock = clk
    tr.clock = clk
    return tr, clk


def _run(tr, clk, secs):
    for _ in range(int(secs * 60)):
        clk.t += 1 / 60
        tr.hands.update()


def test_number_row_pulls_left_wrist_up_the_board_and_dips():
    tr, clk = _tr()
    _run(tr, clk, 1)
    home = tr.hands.wrist("left")
    tr.on_key(KeyEvent(K1, True))
    _run(tr, clk, 0.15)
    w = tr.hands.wrist("left")
    assert w[1] - home[1] > 10          # toward the monitor
    assert w[2] < home[2] - 1           # dipped
    tr.on_key(KeyEvent(K1, False))
    _run(tr, clk, 2)
    after = tr.hands.wrist("left")
    # Stays over the number row (no spring back), dip released.
    assert abs(after[1] - w[1]) < 3 and abs(after[2] - home[2]) < 0.5


def test_home_row_key_barely_moves_hand():
    tr, clk = _tr()
    _run(tr, clk, 1)
    home = tr.hands.wrist("left")
    tr.on_key(KeyEvent(A, True))
    _run(tr, clk, 0.2)
    w = tr.hands.wrist("left")
    assert abs(w[0] - home[0]) < 1 and abs(w[1] - home[1]) < 1


def test_enter_reaches_right_and_reach_is_capped():
    tr, clk = _tr()
    tr.on_key(KeyEvent(ENTER, True))
    _run(tr, clk, 1)
    o = tr.hands.reach_off["right"]
    assert o[0] > 10
    assert (o[0] ** 2 + o[1] ** 2) ** 0.5 <= tr.desk.reach_max_mm + 1e-6


def test_numpad_reach_is_relative_to_numpad_home():
    tr, clk = _tr()
    tr.on_key(KeyEvent(KP9, True))
    _run(tr, clk, 1)
    o = tr.hands.reach_off["right"]
    assert abs(o[0]) < 1 and o[1] > 5   # one row up from 6, same column


def _curl(bones, name):
    return abs(bones[name][1][2])       # z component ~ curl about Z


def test_click_curls_index_less_than_a_key_press():
    tr, clk = _tr()
    tr._last = 0
    for _ in range(30):
        tr.frame()
    grip = _curl(tr.frame()[0], "RightIndexProximal")
    tr.on_button(MouseButton(0x110, True))
    for _ in range(30):
        tr.frame()
    clicked = _curl(tr.frame()[0], "RightIndexProximal")
    assert clicked > grip
    tr.on_button(MouseButton(0x110, False))
    tr.on_button(MouseButton(0x111, True))
    assert "right_middle" in tr._clicks.values()
    assert tr.desk.click_depth < 1.0


def test_mouse_grip_curls_fingers_only_on_the_mouse():
    tr, clk = _tr()
    assert tr.hands.right_on_mouse
    tr.hands.mouse_blend = 1.0
    on_mouse = _curl(tr.frame()[0], "RightRingProximal")
    tr.hands.mouse_blend = 0.0
    on_kb = _curl(tr.frame()[0], "RightRingProximal")
    assert on_mouse > on_kb + 0.05      # ring wraps the mouse side
    left = _curl(tr.frame()[0], "LeftRingProximal")
    assert abs(left - on_kb) < 1e-9     # left hand keeps the typing arch


def test_click_brings_hand_back_to_mouse():
    tr, clk = _tr()
    tr.on_key(KeyEvent(ENTER, True))
    tr.on_key(KeyEvent(ENTER, False))
    assert not tr.hands.right_on_mouse
    tr.on_button(MouseButton(0x110, True))
    assert tr.hands.right_on_mouse


def test_new_desk_keys_load_from_toml(tmp_path, monkeypatch):
    (tmp_path / "config.toml").write_text("[desk]\nreach = 0.2\nkey_dip_mm = 7.5\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NERDATRACK_CONFIG", raising=False)
    tr = Tracker(Config.load())
    assert tr.desk.reach == 0.2 and tr.desk.key_dip_mm == 7.5


def test_hand_stays_at_last_key_no_bounce():
    """P, release, P again: the wrist must not swing home in between."""
    from nerdatrack.fingermap import P
    tr, clk = _tr()
    tr.on_key(KeyEvent(P, True))
    _run(tr, clk, 0.3)
    tr.on_key(KeyEvent(P, False))
    _run(tr, clk, 0.3)
    at_p = list(tr.hands.reach_off["right"])
    _run(tr, clk, 1.0)
    later = tr.hands.reach_off["right"]
    assert at_p[1] > 5 and abs(later[0] - at_p[0]) < 0.5 and abs(later[1] - at_p[1]) < 0.5


def test_optional_return_home_after_idle():
    tr, clk = _tr()
    tr.desk.reach_return_ms = 500
    tr.on_key(KeyEvent(K1, True))
    tr.on_key(KeyEvent(K1, False))
    _run(tr, clk, 3)
    assert abs(tr.hands.reach_off["left"][1]) < 1


def test_arrow_keys_fingers_and_zone():
    from nerdatrack.fingermap import KEY_DOWN, KEY_LEFT, KEY_RIGHT, KEY_UP, US_ANSI
    assert US_ANSI.finger_for(KEY_LEFT) == "right_index"
    assert US_ANSI.finger_for(KEY_UP) == "right_middle"
    assert US_ANSI.finger_for(KEY_DOWN) == "right_middle"
    assert US_ANSI.finger_for(KEY_RIGHT) == "right_ring"
    tr, clk = _tr()
    tr.on_key(KeyEvent(KEY_UP, True))
    assert tr.hands.right_zone == "arrows"
    assert tr.hands.target["right"] == (tr.desk.arrows_hand_x, tr.desk.arrows_hand_y)
    _run(tr, clk, 0.5)
    assert tr.hands.reach_off["right"][1] > 5   # up arrow is a row above down


def test_wheel_flicks_index_and_returns_hand_to_mouse():
    from nerdatrack.capture import MouseWheel
    tr, clk = _tr()
    tr.on_key(KeyEvent(ENTER, True))
    tr.on_key(KeyEvent(ENTER, False))
    tr.on_wheel(MouseWheel(-1))
    assert tr.hands.right_on_mouse
    tr._update_fingers(0.05)
    assert 0 < tr._finger_amt["right_index"] <= tr.desk.wheel_depth
    clk.t += 1
    for _ in range(20):
        tr._update_fingers(0.05)
    assert "right_index" not in tr._finger_amt


def test_hand_turns_toward_sideways_reach():
    from nerdatrack.pose import quat_mul, quat_rotate
    tr, clk = _tr()
    tr.hands.mouse_blend = 0.0
    tr.hands.right_on_mouse = False

    def right_hand_fwd():
        b = tr.frame()[0]
        q = quat_mul(quat_mul(b["RightUpperArm"][1], b["RightLowerArm"][1]), b["RightHand"][1])
        return quat_rotate(q, (1.0, 0.0, 0.0))   # T-pose finger direction
    straight = right_hand_fwd()
    tr.hands.reach_off["right"][0] = 40.0
    turned = right_hand_fwd()
    assert turned[0] > straight[0] + 0.1         # points more to the right


def test_thumbs_tuck_toward_index_when_hands_close():
    from nerdatrack.pose import quat_rotate
    tr, clk = _tr()
    tr.hands.right_on_mouse = False
    tr.hands.mouse_blend = 0.0
    tr.hands.pos["left"] = [-170.0, -90.0]
    tr.hands.pos["right"] = [25.0, -90.0]          # 195 mm: barely any tuck
    tr.hands.target["left"] = (-170.0, -90.0)
    tr.hands.target["right"] = (25.0, -90.0)
    far = tr.frame()[0]
    assert tr.thumb_tuck_amount() < 0.1
    tr.hands.pos["left"] = [-60.0, -90.0]
    tr.hands.pos["right"] = [40.0, -90.0]          # 100 mm: full tuck
    tr.hands.target["left"] = (-60.0, -90.0)       # keep them there through frame()
    tr.hands.target["right"] = (40.0, -90.0)
    assert tr.thumb_tuck_amount() == 1.0
    near = tr.frame()[0]
    fwd = (0.0, 0.0, 1.0)                           # thumb points ~forward in T-pose
    lf = quat_rotate(far["LeftThumbProximal"][1], fwd)[0]
    ln = quat_rotate(near["LeftThumbProximal"][1], fwd)[0]
    rf = quat_rotate(far["RightThumbProximal"][1], fwd)[0]
    rn = quat_rotate(near["RightThumbProximal"][1], fwd)[0]
    assert ln < lf - 0.3        # left thumb swings toward -X (its fingers)
    assert rn > rf + 0.3        # right thumb toward +X


def test_idle_timeout_and_resume():
    from nerdatrack.capture import MouseMotion
    tr, clk = _tr()
    tr.cfg.idle_timeout_s = 10.0
    tr.touch()
    clk.t += 9.5
    assert not tr.idle
    clk.t += 1.0
    assert tr.idle
    tr.on_motion(MouseMotion(1, 0))
    assert not tr.idle
    tr.cfg.idle_timeout_s = 0
    clk.t += 1000
    assert not tr.idle                  # 0 disables


def test_mouse_gain_scales_hand_travel():
    from nerdatrack.capture import MouseMotion
    a, _ = _tr()
    b, _ = _tr()
    b.desk.mouse_gain = 3.0
    x0 = a.hands.mouse[0]
    a.on_motion(MouseMotion(500, 0))
    b.on_motion(MouseMotion(500, 0))
    assert abs((b.hands.mouse[0] - x0) - 3 * (a.hands.mouse[0] - x0)) < 1e-6


def test_tuner_change_counts_as_activity(tmp_path):
    from nerdatrack.tuner import Tuner
    tr, clk = _tr()
    tr.cfg.idle_timeout_s = 10.0
    tr.touch()                          # sync last_input to the fake clock
    clk.t += 60
    assert tr.idle
    Tuner(tr, tmp_path / "desk.toml").set("wrist_z", 40)
    assert not tr.idle


def test_resting_hands_are_curled_not_flat():
    tr, clk = _tr()
    tr.hands.mouse_blend = 0.0
    b = tr.frame()[0]
    for bone in ("LeftIndexProximal", "LeftMiddleIntermediate", "RightRingProximal"):
        assert abs(b[bone][1][2]) > 0.08, bone          # ~>9 deg about Z
    tr.desk.typing_curl = 0.0
    flat = tr.frame()[0]
    assert abs(flat["LeftIndexProximal"][1][2]) < 1e-9


def test_key_press_curls_further_than_rest():
    tr, clk = _tr()
    rest = abs(tr.frame()[0]["LeftIndexProximal"][1][2])
    tr.on_key(KeyEvent(19, True))                     # R -> left index
    tr._last -= 1.0                                   # let the press ramp complete
    tr.frame()
    pressed = abs(tr.frame()[0]["LeftIndexProximal"][1][2])
    assert pressed > rest + 0.1


def test_body_pitch_tilts_desk_plane():
    from nerdatrack.desk import DeskModel
    m = DeskModel(body_pitch_deg=10.0)
    fwd = m.dir_to_unity((0.0, 1.0, 0.0))
    assert fwd[1] < -0.15 and fwd[2] > 0.95           # forward now points down a bit
    assert DeskModel().dir_to_unity((0.0, 1.0, 0.0)) == (0.0, 0.0, 1.0)
