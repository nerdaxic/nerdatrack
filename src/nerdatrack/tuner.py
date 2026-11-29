"""Live desk tuner: a tiny local web page with sliders.

``nerdatrack --ui`` starts this next to the tracking loop. Every slider
change edits the running DeskModel / Config in place, so the very next VMC
frame (≤ 1/fps later) shows it on the avatar. "Save" writes the tuned values
to ``desk.toml`` next to the config; ``Config.load`` merges that file over
the ``[desk]`` section on the next start.

Stdlib only (http.server in a daemon thread). Binds to 127.0.0.1 by default:
there is no auth, so don't expose it to the network.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# (key, label, min, max, step, group). Keys: DeskModel attribute, optionally
# ".i" for a tuple element; "cfg:" prefix = a Config list (hand rotations).
SLIDERS = [
    ("origin_x", "Desk X (avatar m)", -1.0, 1.0, 0.005, "Desk in avatar space"),
    ("origin_y", "Desk height (m)", 0.0, 1.5, 0.005, "Desk in avatar space"),
    ("origin_z", "Desk distance (m)", -1.0, 1.5, 0.005, "Desk in avatar space"),
    ("yaw_deg", "Desk yaw (deg)", -90, 90, 0.5, "Desk in avatar space"),
    ("scale", "Scale", 0.3, 2.0, 0.01, "Desk in avatar space"),
    ("keyboard_x", "Keyboard X (mm)", -300, 300, 1, "Keyboard & mouse"),
    ("keyboard_y", "Keyboard Y (mm)", -300, 300, 1, "Keyboard & mouse"),
    ("keyboard_tilt_deg", "Keyboard tilt (deg)", 0, 20, 0.1, "Keyboard & mouse"),
    ("keyboard_w", "Keyboard width (mm)", 250, 500, 1, "Keyboard & mouse"),
    ("keyboard_d", "Keyboard depth (mm)", 80, 200, 1, "Keyboard & mouse"),
    ("mouse_x", "Mousepad X (mm)", 0, 700, 1, "Keyboard & mouse"),
    ("mouse_y", "Mousepad Y (mm)", -300, 300, 1, "Keyboard & mouse"),
    ("left_hand_x", "Left wrist X (mm)", -400, 100, 1, "Hand homes"),
    ("left_hand_y", "Left wrist Y (mm)", -300, 150, 1, "Hand homes"),
    ("right_hand_x", "Right wrist X (mm)", -100, 400, 1, "Hand homes"),
    ("right_hand_y", "Right wrist Y (mm)", -300, 150, 1, "Hand homes"),
    ("wrist_z", "Wrist height (mm)", -50, 200, 1, "Hand homes"),
    ("mouse_wrist_back", "Wrist behind mouse (mm)", 0, 200, 1, "Hand homes"),
    ("numpad_hand_x", "Numpad wrist X (mm)", 0, 350, 1, "Hand homes"),
    ("numpad_hand_y", "Numpad wrist Y (mm)", -300, 150, 1, "Hand homes"),
    ("move_ms", "Move time (ms)", 30, 600, 5, "Hand travel"),
    ("move_ms_per_100mm", "Extra ms per 100 mm", 0, 300, 5, "Hand travel"),
    ("lift_mm", "Lift over keys (mm)", 0, 120, 1, "Hand travel"),
    ("reach", "Wrist follows fingers (0-1)", 0, 1, 0.01, "Typing motion"),
    ("reach_max_mm", "Max wrist drift (mm)", 0, 120, 1, "Typing motion"),
    ("key_dip_mm", "Wrist dip per key (mm)", 0, 20, 0.5, "Typing motion"),
    ("reach_in_ms", "Reach speed (ms)", 10, 300, 5, "Typing motion"),
    ("reach_out_ms", "Relax speed (ms)", 30, 1000, 5, "Typing motion"),
    ("reach_return_ms", "Return home after idle (ms, 0 = stay)", 0, 5000, 50, "Typing motion"),
    ("wrist_follow", "Wrist in line with forearm (0-1)", 0, 1, 0.01, "Wrist"),
    ("wrist_roll_deg", "Thumbs-up roll (deg)", -40, 40, 0.5, "Wrist"),
    ("reach_yaw", "Turn toward reach (deg/mm)", 0, 1.5, 0.01, "Wrist"),
    ("thumb_tuck_deg", "Thumb tuck (deg)", -80, 80, 0.5, "Thumbs"),
    ("thumb_tuck_far_mm", "Tuck starts at gap (mm)", 50, 400, 1, "Thumbs"),
    ("thumb_tuck_near_mm", "Full tuck at gap (mm)", 0, 300, 1, "Thumbs"),
    ("arrows_hand_x", "Arrows wrist X (mm)", 0, 350, 1, "Hand homes"),
    ("arrows_hand_y", "Arrows wrist Y (mm)", -300, 150, 1, "Hand homes"),
    ("mouse_grip", "Grip curl (0-1.5)", 0, 1.5, 0.01, "Mouse hand"),
    ("mouse_roll_deg", "Hand roll on mouse (deg)", -45, 45, 0.5, "Mouse hand"),
    ("mouse_gain", "Mouse travel (x)", 0.2, 6.0, 0.05, "Mouse hand"),
    ("wrist_range_x", "Wrist-only range sideways (mm)", 0, 150, 1, "Mouse hand"),
    ("wrist_range_y", "Wrist-only range fwd/back (mm)", 0, 100, 1, "Mouse hand"),
    ("typing_curl", "Finger arch on keyboard (0-2)", 0, 2, 0.01, "Wrist"),
    ("click_depth", "Click depth (0-1)", 0, 1, 0.01, "Mouse hand"),
    ("wheel_depth", "Wheel flick depth (0-1)", 0, 1, 0.01, "Mouse hand"),
    ("wheel_ms", "Wheel flick time (ms)", 30, 400, 5, "Mouse hand"),
    ("cfg:desk_left_hand_rot.0", "Left hand pitch (deg)", -60, 60, 0.5, "Hand rotation"),
    ("cfg:desk_left_hand_rot.1", "Left hand yaw (deg)", -60, 60, 0.5, "Hand rotation"),
    ("cfg:desk_left_hand_rot.2", "Left hand roll (deg)", -60, 60, 0.5, "Hand rotation"),
    ("cfg:desk_right_hand_rot.0", "Right hand pitch (deg)", -60, 60, 0.5, "Hand rotation"),
    ("cfg:desk_right_hand_rot.1", "Right hand yaw (deg)", -60, 60, 0.5, "Hand rotation"),
    ("cfg:desk_right_hand_rot.2", "Right hand roll (deg)", -60, 60, 0.5, "Hand rotation"),
    ("body_pitch_deg", "Body lean fix (deg, + = tip forward)", -45, 45, 0.5, "Arms (mm)"),
    ("max_reach", "Max arm stretch (0 = off)", 0.0, 1.0, 0.005, "Arms (mm)"),
    ("left_shoulder.0", "Left shoulder X", -500, 200, 1, "Arms (mm)"),
    ("left_shoulder.1", "Left shoulder Y", -800, 0, 1, "Arms (mm)"),
    ("left_shoulder.2", "Left shoulder Z", 0, 700, 1, "Arms (mm)"),
    ("right_shoulder.0", "Right shoulder X", -200, 500, 1, "Arms (mm)"),
    ("right_shoulder.1", "Right shoulder Y", -800, 0, 1, "Arms (mm)"),
    ("right_shoulder.2", "Right shoulder Z", 0, 700, 1, "Arms (mm)"),
    ("upper_arm_len", "Upper arm length", 150, 450, 1, "Arms (mm)"),
    ("forearm_len", "Forearm length", 150, 450, 1, "Arms (mm)"),
    ("left_elbow_pole.0", "Left elbow out", -1.5, 1.5, 0.01, "Elbows"),
    ("left_elbow_pole.2", "Left elbow down", -1.5, 1.5, 0.01, "Elbows"),
    ("right_elbow_pole.0", "Right elbow out", -1.5, 1.5, 0.01, "Elbows"),
    ("right_elbow_pole.2", "Right elbow down", -1.5, 1.5, 0.01, "Elbows"),
]

TRANSFORM_KEYS = {"origin_x", "origin_y", "origin_z", "yaw_deg", "scale", "mirror_x"}


def _split(key: str):
    idx = None
    if "." in key:
        key, i = key.rsplit(".", 1)
        idx = int(i)
    return key, idx


class Tuner:
    """Reads/writes live tracker parameters by slider key."""

    def __init__(self, tracker, save_path: Path):
        self.tracker = tracker
        self.save_path = Path(save_path)
        self.lock = threading.Lock()

    def _target(self, key: str):
        if key.startswith("cfg:"):
            return self.tracker.cfg, key[4:]
        return self.tracker.desk, key

    def get(self, key: str) -> float:
        obj, k = self._target(key)
        name, idx = _split(k)
        v = getattr(obj, name)
        return float(v[idx] if idx is not None else v)

    def set(self, key: str, value: float) -> None:
        if key not in {s[0] for s in SLIDERS}:
            raise KeyError(key)
        obj, k = self._target(key)
        name, idx = _split(k)
        with self.lock:
            if idx is None:
                setattr(obj, name, float(value))
            else:
                cur = list(getattr(obj, name))
                cur[idx] = float(value)
                old = getattr(obj, name)
                setattr(obj, name, tuple(cur) if isinstance(old, tuple) else cur)
            self._refresh_homes()
            if hasattr(self.tracker, "touch"):
                self.tracker.touch()        # tuning counts as activity: keep sending

    def _refresh_homes(self) -> None:
        """Re-aim hands that are resting at a home so slider moves show live."""
        h, m = self.tracker.hands, self.tracker.desk
        h.target["left"] = (m.left_hand_x, m.left_hand_y)
        if h.right_on_mouse:
            h.target["right"] = h._mouse_wrist()
        else:
            h.target["right"] = h.home_of(h.right_zone)

    def hands_home(self) -> None:
        """Put both hands in the idle typing pose (as after typing)."""
        with self.lock:
            self.tracker.hands.on_key("left_index", True)
            self.tracker.hands.on_key("right_index", True)

    def state(self) -> dict:
        return {
            "sliders": [
                {"key": k, "label": lab, "min": lo, "max": hi, "step": st,
                 "group": g, "value": self.get(k)}
                for k, lab, lo, hi, st, g in SLIDERS
            ],
            "right": "mouse" if self.tracker.hands.right_on_mouse else "keyboard",
            "save_path": str(self.save_path),
        }

    def to_toml(self) -> str:
        d, cfg = self.tracker.desk, self.tracker.cfg
        desk_keys, tr_keys = [], []
        seen = set()
        for k, *_ in SLIDERS:
            name, _idx = _split(k[4:] if k.startswith("cfg:") else k)
            if name in seen:
                continue
            seen.add(name)
            if k.startswith("cfg:"):
                val = getattr(cfg, name)
                name = name[len("desk_"):]
            else:
                val = getattr(d, name)
            (tr_keys if name in TRANSFORM_KEYS else desk_keys).append((name, val))

        def fmt(v):
            if isinstance(v, (list, tuple)):
                return "[" + ", ".join(fmt(x) for x in v) + "]"
            return repr(round(float(v), 4))

        lines = ["# Written by `nerdatrack --ui`. Overrides [desk] in config.toml.",
                 "[desk]"]
        lines += [f"{k} = {fmt(v)}" for k, v in desk_keys]
        lines += ["", "[desk.transform]"]
        lines += [f"{k} = {fmt(v)}" for k, v in tr_keys]
        return "\n".join(lines) + "\n"

    def save(self) -> str:
        text = self.to_toml()
        self.save_path.write_text(text)
        return str(self.save_path)


PAGE = """<!doctype html><html><head><meta charset=utf-8>
<title>NerdaTrack tuner</title><style>
body{font:14px system-ui,sans-serif;background:#111;color:#ddd;margin:0;padding:16px}
h1{font-size:18px;margin:0 0 8px}h2{font-size:14px;color:#f80;margin:18px 0 4px}
.row{display:grid;grid-template-columns:210px 1fr 80px;gap:10px;align-items:center;margin:3px 0}
input[type=range]{width:100%}input[type=number]{width:72px;background:#222;color:#ddd;border:1px solid #444}
button{background:#f80;color:#000;border:0;padding:7px 12px;margin-right:6px;font-weight:600;cursor:pointer}
#msg{margin-left:8px;color:#8c8}.bar{position:sticky;top:0;background:#111;padding:6px 0}
</style></head><body><div class=bar><h1>NerdaTrack desk tuner</h1>
<button onclick="post('/home')">Hands to keyboard (idle pose)</button>
<button onclick="post('/sweep')">Sweep mouse hand (12 s)</button>
<button onclick="post('/save').then(r=>msg('Saved to '+r.path))">Save</button>
<span id=msg></span></div><div id=ui></div><script>
function msg(t){document.getElementById('msg').textContent=t}
function post(u,b){return fetch(u,{method:'POST',body:b?JSON.stringify(b):''}).then(r=>r.json())}
let pending={},timer=null;
function send(k,v){pending[k]=v;if(!timer)timer=setTimeout(()=>{const p=pending;pending={};timer=null;post('/set',p)},30)}
fetch('/state').then(r=>r.json()).then(s=>{const ui=document.getElementById('ui');let g=null;
msg('Right hand on '+s.right+' \u00b7 saves to '+s.save_path);
for(const x of s.sliders){if(x.group!==g){g=x.group;const h=document.createElement('h2');h.textContent=g;ui.appendChild(h)}
const r=document.createElement('div');r.className='row';
r.innerHTML=`<label>${x.label}</label><input type=range min=${x.min} max=${x.max} step=${x.step} value=${x.value}><input type=number step=${x.step} value=${x.value}>`;
const [_,rg,nb]=r.children;rg.oninput=()=>{nb.value=rg.value;send(x.key,+rg.value)};
nb.onchange=()=>{rg.value=nb.value;send(x.key,+nb.value)};ui.appendChild(r)}})
</script></body></html>"""


def serve(tuner: Tuner, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    class H(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # keep the terminal quiet
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                body = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/state":
                self._json(tuner.state())
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            try:
                if self.path == "/set":
                    for k, v in json.loads(raw or b"{}").items():
                        tuner.set(k, float(v))
                    self._json({"ok": True})
                elif self.path == "/home":
                    tuner.hands_home()
                    tuner.tracker.touch()
                    self._json({"ok": True})
                elif self.path == "/sweep":
                    tuner.tracker.start_sweep()
                    self._json({"ok": True})
                elif self.path == "/save":
                    self._json({"ok": True, "path": tuner.save()})
                else:
                    self._json({"error": "not found"}, 404)
            except (KeyError, ValueError, OSError) as e:
                self._json({"error": str(e)}, 400)

    srv = ThreadingHTTPServer((host, port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
