"""NerdaTrack main loop.

Wires capture -> finger mapping -> pose model -> VMC sender, at a fixed frame
rate. Run with:  nerdatrack  (or  python -m nerdatrack.main --config config.toml)
"""

from __future__ import annotations

import argparse
import signal
import sys
import math
import time

from .capture import InputCapture, KeyEvent, MouseMotion, MouseButton
from .config import Config
from .desk import DeskModel, HandController, arm_local_rotations, solve_elbow
from .fingermap import ARROW_KEYS, FINGERS, NONE, NUMPAD_KEYS, get_layout
from .pose import MOUSE_CURL, TYPING_CURL, curl_quats, ARM_BONES, FINGER_BONES, HandPose, WRIST, euler_to_quat, quat_mul, quat_slerp
from .vmc import VMCClient


def desk_from_config(cfg: Config) -> DeskModel:
    m = _desk_base(cfg)
    names = set(DeskModel.__dataclass_fields__)
    for k, v in cfg.desk_extra.items():
        if k in names:
            setattr(m, k, type(getattr(m, k))(v))
    return m


def _desk_base(cfg: Config) -> DeskModel:
    return DeskModel(
        keyboard_x=cfg.desk_keyboard_x,
        keyboard_y=cfg.desk_keyboard_y,
        keyboard_tilt_deg=cfg.desk_keyboard_tilt_deg,
        keyboard_w=cfg.desk_keyboard_w,
        keyboard_d=cfg.desk_keyboard_d,
        mouse_x=cfg.desk_mouse_x,
        mouse_y=cfg.desk_mouse_y,
        mouse_w=cfg.desk_mouse_w,
        mouse_d=cfg.desk_mouse_d,
        mouse_rest_x=cfg.desk_mouse_rest_x,
        mouse_rest_y=cfg.desk_mouse_rest_y,
        left_hand_x=cfg.desk_left_hand_x,
        left_hand_y=cfg.desk_left_hand_y,
        right_hand_x=cfg.desk_right_hand_x,
        right_hand_y=cfg.desk_right_hand_y,
        wrist_z=cfg.desk_wrist_z,
        mouse_wrist_back=cfg.desk_mouse_wrist_back,
        numpad_hand_x=cfg.desk_numpad_hand_x,
        numpad_hand_y=cfg.desk_numpad_hand_y,
        move_ms=cfg.desk_move_ms,
        move_ms_per_100mm=cfg.desk_move_ms_per_100mm,
        lift_mm=cfg.desk_lift_mm,
        left_shoulder=tuple(cfg.desk_left_shoulder),
        right_shoulder=tuple(cfg.desk_right_shoulder),
        upper_arm_len=cfg.desk_upper_arm_len,
        forearm_len=cfg.desk_forearm_len,
        left_elbow_pole=tuple(cfg.desk_left_elbow_pole),
        right_elbow_pole=tuple(cfg.desk_right_elbow_pole),
        origin_x=cfg.desk_origin_x,
        origin_y=cfg.desk_origin_y,
        origin_z=cfg.desk_origin_z,
        yaw_deg=cfg.desk_yaw_deg,
        mirror_x=cfg.desk_mirror_x,
        scale=cfg.desk_scale,
    )


