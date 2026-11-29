"""Configuration loading (TOML)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomllib

DEFAULTS: dict[str, Any] = {
    "keyboard_layout": "us-ansi",
    # Where to send VMC (the machine running VNyan).
    "host": "127.0.0.1",
    "port": 39539,
    # Send cadence.
    "fps": 60,
    # Mouse -> hand motion.
    "mouse_enabled": True,
    # --- Desk model: keyboard/mousepad layout + hand placement --------------
    # Desk space: origin at the keyboard centre, +x right, +y away from the
    # user, +z up, units mm. Mapped into avatar space (metres, +y up) by the
    # [desk.transform] table. Align the black keyboard rectangle with the
    # avatar to calibrate; the hands use the same transform.
    "desk_keyboard_x": 0.0,
    "desk_keyboard_y": 0.0,
    "desk_keyboard_tilt_deg": 7.6,   # keyboard surface tilts toward the user
    "desk_keyboard_w": 420.0,        # Caps Lock -> numpad +, mm
    "desk_keyboard_d": 120.0,        # Pause -> right arrow, mm
    "desk_mouse_x": 330.0,           # mousepad centre, mm
    "desk_mouse_y": -70.0,
    "desk_mouse_w": 240.0,
    "desk_mouse_d": 260.0,
    "desk_mouse_rest_x": 0.0,        # mouse rest point on the pad, mm
    "desk_mouse_rest_y": 0.0,
    # Hand home positions: palm centre on the keyboard, mm from its centre.
    "desk_left_hand_x": -170.0,
    "desk_left_hand_y": -90.0,
    "desk_right_hand_x": 25.0,
    "desk_right_hand_y": -90.0,
    # Arms are solved by 2-bone IK from the shoulders to the wrist targets.
    "desk_wrist_z": 35.0,             # wrist height above the table, mm
    "desk_mouse_wrist_back": 70.0,    # wrist sits this far behind the mouse, mm
    "desk_numpad_hand_x": 160.0,      # right wrist on the numpad, mm
    "desk_numpad_hand_y": -90.0,
    "desk_move_ms": 220.0,            # zone change travel time (keyboard/numpad/mouse)
    "desk_move_ms_per_100mm": 60.0,
    "desk_lift_mm": 40.0,             # hand lifts over the keys mid-move
    "desk_left_shoulder": [-250.0, -445.0, 357.0],
    "desk_right_shoulder": [130.0, -445.0, 357.0],
    "desk_upper_arm_len": 290.0,
    "desk_forearm_len": 260.0,
    "desk_left_elbow_pole": [-0.35, -0.2, -1.0],
    "desk_right_elbow_pole": [0.35, -0.2, -1.0],
    "desk_left_hand_rot": [0.0, 0.0, 0.0],   # extra local tweak, Euler deg
    "desk_right_hand_rot": [0.0, 0.0, 0.0],
    "desk_hand_lerp": 0.25,          # per-frame smoothing toward the target
    "desk_mouse_mm_per_count": 0.0254,  # ~1000 DPI; raise for low-DPI mice
    "desk_mouse_dy_sign": -1.0,      # flip to 1 if hands move opposite the mouse
    "desk_mouse_deadzone_mm": 8.0,   # mouse drift that won't re-claim the hand
    # VMC trackers (props can be linked to them in VNyan).
    "desk_send_keyboard_tracker": True,
    "desk_send_mousepad_tracker": False,
    "desk_tracker_name": "nerdatrack_keyboard",
    # [desk.transform]: desk -> avatar space (metres, +y up).
    "desk_origin_x": 0.0,
    "desk_origin_y": 0.55,           # desk height
    "desk_origin_z": 0.60,           # in front of the avatar
    "desk_yaw_deg": 0.0,
    "desk_mirror_x": False,
    "desk_scale": 1.0,
    # Finger press dynamics.
    "press_attack_ms": 45,
    "press_release_ms": 70,
    # Per-model calibration (rest pose + press offsets). Optional.
    "calibration_file": "",
    # Per-key finger overrides: {"KEY_...": "left_index", ...}
    "key_overrides": {},
    # Send a root bone each frame (usually unnecessary).
    "send_root": False,
    # Ignore machine-injected typing (dictation tools like vocalinux, text
    # expanders, macros). Injected keys arrive a few ms apart; humans can't.
    # When `burst_keys` keydowns in a row are each < `burst_gap_ms` apart,
    # finger output is muted until the keyboard has been quiet for
    # `burst_quiet_ms`.
    "burst_filter": True,
    "burst_gap_ms": 25,
    "burst_keys": 3,
    "burst_quiet_ms": 300,
    "idle_timeout_s": 10.0,          # stop sending after this long without input; 0 = never
}


@dataclass
class Config:
    keyboard_layout: str = "us-ansi"
    host: str = "127.0.0.1"
    port: int = 39539
    fps: int = 60
    mouse_enabled: bool = True
    desk_keyboard_x: float = 0.0
    desk_keyboard_y: float = 0.0
    desk_keyboard_tilt_deg: float = 7.6
    desk_keyboard_w: float = 420.0
    desk_keyboard_d: float = 120.0
    desk_mouse_x: float = 330.0
    desk_mouse_y: float = -70.0
    desk_mouse_w: float = 240.0
    desk_mouse_d: float = 260.0
    desk_mouse_rest_x: float = 0.0
    desk_mouse_rest_y: float = 0.0
    desk_left_hand_x: float = -170.0
    desk_left_hand_y: float = -90.0
    desk_right_hand_x: float = 25.0
    desk_right_hand_y: float = -90.0
    desk_wrist_z: float = 35.0
    desk_mouse_wrist_back: float = 70.0
    desk_numpad_hand_x: float = 160.0
    desk_numpad_hand_y: float = -90.0
    desk_move_ms: float = 220.0
    desk_move_ms_per_100mm: float = 60.0
    desk_lift_mm: float = 40.0
    desk_left_shoulder: list = field(default_factory=lambda: [-250.0, -445.0, 357.0])
    desk_right_shoulder: list = field(default_factory=lambda: [130.0, -445.0, 357.0])
    desk_upper_arm_len: float = 290.0
    desk_forearm_len: float = 260.0
    desk_left_elbow_pole: list = field(default_factory=lambda: [-0.35, -0.2, -1.0])
    desk_right_elbow_pole: list = field(default_factory=lambda: [0.35, -0.2, -1.0])
    desk_left_hand_rot: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    desk_right_hand_rot: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    desk_hand_lerp: float = 0.25
    desk_mouse_mm_per_count: float = 0.0254
    desk_mouse_dy_sign: float = -1.0
    desk_mouse_deadzone_mm: float = 8.0
    desk_send_keyboard_tracker: bool = True
    desk_send_mousepad_tracker: bool = False
    desk_tracker_name: str = "nerdatrack_keyboard"
    desk_origin_x: float = 0.0
    desk_origin_y: float = 0.55
    desk_origin_z: float = 0.60
    desk_yaw_deg: float = 0.0
    desk_mirror_x: bool = False
    desk_scale: float = 1.0
    press_attack_ms: int = 45
    press_release_ms: int = 70
    calibration_file: str = ""
    key_overrides: dict = field(default_factory=dict)
    send_root: bool = False
    burst_filter: bool = True
    burst_gap_ms: int = 25
    burst_keys: int = 3
    burst_quiet_ms: int = 300
    idle_timeout_s: float = 10.0
    source_path: str = ""          # config file actually loaded ("" = defaults)
    desk_extra: dict = field(default_factory=dict)  # other [desk] keys -> DeskModel

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Config":
        data: dict[str, Any] = {}
        candidates: list[str | Path | None] = [path] if path else []
        env_cfg = os.environ.get("NERDATRACK_CONFIG", "").strip()
        if env_cfg:  # NOTE: Path("") is Path(".") — must guard before wrapping
            candidates.append(Path(env_cfg))
        candidates += [
            Path.cwd() / "config.toml",
            Path.home() / ".config" / "nerdatrack" / "config.toml",
        ]
        source = ""
        for c in candidates:
            if c is None:
                continue
            p = Path(c).expanduser()
            if p.is_file():
                with open(p, "rb") as f:
                    data = tomllib.load(f)
                source = str(p)
                break
        # desk.toml (written by `nerdatrack --ui`) overrides the [desk] tables.
        desk_file = desk_toml_path(source)
        if desk_file.is_file():
            with open(desk_file, "rb") as f:
                tuned = tomllib.load(f).get("desk", {})
            desk = dict(data.get("desk") or {})
            tr = {**(desk.get("transform") or {}), **(tuned.get("transform") or {})}
            desk.update({k: v for k, v in tuned.items() if k != "transform"})
            if tr:
                desk["transform"] = tr
            data = {**data, "desk": desk}
        merged = {**DEFAULTS, **data}
        # Flatten the [desk] / [desk.transform] tables onto desk_* keys.
        desk_raw = data.get("desk")
        if isinstance(desk_raw, dict):
            transform_raw = desk_raw.get("transform")
            if isinstance(transform_raw, dict):
                merged.update({f"desk_{k}": v for k, v in transform_raw.items()})
            for k, v in desk_raw.items():
                if k != "transform":
                    merged[f"desk_{k}"] = v

        def vec3(key: str) -> list:
            return [float(v) for v in merged[key]]

        return cls(
            keyboard_layout=merged["keyboard_layout"],
            host=merged["host"],
            port=int(merged["port"]),
            fps=int(merged["fps"]),
            mouse_enabled=bool(merged["mouse_enabled"]),
            desk_keyboard_x=float(merged["desk_keyboard_x"]),
            desk_keyboard_y=float(merged["desk_keyboard_y"]),
            desk_keyboard_tilt_deg=float(merged["desk_keyboard_tilt_deg"]),
            desk_keyboard_w=float(merged["desk_keyboard_w"]),
            desk_keyboard_d=float(merged["desk_keyboard_d"]),
            desk_mouse_x=float(merged["desk_mouse_x"]),
            desk_mouse_y=float(merged["desk_mouse_y"]),
            desk_mouse_w=float(merged["desk_mouse_w"]),
            desk_mouse_d=float(merged["desk_mouse_d"]),
            desk_mouse_rest_x=float(merged["desk_mouse_rest_x"]),
            desk_mouse_rest_y=float(merged["desk_mouse_rest_y"]),
            desk_left_hand_x=float(merged["desk_left_hand_x"]),
            desk_left_hand_y=float(merged["desk_left_hand_y"]),
            desk_right_hand_x=float(merged["desk_right_hand_x"]),
            desk_right_hand_y=float(merged["desk_right_hand_y"]),
            desk_wrist_z=float(merged["desk_wrist_z"]),
            desk_mouse_wrist_back=float(merged["desk_mouse_wrist_back"]),
            desk_numpad_hand_x=float(merged["desk_numpad_hand_x"]),
            desk_numpad_hand_y=float(merged["desk_numpad_hand_y"]),
            desk_move_ms=float(merged["desk_move_ms"]),
            desk_move_ms_per_100mm=float(merged["desk_move_ms_per_100mm"]),
            desk_lift_mm=float(merged["desk_lift_mm"]),
            desk_left_shoulder=vec3("desk_left_shoulder"),
            desk_right_shoulder=vec3("desk_right_shoulder"),
            desk_upper_arm_len=float(merged["desk_upper_arm_len"]),
            desk_forearm_len=float(merged["desk_forearm_len"]),
            desk_left_elbow_pole=vec3("desk_left_elbow_pole"),
            desk_right_elbow_pole=vec3("desk_right_elbow_pole"),
            desk_left_hand_rot=vec3("desk_left_hand_rot"),
            desk_right_hand_rot=vec3("desk_right_hand_rot"),
            desk_hand_lerp=float(merged["desk_hand_lerp"]),
            desk_mouse_mm_per_count=float(merged["desk_mouse_mm_per_count"]),
            desk_mouse_dy_sign=float(merged["desk_mouse_dy_sign"]),
            desk_mouse_deadzone_mm=float(merged["desk_mouse_deadzone_mm"]),
            desk_send_keyboard_tracker=bool(merged["desk_send_keyboard_tracker"]),
            desk_send_mousepad_tracker=bool(merged["desk_send_mousepad_tracker"]),
            desk_tracker_name=merged["desk_tracker_name"],
            desk_origin_x=float(merged["desk_origin_x"]),
            desk_origin_y=float(merged["desk_origin_y"]),
            desk_origin_z=float(merged["desk_origin_z"]),
            desk_yaw_deg=float(merged["desk_yaw_deg"]),
            desk_mirror_x=bool(merged["desk_mirror_x"]),
            desk_scale=float(merged["desk_scale"]),
            press_attack_ms=int(merged["press_attack_ms"]),
            press_release_ms=int(merged["press_release_ms"]),
            calibration_file=merged["calibration_file"],
            key_overrides={int(k) if str(k).isdigit() else k: v
                           for k, v in merged["key_overrides"].items()},
            send_root=bool(merged["send_root"]),
            burst_filter=bool(merged["burst_filter"]),
            burst_gap_ms=int(merged["burst_gap_ms"]),
            burst_keys=int(merged["burst_keys"]),
            burst_quiet_ms=int(merged["burst_quiet_ms"]),
            idle_timeout_s=float(merged["idle_timeout_s"]),
            source_path=source,
            desk_extra={k[5:]: v for k, v in merged.items()
                        if k.startswith("desk_") and k not in DEFAULTS},
        )

    def desk_toml(self) -> Path:
        return desk_toml_path(self.source_path)

    def resolved_calibration(self) -> str:
        if not self.calibration_file:
            return ""
        p = Path(self.calibration_file).expanduser()
        return str(p if p.is_absolute() else Path.home() / p)


def desk_toml_path(config_path: str) -> Path:
    """desk.toml lives next to the loaded config (or in the cwd)."""
    return (Path(config_path).parent if config_path else Path.cwd()) / "desk.toml"
