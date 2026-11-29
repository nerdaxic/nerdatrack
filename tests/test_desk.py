"""Desk model: coordinate transform, keyboard tracker, and the hand
state machine (home positions, mouse follow, deadzone, pad clamping)."""

import math

from nerdatrack.desk import DeskModel, HandController
from nerdatrack.vmc import TRA_POS, tracker_message


def _model(**kw) -> DeskModel:
    base = dict(
        keyboard_tilt_deg=7.6,
        keyboard_w=440.0, keyboard_d=130.0,
        mouse_x=320.0, mouse_y=-20.0, mouse_w=300.0, mouse_d=260.0,
        mouse_rest_x=0.0, mouse_rest_y=0.0,
        left_hand_x=-9.5, left_hand_y=-19.0,
        right_hand_x=138.0, right_hand_y=9.5,
        origin_x=0.0, origin_y=0.55, origin_z=0.60,
    )
    base.update(kw)
    return DeskModel(**base)


class TestTransform:
    def test_identity_scales_mm_to_metres(self):
        m = _model()
        x, y, z = m.to_avatar(100.0, 200.0, 0.0)
        assert x == 0.1
        assert z == 0.6 + 0.2
        assert y == 0.55  # z=0 desk plane sits at desk height

    def test_height_maps_to_y(self):
        m = _model()
        _, y, _ = m.to_avatar(0.0, 0.0, 50.0)
        assert y == 0.55 + 0.05

    def test_origin_offset(self):
        m = _model(origin_x=1.0, origin_y=0.7, origin_z=-0.5)
        assert m.to_avatar(0.0, 0.0, 0.0) == (1.0, 0.7, -0.5)

    def test_yaw_rotates_around_up_axis(self):
        m = _model(yaw_deg=90.0)
        # +x desk point rotates to +z (away) at yaw 90
        x, y, z = m.to_avatar(100.0, 0.0, 0.0)
        assert abs(x) < 1e-9
        assert z == 0.6 + 0.1
        assert y == 0.55

    def test_mirror_flips_left_right(self):
        m = _model(mirror_x=True)
        x, _, _ = m.to_avatar(100.0, 0.0, 0.0)
        assert x == -0.1

    def test_scale(self):
        m = _model(scale=0.5)
        x, _, _ = m.to_avatar(100.0, 0.0, 0.0)
        assert x == 0.05


class TestKeyboardTracker:
    def test_position_is_keyboard_centre(self):
        m = _model(origin_y=0.72, origin_z=0.65)
        pos, quat = m.keyboard_tracker()
        assert pos == (0.0, 0.72, 0.65)
        # quaternion is unit length
        assert abs(math.sqrt(sum(q * q for q in quat)) - 1.0) < 1e-9

    def test_tilt_tilts_surface_toward_user(self):
        # Surface normal = quat applied to (0,0,1); with 7.6 deg tilt the
        # normal should stay mostly up (unity +y) but lean.
        m = _model(keyboard_tilt_deg=7.6)
        _, quat = m.keyboard_tracker()

        def rotate(v, q):
            # v' = v + 2*w*(qv x v) + 2*qv x (qv x v)
            def cross(a, b):
                return (a[1] * b[2] - a[2] * b[1],
                        a[2] * b[0] - a[0] * b[2],
                        a[0] * b[1] - a[1] * b[0])
            qv = (q[0], q[1], q[2])
            t = (2 * q[3] * cross(qv, v)[0],
                 2 * q[3] * cross(qv, v)[1],
                 2 * q[3] * cross(qv, v)[2])
            c = cross(qv, (2 * cross(qv, v)[0],
                           2 * cross(qv, v)[1],
                           2 * cross(qv, v)[2]))
            return (v[0] + t[0] + c[0], v[1] + t[1] + c[1], v[2] + t[2] + c[2])

        nx, ny, nz = rotate((0.0, 0.0, 1.0), quat)
        assert abs(math.hypot(nx, ny, nz) - 1.0) < 1e-9
        assert ny > 0.9  # still mostly up
        # The tilt must do something: compare against the zero-tilt normal.
        _, quat0 = _model(keyboard_tilt_deg=0.0).keyboard_tracker()
        nx0, ny0, nz0 = rotate((0.0, 0.0, 1.0), quat0)
        assert (nx, ny, nz) != (nx0, ny0, nz0)

    def test_mousepad_tracker_position(self):
        m = _model()
        pos, _ = m.mousepad_tracker()
        assert pos[0] == 0.32  # 320 mm
        assert pos[2] == 0.6 - 0.02  # -20 mm


