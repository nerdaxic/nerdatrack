"""VMC protocol (OSC over UDP) encoder + sender.

VNyan receives external hand/finger tracking as VMC messages over OSC/UDP.
The only messages NerdaTrack needs are:

    /VMC/Ext/Bone/Pos  <boneName> <px> <py> <pz> <qx> <qy> <qz> <qw>

where ``boneName`` is a Unity ``HumanBodyBones`` string (e.g.
``LeftIndexProximal``) and the floats are the bone's local position +
orientation (position is normally 0 for finger bones; the orientation drives
the finger).

We also send:
    /VMC/Ext/Root/Pos  "root" <px..qw>          (optional, kept for completeness)
    /VMC/Ext/Tra/Pos   <name> <px..qw>          (trackers: the black keyboard
                                                rectangle, linked to a VNyan
                                                prop via tracker mapping)
    /VMC/Ext/OK        <loaded:int>             (handshake ack, optional)

OSC is encoded by hand (the wire format is simple) so the sender has no extra
dependency beyond the standard library. Frames are bundled into a single OSC
bundle (``#bundle``) and sent as one UDP datagram, kept under the MTU.
"""

from __future__ import annotations

import socket
import struct

BONE_POS = "/VMC/Ext/Bone/Pos"
ROOT_POS = "/VMC/Ext/Root/Pos"
OK = "/VMC/Ext/OK"
TRA_POS = "/VMC/Ext/Tra/Pos"

# Keep datagrams safely under the typical 1500-byte MTU.
_MAX_DATAGRAM = 1400


# --- OSC encoding ------------------------------------------------------------
def _pad4(b: bytes) -> bytes:
    pad = (4 - len(b) % 4) % 4
    return b + b"\x00" * pad


def osc_string(s: str) -> bytes:
    return _pad4(s.encode("utf-8") + b"\x00")


def _tag_and_bytes(v):
    if isinstance(v, str):
        return "s", osc_string(v)
    if isinstance(v, bool):  # bool is a subclass of int; handle first
        return "i", struct.pack(">i", 1 if v else 0)
    if isinstance(v, int):
        return "i", struct.pack(">i", v)
    if isinstance(v, float):
        return "f", struct.pack(">f", v)
    raise TypeError(f"unsupported OSC arg type: {type(v)!r}")


def osc_message(address: str, *args) -> bytes:
    tags = [","]
    body = bytearray()
    for a in args:
        t, b = _tag_and_bytes(a)
        tags.append(t)
        body += b
    tag = _pad4("".join(tags).encode("ascii") + b"\x00")
    return osc_string(address) + tag + bytes(body)


def osc_bundle(timestamp: tuple[int, int], *messages: bytes) -> bytes:
    """Wrap OSC messages in a single #bundle. timestamp = (sec, usec).

    Each message is prefixed with its (padded) 4-byte big-endian length, per
    the OSC spec.
    """
    out = _pad4(b"#bundle")
    out += struct.pack(">II", *timestamp)
    for m in messages:
        padded = _pad4(m)
        out += struct.pack(">I", len(padded))
        out += padded
    return out


IMMEDIATE = (0, 0)


# --- VMC frame builder -------------------------------------------------------
def bone_pos_message(bone: str, quat: tuple, pos: tuple = (0.0, 0.0, 0.0)) -> bytes:
    px, py, pz = pos
    qx, qy, qz, qw = quat
    return osc_message(BONE_POS, bone, float(px), float(py), float(pz),
                       float(qx), float(qy), float(qz), float(qw))


def root_pos_message(quat: tuple = (0.0, 0.0, 0.0, 1.0),
                     pos: tuple = (0.0, 0.0, 0.0)) -> bytes:
    px, py, pz = pos
    qx, qy, qz, qw = quat
    return osc_message(ROOT_POS, "root", float(px), float(py), float(pz),
                       float(qx), float(qy), float(qz), float(qw))


def ok_message(loaded: int = 1) -> bytes:
    return osc_message(OK, int(loaded))


def tracker_message(name: str, pos: tuple, quat: tuple) -> bytes:
    """/VMC/Ext/Tra/Pos <name> <px py pz> <qx qy qz qw>

    VMC tracker: VNyan maps named trackers to Tracker slots, which props
    (e.g. the black keyboard rectangle) can be linked to.
    """
    px, py, pz = pos
    qx, qy, qz, qw = quat
    return osc_message(TRA_POS, name, float(px), float(py), float(pz),
                       float(qx), float(qy), float(qz), float(qw))


def build_frame(bone_data: dict[str, tuple],
                timestamp: tuple[int, int] = IMMEDIATE,
                include_root: bool = False,
                trackers: dict[str, tuple] | None = None) -> list[bytes]:
    """Build one or more OSC bundles covering all bones in ``bone_data``.

    ``bone_data`` maps bone name -> ``(position, quaternion)``. A bare
    quaternion tuple ``(x,y,z,w)`` is also accepted and treated as
    ``((0,0,0), quat)``.

    ``trackers`` optionally maps tracker name -> ``(position, quaternion)``
    and is sent as /VMC/Ext/Tra/Pos messages after the bones.

    Splits into multiple datagrams if a single bundle would exceed
    ``_MAX_DATAGRAM``. Returns a list of ready-to-send datagrams.
    """
    messages = []
    for bone, spec in bone_data.items():
        if len(spec) == 4:  # quat only
            pos, quat = (0.0, 0.0, 0.0), spec
        else:               # (pos, quat)
            pos, quat = spec
        messages.append(bone_pos_message(bone, quat, pos))
    for name, (pos, quat) in (trackers or {}).items():
        messages.append(tracker_message(name, pos, quat))
    if include_root:
        messages.insert(0, root_pos_message())

    datagrams: list[bytes] = []
    current: list[bytes] = []
    # bundle = 8 (header) + 8 (timestamp) + sum(4 length-prefix + padded msg)
    current_len = 16
    for m in messages:
        added = 4 + ((len(m) + 3) & ~3)
        if current and current_len + added > _MAX_DATAGRAM:
            datagrams.append(osc_bundle(timestamp, *current))
            current, current_len = [], 16
        current.append(m)
        current_len += added
    if current:
        datagrams.append(osc_bundle(timestamp, *current))
    return datagrams


# --- sender ------------------------------------------------------------------
class VMCClient:
    """Fire-and-forget UDP sender for VMC messages to a VNyan receiver."""

    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send_datagram(self, data: bytes) -> None:
        self._sock.sendto(data, (self.host, self.port))

    def send_frame(self, bone_data: dict[str, tuple],
                   timestamp: tuple[int, int] = IMMEDIATE,
                   include_root: bool = False,
                   trackers: dict[str, tuple] | None = None) -> int:
        n = 0
        for d in build_frame(bone_data, timestamp, include_root, trackers):
            self.send_datagram(d)
            n += 1
        return n

    def send_ok(self) -> None:
        self.send_datagram(ok_message())

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
