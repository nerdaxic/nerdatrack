"""Quaternion + pose model tests."""

import math

from nerdatrack import pose


def _norm(q):
    return math.sqrt(sum(c * c for c in q))


def test_identity_norm():
    assert _norm(pose.IDENTITY) == 1.0


def test_quat_from_axis_angle_identity_at_zero():
    q = pose.quat_from_axis_angle((0, 1, 0), 0.0)
    assert q == (0.0, 0.0, 0.0, 1.0)


def test_quat_from_axis_angle_half_turn():
    # 180 deg about Y -> (0, 1, 0, 0)
    q = pose.quat_from_axis_angle((0, 1, 0), math.pi)
    assert abs(q[1] - 1.0) < 1e-9
    assert abs(q[3]) < 1e-9
    assert abs(_norm(q) - 1.0) < 1e-9


def test_quat_mul_identity():
    a = (0.1, 0.2, 0.3, 0.9)
    r = pose.quat_mul(a, pose.IDENTITY)
    for x, y in zip(r, a):
        assert abs(x - y) < 1e-9


def test_default_press_quats_are_unit():
    for finger in pose.FINGER_BONES:
        for bone, q in pose.default_press_quats(finger).items():
            assert abs(_norm(q) - 1.0) < 1e-6, (finger, bone)


def test_hand_pose_default_bone_quat_rest_is_identity():
    hp = pose.HandPose.default()
    q = hp.bone_quat("LeftIndexProximal", "left_index", pressed=False)
    assert q == pose.IDENTITY


def test_hand_pose_pressed_differs_from_rest():
    hp = pose.HandPose.default()
    bone = "LeftIndexProximal"
    rest = hp.bone_quat(bone, "left_index", pressed=False)
    pressed = hp.bone_quat(bone, "left_index", pressed=True)
    # pressing should rotate the bone away from rest
    assert rest != pressed
    assert abs(_norm(pressed) - 1.0) < 1e-6


def test_all_bones_cover_every_finger():
    # every finger has 3 bones and they are all in ALL_BONES
    for finger, bones in pose.FINGER_BONES.items():
        assert len(bones) == 3
        for b in bones:
            assert b in pose.ALL_BONES


def test_calibration_roundtrip(tmp_path):
    hp = pose.HandPose.default()
    hp.rest["LeftIndexProximal"] = (0.0, 0.5, 0.0, 0.866)
    p = tmp_path / "calib.json"
    hp.save_rest_to(p)
    hp2 = pose.HandPose.default()
    hp2.load_rest_from(p)
    assert hp2.rest["LeftIndexProximal"] == (0.0, 0.5, 0.0, 0.866)


def test_slerp_endpoints():
    a = (0.0, 0.0, 0.0, 1.0)
    b = (0.0, 1.0, 0.0, 0.0)
    assert pose.quat_slerp(a, b, 0.0) == a
    assert pose.quat_slerp(a, b, 1.0) == b
    mid = pose.quat_slerp(a, b, 0.5)
    assert abs(_norm(mid) - 1.0) < 1e-6
