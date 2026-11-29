"""evdev input capture (keyboard + mouse).

Reads raw events from ``/dev/input/event*``. This is kernel-level, so it works
identically under X11 *and* Wayland (Hyprland/Sway/GNOME) with no compositor
integration. Requires read access to ``/dev/input`` — on Arch, add the user to
the ``input`` group (``sudo usermod -aG input $USER``) or run with a udev rule.

We never ``grab()`` the devices: NerdaTrack is a passive observer and must not
steal input from the OS.

``python-evdev`` is imported lazily (on first use) so the rest of the package
config, pose and VMC layers can be imported and tested on a machine that
doesn't have it, and so a missing dependency produces an actionable error
instead of an import-time traceback.
"""

from __future__ import annotations

import select
from dataclasses import dataclass
from typing import Callable

_evdev = None


def _get_evdev():
    """Import and cache the ``evdev`` package, or raise a helpful error."""
    global _evdev
    if _evdev is None:
        try:
            import evdev
        except ImportError as e:
            raise ImportError(
                "python-evdev is required for input capture. On Arch: "
                "sudo pacman -S python-evdev, then add your user to the "
                "'input' group (sudo usermod -aG input $USER) and re-login."
            ) from e
        _evdev = evdev
    return _evdev


# --- event types -------------------------------------------------------------
@dataclass
class KeyEvent:
    code: int  # evdev KEY_* code (physical key)
    down: bool


@dataclass
class MouseWheel:
    delta: int  # notches, + = away from the user


@dataclass
class MouseMotion:
    dx: int
    dy: int


@dataclass
class MouseButton:
    code: int  # evdev BTN_* code
    down: bool


# --- device discovery --------------------------------------------------------
def _caps(dev) -> dict:
    return dev.capabilities(verbose=False)


SKIPPED: list[str] = []  # device paths we could not open (permission etc.)


def _all_event_paths() -> list[str]:
    # NOT evdev.list_devices(): it silently drops devices we can't read,
    # which hid the permission problem (vocalinux uinput devices, root-owned).
    import glob
    return sorted(glob.glob("/dev/input/event*"))


def find_keyboards() -> list:
    evdev = _get_evdev()
    out = []
    for path in _all_event_paths():
        try:
            dev = evdev.InputDevice(path)
        except (OSError, PermissionError):
            if path not in SKIPPED:
                SKIPPED.append(path)
            continue
        caps = _caps(dev)
        keys = caps.get(evdev.ecodes.EV_KEY, [])
        # A real keyboard has letter keys (not just a numpad / gamepad).
        if any(c in keys for c in
               (evdev.ecodes.KEY_A, evdev.ecodes.KEY_B, evdev.ecodes.KEY_C)):
            out.append(dev)
    return out


def find_mice() -> list:
    evdev = _get_evdev()
    out = []
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
        except (OSError, PermissionError):
            continue
        caps = _caps(dev)
        rel = caps.get(evdev.ecodes.EV_REL, [])
        keys = caps.get(evdev.ecodes.EV_KEY, [])
        has_rel_motion = (evdev.ecodes.REL_X in rel
                          and evdev.ecodes.REL_Y in rel)
        has_abs_motion = (evdev.ecodes.EV_ABS in caps
                          and evdev.ecodes.ABS_X in caps[evdev.ecodes.EV_ABS])
        is_mouse_button = evdev.ecodes.BTN_MOUSE in keys
        if (has_rel_motion or has_abs_motion) and is_mouse_button:
            out.append(dev)
    return out


