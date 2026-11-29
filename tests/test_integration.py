"""End-to-end: key press -> Tracker -> VMC datagram -> decoded off the wire.

No hardware and no evdev needed: we drive the Tracker's input callbacks
directly (exactly what InputCapture._dispatch would call) and listen on a
loopback UDP socket for the VMC output.
"""

import socket
import time

from nerdatrack.config import Config
from nerdatrack.fingermap import R
from nerdatrack.main import Tracker
from nerdatrack.vmc import BONE_POS, TRA_POS, VMCClient


class _Decoder:
    """Bare-minimum OSC bundle/message decoder for received datagrams."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.settimeout(2.0)

    def collect(self, expect_msgs: int) -> list[tuple[str, list]]:
        import struct
        msgs: list[tuple[str, list]] = []
        deadline = time.time() + 2.0
        while len(msgs) < expect_msgs and time.time() < deadline:
            try:
                data, _ = self.sock.recvfrom(65536)
            except socket.timeout:
                break
            assert data.startswith(b"#bundle"), f"not a bundle: {data[:8]!r}"
            pos = 16  # 8 header + 8 timestamp
            while pos < len(data):
                length = struct.unpack(">I", data[pos:pos + 4])[0]
                pos += 4
                body = data[pos:pos + length]
                pos += (length + 3) & ~3
                nul = body.index(b"\x00")
                addr = body[:nul].decode()
                pos2 = ((nul + 1 + 3) & ~3)
                nul2 = body.index(b"\x00", pos2)
                tags = body[pos2:nul2].decode()
                p = ((nul2 + 1 + 3) & ~3)
                args = []
                for t in tags[1:]:
                    if t == "f":
                        args.append(struct.unpack(">f", body[p:p + 4])[0]); p += 4
                    elif t == "i":
                        args.append(struct.unpack(">i", body[p:p + 4])[0]); p += 4
                    elif t == "s":
                        e = body.index(b"\x00", p)
                        args.append(body[p:e].decode()); p = ((e + 1 + 3) & ~3)
                msgs.append((addr, args))
        return msgs

    def close(self):
        self.sock.close()

    def drain(self) -> None:
        """Discard datagrams queued from earlier phases (avoid stale frames)."""
        import socket as _s
        self.sock.settimeout(0.05)
        while True:
            try:
                self.sock.recvfrom(65536)
            except _s.timeout:
                return


def _cfg(port: int) -> Config:
    return Config(
        keyboard_layout="us-ansi",
        host="127.0.0.1",
        port=port,
        fps=60,
        mouse_enabled=False,
    )


def test_keypress_reaches_the_wire():
    dec = _Decoder(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
    try:
        tracker = Tracker(_cfg(dec.port))
        tracker.desk.typing_curl = 0.0      # rest pose = identity for the wire check
        client = VMCClient("127.0.0.1", dec.port)

        # Press R (left index) and let the press amount ramp up.
        from nerdatrack.capture import KeyEvent
        tracker.on_key(KeyEvent(code=R, down=True))
        for _ in range(30):  # ~ enough frames to ramp past 50%
            time.sleep(1 / 60)
            bones, trackers = tracker.frame()
            client.send_frame(bones, trackers=trackers)

        msgs = dec.collect(expect_msgs=len(bones) + len(trackers))
        assert msgs, "no VMC datagram received"
        # The full frame now carries every hand bone + the keyboard tracker;
        # split by address and find the pressed bone.
        by_name: dict[str, list] = {}
        trackers_seen: dict[str, list] = {}
        for addr, args in msgs:
            if addr == BONE_POS:
                by_name.setdefault(args[0], args)
            elif addr == TRA_POS:
                trackers_seen.setdefault(args[0], args)
        assert "LeftIndexProximal" in by_name, \
            f"missing pressed bone; got {sorted(by_name)}"
        assert "nerdatrack_keyboard" in trackers_seen, \
            f"keyboard tracker missing; got {sorted(trackers_seen)}"
        qx, qy, qz, qw = by_name["LeftIndexProximal"][4:8]
        # Pressed finger must differ from the identity rest pose.
        assert (qx, qy, qz, qw) != (0.0, 0.0, 0.0, 1.0)

        # Release R; after enough frames the finger returns to rest.
        tracker.on_key(KeyEvent(code=R, down=False))
        for _ in range(60):
            time.sleep(1 / 60)
            bones, trackers = tracker.frame()
            client.send_frame(bones, trackers=trackers)

        # The finger should have fully relaxed out of the active set.
        assert "left_index" not in tracker._finger_amt, \
            "finger should be back at rest after release"

        # And the bone must still be IN the stream at its rest pose: VMC
        # holds the last received pose per bone, so omitting it would leave
        # the avatar's finger stuck in the pressed pose.
        dec.drain()
        for _ in range(5):  # fresh rest frames after draining the queue
            time.sleep(1 / 60)
            bones, trackers = tracker.frame()
            client.send_frame(bones, trackers=trackers)
        msgs = dec.collect(expect_msgs=len(bones) + len(trackers))
        by_name: dict[str, list] = {}
        for addr, args in msgs:
            if addr == BONE_POS:
                by_name.setdefault(args[0], args)
        assert "LeftIndexProximal" in by_name, \
            "released bone missing from the stream"
        assert tuple(by_name["LeftIndexProximal"][4:8]) == (0.0, 0.0, 0.0, 1.0), \
            "released bone should carry the rest pose"
        client.close()
    finally:
        dec.close()


def test_unmapped_key_produces_no_finger_activity():
    from nerdatrack.capture import KeyEvent
    tracker = Tracker(_cfg(0))
    tracker.on_key(KeyEvent(code=1, down=True))  # ESC: not in the table
    assert tracker._finger_amt == {}
