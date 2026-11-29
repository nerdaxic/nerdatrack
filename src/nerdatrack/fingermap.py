"""Keyboard layout -> finger mapping.

The core insight: *which finger* reaches a key is a property of the key's
**physical position** on the board, not the character printed on it. Linux
evdev reports the physical key code (a US/ANSI-centric numbering), so a single
table keyed by evdev code gives the right finger for most layouts without any
layout translation.

The layout selector therefore serves two purposes:
  1. Pick the *physical* variant (ANSI vs ISO vs 60%) so board-specific keys
     (extra ISO keys, different backslash position, numpad presence) resolve
     correctly.
  2. Allow per-key overrides so the default assignment of ambiguous keys
     (the index-finger shared keys Y/H/N/B) can be tuned to the user's habit.

Finger naming
-------------
    left_pinky  left_ring  left_middle  left_index  left_thumb
    right_index right_middle right_ring right_pinky right_thumb
    none        (no finger / key not mapped)

The split below is position-based: the dividing line runs down the center gap
(between G/H on the home row, T/Y top row, B/N bottom row). Keys exactly on a
shared line are assigned to one side by default and are trivially overridable.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --- evdev key codes (linux/input-event-codes.h) -----------------------------
ESC = 1
K1, K2, K3, K4, K5, K6, K7, K8, K9, K0 = 2, 3, 4, 5, 6, 7, 8, 9, 10, 11
MINUS, EQUAL = 12, 13
BACKSPACE, TAB = 14, 15
Q, W, E, R, T, Y, U, I, O, P = 16, 17, 18, 19, 20, 21, 22, 23, 24, 25
LEFTBRACE, RIGHTBRACE = 26, 27
ENTER, LEFTCTRL = 28, 29
A, S, D, F, G, H, J, K, L = 30, 31, 32, 33, 34, 35, 36, 37, 38
SEMICOLON, APOSTROPHE, GRAVE = 39, 40, 41
LEFTSHIFT = 42
KEY_102ND = 86
KEY_UP, KEY_LEFT, KEY_RIGHT, KEY_DOWN = 103, 105, 106, 108
ARROW_KEYS = frozenset({KEY_UP, KEY_LEFT, KEY_RIGHT, KEY_DOWN})  # ISO <> key next to left Shift (Nordic/German boards)
BACKSLASH = 43
Z, X, C, V, B, N, M = 44, 45, 46, 47, 48, 49, 50
COMMA, PERIOD, SLASH = 51, 52, 53
RIGHTSHIFT = 54
LEFTALT = 56
SPACE = 57
CAPSLOCK = 58
SCROLLLOCK = 70
RIGHTCTRL = 97
KP_ENTER = 96
# numpad
NUMLOCK, KP_SLASH, KP_ASTERISK, KP_MINUS, KP_PLUS = 69, 98, 55, 74, 78
KP7, KP8, KP9, KP4, KP5, KP6, KP1, KP2, KP3, KP0, KP_DOT = 71, 72, 73, 75, 76, 77, 79, 80, 81, 82, 83
NUMPAD_KEYS = frozenset({NUMLOCK, KP_SLASH, KP_ASTERISK, KP_MINUS, KP_PLUS, KP_ENTER,
                         KP7, KP8, KP9, KP4, KP5, KP6, KP1, KP2, KP3, KP0, KP_DOT})
MENU = 127
LEFTMETA = 125
RIGHTMETA = 126

# --- fingers -----------------------------------------------------------------
LEFT_PINKY = "left_pinky"
LEFT_RING = "left_ring"
LEFT_MIDDLE = "left_middle"
LEFT_INDEX = "left_index"
LEFT_THUMB = "left_thumb"
RIGHT_INDEX = "right_index"
RIGHT_MIDDLE = "right_middle"
RIGHT_RING = "right_ring"
RIGHT_PINKY = "right_pinky"
RIGHT_THUMB = "right_thumb"
NONE = "none"

FINGERS = (
    LEFT_PINKY,
    LEFT_RING,
    LEFT_MIDDLE,
    LEFT_INDEX,
    LEFT_THUMB,
    RIGHT_INDEX,
    RIGHT_MIDDLE,
    RIGHT_RING,
    RIGHT_PINKY,
    RIGHT_THUMB,
)

HANDS = {
    LEFT_PINKY: "left",
    LEFT_RING: "left",
    LEFT_MIDDLE: "left",
    LEFT_INDEX: "left",
    LEFT_THUMB: "left",
    RIGHT_INDEX: "right",
    RIGHT_MIDDLE: "right",
    RIGHT_RING: "right",
    RIGHT_PINKY: "right",
    RIGHT_THUMB: "right",
}

# --- US-ANSI QWERTY default table --------------------------------------------
_US_ANSI: dict[int, str] = {
    # left pinky
    Q: LEFT_PINKY,
    A: LEFT_PINKY,
    Z: LEFT_PINKY,
    GRAVE: LEFT_PINKY,
    TAB: LEFT_PINKY,
    CAPSLOCK: LEFT_PINKY,
    LEFTSHIFT: LEFT_PINKY,
    LEFTCTRL: LEFT_PINKY,
    LEFTMETA: LEFT_PINKY,
    K1: LEFT_PINKY,
    K2: LEFT_PINKY,
    # left ring
    W: LEFT_RING,
    S: LEFT_RING,
    X: LEFT_RING,
    K3: LEFT_RING,
    K4: LEFT_RING,
    # left middle
    E: LEFT_MIDDLE,
    D: LEFT_MIDDLE,
    C: LEFT_MIDDLE,
    K5: LEFT_MIDDLE,
    K6: LEFT_MIDDLE,
    # left index (center-gap split: R T / F G / V B)
    R: LEFT_INDEX,
    T: LEFT_INDEX,
    F: LEFT_INDEX,
    G: LEFT_INDEX,
    V: LEFT_INDEX,
    B: LEFT_INDEX,
    K7: LEFT_INDEX,
    K8: LEFT_INDEX,
    # left thumb
    SPACE: LEFT_THUMB,
    # right index (center-gap split: Y U / H J / N M)
    Y: RIGHT_INDEX,
    U: RIGHT_INDEX,
    H: RIGHT_INDEX,
    J: RIGHT_INDEX,
    N: RIGHT_INDEX,
    M: RIGHT_INDEX,
    K9: RIGHT_INDEX,
    K0: RIGHT_INDEX,
    # right middle
    I: RIGHT_MIDDLE,
    K: RIGHT_MIDDLE,
    COMMA: RIGHT_MIDDLE,
    # right ring
    O: RIGHT_RING,
    L: RIGHT_RING,
    PERIOD: RIGHT_RING,
    # right pinky
    P: RIGHT_PINKY,
    SEMICOLON: RIGHT_PINKY,
    SLASH: RIGHT_PINKY,
    APOSTROPHE: RIGHT_PINKY,
    LEFTBRACE: RIGHT_PINKY,
    RIGHTBRACE: RIGHT_PINKY,
    BACKSLASH: RIGHT_PINKY,
    ENTER: RIGHT_PINKY,
    KEY_102ND: LEFT_PINKY,
    # arrows (author's grip): left = index, up/down = middle, right = ring
    KEY_LEFT: RIGHT_INDEX, KEY_UP: RIGHT_MIDDLE, KEY_DOWN: RIGHT_MIDDLE,
    KEY_RIGHT: RIGHT_RING,
    # numpad: one column per finger, 0 on the thumb
    NUMLOCK: RIGHT_INDEX, KP7: RIGHT_INDEX, KP4: RIGHT_INDEX, KP1: RIGHT_INDEX,
    KP_SLASH: RIGHT_MIDDLE, KP8: RIGHT_MIDDLE, KP5: RIGHT_MIDDLE, KP2: RIGHT_MIDDLE,
    KP_ASTERISK: RIGHT_RING, KP9: RIGHT_RING, KP6: RIGHT_RING, KP3: RIGHT_RING, KP_DOT: RIGHT_RING,
    KP_MINUS: RIGHT_PINKY, KP_PLUS: RIGHT_PINKY, KP_ENTER: RIGHT_PINKY,
    KP0: RIGHT_THUMB,
    RIGHTSHIFT: RIGHT_PINKY,
    RIGHTCTRL: RIGHT_PINKY,
    RIGHTMETA: RIGHT_PINKY,
    MINUS: RIGHT_PINKY,
    EQUAL: RIGHT_PINKY,
}

# --- physical key positions ---------------------------------------------------
# Key centres in key units (1 u = 19.05 mm) on a full-size board: x from the
# left edge of the main block, y = rows relative to the home row (+ = away
# from the user). Used for "reach": the hand drifts toward the pressed key.
KEY_UNIT_MM = 19.05


def _row(y: float, start: float, keys, widths=None) -> dict:
    out, x = {}, start
    for i, k in enumerate(keys):
        w = widths[i] if widths else 1.0
        if k is not None:
            out[k] = (x + w / 2.0, y)
        x += w
    return out


KEY_POS: dict[int, tuple[float, float]] = {}
KEY_POS.update(_row(2.0, 0.0, [GRAVE, K1, K2, K3, K4, K5, K6, K7, K8, K9, K0, MINUS, EQUAL, BACKSPACE],
                    [1] * 13 + [2]))
KEY_POS.update(_row(1.0, 0.0, [TAB, Q, W, E, R, T, Y, U, I, O, P, LEFTBRACE, RIGHTBRACE, BACKSLASH],
                    [1.5] + [1] * 12 + [1.5]))
KEY_POS.update(_row(0.0, 0.0, [CAPSLOCK, A, S, D, F, G, H, J, K, L, SEMICOLON, APOSTROPHE, ENTER],
                    [1.75] + [1] * 11 + [2.25]))
KEY_POS.update(_row(-1.0, 0.0, [LEFTSHIFT, Z, X, C, V, B, N, M, COMMA, PERIOD, SLASH, RIGHTSHIFT],
                    [2.25] + [1] * 10 + [2.75]))
KEY_POS.update(_row(-2.0, 0.0, [LEFTCTRL, LEFTMETA, LEFTALT, SPACE, None, RIGHTMETA, MENU, RIGHTCTRL],
                    [1.25, 1.25, 1.25, 6.25, 1.25, 1.25, 1.25, 1.25]))
KEY_POS[KEY_102ND] = (1.25 + 0.5, -1.0)          # ISO: short left shift + <>
# numpad block: starts after main (15 u) + nav cluster (3 u) + two gaps
_NP = 18.5
KEY_POS.update(_row(2.0, _NP, [NUMLOCK, KP_SLASH, KP_ASTERISK, KP_MINUS]))
KEY_POS.update(_row(1.0, _NP, [KP7, KP8, KP9]))
KEY_POS.update(_row(0.0, _NP, [KP4, KP5, KP6]))
KEY_POS.update(_row(-1.0, _NP, [KP1, KP2, KP3]))
KEY_POS[KP_PLUS] = (_NP + 3.5, 0.5)
KEY_POS[KP_ENTER] = (_NP + 3.5, -1.5)
KEY_POS[KP0] = (_NP + 1.0, -2.0)
# arrow cluster (between main block and numpad)
KEY_POS[KEY_LEFT] = (15.75, -2.0)
KEY_POS[KEY_DOWN] = (16.75, -2.0)
KEY_POS[KEY_RIGHT] = (17.75, -2.0)
KEY_POS[KEY_UP] = (16.75, -1.0)
KEY_POS[KP_DOT] = (_NP + 2.5, -2.0)

# Where each finger rests (touch-typing home), per zone.
FINGER_HOME_KEY = {
    "keyboard": {"left_pinky": A, "left_ring": S, "left_middle": D, "left_index": F,
                 "right_index": J, "right_middle": K, "right_ring": L,
                 "right_pinky": SEMICOLON},
    "arrows": {"right_index": KEY_LEFT, "right_middle": KEY_DOWN,
               "right_ring": KEY_RIGHT},
    "numpad": {"right_index": KP4, "right_middle": KP5, "right_ring": KP6,
               "right_pinky": KP_PLUS},
}


def reach_mm(code: int, finger: str, zone: str = "keyboard") -> tuple[float, float] | None:
    """Offset (x right, y away; mm) from the finger's home key to ``code``.

    None for keys without a known position or fingers without a home
    (thumbs: the space bar is under them already).
    """
    home = FINGER_HOME_KEY.get(zone, {}).get(finger)
    if home is None or code not in KEY_POS:
        return None
    kx, ky = KEY_POS[code]
    hx, hy = KEY_POS[home]
    return ((kx - hx) * KEY_UNIT_MM, (ky - hy) * KEY_UNIT_MM)


# Human-readable labels for the UI / debug output.
_KEY_LABELS: dict[int, str] = {
    ESC: "Esc",
    K1: "1", K2: "2", K3: "3", K4: "4", K5: "5",
    K6: "6", K7: "7", K8: "8", K9: "9", K0: "0",
    MINUS: "-", EQUAL: "=", BACKSPACE: "Bksp", TAB: "Tab",
    Q: "Q", W: "W", E: "E", R: "R", T: "T",
    Y: "Y", U: "U", I: "I", O: "O", P: "P",
    LEFTBRACE: "[", RIGHTBRACE: "]", ENTER: "Enter", LEFTCTRL: "L-Ctrl",
    A: "A", S: "S", D: "D", F: "F", G: "G",
    H: "H", J: "J", K: "K", L: "L",
    SEMICOLON: ";", APOSTROPHE: "'", GRAVE: "`", LEFTSHIFT: "L-Shift",
    BACKSLASH: "\\", Z: "Z", X: "X", C: "C", V: "V",
    B: "B", N: "N", M: "M", COMMA: ",", PERIOD: ".",
    SLASH: "/", RIGHTSHIFT: "R-Shift", LEFTALT: "L-Alt", SPACE: "Space",
    CAPSLOCK: "Caps", SCROLLLOCK: "Scroll", RIGHTCTRL: "R-Ctrl",
    KP_ENTER: "Kp-Enter", MENU: "Menu", LEFTMETA: "L-Meta", RIGHTMETA: "R-Meta",
}


def key_label(code: int) -> str:
    return _KEY_LABELS.get(code, f"KEY_{code}")


@dataclass
class Layout:
    """A keyboard layout: a physical-variant name plus a code->finger table.

    ``overrides`` wins over ``table`` so a user can remap individual keys
    (e.g. their personal habit for the shared index keys) without forking the
    whole table.
    """

    name: str
    description: str
    table: dict[int, str] = field(default_factory=dict)
    overrides: dict[int, str] = field(default_factory=dict)

    def finger_for(self, code: int) -> str:
        if code in self.overrides:
            return self.overrides[code]
        return self.table.get(code, NONE)


# Layout registry. Add ISO/60% variants here as they get data.
LAYOUTS: dict[str, Layout] = {
    "us-ansi": Layout(
        name="us-ansi",
        description="US / ANSI QWERTY (87-104 key). Default.",
        table=dict(_US_ANSI),
    ),
}

# Back-compat / convenience.
US_ANSI = LAYOUTS["us-ansi"]


def get_layout(name: str) -> Layout:
    try:
        return LAYOUTS[name]
    except KeyError:
        known = ", ".join(sorted(LAYOUTS))
        raise KeyError(f"unknown keyboard layout {name!r}; known: {known}") from None


def available_layouts() -> list[str]:
    return sorted(LAYOUTS)