# --- capture -----------------------------------------------------------------
class InputCapture:
    """Passive reader over one keyboard + one (or more) mouse devices.

    Callbacks:
        on_key(KeyEvent)
        on_motion(MouseMotion)
        on_button(MouseButton)

    Run ``poll(timeout)`` from the app loop.
    """

    def __init__(self, keyboards: list | None = None,
                 mice: list | None = None,
                 on_key: Callable[[KeyEvent], None] | None = None,
                 on_motion: Callable[[MouseMotion], None] | None = None,
                 on_button: Callable[[MouseButton], None] | None = None,
                 on_wheel: Callable[[MouseWheel], None] | None = None):
        _get_evdev()  # fail fast with a helpful message if missing
        self.keyboards = keyboards if keyboards is not None else find_keyboards()
        self.mice = mice if mice is not None else find_mice()
        self.on_key = on_key
        self.on_motion = on_motion
        self.on_button = on_button
        self.on_wheel = on_wheel
        self._fds = {d.fd: d for d in (*self.keyboards, *self.mice)}
        self._abs_last: dict[int, dict[int, int]] = {}  # fd -> {code: last}

    @property
    def device_names(self) -> str:
        kb = ", ".join(f"{d.name} [{d.path}]" for d in self.keyboards) or "(none)"
        ms = ", ".join(f"{d.name} [{d.path}]" for d in self.mice) or "(none)"
        return f"keyboards=[{kb}] mice=[{ms}]"

    def poll(self, timeout: float | None = None) -> int:
        """Block up to ``timeout`` seconds, dispatch pending events.

        Returns the number of events dispatched.
        """
        if not self._fds:
            return 0
        ready, _, _ = select.select(list(self._fds), [], [], timeout)
        count = 0
        for fd in ready:
            dev = self._fds[fd]
            try:
                events = dev.read()
            except (BlockingIOError, OSError):
                continue
            for ev in events:
                count += self._dispatch(dev, ev)
        return count

    debug = False

    def _dispatch(self, dev, ev) -> int:
        ecodes = _get_evdev().ecodes
        if self.debug and ev.type == ecodes.EV_KEY:
            import sys
            name = ecodes.KEY.get(ev.code) or ecodes.BTN.get(ev.code) or ev.code
            print(f"[debug] {dev.path} ({dev.name}) {name} value={ev.value}",
                  file=sys.stderr)
        if ev.type == ecodes.EV_KEY:
            # Distinguish keyboard keys (KEY_*) from mouse buttons (BTN_*).
            if ev.code >= ecodes.BTN_MOUSE:
                if self.on_button:
                    self.on_button(MouseButton(code=ev.code, down=bool(ev.value)))
            else:
                if self.on_key:
                    self.on_key(KeyEvent(code=ev.code, down=bool(ev.value)))
            return 1
        if ev.type == ecodes.EV_REL:
            if ev.code == ecodes.REL_X:
                if self.on_motion:
                    self.on_motion(MouseMotion(dx=ev.value, dy=0))
                return 1
            if ev.code == ecodes.REL_Y:
                if self.on_motion:
                    self.on_motion(MouseMotion(dx=0, dy=ev.value))
                return 1
            # REL_WHEEL only (hi-res wheels also send REL_WHEEL_HI_RES; using
            # both would double-count).
            if ev.code == ecodes.REL_WHEEL:
                if self.on_wheel:
                    self.on_wheel(MouseWheel(delta=ev.value))
                return 1
            return 0
        if ev.type == ecodes.EV_ABS:
            # Touchpad/absolute devices report ABSOLUTE coords; convert to
            # deltas by diffing against the previous sample for this device.
            if ev.code in (ecodes.ABS_X, ecodes.ABS_Y):
                last = self._abs_last.setdefault(dev.fd, {})
                prev = last.get(ev.code)
                last[ev.code] = ev.value
                if prev is None:
                    return 0  # first sample: just establish the baseline
                delta = ev.value - prev
                if delta == 0:
                    return 0
                if self.on_motion:
                    self.on_motion(MouseMotion(
                        dx=delta if ev.code == ecodes.ABS_X else 0,
                        dy=delta if ev.code == ecodes.ABS_Y else 0,
                    ))
                return 1
            return 0
        return 0

    def close(self) -> None:
        for d in list(self.keyboards) + list(self.mice):
            try:
                d.close()
            except OSError:
                pass
        self._fds.clear()
