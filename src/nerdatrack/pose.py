"""Hand/finger pose model.

Turns "finger F is pressed" into VMC bone rotations.

A finger is three bones (Proximal / Intermediate / Distal). We hold a *rest*
orientation for every hand bone (the neutral typing posture, calibrated per
model) and add a small *press* rotation when the finger is active. The result
is sent as ``/VMC/Ext/Bone/Pos`` quaternions.

Quaternions are ``(x, y, z, w)``. ``quat_mul(a, b)`` is the Hamilton product
``a * b`` (b applied first, in a's local frame), so a local-frame extra
rotation is ``total = quat_mul(rest, extra)``.

The rest pose is the one thing that must be calibrated per avatar (each VRM
rigs its hand differently). See docs/ARCHITECTURE.md, "Calibration".
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from .fingermap import FINGERS, HANDS

IDENTITY = (0.0, 0.0, 0.0, 1.0)

# finger -> [Proximal, Intermediate, Distal] VMC bone names (HumanBodyBones).
FINGER_BONES: dict[str, list[str]] = {
    "left_pinky": ["LeftLittleProximal", "LeftLittleIntermediate", "LeftLittleDistal"],
    "left_ring": ["LeftRingProximal", "LeftRingIntermediate", "LeftRingDistal"],
    "left_middle": ["LeftMiddleProximal", "LeftMiddleIntermediate", "LeftMiddleDistal"],
    "left_index": ["LeftIndexProximal", "LeftIndexIntermediate", "LeftIndexDistal"],
    "left_thumb": ["LeftThumbProximal", "LeftThumbIntermediate", "LeftThumbDistal"],
    "right_index": ["RightIndexProximal", "RightIndexIntermediate", "RightIndexDistal"],
    "right_middle": ["RightMiddleProximal", "RightMiddleIntermediate", "RightMiddleDistal"],
    "right_ring": ["RightRingProximal", "RightRingIntermediate", "RightRingDistal"],
    "right_pinky": ["RightLittleProximal", "RightLittleIntermediate", "RightLittleDistal"],
    "right_thumb": ["RightThumbProximal", "RightThumbIntermediate", "RightThumbDistal"],
}

WRIST = {"left": "LeftHand", "right": "RightHand"}
ARM_BONES = {"left": ("LeftUpperArm", "LeftLowerArm"),
             "right": ("RightUpperArm", "RightLowerArm")}


def euler_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> tuple[float, float, float, float]:
    """XYZ Euler angles (degrees) -> unit quaternion.

    Small angles only (arm rest poses), so axis conventions don't matter
    much; tune the config values against the avatar until it looks right.
    """
    qx = quat_from_axis_angle((1.0, 0.0, 0.0), math.radians(rx_deg))
    qy = quat_from_axis_angle((0.0, 1.0, 0.0), math.radians(ry_deg))
    qz = quat_from_axis_angle((0.0, 0.0, 1.0), math.radians(rz_deg))
    return quat_mul(quat_mul(qx, qy), qz)

# All bones NerdaTrack drives, for a fixed send order (stable frame layout).
ALL_BONES: list[str] = []
for _f in FINGERS:
    ALL_BONES.extend(FINGER_BONES[_f])
ALL_BONES.append(WRIST["left"])
ALL_BONES.append(WRIST["right"])


# --- quaternion helpers ------------------------------------------------------
def quat_mul(a: tuple[float, float, float, float], b: tuple[float, float, float, float]):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def quat_from_axis_angle(axis: tuple[float, float, float], angle_rad: float):
    ax, ay, az = axis
    n = math.sqrt(ax * ax + ay * ay + az * az) or 1.0
    ax, ay, az = ax / n, ay / n, az / n
    s = math.sin(angle_rad / 2.0)
    return (ax * s, ay * s, az * s, math.cos(angle_rad / 2.0))


def quat_conj(q):
    return (-q[0], -q[1], -q[2], q[3])


def quat_rotate(q, v):
    """Rotate vector v by unit quaternion q."""
    p = quat_mul(quat_mul(q, (v[0], v[1], v[2], 0.0)), quat_conj(q))
    return (p[0], p[1], p[2])


def quat_from_to(a, b):
    """Shortest-arc rotation taking unit vector a onto unit vector b."""
    ax, ay, az = a
    bx, by, bz = b
    dot = ax * bx + ay * by + az * bz
    if dot < -0.999999:  # opposite: any perpendicular axis
        axis = (0.0, 1.0, 0.0) if abs(ax) > 0.9 else (1.0, 0.0, 0.0)
        return quat_from_axis_angle(axis, math.pi)
    cx, cy, cz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    w = 1.0 + dot
    n = math.sqrt(cx * cx + cy * cy + cz * cz + w * w)
    return (cx / n, cy / n, cz / n, w / n)


def quat_slerp(a, b, t: float):
    """Spherical linear interpolation a->b. Good enough for small angles."""
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    # dot
    dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]
    # ensure shortest path
    if dot < 0.0:
        b = (-b[0], -b[1], -b[2], -b[3])
        dot = -dot
    if dot > 0.9995:  # near-identical -> lerp is fine
        x = a[0] + (b[0] - a[0]) * t
        y = a[1] + (b[1] - a[1]) * t
        z = a[2] + (b[2] - a[2]) * t
        w = a[3] + (b[3] - a[3]) * t
        n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
        return (x / n, y / n, z / n, w / n)
    theta = math.acos(min(1.0, max(-1.0, dot)))
    sin_t = math.sin(theta)
    wa = math.sin((1.0 - t) * theta) / sin_t
    wb = math.sin(t * theta) / sin_t
    return (
        wa * a[0] + wb * b[0],
        wa * a[1] + wb * b[1],
        wa * a[2] + wb * b[2],
        wa * a[3] + wb * b[3],
    )


# --- default press offsets ---------------------------------------------------
# VMC bone rotations are LOCAL rotations in Unity's normalized humanoid frame,
# where the T-pose is identity: arms and fingers lie along -X (left) / +X
# (right), palms face down (-Y), the avatar faces +Z. Curling a finger toward
# the palm (pointing direction swings toward -Y) is therefore a rotation
# about Z: POSITIVE on the left hand, NEGATIVE on the right (mirror image).
# Rotating about Y would swing the finger sideways/forward (the bug seen in
# VNyan: R moved the left index across the other fingers).
# The thumb points forward-ish (+Z); pressing it (toward -Y) is a rotation
# about +X, the same sign on both hands (X rotations survive mirroring).
_FINGER_FLEX = {  # degrees for [proximal, intermediate, distal]; axis below
    "index": (35, 25, 15),
    "middle": (30, 22, 13),
    "ring": (26, 20, 12),
    "pinky": (22, 18, 10),
    "thumb": (20, 12, 6),
}


def _flex_axis_sign(finger: str) -> tuple[tuple[float, float, float], float]:
    side, kind = finger.split("_", 1)
    if kind == "thumb":
        return (1.0, 0.0, 0.0), 1.0
    return (0.0, 0.0, 1.0), (1.0 if side == "left" else -1.0)


def _finger_kind(finger: str) -> str:
    return finger.split("_", 1)[1]  # left_index -> index


# Resting curl, degrees per joint [proximal, intermediate, distal]. Real
# hands never sit flat: on keys the fingers arch; over a mouse the index and
# middle lie on the buttons while ring and little curl around the side.
TYPING_CURL = {"index": (24, 30, 12), "middle": (26, 32, 14), "ring": (26, 32, 14),
               "pinky": (22, 28, 12), "thumb": (8, 10, 6)}
MOUSE_CURL = {"index": (12, 16, 8), "middle": (14, 18, 8), "ring": (38, 42, 20),
              "pinky": (48, 46, 24), "thumb": (10, 12, 6)}


def curl_quats(finger: str, degs) -> list[tuple]:
    """Curl rotations (local frame) for a finger's three bones."""
    axis, sign = _flex_axis_sign(finger)
    return [quat_from_axis_angle(axis, math.radians(sign * d)) for d in degs]


