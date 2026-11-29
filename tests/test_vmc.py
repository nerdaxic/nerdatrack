"""Round-trip tests for the hand-rolled OSC/VMC encoder.

Includes a minimal independent OSC decoder so we verify the *wire bytes*, not
just that our encoder and decoder agree with each other.
"""

import struct

from nerdatrack import vmc


# --- minimal OSC decoder (independent of the encoder) ------------------------
def _unpad(b: bytes, pos: int, length: int) -> tuple[bytes, int]:
    return b[pos:pos + length], pos + ((length + 3) & ~3)


def decode_osc_message(b: bytes) -> tuple[str, list]:
    assert b[:1] != b"#", "expected a message, got a bundle"
    # address string
    nul = b.index(b"\x00")
    addr = b[:nul].decode("utf-8")
    pos = ((nul + 1 + 3) & ~3)
    # type tag string
    nul2 = b.index(b"\x00", pos)
    tags = b[pos:nul2].decode("ascii")
    assert tags.startswith(",")
    pos = ((nul2 + 1 + 3) & ~3)
    args = []
    for t in tags[1:]:
        if t == "f":
            args.append(struct.unpack(">f", b[pos:pos + 4])[0])
            pos += 4
        elif t == "i":
            args.append(struct.unpack(">i", b[pos:pos + 4])[0])
            pos += 4
        elif t == "s":
            nul = b.index(b"\x00", pos)
            args.append(b[pos:nul].decode("utf-8"))
            pos = ((nul + 1 + 3) & ~3)
        else:
            raise AssertionError(f"unsupported tag {t}")
    return addr, args


def decode_bundle(b: bytes) -> list[tuple[str, list]]:
    assert b.startswith(b"#bundle"), f"not a bundle: {b[:8]!r}"
    pos = 8
    pos += 8  # 64-bit OSC timestamp (two uint32)
    msgs = []
    while pos < len(b):
        length = struct.unpack(">I", b[pos:pos + 4])[0]
        pos += 4
        body, pos = _unpad(b, pos, length)
        msgs.append(decode_osc_message(body))
    return msgs


# --- tests -------------------------------------------------------------------
def test_bone_pos_message_roundtrip():
    q = (0.1, -0.2, 0.3, 0.9)
    m = vmc.bone_pos_message("LeftIndexProximal", q)
    addr, args = decode_osc_message(m)
    assert addr == vmc.BONE_POS
    assert args[0] == "LeftIndexProximal"
    px, py, pz, qx, qy, qz, qw = args[1:]
    assert (px, py, pz) == (0.0, 0.0, 0.0)
    assert abs(qx - 0.1) < 1e-6
    assert abs(qy - (-0.2)) < 1e-6
    assert abs(qz - 0.3) < 1e-6
    assert abs(qw - 0.9) < 1e-6


def test_bone_pos_message_with_position():
    m = vmc.bone_pos_message("LeftHand", (0, 0, 0, 1), pos=(0.5, -0.25, 0.0))
    addr, args = decode_osc_message(m)
    assert addr == vmc.BONE_POS
    assert args[0] == "LeftHand"
    assert args[1] == 0.5
    assert abs(args[2] - (-0.25)) < 1e-6


def test_build_frame_single_bundle_under_mtu():
    bones = {f"Bone{i}": ((0, 0, 0, 1)) for i in range(24)}
    dgrams = vmc.build_frame(bones)
    for d in dgrams:
        assert len(d) <= vmc._MAX_DATAGRAM
        msgs = decode_bundle(d)
        assert all(addr == vmc.BONE_POS for addr, _ in msgs)
    total = sum(len(decode_bundle(d)) for d in dgrams)
    assert total == 24  # every bone present exactly once across datagrams


def test_build_frame_accepts_pos_and_quat():
    bones = {"LeftHand": ((0.1, 0.2, 0.3), (0, 0, 0, 1))}
    dgrams = vmc.build_frame(bones)
    msgs = decode_bundle(dgrams[0])
    addr, args = msgs[0]
    assert addr == vmc.BONE_POS
    assert args[0] == "LeftHand"
    assert abs(args[1] - 0.1) < 1e-6
    assert abs(args[2] - 0.2) < 1e-6
    assert abs(args[3] - 0.3) < 1e-6


def test_build_frame_splits_when_large():
    # Force many bones so a single bundle would exceed the datagram limit.
    bones = {f"Bone{i:03d}": ((0, 0, 0, 1)) for i in range(400)}
    dgrams = vmc.build_frame(bones)
    assert len(dgrams) > 1
    for d in dgrams:
        assert len(d) <= vmc._MAX_DATAGRAM


def test_ok_message():
    addr, args = decode_osc_message(vmc.ok_message(1))
    assert addr == vmc.OK
    assert args == [1]
