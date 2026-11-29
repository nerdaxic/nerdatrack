# NerdaTrack

**⚠️ Early alpha — tested on Arch Linux only.** Expect rough edges; the config and code are still moving.

Turns your **keyboard + mouse** into **hand & finger tracking** for [VNyan](https://vnyan.net/) over the network, so your VTubing avatar's hands move when you type and move your mouse.

It runs on the machine where you type (your Arch workstation) and sends the resulting bone poses to VNyan (on the streaming machine) using the **VMC protocol** (OSC over UDP). No VNyan plugin is needed — you point it at one of VNyan's built-in VMC receivers.

```
 your hands
     |
     v
 +-----------+   evdev    +------------+   finger   +--------+  VMC/OSC  +-------+
 | keyboard  | ---------> | NerdaTrack | --------> | pose   | --------> | VNyan |
 | + mouse   |  /dev/     |  (this     |  which    | model  |  UDP/VMC  | (recv)|
 +-----------+   input/   |   repo)    |  finger?  +--------+          +-------+
```

- **Which finger** a key uses is looked up from a table keyed by the *physical* evdev key code (touch-typing convention). Pressing `R` → left index finger → the avatar's left index finger flexes.
- **Hand position** comes from a small desk model: the keyboard and mousepad sit at configured positions in desk space (mm), and the hands rest on them — left hand at its home keys, right hand at the mouse. Typing snaps the hand back to the keyboard home; mouse motion moves the right hand across the mousepad, and it stays where the mouse was left. A **black keyboard rectangle** is sent as a VMC tracker so you can line up the model with the avatar.
- The result is a per-frame set of bone poses (fingers + wrists + arms) and the keyboard rectangle, sent as `/VMC/Ext/Bone/Pos` and `/VMC/Ext/Tra/Pos` messages, bundled into OSC datagrams under the MTU.

It reads `/dev/input` directly (kernel level), so it works the same under **X11 and Wayland** (Hyprland, Sway, GNOME…) and never steals your input — it's a passive observer.

---

## 1. Install (Arch, the machine you type on)

```sh
# 1. Dependencies
sudo pacman -S --needed python python-evdev

# 2. Read access to /dev/input
sudo usermod -aG input "$USER"     # then log out and back in
#    (or, just for testing, run nerdatrack with sudo)

# 3. Get the code
git clone https://github.com/nerdaxic/nerdatrack.git
cd nerdatrack

# 4. Install
# python-evdev comes from pacman into the *system* Python, so the venv
# needs --system-site-packages to see it.
#
# Use --no-deps: pip's resolver only knows about *its own* package index
# (on this network a partial mirror that doesn't carry python-evdev) and
# doesn't recognize pacman-provided distributions. The runtime dependency
# is already satisfied by pacman, so just skip resolution. If you ever
# run on a box without python-evdev, nerdatrack will tell you exactly
# how to install it when you start it.
python -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e . --no-deps
```

That's the whole install. `nerdatrack` is now on your PATH (inside the venv).

> If you already made a venv without `--system-site-packages` and hit
> `ERROR: No matching distribution found for python-evdev`: `deactivate`,
> `rm -rf .venv`, and redo step 4. Sanity check after install:
> `python -c "import evdev; print('evdev OK:', evdev.__file__)"` should
> print a path under `/usr/lib/python3/...`.

## 2. Set up the receiver (VNyan, the streaming machine)

1. In VNyan open **Settings → Tracking → VMC Receivers**.
2. Enable one of the four receivers and note **its port**.
3. Turn that receiver's tracking sliders so it drives **hands/fingers** (and nothing you don't want it to).
4. Important: if another tracking layer (phone tracker, webcam, LeapMotion) is also claiming the hand/finger bones, it can override this — in practice, **Leap Motion wins over VMC** when it sees your hands. For NerdaTrack-driven hands, turn Leap's hand tracking off (Settings → Tracking → Leap).
5. Make sure UDP to that port isn't firewalled between the two machines.

## 3. Configure & run

```sh
cd nerdatrack
cp config.example.toml config.toml
$EDITOR config.toml
```

Set the two things that matter first:

```toml
# IP of the VNyan/streaming machine + the receiver port from step 2
host = "192.168.1.50"
port = 39539
```

Everything else has working defaults and is documented in the file. Then run:

```sh
nerdatrack            # reads ./config.toml (or ~/.config/nerdatrack/config.toml)
```

You'll see the detected keyboards/mice and the target it's sending to. **Type and move your mouse** — the avatar's fingers should follow. `Ctrl-C` stops it.