class Tracker:
    """Holds tracking state and turns input events into a per-frame bone pose."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.layout = get_layout(cfg.keyboard_layout)
        for code, finger in cfg.key_overrides.items():
            if isinstance(code, int):
                self.layout.overrides[code] = finger
        self.pose = HandPose.default()
        calib = cfg.resolved_calibration()
        if calib:
            self.pose.load_rest_from(calib)

        self.desk = desk_from_config(cfg)
        self.hands = HandController(
            self.desk,
            mm_per_count=cfg.desk_mouse_mm_per_count,
            deadzone_mm=cfg.desk_mouse_deadzone_mm,
            lerp=cfg.desk_hand_lerp,
            dy_sign=cfg.desk_mouse_dy_sign,
        )

        self._pressed: dict[int, str] = {}          # key code -> finger
        self._clicks: dict[int, str] = {}           # mouse button -> finger
        self._wheel_until = 0.0                     # index flick from the wheel
        self.last_input = time.monotonic()              # for the idle timeout
        self.sweep_until = 0.0                      # tuner: animate mouse hand back<->front
        self.wheel_notches = 0
        self._finger_amt: dict[str, float] = {}     # finger -> 0..1 press amount
        self._last = time.time()
        # Burst filter state (machine-injected typing, e.g. dictation).
        self.clock = time.monotonic                 # injectable for tests
        self._kd_times: list[float] = []            # recent keydown times
        self._kd_codes: list[int] = []
        self._mute_until = 0.0
        self.suppressed = 0                         # keydowns filtered (stats)

    @property
    def muted(self) -> bool:
        return self.clock() < self._mute_until

    def _burst_check(self, code: int) -> bool:
        """Record a keydown; return True if it belongs to an injected burst."""
        cfg = self.cfg
        now = self.clock()
        quiet = cfg.burst_quiet_ms / 1000.0
        if now < self._mute_until:
            self._mute_until = now + quiet          # extend while it keeps typing
            return True
        gap = cfg.burst_gap_ms / 1000.0
        if self._kd_times and now - self._kd_times[-1] >= gap:
            self._kd_times.clear()
            self._kd_codes.clear()
        self._kd_times.append(now)
        self._kd_codes.append(code)
        if len(self._kd_times) >= max(cfg.burst_keys, 2):
            # Burst detected: mute and retract the keys that leaked in.
            self._mute_until = now + quiet
            for c in self._kd_codes:
                self._pressed.pop(c, None)
            self._kd_times.clear()
            self._kd_codes.clear()
            return True
        return False

    # -- input callbacks -----------------------------------------------------
    def start_sweep(self, seconds: float = 12.0) -> None:
        """Move the mouse hand back and forth over the pad (calibration aid)."""
        self.sweep_until = self.clock() + seconds
        self.hands.to_mouse()
        self.touch()

    def _apply_sweep(self) -> None:
        now = self.clock()
        if now >= self.sweep_until:
            return
        _x0, y0, _x1, y1 = self.desk.pad_rect()
        u = 0.5 - 0.5 * math.cos(2.0 * math.pi * now / 3.0)   # 3 s per cycle
        self.hands.mouse[1] = y0 + (y1 - y0) * u
        self.hands.target["right"] = self.hands._mouse_wrist()
        self.last_input = now

    def touch(self) -> None:
        """Record activity (input or live tuning) for the idle timeout."""
        self.last_input = self.clock()

    @property
    def idle(self) -> bool:
        t = self.cfg.idle_timeout_s
        return t > 0 and self.clock() - self.last_input > t

    def on_key(self, ev: KeyEvent) -> None:
        self.touch()
        finger = self.layout.finger_for(ev.code)
        if finger == NONE:
            return
        if ev.down:
            if ev.code in self._pressed:
                return                              # autorepeat (value=2)
            if self.cfg.burst_filter and self._burst_check(ev.code):
                self.suppressed += 1
                return
            self._pressed[ev.code] = finger
            zone = ("numpad" if ev.code in NUMPAD_KEYS else
                    "arrows" if ev.code in ARROW_KEYS else "keyboard")
            self.hands.on_key(finger, True, code=ev.code, zone=zone)
        else:
            if self._pressed.pop(ev.code, None) is not None:
                self.hands.on_key(finger, False, code=ev.code)

    def on_motion(self, ev: MouseMotion) -> None:
        self.touch()
        if not self.cfg.mouse_enabled:
            return
        self.hands.on_motion(ev.dx, ev.dy)

    # Mouse buttons -> right-hand fingers (MX-style: index left, middle right).
    BUTTON_FINGER = {0x110: "right_index",    # BTN_LEFT
                     0x111: "right_middle",   # BTN_RIGHT
                     0x112: "right_index"}    # BTN_MIDDLE (wheel)

    def on_wheel(self, ev) -> None:
        """Wheel notch: the index finger flicks (scrolling is an index job)."""
        self.touch()
        if not self.cfg.mouse_enabled or not ev.delta:
            return
        self.wheel_notches += abs(ev.delta)
        self._wheel_until = self.clock() + self.desk.wheel_ms / 1000.0
        self.hands.to_mouse()

    def on_button(self, ev: MouseButton) -> None:
        self.touch()
        finger = self.BUTTON_FINGER.get(ev.code)
        if finger is None or not self.cfg.mouse_enabled:
            return
        if ev.down:
            self._clicks[ev.code] = finger
            self.hands.to_mouse()
        else:
            self._clicks.pop(ev.code, None)

    # -- per-frame update ----------------------------------------------------
    def _update_fingers(self, dt: float) -> None:
        # A key press drives a finger to 1.0; a mouse click only to click_depth.
        active = {f: self.desk.click_depth for f in self._clicks.values()}
        if self.clock() < self._wheel_until:
            active["right_index"] = max(active.get("right_index", 0.0), self.desk.wheel_depth)
        active.update({f: 1.0 for f in self._pressed.values()})
        attack = max(self.cfg.press_attack_ms, 1) / 1000.0
        release = max(self.cfg.press_release_ms, 1) / 1000.0
        for finger, limit in active.items():
            cur = self._finger_amt.get(finger, 0.0)
            if cur < limit:
                cur = min(limit, cur + dt / attack)
            else:
                cur = max(limit, cur - dt / release)
            self._finger_amt[finger] = cur
        for finger, amt in list(self._finger_amt.items()):
            if finger not in active:
                self._finger_amt[finger] = max(0.0, amt - dt / release)
                if self._finger_amt[finger] == 0.0:
                    del self._finger_amt[finger]

    def thumb_tuck_amount(self) -> float:
        """0..1: how far the thumbs tuck in (wrists close -> thumbs collide)."""
        d = self.desk
        lw, rw = self.hands.wrist("left"), self.hands.wrist("right")
        gap = math.hypot(rw[0] - lw[0], rw[1] - lw[1])
        span = max(d.thumb_tuck_far_mm - d.thumb_tuck_near_mm, 1.0)
        u = max(0.0, min(1.0, (d.thumb_tuck_far_mm - gap) / span))
        return u * u * (3.0 - 2.0 * u)

    def _thumb_tuck(self, out: dict) -> None:
        """Swing both thumbs toward the index fingers when the hands are close.

        In the T-pose frame the thumb points roughly forward (+Z); turning it
        toward the fingers (-X left, +X right) is a rotation about Y,
        mirrored between hands. Applied to the proximal (the whole thumb
        swings) with a little extra on the intermediate.
        """
        amt = self.thumb_tuck_amount()
        if amt <= 0.0:
            return
        deg = self.desk.thumb_tuck_deg * amt
        for side, sign in (("left", -1.0), ("right", 1.0)):
            bones = FINGER_BONES[f"{side}_thumb"]
            for bone, share in ((bones[0], 1.0), (bones[1], 0.3)):
                pos, q = out[bone]
                out[bone] = (pos, quat_mul(q, euler_to_quat(0.0, sign * deg * share, 0.0)))

    def _arm_pose(self, side: str) -> dict[str, tuple]:
        """Upper arm, forearm and hand bones from IK to the wrist target.

        Bone positions are zero: VMC receivers apply rotations for limb bones
        and ignore their positions, so the hand is placed by rotating the
        arm, not by offsetting the wrist.
        """
        d = self.desk
        wrist = self.hands.wrist(side)
        b = self.hands.mouse_blend if side == "right" else 0.0
        # Natural wrist: the hand doesn't point dead ahead like a robot. It
        # splits the difference with the forearm (which converges inward from
        # the shoulder), and turns toward sideways reaches (Enter, Tab...).
        sh = d.shoulder(side)
        pole = d.left_elbow_pole if side == "left" else d.right_elbow_pole
        elbow = solve_elbow(sh, wrist, d.upper_arm_len, d.forearm_len, pole)
        fx, fy = wrist[0] - elbow[0], wrist[1] - elbow[1]
        fn = math.hypot(fx, fy) or 1.0
        k = d.wrist_follow
        hx, hy = k * fx / fn, (1.0 - k) + k * fy / fn
        a = math.radians(max(-25.0, min(25.0, d.reach_yaw * self.hands.reach_off[side][0])))
        hx, hy = hx * math.cos(a) + hy * math.sin(a), -hx * math.sin(a) + hy * math.cos(a)
        if b > 0.0:
            # On the mouse the hand points from the wrist at the mouse, so
            # small mouse moves are wrist pivots, not forearm slides.
            mx, my = self.hands.mouse_hand_dir()
            hx, hy = hx * (1.0 - b) + mx * b, hy * (1.0 - b) + my * b
        hn = math.hypot(hx, hy) or 1.0
        hx, hy = hx / hn, hy / hn
        # Pitch: climb the keyboard tilt; flat on the mouse (blended).
        p = math.radians(d.keyboard_tilt_deg) * (1.0 - b)
        hand_dir = (hx * math.cos(p), hy * math.cos(p), math.sin(p))
        up, fo, ha = arm_local_rotations(d, side, wrist, hand_dir)
        # Roll about the hand's long axis (local X): thumbs slightly up when
        # typing, more over an ergonomic mouse. Mirrored between hands.
        roll = d.wrist_roll_deg * (1.0 - b) + d.mouse_roll_deg * b
        if roll:
            # A wrist can't twist; the roll is forearm pronation. Twist the
            # forearm about its axis and counter-rotate the hand's swing so
            # the hand still points the same way (hand_world = fo*ha*Rx(r)).
            r = euler_to_quat(roll if side == "left" else -roll, 0.0, 0.0)
            fo = quat_mul(fo, r)
            ha = quat_mul(quat_mul((-r[0], -r[1], -r[2], r[3]), ha), r)
        rx, ry, rz = getattr(self.cfg, f"desk_{side}_hand_rot")
        if rx or ry or rz:
            ha = quat_mul(ha, euler_to_quat(rx, ry, rz))
        zero = (0.0, 0.0, 0.0)
        upper, fore = ARM_BONES[side]
        return {upper: (zero, up), fore: (zero, fo), WRIST[side]: (zero, ha)}

    def _trackers(self) -> dict[str, tuple]:
        cfg = self.cfg
        t: dict[str, tuple] = {}
        if cfg.desk_send_keyboard_tracker:
            t[cfg.desk_tracker_name] = self.desk.keyboard_tracker()
        if cfg.desk_send_mousepad_tracker:
            t[cfg.desk_tracker_name + "_mousepad"] = self.desk.mousepad_tracker()
        return t

    def frame(self) -> tuple[dict[str, tuple], dict[str, tuple]]:
        """Current frame: (bone_data, trackers).

        bone_data: bone name -> (position, quaternion). Sends ALL hand bones
        (fingers + wrists + upper arm/forearm) every frame. VMC receivers
        hold the last pose received per bone, so a released finger must be
        told to return to rest explicitly.

        trackers: tracker name -> (position, quaternion), sent as
        /VMC/Ext/Tra/Pos for props to link to (the black keyboard rectangle).
        """
        now = time.time()
        dt = now - self._last
        self._last = now
        self._update_fingers(dt)
        self._apply_sweep()
        self.hands.update()

        out: dict[str, tuple] = {}
        d = self.desk
        for finger in FINGERS:
            amt = self._finger_amt.get(finger, 0.0)
            side, kind = finger.split("_", 1)
            # Resting curl: typing arch, blending into the mouse grip on the
            # right hand. Key presses / clicks add on top of it.
            b = self.hands.mouse_blend if side == "right" else 0.0
            degs = [t * d.typing_curl * (1.0 - b) + m * d.mouse_grip * b
                    for t, m in zip(TYPING_CURL[kind], MOUSE_CURL[kind])]
            curls = curl_quats(finger, degs)
            for i, bone in enumerate(FINGER_BONES[finger]):
                rest = self.pose.rest.get(bone, (0.0, 0.0, 0.0, 1.0))
                q = quat_mul(rest, curls[i])
                press = self.pose.press.get(finger, {}).get(bone)
                if press is not None and amt > 0.0:
                    q = quat_mul(q, quat_slerp((0.0, 0.0, 0.0, 1.0), press, amt))
                out[bone] = ((0.0, 0.0, 0.0), q)

        self._thumb_tuck(out)
        for side in ("left", "right"):
            out.update(self._arm_pose(side))
        return out, self._trackers()

    def status_line(self) -> str:
        active = [f for f, a in self._finger_amt.items() if a > 0.05]
        m = self.hands.mouse
        mode = "mouse" if self.hands.right_on_mouse else "home"
        return (f"layout={self.cfg.keyboard_layout} "
                f"active={','.join(sorted(active)) or '-'} "
                f"mouse=({m[0]:.0f},{m[1]:.0f}) "
                f"right={mode}"
                + (f" filtered={self.suppressed}" if self.suppressed else "")
                + (" [MUTED: injected typing]" if self.muted else "")
                + (" [IDLE: not sending]" if self.idle else ""))


def run(cfg: Config, verbose: bool = True, debug: bool = False,
        ui_port: int | None = None) -> None:
    tracker = Tracker(cfg)
    if ui_port:
        from .tuner import Tuner, serve
        tuner = Tuner(tracker, cfg.desk_toml())
        tuner.hands_home()          # start in the idle typing pose
        serve(tuner, port=ui_port)
        print(f"[nerdatrack] tuner: http://127.0.0.1:{ui_port}/  (saves to {cfg.desk_toml()})",
              file=sys.stderr)
    cap = InputCapture(on_key=tracker.on_key,
                       on_motion=tracker.on_motion,
                       on_button=tracker.on_button,
                       on_wheel=tracker.on_wheel)
    cap.debug = debug
    if verbose:
        print(f"[nerdatrack] {cap.device_names}", file=sys.stderr)
        from .capture import SKIPPED
        if SKIPPED:
            print(f"[nerdatrack] WARNING: no permission to read {', '.join(SKIPPED)}"
                  " - add yourself to the 'input' group (sudo usermod -aG input"
                  " $USER) and log out/in", file=sys.stderr)
        print(f"[nerdatrack] -> VMC {cfg.host}:{cfg.port} @ {cfg.fps} fps",
              file=sys.stderr)

    client = VMCClient(cfg.host, cfg.port)
    client.send_ok()
    period = 1.0 / max(cfg.fps, 1)
    stop = {"flag": False}

    def _sig(_signum, _frame):
        stop["flag"] = True

    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)

    last = time.time()
    last_log = 0.0
    try:
        while not stop["flag"]:
            cap.poll(timeout=0.005)
            now = time.time()
            if now - last >= period - 1e-4:
                last = now
                bones, trackers = tracker.frame()
                # Idle: go silent so VNyan drops this source (hands back to its
                # default) instead of holding a frozen typing pose.
                if not tracker.idle:
                    client.send_frame(bones, include_root=cfg.send_root,
                                      trackers=trackers)
                if verbose and now - last_log > 5.0:
                    last_log = now
                    print(f"[nerdatrack] {tracker.status_line()}", file=sys.stderr)
    finally:
        client.close()
        cap.close()
        if verbose:
            print("[nerdatrack] stopped.", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="NerdaTrack: keyboard/mouse -> VMC finger tracking for VNyan")
    ap.add_argument("--config", "-c", help="path to config.toml")
    ap.add_argument("--quiet", "-q", action="store_true", help="less logging")
    ap.add_argument("--debug", action="store_true",
                    help="print every key/button event with its device")
    ap.add_argument("--ui", nargs="?", const=8765, type=int, metavar="PORT",
                    help="live slider tuner at http://127.0.0.1:PORT/ (default 8765)")
    args = ap.parse_args(argv)
    cfg = Config.load(args.config)
    run(cfg, verbose=not args.quiet, debug=args.debug, ui_port=args.ui)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
