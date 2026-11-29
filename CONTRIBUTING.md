# Contributing to NerdaTrack

NerdaTrack is **early alpha**, but people already stream with it. These rules
exist so a pull request doesn't wreck someone's show.

## The main rule: don't break streaming setups

A user who updates should get the **same avatar behaviour** they tuned, unless
they chose otherwise.

- **Defaults are frozen behaviour.** Anything that changes how the avatar
  moves, rests or looks with an *unchanged* config (pose maths, desk model,
  IK, finger curls, smoothing, timing, bone names, coordinate conventions)
  must be **opt-in** behind a config key whose default reproduces the old
  behaviour. Say what the old default was in the PR.
- **Bug fixes that change motion count too.** If a fix visibly changes the
  avatar, it's a behaviour change: gate it, or justify clearly in the PR why
  the old behaviour was wrong enough to break for everyone. Maintainers decide.
- **Config and `desk.toml` stay compatible.** Don't rename or remove keys,
  change units or change meaning. Add new keys with safe defaults; deprecate
  old ones with a warning for at least one release before removal.
- **VMC output is an interface.** Bone names, tracker names
  (`nerdatrack_keyboard`), message types and datagram size (<= 1400 B) are what
  VNyan setups depend on. Don't change them silently.
- **CLI and tuner**: don't rename flags; don't change what Save writes.
- **Early alpha is not a licence to break things.** Breaking changes are rare,
  go in a release marked as breaking, and come with a migration note in the
  README.

If you're unsure whether something is breaking, assume it is and ask in the
issue first.

## Other rules

1. **Open an issue first** for anything bigger than a small fix, so you don't
   spend a weekend on something we can't merge.
2. **One topic per PR.** Small and reviewable beats big and clever.
3. **Tests are required and must pass** (`python -m pytest -q`). No hardware
   needed. Bug fixes need a test that fails without the fix. Behaviour that
   must not change gets a regression test pinning it.
4. **Passive input only.** Read via evdev; never `grab()` a device, never
   inject or alter input, never log keystrokes. NerdaTrack is a keylogger-shaped
   tool: it must only map keys to fingers in memory, never store or transmit
   what was typed. PRs that persist or send key content will be rejected.
5. **Network.** Output goes only to the configured VMC host/port. No telemetry,
   no update checks, no phoning home. The tuner listens on 127.0.0.1 only.
6. **Dependencies.** The only runtime dependency is `python-evdev`. Don't add
   more without discussion. OSC is hand-written on purpose.
7. **Stay hardware-agnostic.** Lazy-import `evdev`, so tests run anywhere.
   Finger assignment uses *physical* key codes (not layouts/characters).
8. **Keep docs current.** New config key -> `config.example.toml` and the README
   table. New behaviour -> README or `docs/ARCHITECTURE.md`.
9. **Platform claims must be honest.** Only Arch Linux is tested. Say what you
   tested on; don't claim other distros, Wayland/X11 or VNyan versions you
   didn't try.
10. **Licence.** The project is AGPL-3.0-or-later. By contributing you agree
    your work is released under it. Don't paste in code you can't relicense.
    Sign off commits (`git commit -s`) to confirm the
    [DCO](https://developercertificate.org/).

## AI-assisted ("vibe coded") contributions

Welcome, with one condition: **you are the author and you are accountable.**

- You must understand every line you submit and be able to explain it in
  review. "The AI wrote it" is not an answer.
- Run the tests yourself and, for anything that changes motion, **check it on
  a real avatar** and say so in the PR. A green test run on generated code
  proves little here, because the hard part is how it looks in VNyan.
- Don't submit large unreviewed generated rewrites, mass refactors or
  speculative "improvements". They will be closed.
- Disclose substantial AI assistance in the PR description.
- Generated code must follow the rules above exactly like hand-written code:
  frozen defaults, no new dependencies, no new network behaviour.

## Practical

```sh
python -m venv --system-site-packages .venv && . .venv/bin/activate
pip install -e . --no-deps
python -m pytest -q
```

PR checklist:

- [ ] Same avatar behaviour with an unchanged config (or opt-in, default off)
- [ ] Tests added/updated, `pytest` passes
- [ ] Docs / `config.example.toml` updated
- [ ] What I tested on (distro, VNyan version, avatar) is stated
- [ ] AI assistance disclosed, if any