def default_press_quats(finger: str) -> dict[str, tuple]:
    """Default press rotation for each bone of ``finger`` (local frame)."""
    kind = _finger_kind(finger)
    axis, sign = _flex_axis_sign(finger)
    out = {}
    for bone, deg in zip(FINGER_BONES[finger], _FINGER_FLEX[kind]):
        out[bone] = quat_from_axis_angle(axis, math.radians(sign * deg))
    return out


# --- the pose model ----------------------------------------------------------
@dataclass
class HandPose:
    """Rest pose + per-finger press rotations -> current bone quaternions.

    ``rest`` maps bone name -> rest quaternion. Bones absent from ``rest``
    default to identity (they will not visibly move until calibrated).
    """

    rest: dict[str, tuple] = field(default_factory=dict)
    press: dict[str, dict[str, tuple]] = field(default_factory=dict)

    def __post_init__(self):
        for f in FINGERS:
            self.press.setdefault(f, default_press_quats(f))

    def bone_quat(self, bone: str, finger: str | None, pressed: bool) -> tuple:
        base = self.rest.get(bone, IDENTITY)
        if pressed and finger is not None and bone in self.press.get(finger, {}):
            return quat_mul(base, self.press[finger][bone])
        return base

    @classmethod
    def default(cls) -> "HandPose":
        return cls(rest={}, press={})

    # -- calibration (per-model) -------------------------------------------
    def load_rest_from(self, path: str | Path) -> None:
        data = json.loads(Path(path).read_text())
        self.rest = {k: tuple(v) for k, v in data.get("rest", {}).items()}
        for f, joints in data.get("press", {}).items():
            self.press[f] = {k: tuple(v) for k, v in joints.items()}

    def save_rest_to(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(
                {"rest": self.rest, "press": self.press},
                indent=2,
            )
        )
