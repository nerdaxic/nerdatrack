# NerdaTrack

**A keylogger to animate your V-tubing avatar.**

I wanted my avatar to type when I type. So NerdaTrack reads your keyboard and mouse straight from the kernel, works out which finger hit which key, and sends the hand and finger poses to [VNyan](https://vnyan.net/) over the VMC protocol (OSC over UDP). No VNyan plugin needed, you point it at one of VNyan's built-in VMC receivers.

**Early alpha, tested on Arch Linux only.** It works on my setup. Yours may find new ways to break it. Updates are not supposed to change how your avatar moves, though (see [Contributing](#contributing)).

About the name: key presses only decide which finger moves. They are not saved or sent anywhere (`--debug` prints them to your own terminal, that's all). The only thing that leaves your machine is the avatar pose, to the VMC host you configured. The avatar itself does show what you type, which is [a known issue](#known-issues).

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
- **Hand position** comes from a small desk model: the keyboard and mousepad sit at configured positions in desk space (mm), and the hands rest on them - left hand at its home keys, right hand at the mouse. Typing snaps the hand back to the keyboard home; mouse motion moves the right hand across the mousepad, and it stays where the mouse was left. A **black keyboard rectangle** is sent as a VMC tracker so you can line up the model with the avatar.
- The result is a per-frame set of bone poses (fingers + wrists + arms) and the keyboard rectangle, sent as `/VMC/Ext/Bone/Pos` and `/VMC/Ext/Tra/Pos` messages, bundled into OSC datagrams under the MTU.

It reads `/dev/input` directly (kernel level), so it works the same under **X11 and Wayland** (Hyprland, Sway, GNOME…) and never steals your input - it's a passive observer.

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
# Use --no-deps: pip's resolver doesn't know about pacman-provided
# packages and may fail to find python-evdev. It's already installed by
# pacman, so skip resolution. If python-evdev is ever missing, nerdatrack
# tells you how to install it when you start it.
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
4. If another tracking layer (phone tracker, webcam, UltraLeap) also claims the hand and finger bones, it can override this. In practice **UltraLeap wins over VMC** when it sees your hands. See [Known issues](#known-issues) for the workaround.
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

You'll see the detected keyboards/mice and the target it's sending to. **Type and move your mouse** - the avatar's fingers should follow. `Ctrl-C` stops it.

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
| `key_overrides` | remap individual keys to a different finger, e.g. `key_overrides = { 21 = "left_index" }` (bare keys - TOML 1.0 forbids quoted keys in inline tables) |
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

The hands don't float - they sit on a modelled desk. Desk space has its origin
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

## Updating

No releases yet, `main` is the latest version. To update:

```sh
cd nerdatrack
git pull origin main
source .venv/bin/activate
pip install -e . --no-deps      # only needed if dependencies changed
```

Your `config.toml` and `desk.toml` are untracked, so a pull never touches
them. An update should not change how your avatar behaves with the same
config. If one does, that's a bug: open an issue.

## Known issues

- **Your avatar's fingers can leak what you type.** The tracking is deterministic: the same key always moves the same finger the same way. So in theory someone can study the video of your stream and work out which keys you pressed, passwords included. Bad look for something with this name. Tracked in [#1](https://github.com/nerdaxic/nerdatrack/issues/1). **Workaround:** keep the fingers off stream while you type anything sensitive. **Planned fix:** now and then animate a neighbouring key's finger instead (an L that looks like an O), so the video no longer matches what you typed.
- **VNyan's UltraLeap tracking wins over this.** If UltraLeap sees your hands, VNyan uses that and ignores NerdaTrack (in the current version at least). **Workaround:** keep UltraLeap, but place it on the desk facing you, so it can't see your keyboard and mouse and only sees you when you wave at the camera. Leap does the waving, NerdaTrack does the typing.
- **The arm height depends on your avatar's sitting pose.** Arm angles are sent relative to the chest. If the avatar leans back, "forward" on the mouse pad becomes up and down. In the tuner, press *Sweep mouse hand* and change *Body lean fix* until the hand slides along the table.
- **Mouse movement comes from the wrist first.** The forearm stays put while the mouse is inside the wrist's range, and follows once you go past it. Change the range with `wrist_range_x/y`.
- **One keyboard layout** (`us-ansi`). ISO, 60% and 75% only need table data, nobody has written it yet.

## 5. Development

```sh
python -m pytest -q     # 108 tests, no hardware needed
```

The OSC/VMC wire format, the desk model, the finger table, and the quaternion math are unit-tested (the VMC test decodes real datagrams off a loopback socket). The evdev capture layer needs a real machine.

## Status

Early alpha. On my setup the fingers flex per key, the hands rest on the modelled keyboard and mouse pad, the right hand follows the mouse, and the burst filter keeps dictation from spasming the avatar. Still to do:

1. **Calibration**: align the black rectangle in VNyan (Tracker Mapping), then set hand homes and arm angles in `config.toml` or the tuner.
2. More keyboard layouts (ISO, 60/75%).
3. Mouse-button gestures (open/close hand, thumb).
4. A UI for layout and target host/port (it's a TOML file for now).
5. The privacy fix for [#1](https://github.com/nerdaxic/nerdatrack/issues/1).

Full pipeline, protocol and roadmap details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Contributing

Pull requests are welcome. One rule matters most: **an update must not change how anyone's avatar behaves with an unchanged config.** New behaviour goes behind an opt-in setting. The rest, including what I expect from AI-assisted code, is in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

AGPL-3.0-or-later - see [LICENSE](LICENSE).