### First-run check

If nothing moves in VNyan, work through this order:

1. Does the terminal show your keyboard and mouse under `keyboards=[…] mice=[…]`?
   - No keyboard → you're missing `/dev/input` access (step 1.2) or it's a device NerdaTrack doesn't recognize.
   - Keyboard listed but `nerdatrack --debug` shows no key events → another tool has grabbed it (e.g. vocalinux); see "Running alongside vocalinux" below.
2. In VNyan, is the VMC receiver actually receiving? (It shows connection/traffic state.) If not: wrong host/port, or a firewall between the machines.
3. Fingers track but look wrong → that's the calibration step (per-avatar rest pose, see below), not a bug.
4. Fingers don't move at all but the receiver sees traffic → the other tracking layers are overriding (step 2.4).

## 4. Configuration reference

`config.example.toml` documents every knob; the essentials:

| key | meaning |
|-----|---------|
| `keyboard_layout` | physical variant (`us-ansi` for now) |
| `host` / `port` | where VNyan's VMC receiver is listening |
| `fps` | send cadence |
| `mouse_enabled` | follow the mouse with the right hand (off = hands stay at home, fingers only) |
| `[desk]` | keyboard/mousepad geometry + hand homes in mm (see "The desk model" below) |
| `[desk.transform]` | maps desk space into the avatar: `origin_x/y/z`, `yaw_deg`, `mirror_x`, `scale` |
| `[desk] left_shoulder` / `right_shoulder`, `upper_arm_len`, `forearm_len`, `*_elbow_pole` | arm IK: shoulder joints (desk mm), segment lengths, elbow bend direction |
| `[desk] wrist_z`, `mouse_wrist_back` | wrist height above the table; wrist offset behind the mouse |
| `desk_…_hand_rot` | rest hand rotation, Euler degrees |
| `[desk] hand_lerp` | hand smoothing (0 = raw, 1 = frozen) |
| `[desk] mouse_mm_per_count` / `mouse_dy_sign` / `mouse_deadzone_mm` | mouse sensitivity (1000 DPI ≈ 0.0254); axis flip; drift that won't pull the right hand off the keyboard |
| `[desk] send_keyboard_tracker` / `tracker_name` | send the black keyboard rectangle as VMC tracker `nerdatrack_keyboard` |
| `press_attack_ms` / `press_release_ms` | how fast fingers flex / relax |
| `calibration_file` | per-avatar rest pose + press offsets (optional) |
| `key_overrides` | remap individual keys to a different finger, e.g. `key_overrides = { 21 = "left_index" }` (bare keys — TOML 1.0 forbids quoted keys in inline tables) |
| `send_root` | also send a root position each frame (usually off) |
| `burst_filter` (+ `burst_gap_ms`, `burst_keys`, `burst_quiet_ms`) | ignore machine-injected typing (dictation, macros): 3+ keydowns < 25 ms apart mute the fingers until 300 ms of quiet |

### Live tuner (sliders)

```sh
nerdatrack --ui          # then open http://127.0.0.1:8765/
```

A local page with sliders for the desk position, keyboard/mousepad, hand
homes, hand rotation, shoulders, arm lengths and elbows. Changes apply to
the running tracker immediately, so the avatar follows while you drag.
**Hands to keyboard** puts both hands in the idle typing pose. **Save**
writes `desk.toml` next to your config; it overrides `[desk]` in
`config.toml` from the next start. The page only listens on 127.0.0.1 and has
no login, so don't expose it to the network.

### The desk model & calibrating the black rectangle

The hands don't float — they sit on a modelled desk. Desk space has its origin
at the **keyboard centre**, +x right, +y toward the monitor, +z up, in
**millimetres**; the table is flat (z = 0). One transform
(`[desk.transform]`) maps that whole desk into the avatar's space (metres,
+y up), so the keyboard, the mousepad and both hands move together.

The black keyboard rectangle is sent as a VMC **tracker**
(`/VMC/Ext/Tra/Pos`, name `nerdatrack_keyboard`). To use it for alignment:

1. In VNyan open **Settings → Tracking → VMC/SteamVR Tracker Mapping** and map
   the tracker named `nerdatrack_keyboard` to a free tracker slot.
2. In the stage, attach a flat prop (a plane/cube) to that tracker and make it
   black. That prop *is* the keyboard rectangle in avatar space.
3. Run `nerdatrack` and type/move the mouse. The avatar's hands rest on the
   modelled keyboard and mousepad.