class TestHandController:
    def make(self, **model_kw) -> HandController:
        return HandController(_model(**model_kw),
                              mm_per_count=0.0254, deadzone_mm=8.0, lerp=0.5)

    def test_initial_positions(self):
        h = self.make()
        assert h.pos["left"] == [-9.5, -19.0]
        assert h.pos["right"] == [320.0, -90.0]  # wrist 70 mm behind the mouse
        assert h.right_on_mouse is True

    def test_left_key_returns_left_home(self):
        h = self.make()
        h.pos["left"] = [10.0, 10.0]
        h.on_key("left_index", True)
        assert h.target["left"] == (-9.5, -19.0)

    def test_right_key_sends_right_home_and_releases_mouse(self):
        h = self.make()
        h.on_key("right_index", True)
        assert h.target["right"] == (138.0, 9.5)
        assert h.right_on_mouse is False

    def test_mouse_drift_below_deadzone_does_not_reclaim(self):
        h = self.make()
        h.on_key("right_index", True)   # hand on keyboard
        h.on_motion(10, 0)              # 10 counts * 0.0254 = 0.254 mm
        assert h.right_on_mouse is False
        assert h.target["right"] == (138.0, 9.5)

    def test_mouse_motion_past_deadzone_reclaims(self):
        h = self.make()
        h.on_key("right_index", True)
        h.on_motion(1000, 0)            # ~25 mm > 8 mm deadzone
        assert h.right_on_mouse is True
        assert h.target["right"] == h._mouse_wrist()

    def test_mouse_follows_while_active(self):
        h = self.make()
        h.on_motion(200, 0)
        assert h.target["right"] == h._mouse_wrist()

    def test_mouse_clamped_to_pad(self):
        h = self.make()
        for _ in range(50):
            h.on_motion(5000, 0)        # far beyond the pad edge
        x0, _, x1, _ = h.model.pad_rect()
        assert h.mouse[0] == x1
        for _ in range(50):
            h.on_motion(-5000, 0)
        assert h.mouse[0] == x0

    def test_dy_sign_flips(self):
        h = self.make()
        h = HandController(_model(), mm_per_count=0.0254, lerp=0.5, dy_sign=1.0)
        y0 = h.mouse[1]
        h.on_motion(0, 100)
        assert h.mouse[1] > y0

    def test_update_moves_toward_target(self):
        h = self.make()
        h.pos["right"] = [320.0, -20.0]
        h.target["right"] = (138.0, 9.5)
        h.update()
        assert h.pos["right"][0] < 320.0  # heading toward the keyboard
        for _ in range(200):
            h.update()
        assert abs(h.pos["right"][0] - 138.0) < 0.5
        assert abs(h.pos["right"][1] - 9.5) < 0.5


def test_tracker_message_encodes_name_and_pose():
    data = tracker_message("kb", (1.0, 2.0, 3.0), (0.0, 0.0, 0.0, 1.0))
    assert b"/VMC/Ext/Tra/Pos" in data
    assert b"kb" in data
    assert TRA_POS == "/VMC/Ext/Tra/Pos"


# --- arm IK + finger curl (VMC T-pose frame) ---------------------------------
import math as _m

from nerdatrack.desk import DeskModel, arm_local_rotations, desk_to_unity, solve_elbow
from nerdatrack.pose import default_press_quats, quat_mul, quat_rotate


def _dist(a, b):
    return _m.dist(a, b)


def test_elbow_respects_segment_lengths():
    s, w = (0.0, 0.0, 0.0), (100.0, 300.0, -200.0)
    e = solve_elbow(s, w, 290.0, 260.0, (0.0, -0.2, -1.0))
    assert abs(_dist(s, e) - 290.0) < 1e-6
    assert abs(_dist(e, w) - 260.0) < 1e-6
    assert e[2] < 0.0          # elbow bends downward (pole)


def test_unreachable_target_stretches_arm():
    e = solve_elbow((0, 0, 0), (2000.0, 0.0, 0.0), 290.0, 260.0, (0, 0, -1))
    assert abs(e[0] - 290.0) < 0.5 and abs(e[2]) < 5.0


