"""Desk-space model: where the keyboard and mousepad sit, and how the
hands rest on them.

Desk space
----------
Origin at the keyboard centre, +x right, +y away from the user (toward the
monitor), +z up. Units are millimetres. The table is flat, so everything
lives on the z = 0 plane except the keyboard surface tilt.

Avatar space
------------
Unity metres, +y up. Desk points are mapped into it by a single transform
(origin + yaw + mirror + scale) so the whole desk — keyboard rectangle,
mousepad, hand positions — moves with one set of numbers. The black
keyboard rectangle (sent as a VMC tracker) is the visual calibration aid:
align it with the avatar and the hands, which use the same transform, land
on it.

Hand behaviour
--------------
- A hand returns to its keyboard home whenever a finger of that hand is
  pressed (that's the resting position: left pinky over Shift, index at E;
  right index at P, ring at Backspace).
- The right hand follows the mouse while the mouse is in use and *stays
  where the mouse was left* when it goes idle.
- Tiny mouse drift while typing (below the deadzone) does not pull the
  right hand back from the keyboard.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from .fingermap import reach_mm
from .pose import quat_conj, quat_from_axis_angle, quat_from_to, quat_mul


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


@dataclass
class DeskModel:
    """Geometry of the desk in millimetres + transform into avatar space."""

    # Keyboard (origin of desk space is its centre)
    keyboard_x: float = 0.0
    keyboard_y: float = 0.0
    keyboard_tilt_deg: float = 7.6      # surface tilted toward the user
    keyboard_w: float = 420.0           # Caps Lock -> numpad +, mm (author's board)
    keyboard_d: float = 120.0           # Pause -> right arrow, mm

    # Mousepad: centre + size, mm
    mouse_x: float = 330.0              # 12 cm right of the keyboard edge
    mouse_y: float = -70.0              # 7 cm toward the user
    mouse_w: float = 240.0
    mouse_d: float = 260.0
    # Where the mouse sits at rest, relative to the pad centre (mm).
    mouse_rest_x: float = 0.0
    mouse_rest_y: float = 0.0

    # Hand home positions = WRIST position on the desk, mm from kb centre.
    # Author's resting posture on a full-size ANSI board (centre ~ Enter):
    # left pinky over Shift/Ctrl, index at E -> wrist below S/D, ~90 mm in
    # front of the keys; right index at P, ring at Backspace.
    left_hand_x: float = -170.0
    left_hand_y: float = -90.0
    right_hand_x: float = 25.0
    right_hand_y: float = -90.0
    # Right wrist when typing on the numpad (middle finger over 5).
    numpad_hand_x: float = 160.0
    numpad_hand_y: float = -90.0
    # Right wrist on the arrow keys (index on Left, middle on Down).
    arrows_hand_x: float = 105.0
    arrows_hand_y: float = -125.0
    wrist_z: float = 35.0               # wrist height above the table, mm
    mouse_wrist_back: float = 70.0      # wrist sits this far behind the mouse
    # Hand moves between zones (keyboard / numpad / mouse) as a timed arc.
    move_ms: float = 110.0              # base travel time (real hands: ~150-300 ms)
    move_ms_per_100mm: float = 35.0     # extra time per 100 mm of travel
    lift_mm: float = 30.0               # peak lift over the keys mid-move

    # --- typing motion: the hand follows the fingers ------------------------
    reach: float = 0.55                 # share of finger travel the wrist follows
    reach_max_mm: float = 55.0          # cap on how far the wrist drifts
    key_dip_mm: float = 4.0             # wrist drops this much while a key is held
    reach_in_ms: float = 55.0           # time constant toward a new key
    reach_out_ms: float = 220.0         # relax back to home after typing
    reach_hold_ms: float = 180.0        # (legacy, unused)
    reach_return_ms: float = 0.0        # return home after this idle time; 0 = stay put

    # --- natural wrist ----------------------------------------------------------
    wrist_follow: float = 0.45          # 0 = hand points straight ahead, 1 = in line with forearm
    wrist_roll_deg: float = 12.0        # thumbs up a little (both hands, mirrored)
    reach_yaw: float = 0.35             # hand turns toward sideways reaches (deg per mm)

    # --- thumb tuck: hands close together -> thumbs swing toward the index ----
    thumb_tuck_deg: float = 35.0        # max swing (flip sign if thumbs go outward)
    thumb_tuck_far_mm: float = 200.0    # wrists this far apart: no tuck
    thumb_tuck_near_mm: float = 110.0   # wrists this close: full tuck

    # --- mouse hand ----------------------------------------------------------
    mouse_grip: float = 1.0             # finger curl over the mouse (0 = flat)
    mouse_roll_deg: float = 12.0        # hand rolls thumb-up on the mouse
    click_depth: float = 0.35           # click = this fraction of a key press
    mouse_gain: float = 1.0             # hand travel multiplier (>1 = more pronounced)
    # Mouse comes from the WRIST first: the forearm stays put while the mouse
    # is within this ellipse (mm, +/-) around the wrist's natural spot; the
    # hand pivots to point at the mouse. Past it, the forearm is dragged along.
    wrist_range_x: float = 45.0         # sideways
    wrist_range_y: float = 20.0         # forward/back
    typing_curl: float = 1.0            # finger arch on the keyboard (0 = flat)

    # The avatar's chest may not be upright (sitting poses often lean back).
    # Arm directions are relative to it, so a lean tilts the whole "desk
    # plane": the hand rises/sinks as it moves forward/back. Tilt the solved
    # directions by this much to compensate (+ = tip forward/down).
    body_pitch_deg: float = 0.0
    wheel_depth: float = 0.25           # index flick per wheel notch
    wheel_ms: float = 110.0             # how long one notch keeps the finger moving

    # --- arms (inverse kinematics) ----------------------------------------
    # Shoulder joints in desk mm. Defaults reproduce the author's measured
    # posture at the left home: upper arm ~20 deg forward of vertical,
    # forearm ~10 deg below horizontal.
    left_shoulder: tuple = (-250.0, -445.0, 357.0)
    right_shoulder: tuple = (130.0, -445.0, 357.0)
    upper_arm_len: float = 290.0
    forearm_len: float = 260.0
    # Which way elbows bend: out, back (toward the user) and down.
    left_elbow_pole: tuple = (-0.35, -0.2, -1.0)
    right_elbow_pole: tuple = (0.35, -0.2, -1.0)

    # --- transform desk -> avatar space (metres) --------------------------
    origin_x: float = 0.0               # where the kb centre ends up, m
    origin_y: float = 0.55              # desk height, m
    origin_z: float = 0.60              # distance in front of the avatar, m
    yaw_deg: float = 0.0                # rotate desk around the up axis
    mirror_x: bool = False              # flip left/right if hands mirror
    scale: float = 1.0                  # desk mm -> avatar m

    # The shoulders above are measured relative to the desk AT THIS reference
    # placement. The body is fixed in avatar space, so moving the desk
    # (origin/yaw sliders) moves it relative to the shoulders: lower the
    # desk and the arms angle down.
    ref_origin_x: float = 0.0
    ref_origin_y: float = 0.55
    ref_origin_z: float = 0.60

    # -- transforms ----------------------------------------------------------
    def to_avatar(self, x: float, y: float, z: float = 0.0) -> tuple[float, float, float]:
        """Desk point (mm) -> avatar-space point (metres, +y up)."""
        if self.mirror_x:
            x = -x
        a = math.radians(self.yaw_deg)
        xr = x * math.cos(a) - y * math.sin(a)
        yr = x * math.sin(a) + y * math.cos(a)
        s = self.scale / 1000.0
        # desk (x right, y away, z up) -> unity (x, z up->y, y away->z)
        return (self.origin_x + xr * s,
                self.origin_y + z * s,
                self.origin_z + yr * s)

    def from_avatar(self, ax: float, ay: float, az: float) -> tuple[float, float, float]:
        """Inverse of to_avatar: avatar point (m) -> desk point (mm)."""
        s = (self.scale / 1000.0) or 1e-6
        xr, z, yr = (ax - self.origin_x) / s, (ay - self.origin_y) / s, (az - self.origin_z) / s
        a = math.radians(self.yaw_deg)
        x = xr * math.cos(a) + yr * math.sin(a)
        y = -xr * math.sin(a) + yr * math.cos(a)
        return (-x if self.mirror_x else x, y, z)

    def shoulder(self, side: str) -> tuple[float, float, float]:
        """Shoulder in CURRENT desk space; fixed in avatar space."""
        sx, sy, sz = self.left_shoulder if side == "left" else self.right_shoulder
        # avatar position at the reference placement (yaw 0, scale 1)
        av = (self.ref_origin_x + sx / 1000.0,
              self.ref_origin_y + sz / 1000.0,
              self.ref_origin_z + sy / 1000.0)
        return self.from_avatar(*av)

    max_reach: float = 0.0              # >0: clamp wrist targets to this share of arm length (0 = off)

    def clamp_reach(self, side: str, w) -> tuple:
        """Keep the wrist on its height plane but within arm's reach.

        An out-of-reach target makes IK stretch the arm toward it and stop
        short ABOVE the table; pulling the target back horizontally keeps
        the hand on the desk instead.
        """
        if self.max_reach <= 0.0:
            return w
        sh = self.shoulder(side)
        rmax = self.max_reach * (self.upper_arm_len + self.forearm_len)
        dx, dy, dz = w[0] - sh[0], w[1] - sh[1], w[2] - sh[2]
        if dx * dx + dy * dy + dz * dz <= rmax * rmax:
            return w
        horiz = math.sqrt(max(rmax * rmax - dz * dz, 1.0))
        k = horiz / (math.hypot(dx, dy) or 1.0)
        return (sh[0] + dx * k, sh[1] + dy * k, w[2])

    def dir_to_unity(self, v) -> tuple[float, float, float]:
        """Desk-space direction -> avatar (Unity) direction, incl. yaw/mirror."""
        x, y, z = v
        if self.mirror_x:
            x = -x
        a = math.radians(self.yaw_deg)
        xr = x * math.cos(a) - y * math.sin(a)
        yr = x * math.sin(a) + y * math.cos(a)
        uy, uz = z, yr
        if self.body_pitch_deg:
            p = math.radians(self.body_pitch_deg)
            uy, uz = uy * math.cos(p) - uz * math.sin(p), uy * math.sin(p) + uz * math.cos(p)
        return (xr, uy, uz)

    def _desk_rotation(self) -> tuple:
        """Quaternion rotating desk axes into avatar axes (before yaw)."""
        # desk +z (up) -> unity +y; desk +y (away) -> unity +z: that is a
        # -90 deg turn around x, plus the user-facing yaw around unity y.
        base = quat_from_axis_angle((1.0, 0.0, 0.0), math.radians(-90.0))
        yaw = quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(self.yaw_deg))
        return quat_mul(yaw, base)

    def keyboard_tracker(self) -> tuple[tuple, tuple]:
        """(position, quaternion) for the keyboard rectangle tracker.

        The orientation puts the rectangle's face on the tilted keyboard
        surface (tilt toward the user).
        """
        pos = self.to_avatar(self.keyboard_x, self.keyboard_y, 0.0)
        tilt = quat_from_axis_angle((1.0, 0.0, 0.0),
                                    math.radians(self.keyboard_tilt_deg))
        return pos, quat_mul(self._desk_rotation(), tilt)

    def mousepad_tracker(self) -> tuple[tuple, tuple]:
        pos = self.to_avatar(self.mouse_x, self.mouse_y, 0.0)
        return pos, self._desk_rotation()

    # -- rectangles ----------------------------------------------------------
    def pad_rect(self) -> tuple[float, float, float, float]:
        """Mousepad clamp rectangle: (x_min, y_min, x_max, y_max) in mm."""
        return (self.mouse_x - self.mouse_w / 2.0,
                self.mouse_y - self.mouse_d / 2.0,
                self.mouse_x + self.mouse_w / 2.0,
                self.mouse_y + self.mouse_d / 2.0)


# --- inverse kinematics ------------------------------------------------------
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    n = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def solve_elbow(shoulder, wrist, upper: float, fore: float, pole) -> tuple:
    """Two-bone IK in desk space: elbow position for shoulder -> wrist.

    Out-of-reach targets are clamped (arm fully stretched toward the wrist).
    ``pole`` picks the bend plane (the direction the elbow points).
    """
    d = _sub(wrist, shoulder)
    length = math.sqrt(_dot(d, d)) or 1e-6
    dhat = _scale(d, 1.0 / length)
    length = max(abs(upper - fore) + 1e-3, min(upper + fore - 1e-3, length))
    cos_a = (upper * upper + length * length - fore * fore) / (2.0 * upper * length)
    cos_a = max(-1.0, min(1.0, cos_a))
    sin_a = math.sqrt(1.0 - cos_a * cos_a)
    n = _sub(pole, _scale(dhat, _dot(pole, dhat)))
    if _dot(n, n) < 1e-9:
        n = (0.0, 0.0, -1.0)
    n = _norm(n)
    return _add(shoulder, _add(_scale(dhat, upper * cos_a), _scale(n, upper * sin_a)))


def desk_to_unity(v) -> tuple:
    """Desk direction (x right, y away, z up) -> Unity (x right, y up, z fwd)."""
    return (v[0], v[2], v[1])


T_POSE_DIR = {"left": (-1.0, 0.0, 0.0), "right": (1.0, 0.0, 0.0)}


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _quat_from_basis(c0, c1, c2) -> tuple:
    """Quaternion for the rotation whose matrix columns are c0, c1, c2
    (the images of local X, Y, Z)."""
    m00, m10, m20 = c0
    m01, m11, m21 = c1
    m02, m12, m22 = c2
    tr = m00 + m11 + m22
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        q = ((m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25 * s)
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        q = (0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s)
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        q = ((m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s)
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        q = ((m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s)
    n = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def _rot(q, v):
    from .pose import quat_rotate
    return quat_rotate(q, v)


def arm_local_rotations(model: "DeskModel", side: str, wrist, hand_dir) -> tuple:
    """(upper_local, forearm_local, hand_local) VMC quaternions, anatomical.

    VMC bone rotations are local, T-pose = identity: arm along -X (left) /
    +X (right), palm down (-Y), avatar facing +Z. Receivers retarget through
    Unity's humanoid muscles, where the ELBOW IS A HINGE about local Y and the
    wrist only swings. Anything else gets projected away, which bends the
    forearm in the wrong plane (mouse forward -> hand moved up/down).

    So we build it like a real arm:
      - upper arm: points at the elbow, twisted so its local Y is the elbow
        hinge axis (normal of the shoulder-elbow-wrist plane);
      - forearm: pure hinge rotation about Y (elbow flex), then a twist about
        its own axis (pronation) so the palm faces down onto the desk;
      - hand: swing only (flex / side bend), no twist.
    """
    shoulder = model.shoulder(side)
    pole = model.left_elbow_pole if side == "left" else model.right_elbow_pole
    elbow = solve_elbow(shoulder, wrist, model.upper_arm_len, model.forearm_len, pole)
    u = _norm(model.dir_to_unity(_sub(elbow, shoulder)))
    f = _norm(model.dir_to_unity(_sub(wrist, elbow)))
    sgn = -1.0 if side == "left" else 1.0          # local +X maps to sgn * bone dir

    # Hinge axis. Right arm flexes by a NEGATIVE rotation about +Y, left by a
    # positive one (mirror), which gives these cross-product orders.
    h = _cross(u, f) if side == "left" else _cross(f, u)
    if _dot(h, h) < 1e-8:                          # arm straight: use the pole
        pl = _norm(model.dir_to_unity(pole))
        h = _cross(u, pl) if side == "left" else _cross(pl, u)
        if _dot(h, h) < 1e-8:
            h = (0.0, 1.0, 0.0)
    h = _norm(h)
    c0 = _scale(u, sgn)
    c1 = _norm(_sub(h, _scale(c0, _dot(h, c0))))
    c2 = _cross(c0, c1)
    up_w = _quat_from_basis(c0, c1, c2)

    # Elbow: pure hinge about local Y.
    theta = math.acos(max(-1.0, min(1.0, _dot(u, f))))
    hinge = quat_from_axis_angle((0.0, 1.0, 0.0), -sgn * theta)
    fo_hinged = quat_mul(up_w, hinge)

    # Pronation: twist about the forearm's own axis so the palm (local -Y)
    # faces down, perpendicular to where the hand points.
    hd = _norm(model.dir_to_unity(hand_dir))
    down = model.dir_to_unity((0.0, 0.0, -1.0))
    palm = _sub(down, _scale(hd, _dot(down, hd)))
    if _dot(palm, palm) < 1e-8:
        palm = (0.0, -1.0, 0.0)
    pl_local = _rot(quat_conj(fo_hinged), _norm(palm))
    tau = math.atan2(-pl_local[2], -pl_local[1])   # X-rotation taking -Y onto it
    twist = quat_from_axis_angle((1.0, 0.0, 0.0), tau)
    fore_local = quat_mul(hinge, twist)
    fo_w = quat_mul(up_w, fore_local)

    # Hand: swing from the forearm axis to the hand direction (no twist).
    hd_local = _rot(quat_conj(fo_w), hd)
    ha_local = quat_from_to((sgn, 0.0, 0.0), _norm(hd_local))
    return up_w, fore_local, ha_local


@dataclass
class HandController:
    """Per-hand target points on the desk, with the rest-position rules.

    ``pos`` is the smoothed hand position (desk mm); ``target`` is where the
    hand is heading. The left hand always rests at its keyboard home; the
    right hand rests at the keyboard home OR follows/stays at the mouse.
    """

    model: DeskModel
    mm_per_count: float = 0.0254        # ~1000 DPI
    deadzone_mm: float = 8.0            # mouse drift that won't re-claim the hand
    lerp: float = 0.25                  # per-frame smoothing while following the mouse
    dy_sign: float = -1.0               # desk-y per mouse +dy (flip if mirrored)
    clock: object = time.monotonic      # injectable for tests

    mouse: list = field(default_factory=list)     # integrated, desk mm
    pos: dict = field(default_factory=dict)       # side -> [x, y] desk mm
    target: dict = field(default_factory=dict)    # side -> (x, y) desk mm
    right_on_mouse: bool = True
    right_zone: str = "mouse"           # "keyboard" | "numpad" | "mouse"
    mouse_blend: float = 1.0            # 0 = keyboard hand shape, 1 = mouse grip
    lift: dict = field(default_factory=lambda: {"left": 0.0, "right": 0.0})
    _moves: dict = field(default_factory=dict)    # side -> (start, t0, dur, blend0, blend1)
    # typing reach: side -> current offset [x, y, z] mm and held keys
    reach_off: dict = field(default_factory=lambda: {"left": [0.0, 0.0, 0.0],
                                                     "right": [0.0, 0.0, 0.0]})
    _held: dict = field(default_factory=lambda: {"left": {}, "right": {}})
    _last_key: dict = field(default_factory=lambda: {"left": (None, -1e9),
                                                     "right": (None, -1e9)})
    _t_prev: float | None = None
    _mouse_when_released: tuple | None = None
    _anchor: tuple | None = None        # wrist anchor while on the mouse

    def __post_init__(self):
        m = self.model
        if not self.mouse:
            self.mouse = [m.mouse_x + m.mouse_rest_x, m.mouse_y + m.mouse_rest_y]
        if not self.pos:
            self.pos = {
                "left": [m.left_hand_x, m.left_hand_y],
                "right": list(self._mouse_wrist()),
            }
        if not self.target:
            self.target = {
                "left": (m.left_hand_x, m.left_hand_y),
                "right": self._mouse_wrist(),
            }

    def _mouse_wrist(self) -> tuple:
        """Wrist (forearm end) for the current mouse position, with a leash.

        The wrist anchor stays where it is while the mouse moves inside the
        wrist's range; only the excess drags the forearm.
        """
        m = self.model
        ideal = (self.mouse[0], self.mouse[1] - m.mouse_wrist_back)
        a = self._anchor
        if a is None:
            self._anchor = ideal
            return ideal
        dx, dy = ideal[0] - a[0], ideal[1] - a[1]
        rx, ry = max(m.wrist_range_x, 1e-3), max(m.wrist_range_y, 1e-3)
        r = math.hypot(dx / rx, dy / ry)
        if r > 1.0:
            k = 1.0 - 1.0 / r
            self._anchor = (a[0] + dx * k, a[1] + dy * k)
        return self._anchor

    def mouse_hand_dir(self) -> tuple:
        """Desk xy unit vector from the current wrist to the mouse."""
        w = self.wrist("right")
        dx, dy = self.mouse[0] - w[0], self.mouse[1] - w[1]
        n = math.hypot(dx, dy)
        return (0.0, 1.0) if n < 1e-6 else (dx / n, dy / n)

    def wrist(self, side: str) -> tuple:
        """Current wrist point in desk mm (x, y, z)."""
        p, o = self.pos[side], self.reach_off[side]
        w = (p[0] + o[0], p[1] + o[1], self.model.wrist_z + self.lift[side] + o[2])
        return self.model.clamp_reach(side, w)

    # -- events ----------------------------------------------------------------
    def _go(self, side: str, dest: tuple, blend_to: float | None = None) -> None:
        """Move a hand to ``dest`` as a timed, eased arc (lifted over the keys)."""
        self.target[side] = dest
        p = self.pos[side]
        dist = math.hypot(dest[0] - p[0], dest[1] - p[1])
        if dist < 15.0 and blend_to is None:
            self._moves.pop(side, None)
            return
        m = self.model
        dur = (m.move_ms + m.move_ms_per_100mm * dist / 100.0) / 1000.0
        b0 = self.mouse_blend if side == "right" else 0.0
        b1 = b0 if blend_to is None else blend_to
        self._moves[side] = ((p[0], p[1]), self.clock(), max(dur, 0.05), b0, b1)

    def home_of(self, zone: str) -> tuple:
        m = self.model
        return {"numpad": (m.numpad_hand_x, m.numpad_hand_y),
                "arrows": (m.arrows_hand_x, m.arrows_hand_y)}.get(
                    zone, (m.right_hand_x, m.right_hand_y))

    def on_key(self, finger: str, down: bool, numpad: bool = False,
               code: int | None = None, zone: str | None = None) -> None:
        side = finger.split("_", 1)[0]
        zone = zone or ("numpad" if numpad else "keyboard")
        if side == "left":
            zone = "keyboard"
        if code is not None:
            if down:
                r = reach_mm(code, finger, zone)
                self._held[side][code] = r or (0.0, 0.0)
                if r is not None:       # thumbs/unknown keys keep the hand where it is
                    self._last_key[side] = (r, self.clock())
            else:
                self._held[side].pop(code, None)
        if not down:
            return
        m = self.model
        if side == "left":
            if self.target["left"] != (m.left_hand_x, m.left_hand_y):
                self._go("left", (m.left_hand_x, m.left_hand_y))
            return
        if zone == self.right_zone and not self.right_on_mouse:
            return                      # already there: don't restart the move
        self.right_on_mouse = False
        self.right_zone = zone
        self._anchor = None
        self._mouse_when_released = tuple(self.mouse)
        # New zone: reach is relative to the new home; start it fresh.
        if code is None or reach_mm(code, finger, zone) is None:
            self._last_key["right"] = ((0.0, 0.0), self.clock())
        self._go("right", self.home_of(zone), blend_to=0.0)

    def to_mouse(self) -> None:
        """A mouse click means the hand is on the mouse, even without motion."""
        if not self.right_on_mouse:
            self.right_on_mouse = True
            self.right_zone = "mouse"
            self._go("right", self._mouse_wrist(), blend_to=1.0)

    def on_motion(self, dx: float, dy: float) -> None:
        k = self.mm_per_count * self.model.mouse_gain
        self.mouse[0] += dx * k
        self.mouse[1] += dy * self.dy_sign * k
        x0, y0, x1, y1 = self.model.pad_rect()
        self.mouse[0] = _clamp(self.mouse[0], x0, x1)
        self.mouse[1] = _clamp(self.mouse[1], y0, y1)
        if self.right_on_mouse:
            self.target["right"] = self._mouse_wrist()
            return
        ref = self._mouse_when_released or (x0, y0)
        if math.hypot(self.mouse[0] - ref[0], self.mouse[1] - ref[1]) > self.deadzone_mm:
            self.right_on_mouse = True
            self.right_zone = "mouse"
            self._go("right", self._mouse_wrist(), blend_to=1.0)

    def _update_reach(self, now: float, dt: float) -> None:
        m = self.model
        for side in ("left", "right"):
            held = self._held[side]
            on_mouse = side == "right" and self.right_on_mouse
            if held and not on_mouse:
                xs = [v[0] for v in held.values()]
                ys = [v[1] for v in held.values()]
                tx, ty, tz = sum(xs) / len(xs), sum(ys) / len(ys), -m.key_dip_mm
                tau = m.reach_in_ms
            else:
                # Leave the hand over the last key it pressed (real hands don't
                # spring back to the home row between presses). Optional
                # return home after reach_return_ms of idleness.
                last, t_last = self._last_key[side]
                idle = now - t_last
                if on_mouse or last is None or (m.reach_return_ms > 0 and idle > m.reach_return_ms / 1000):
                    tx, ty, tz, tau = 0.0, 0.0, 0.0, m.reach_out_ms
                else:
                    tx, ty, tz, tau = last[0], last[1], 0.0, m.reach_out_ms
            tx, ty = tx * m.reach, ty * m.reach
            n = math.hypot(tx, ty)
            if n > m.reach_max_mm:
                tx, ty = tx * m.reach_max_mm / n, ty * m.reach_max_mm / n
            a = 1.0 - math.exp(-dt / max(tau / 1000.0, 1e-3))
            o = self.reach_off[side]
            o[0] += (tx - o[0]) * a
            o[1] += (ty - o[1]) * a
            o[2] += (tz - o[2]) * a

    def update(self) -> None:
        now = self.clock()
        dt = 1.0 / 60.0 if self._t_prev is None else max(0.0, min(0.1, now - self._t_prev))
        self._t_prev = now
        self._update_reach(now, dt)
        for side in ("left", "right"):
            p, t = self.pos[side], self.target[side]
            mv = self._moves.get(side)
            if mv is None:
                p[0] += (t[0] - p[0]) * self.lerp
                p[1] += (t[1] - p[1]) * self.lerp
                self.lift[side] = 0.0
                continue
            start, t0, dur, b0, b1 = mv
            u = (now - t0) / dur
            if u >= 1.0:
                p[0], p[1] = t[0], t[1]
                self.lift[side] = 0.0
                if side == "right":
                    self.mouse_blend = b1
                del self._moves[side]
                continue
            e = u * u * u * (10.0 + u * (6.0 * u - 15.0))   # minimum-jerk profile
            # The destination may move (mouse follow) - track it live.
            p[0] = start[0] + (t[0] - start[0]) * e
            p[1] = start[1] + (t[1] - start[1]) * e
            dist = math.hypot(t[0] - start[0], t[1] - start[1])
            self.lift[side] = self.model.lift_mm * min(1.0, dist / 120.0) * math.sin(math.pi * e)
            if side == "right":
                self.mouse_blend = b0 + (b1 - b0) * e