4. Tune `[desk.transform]` (`origin_x/y/z`, `yaw_deg`, `scale`, `mirror_x`)
   until the rectangle sits exactly on the avatar's keyboard. Then tune the
   `[desk]` hand homes (`left_hand_x/y`, `right_hand_x/y`) so the hands land
   where your real fingers rest, and the arm rest angles until the arms look
   natural.

Everything is in one coordinate system on purpose: align the rectangle and
the hands follow, because they share the same transform.

### Running alongside vocalinux (or other input tools)

Tools like vocalinux **grab** your physical keyboards and re-emit the keys on
virtual `(vocalinux)` devices. A grabbed device delivers nothing to other
readers, so NerdaTrack must read the virtual copies, which are only readable
with `input` group membership:

```sh
sudo usermod -aG input $USER   # then REBOOT; verify with: id -nG
nerdatrack --debug             # keys should now show from the (vocalinux) devices
```

If NerdaTrack prints `WARNING: no permission to read …`, you're not in the
group yet. Dictated text is typed at machine speed and is ignored by the
burst filter, so the avatar's hands stay still while vocalinux types.

"## Updating

There are no releases yet; `main` is the latest version. To update:

```sh
cd nerdatrack
git pull origin main
source .venv/bin/activate
pip install -e . --no-deps      # only needed if dependencies changed
```

Your `config.toml` and `desk.toml` are untracked, so a pull never touches
them. Updates are not supposed to change how your avatar behaves with an
unchanged config (see [CONTRIBUTING.md](CONTRIBUTING.md)); if one does, please
open an issue.

## Known issues

- **Privacy: your avatar's fingers can leak what you type.** Because the tracking is deterministic (each key always moves the same finger the same way), someone could in theory analyse the output video of your stream and work out which keys you pressed, including passwords. Tracked in [#1](https://github.com/nerdaxic/nerdatrack/issues/1). **Workaround:** don't show the avatar's fingers on stream while typing anything sensitive. Planned fix: add some randomisation so a key sometimes animates a neighbouring key's finger, which throws off reconstruction.
- **VNyan's UltraLeap hand tracker overrides NerdaTrack.** If UltraLeap (Leap Motion) is enabled and it sees your hands, its data wins and this tracker's data is ignored (current VNyan versions only). Workaround: keep using the Leap tracker, but mount it on the desk where it **cannot see your keyboard and mouse** — for example, high enough that it only sees you when you wave at the camera. Then Leap handles the waving, NerdaTrack drives the typing/mouse hands, and the two stop fighting.
- **Right-hand arm look depends on your avatar's sitting pose.** The arm angles are sent relative to the avatar's chest, so a reclined sitting pose makes "forward" reach up and down instead of staying at table height. Use the tuner's *Sweep mouse hand* + *Body lean fix* sliders to level it out.
- **Mouse movement is wrist-first by design:** the forearm stays put while the mouse is within the wrist's range (config `wrist_range_x/y`); beyond it, the forearm follows. Tune the ranges to taste.
- **One keyboard layout** (`us-ansi`) so far; ISO/60/75% layouts are data-only follow-ups.

## 5. Development

```sh
python -m pytest -q     # 108 tests, no hardware needed
```

The OSC/VMC wire format, the desk model, the finger table, and the quaternion math are unit-tested (the VMC test decodes real datagrams off a loopback socket). The evdev capture layer needs a real machine.

## Status

**Early alpha.** Working end-to-end on the author's setup: fingers flex per key, hands rest on the modelled keyboard/mousepad, right hand follows the mouse, black keyboard rectangle sent as a VMC tracker, burst filter keeps dictation from spasming the avatar. Known follow-ups, in priority order:

1. **Calibration pass**: align the rectangle in VNyan (Tracker Mapping), then set the hand homes and arm angles in `config.toml`.
2. **Leap Motion conflict**: VNyan's Leap layer outranks VMC, so when it sees hands it overrides them. Keep Leap's hand tracking off (or use it only for face/body) while NerdaTrack drives the hands.
3. More keyboard layouts (ISO, 60/75%) — table data only.
4. Mouse-button gestures (open/close hand, thumb).
5. UI for layout + target host/port (currently the TOML config).

Full pipeline, protocol and roadmap details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Contributing

Pull requests welcome. The one rule that matters: **updates must not change how people's avatars behave with an unchanged config** — behaviour changes go behind opt-in settings. Full guidelines (including for AI-assisted contributions) in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

AGPL-3.0-or-later — see [LICENSE](LICENSE).
