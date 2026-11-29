# NerdaTrack - Architecture

NerdaTrack converts keyboard + mouse input into hand/finger bone poses and
streams them to VNyan over the VMC protocol. This doc explains the pipeline,
the protocol, the calibration model, and the known limitations.

## Pipeline

```
evdev /dev/input  ->  InputCapture   ->  Tracker  ->  VMCClient  ->  VNyan
 (kernel)           (capture.py)        (main.py)    (vmc.py)
                                   |
                                   +-> desk.py (desk-space model)
```

1. **`capture.py` - `InputCapture`**
   Discovers keyboards (EV_KEY devices that have letter keys) and mice
   (EV_REL/EV_ABS motion + `BTN_MOUSE`) via `python-evdev`. `poll(timeout)`
   dispatches:
   - `KeyEvent(code, down)` - an EV_KEY code (the *physical* key, US/ANSI-centric).
   - `MouseMotion(dx, dy)` - relative mouse motion; for absolute touchpad
     devices the code diffs consecutive ABS_X/ABS_Y samples to get a delta.
   - `MouseButton(code, down)` - EV_KEY codes >= `BTN_MOUSE` (reserved for gestures).
   It **never** `grab()`s a device - passive observation only.

2. **`fingermap.py` - which finger**
   A `code -> finger` table for the chosen physical layout (`us-ansi` for now).
   The split runs down the center gap of the board; the shared index-finger keys
   (Y H N B / R T / F G / V B) default to one side and are overridable per key.
   Fingers are `left_*` / `right_*` of `{pinky,ring,middle,index,thumb}` plus
   `none`.

3. **`pose.py` - hand/finger pose model**
   Each finger is three bones (Proximal/Intermediate/Distal). A **rest**
   quaternion (neutral typing posture) is held per bone; when a finger is
   active, a **press** rotation (local-frame flexion) is composed on and
   slerped in by the finger's 0..1 press amount. Quaternions are `(x,y,z,w)`.
   The wrist and arm bones are driven by the desk model (next section).

4. **`main.py` - `Tracker` + run loop**
   Tracks which keys are held and each frame (`fps`) produces
   `bone -> (position, quaternion)` plus a tracker dict, and sends it.
   Press attack/release are time-based ramps so fingers don't snap.
   A **burst filter** mutes machine-injected typing (dictation/macros).
   The wrist/arm bones come from `desk.py`:
   - `DeskModel` holds the desk geometry (keyboard + mousepad, mm, origin at
     the keyboard centre, flat table) and the single transform into avatar
     space (metres, +y up: origin + yaw + mirror + scale).
   - `HandController` keeps per-hand targets: the left hand returns to its
     keyboard home on any left keydown; the right hand returns home on right
     keydowns, follows mouse deltas (clamped to the mousepad) while the mouse
     is in use, and stays where the mouse was left when idle. Drift under
     `mouse_deadzone_mm` doesn't re-claim the right hand from the keyboard.
   - Wrists get a bone-local position offset that seats the hand at its desk
     target (target minus a per-side anchor, scaled); arm bones get the
     configured rest Euler angles.
   - The keyboard surface is emitted as a VMC tracker
     (`nerdatrack_keyboard`, orientation = desk rotation + 7.6° tilt toward
     the user) for in-avatar alignment.

5. **`vmc.py` - VMC/OSC sender**
   Encodes `/VMC/Ext/Bone/Pos <name> px py pz qx qy qz qw` and
   `/VMC/Ext/Tra/Pos <name> px py pz qx qy qz qw` (hand-rolled OSC, stdlib
   only), bundles into `#bundle` datagrams kept under 1400 bytes, and sends
   over UDP. `VMCClient.send_frame(bones, trackers=...)` is fire-and-forget.

## The VMC protocol (what VNyan expects)

VMC is OSC over UDP. VNyan exposes **4 independent VMC receivers**, each on its
own port, each with per-body-part tracking sliders and smoothing. Other
tracking layers (phone, webcam, LeapMotion, MediaPipe) can override the bones
they also claim - **Leap Motion is observed to win over VMC** when it sees
hands, so disable Leap's hand tracking for NerdaTrack-driven hands.

Messages we send:
- `/VMC/Ext/Bone/Pos <boneName:str> <px> <py> <pz> <qx> <qy> <qz> <qw>` - the
  workhorse. `boneName` is a Unity `HumanBodyBones` string (e.g.
  `LeftIndexProximal`). Finger bones normally keep position at 0; the
  quaternion drives the motion. Wrists carry a small position offset that
  seats the hand at its desk target.
- `/VMC/Ext/Tra/Pos <name:str> <px> <py> <pz> <qx> <qy> <qz> <qw>` - a named
  tracker; VNyan maps it to a tracker slot (Tracker Mapping) and a prop can
  be linked to it. We use it for the black keyboard rectangle.
- `/VMC/Ext/Root/Pos "root" ...` - optional, off by default.
- `/VMC/Ext/OK <int>` - handshake/ack, sent once at start.

Bundle framing: a `#bundle` is a 4-byte-padded `"#bundle"`, an 8-byte
(timestamp) header, then for each message a 4-byte big-endian **length**
followed by the padded message. All datagrams stay under `_MAX_DATAGRAM`
(1400) so they survive the network MTU intact.

## Calibration

The **rest pose** is the one thing that must be per-avatar: each VRM rigs its
hands differently, so the neutral typing orientation and the press flexion
angles differ. `HandPose` loads `{rest, press}` from a JSON file
(`calibration_file` in config). Until you calibrate, bones use the built-in
defaults (identity rest + generic flexion), which is enough to *see* motion but
won't look right on every model.

Calibration plan (roadmap): a small utility that (a) reads the avatar's current
bone orientations from VNyan/VMC, (b) you hold a neutral pose, it records the
rest, (c) you flex each finger, it records the press deltas.

## Why evdev and not X/Wayland APIs

- Kernel-level: identical behaviour under X11 *and* Wayland, no compositor
  integration or global-shortcut permission needed.
- Gives the **physical** key code, which is exactly what finger-mapping needs
  (the finger is a property of the key's position, not the printed character).
- Cost: needs read access to `/dev/input` (the `input` group on Arch).

## Roadmap / known limitations (current)

- **Single layout** - `us-ansi` only. ISO/60%/75% variants are just more table
  data; the registry (`LAYOUTS`) is ready to accept them.
- **No calibration tool** - rest pose is defaults until the calibration utility
  lands. The desk transform is calibrated by eye against the keyboard
  rectangle (README, "The desk model").
- **Per-key position is not sent** - we send *which finger*, not *where on the
  keyboard*, because VNyan finger tracking is orientation-driven, not
  position-driven.
- **Buttons are a no-op** - mouse buttons are captured but not yet used
  (future: open/close hand, thumb gestures).
- **Single keyboard/mouse set** - picks the first matching devices; multi-device
  selection is a config tweak away.
- **Leap Motion conflict** - while Leap sees hands it overrides the VMC hands.
  Run with Leap's hand tracking off for the full NerdaTrack experience.
- **Fire-and-forget UDP** - no retransmit/ack. Fine for real-time tracking
  (a dropped frame just costs one pose); add sequencing only if needed.

## Test strategy

Hardware-free units cover the things that can be wrong without a human
watching: the OSC/VMC **wire bytes** (round-tripped through an independent
decoder), the **desk model** (transform, tracker pose, hand state machine),
the **finger table** (data correctness), the **burst filter**, and the
**quaternion math** (unit norms, slerp endpoints, rest vs press). The evdev
capture layer is exercised on the workstation, not in CI.