def test_default_left_posture_matches_measurement():
    """Author: upper arm ~20 deg forward of vertical, forearm ~10 deg down."""
    m = DeskModel()
    w = (m.left_hand_x, m.left_hand_y, m.wrist_z)
    e = solve_elbow(m.left_shoulder, w, m.upper_arm_len, m.forearm_len, m.left_elbow_pole)
    up = [e[i] - m.left_shoulder[i] for i in range(3)]
    fo = [w[i] - e[i] for i in range(3)]
    up_from_vertical = _m.degrees(_m.acos(-up[2] / _m.hypot(*up)))
    fore_down = _m.degrees(_m.asin(-fo[2] / _m.hypot(*fo)))
    assert 12 < up_from_vertical < 32, up_from_vertical
    assert 3 < fore_down < 20, fore_down


def test_arm_rotations_point_bones_at_targets():
    m = DeskModel()
    for side, rest in (("left", (-1, 0, 0)), ("right", (1, 0, 0))):
        x = m.left_hand_x if side == "left" else m.right_hand_x
        w = (x, m.left_hand_y, m.wrist_z)
        sh = m.left_shoulder if side == "left" else m.right_shoulder
        pole = m.left_elbow_pole if side == "left" else m.right_elbow_pole
        e = solve_elbow(sh, w, m.upper_arm_len, m.forearm_len, pole)
        up, fo, ha = arm_local_rotations(m, side, w, (0.0, 1.0, 0.0))
        fo_w = quat_mul(up, fo)
        ha_w = quat_mul(fo_w, ha)

        def unit(v):
            n = _m.hypot(*v)
            return tuple(c / n for c in v)
        want_up = unit(desk_to_unity([e[i] - sh[i] for i in range(3)]))
        want_fo = unit(desk_to_unity([w[i] - e[i] for i in range(3)]))
        for got, want in ((quat_rotate(up, rest), want_up),
                          (quat_rotate(fo_w, rest), want_fo),
                          (quat_rotate(ha_w, rest), (0.0, 0.0, 1.0))):
            assert _m.dist(got, want) < 1e-6
        # palm stays facing down on the hand
        assert quat_rotate(ha_w, (0.0, -1.0, 0.0))[1] < -0.99


def test_finger_press_curls_toward_palm_not_sideways():
    """Regression: R moved the left index sideways (rotation about Y)."""
    for finger, along in (("left_index", (-1.0, 0.0, 0.0)),
                          ("right_index", (1.0, 0.0, 0.0)),
                          ("left_pinky", (-1.0, 0.0, 0.0)),
                          ("right_ring", (1.0, 0.0, 0.0))):
        q = next(iter(default_press_quats(finger).values()))   # proximal
        d = quat_rotate(q, along)
        assert d[1] < -0.3, (finger, d)     # bends down toward the palm
        assert abs(d[2]) < 1e-9, (finger, d)  # no sideways/forward swing


# Unity HumanBodyBones names (the VMC bone vocabulary). Receivers silently
# drop anything else — "LeftArm"/"LeftForeArm" left the avatar in T-pose.
_HUMAN_BODY_BONES = {
    "Hips", "LeftUpperLeg", "RightUpperLeg", "LeftLowerLeg", "RightLowerLeg",
    "LeftFoot", "RightFoot", "Spine", "Chest", "UpperChest", "Neck", "Head",
    "LeftShoulder", "RightShoulder", "LeftUpperArm", "RightUpperArm",
    "LeftLowerArm", "RightLowerArm", "LeftHand", "RightHand", "LeftToes",
    "RightToes", "LeftEye", "RightEye", "Jaw",
} | {f"{s}{f}{j}" for s in ("Left", "Right")
     for f in ("Thumb", "Index", "Middle", "Ring", "Little")
     for j in ("Proximal", "Intermediate", "Distal")}


def test_every_sent_bone_is_a_unity_humanbodybone():
    from nerdatrack.config import Config
    from nerdatrack.main import Tracker
    bones, _ = Tracker(Config()).frame()
    bad = set(bones) - _HUMAN_BODY_BONES
    assert not bad, f"unknown bone names (receiver drops them): {sorted(bad)}"



# --- zone transitions (keyboard / numpad / mouse) ------------------------------
class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def _hc():
    clk = _Clock()
    h = HandController(DeskModel(), clock=clk)
    return h, clk


