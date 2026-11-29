"""Live tuner: sliders edit the running tracker; save round-trips via desk.toml."""

import json
import urllib.request

from nerdatrack.config import Config
from nerdatrack.main import Tracker
from nerdatrack.tuner import SLIDERS, Tuner, serve


def _tracker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NERDATRACK_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = Config.load()
    return Tracker(cfg), cfg


def test_every_slider_reads_and_writes(tmp_path, monkeypatch):
    tr, cfg = _tracker(tmp_path, monkeypatch)
    tu = Tuner(tr, cfg.desk_toml())
    for key, _l, lo, hi, _s, _g in SLIDERS:
        v = (lo + hi) / 2
        tu.set(key, v)
        assert abs(tu.get(key) - v) < 1e-9, key


def test_slider_moves_live_frame(tmp_path, monkeypatch):
    tr, cfg = _tracker(tmp_path, monkeypatch)
    tu = Tuner(tr, cfg.desk_toml())
    tu.hands_home()
    for _ in range(40):
        tr.frame()
    before = tr.frame()[0]["LeftUpperArm"][1]
    tu.set("left_hand_x", tr.desk.left_hand_x - 120)
    for _ in range(40):
        tr.frame()
    after = tr.frame()[0]["LeftUpperArm"][1]
    assert max(abs(a - b) for a, b in zip(before, after)) > 0.01
    tu.set("origin_z", 0.9)
    assert abs(tr.frame()[1][cfg.desk_tracker_name][0][2] - 0.9) < 1e-6


def test_save_roundtrips_through_config_load(tmp_path, monkeypatch):
    tr, cfg = _tracker(tmp_path, monkeypatch)
    tu = Tuner(tr, cfg.desk_toml())
    tu.set("keyboard_tilt_deg", 9.25)
    tu.set("left_shoulder.2", 400)
    tu.set("cfg:desk_left_hand_rot.0", -12.5)
    tu.set("origin_y", 0.71)
    tu.save()
    cfg2 = Config.load()
    assert cfg2.desk_keyboard_tilt_deg == 9.25
    assert cfg2.desk_left_shoulder[2] == 400
    assert cfg2.desk_left_hand_rot[0] == -12.5
    assert cfg2.desk_origin_y == 0.71


def test_http_endpoints(tmp_path, monkeypatch):
    tr, cfg = _tracker(tmp_path, monkeypatch)
    tu = Tuner(tr, cfg.desk_toml())
    srv = serve(tu, port=0)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert b"NerdaTrack desk tuner" in urllib.request.urlopen(base + "/").read()
        st = json.load(urllib.request.urlopen(base + "/state"))
        assert len(st["sliders"]) == len(SLIDERS)
        req = urllib.request.Request(base + "/set", data=json.dumps({"wrist_z": 77}).encode(),
                                     method="POST")
        assert json.load(urllib.request.urlopen(req))["ok"]
        assert tr.desk.wrist_z == 77
    finally:
        srv.shutdown()
