"""NerdaTrack: keyboard/mouse -> VMC finger tracking for VNyan.

Captures evdev keyboard/mouse events on the streaming workstation, maps key
presses to touch-typing fingers, and sends VMC-protocol (OSC over UDP) finger
bone rotations to a VNyan VMC receiver so the avatar's hands type along with
you.
"""

__version__ = "0.1.0"