def test_mouse_to_keyboard_is_a_lifted_eased_arc():
    h, clk = _hc()
    m = h.model
    start = list(h.pos["right"])
    h.on_key("right_index", True)
    dist = math.hypot(m.right_hand_x - start[0], m.right_hand_y - start[1])
    dur = (m.move_ms + m.move_ms_per_100mm * dist / 100) / 1000
    clk.t += dur * 0.1
    h.update()
    early = math.hypot(h.pos["right"][0] - start[0], h.pos["right"][1] - start[1])
    assert early < dist * 0.1           # eased start: slower than linear
    clk.t += dur * 0.4                  # now at the midpoint
    h.update()
    assert h.lift["right"] > m.lift_mm * 0.9      # lifted over the keys
    assert 0.3 < h.mouse_blend < 0.7              # hand shape mid-blend
    assert h.wrist("right")[2] > m.wrist_z
    clk.t += dur                        # past the end
    h.update()
    assert h.pos["right"] == [m.right_hand_x, m.right_hand_y]
    assert h.lift["right"] == 0.0 and h.mouse_blend == 0.0


def test_typing_again_does_not_restart_the_move():
    h, clk = _hc()
    h.on_key("right_index", True)
    clk.t += 0.1
    h.update()
    mid = list(h.pos["right"])
    h.on_key("right_middle", True)      # same zone, mid-move
    h.update()
    assert h.pos["right"] == mid


def test_numpad_key_moves_right_hand_to_numpad():
    from nerdatrack.config import Config
    from nerdatrack.fingermap import KP5, NUMPAD_KEYS, US_ANSI
    from nerdatrack.main import Tracker
    assert US_ANSI.finger_for(KP5) == "right_middle"
    assert all(US_ANSI.finger_for(c) != "none" for c in NUMPAD_KEYS)
    tr = Tracker(Config())
    tr.hands.clock = lambda: 0.0
    tr.on_key(__import__("nerdatrack.capture", fromlist=["KeyEvent"]).KeyEvent(KP5, True))
    assert tr.hands.right_zone == "numpad"
    assert tr.hands.target["right"] == (tr.desk.numpad_hand_x, tr.desk.numpad_hand_y)


def test_mouse_reclaim_blends_back_to_mouse_grip():
    h, clk = _hc()
    h.on_key("right_index", True)
    clk.t += 5
    h.update()
    assert h.mouse_blend == 0.0
    h.on_motion(2000, 0)                # well past the deadzone
    assert h.right_zone == "mouse"
    clk.t += 5
    h.update()
    assert h.mouse_blend == 1.0



# --- table placement moves the desk relative to the (fixed) body -------------
def _forearm_down_deg(m, side="left"):
    w = (m.left_hand_x, m.left_hand_y, m.wrist_z)
    sh = m.shoulder(side)
    e = solve_elbow(sh, w, m.upper_arm_len, m.forearm_len, m.left_elbow_pole)
    fo = [w[i] - e[i] for i in range(3)]
    return _m.degrees(_m.asin(-fo[2] / _m.hypot(*fo)))


def test_reference_placement_keeps_measured_shoulders():
    m = DeskModel()
    assert all(abs(a - b) < 1e-9 for a, b in zip(m.shoulder("left"), m.left_shoulder))


def test_lowering_the_table_angles_forearms_down():
    m = DeskModel()
    base = _forearm_down_deg(m)
    m.origin_y -= 0.08                  # table 8 cm lower
    assert _forearm_down_deg(m) > base + 5
    sh = m.shoulder("left")
    assert abs(sh[2] - (m.left_shoulder[2] + 80)) < 1e-6   # shoulder 80 mm higher vs desk


def test_moving_table_away_moves_shoulders_back():
    m = DeskModel()
    m.origin_z += 0.05
    assert abs(m.shoulder("left")[1] - (m.left_shoulder[1] - 50)) < 1e-6


def test_from_avatar_inverts_to_avatar():
    m = DeskModel(yaw_deg=17.0, scale=1.3, origin_x=0.1, mirror_x=True)
    for p in ((10.0, -40.0, 5.0), (-200.0, 90.0, 0.0)):
        q = m.from_avatar(*m.to_avatar(*p))
        assert all(abs(a - b) < 1e-9 for a, b in zip(p, q))



# --- anatomical arm: the receiver retargets through humanoid muscles ---------
def _arm_frames(side, mouse_y=None):
    from nerdatrack.config import Config
    from nerdatrack.main import Tracker
    tr = Tracker(Config(burst_filter=False))
    tr.hands.lerp = 1.0
    if mouse_y is not None:
        tr.hands.mouse[1] = mouse_y
        tr.hands.target["right"] = tr.hands._mouse_wrist()
    for _ in range(3):
        tr.frame()
    b = tr.frame()[0]
    pre = "Left" if side == "left" else "Right"
    return b[pre + "UpperArm"][1], b[pre + "LowerArm"][1], b[pre + "Hand"][1]


def test_elbow_is_a_pure_hinge_plus_forearm_twist():
    for side in ("left", "right"):
        for my in (-200.0, -70.0, 40.0):
            _up, fo, _ha = _arm_frames(side, my)
            # hinge about Y then twist about X never lifts the bone axis out of XZ
            x_img = quat_rotate(fo, (1.0, 0.0, 0.0))
            assert abs(x_img[1]) < 1e-9, (side, my, x_img)


def test_hand_has_no_twist_component():
    for side in ("left", "right"):
        _up, _fo, ha = _arm_frames(side)
        assert abs(ha[0]) < 1e-9, (side, ha)        # swing only (x = twist about X)


def test_mouse_forward_moves_wrist_forward_not_up():
    """Regression: mouse forward/back moved the avatar's hand up/down."""
    def wrist(my):
        up, fo, _ = _arm_frames("right", my)
        e = quat_rotate(up, (0.29, 0.0, 0.0))
        w = quat_rotate(quat_mul(up, fo), (0.26, 0.0, 0.0))
        return [e[i] + w[i] for i in range(3)]
    back, front = wrist(-190.0), wrist(50.0)
    assert front[2] - back[2] > 0.15               # moves forward (+Z)
    assert abs(front[1] - back[1]) < 0.03          # stays at table height


def test_palms_face_down_on_keyboard():
    for side in ("left", "right"):
        up, fo, ha = _arm_frames(side)
        palm = quat_rotate(quat_mul(quat_mul(up, fo), ha), (0.0, -1.0, 0.0))
        assert palm[1] < -0.8, (side, palm)



def test_reach_clamp_is_off_by_default():
    m = DeskModel()
    far = (m.mouse_x, 200.0, m.wrist_z)
    assert m.clamp_reach("right", far) == far


def test_out_of_reach_target_stays_on_table():
    m = DeskModel(max_reach=0.96)
    sh = m.shoulder("right")
    far = (m.mouse_x, 200.0, m.wrist_z)           # way past arm length
    w = m.clamp_reach("right", far)
    assert w[2] == m.wrist_z                       # same height, not lifted
    L = m.max_reach * (m.upper_arm_len + m.forearm_len)
    assert abs(_m.dist(sh, w) - L) < 1e-6
    near = (m.mouse_x, -200.0, m.wrist_z)
    assert m.clamp_reach("right", near) == near


def test_sweep_moves_mouse_hand_over_pad():
    from nerdatrack.config import Config
    from nerdatrack.main import Tracker

    class Clk:
        t = 10.0

        def __call__(self):
            return self.t
    tr = Tracker(Config())
    tr.clock = tr.hands.clock = Clk()
    tr.start_sweep(5)
    ys = []
    for _ in range(200):
        tr.clock.t += 1 / 60
        tr.frame()
        ys.append(tr.hands.mouse[1])
    _x0, y0, _x1, y1 = tr.desk.pad_rect()
    assert min(ys) < y0 + 20 and max(ys) > y1 - 20



def test_small_mouse_moves_pivot_the_wrist_not_the_forearm():
    h = HandController(DeskModel(), mm_per_count=1.0)
    w0 = h._mouse_wrist()
    h.on_motion(30, 0)                      # 30 mm sideways: inside the range
    assert h.target["right"] == w0          # forearm end didn't move
    d = h.mouse_hand_dir()
    h.pos["right"] = list(w0)
    d = h.mouse_hand_dir()
    assert d[0] > 0.3                       # hand now points to the right


def test_large_mouse_moves_drag_the_forearm():
    m = DeskModel()
    h = HandController(m, mm_per_count=1.0)
    w0 = h._mouse_wrist()
    h.on_motion(100, 0)                     # past the 45 mm wrist range
    w1 = h.target["right"]
    assert abs((w1[0] - w0[0]) - (100 - m.wrist_range_x)) < 1e-6
    h.on_motion(-20, 0)                     # small move back: wrist only again
    assert h.target["right"] == w1
