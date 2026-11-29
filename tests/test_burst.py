"""Burst filter: machine-injected typing (dictation) must not move fingers."""

from nerdatrack.capture import KeyEvent
from nerdatrack.config import Config
from nerdatrack.main import Tracker

# evdev codes: Q=16 W=17 E=18 R=19 T=20
Q, W, E, R, T = 16, 17, 18, 19, 20


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, ms):
        self.t += ms / 1000.0


def _tracker(**kw):
    t = Tracker(Config(**kw))
    clk = FakeClock()
    t.clock = clk
    return t, clk


def _tap(t, clk, code, gap_ms, hold_ms=1):
    clk.advance(gap_ms)
    t.on_key(KeyEvent(code, True))
    clk.advance(hold_ms)
    t.on_key(KeyEvent(code, False))


def test_human_typing_passes():
    t, clk = _tracker()
    for code in (R, E, T, R, E, T):
        clk.advance(90)                     # ~130 wpm, still way above 25 ms
        t.on_key(KeyEvent(code, True))
        assert code in t._pressed
        clk.advance(60)
        t.on_key(KeyEvent(code, False))
    assert t.suppressed == 0
    assert not t.muted


def test_injected_burst_is_muted_and_leaks_retracted():
    t, clk = _tracker()
    # Injected keys: pressed without release in between, 3 ms apart.
    for code in (Q, W, E):
        clk.advance(3)
        t.on_key(KeyEvent(code, True))
    assert t.muted
    assert t._pressed == {}, "keys that leaked before detection must be retracted"
    clk.advance(3)
    t.on_key(KeyEvent(R, True))
    assert R not in t._pressed
    assert t.suppressed >= 2


def test_mute_extends_while_burst_continues_then_recovers():
    t, clk = _tracker()
    for _ in range(20):
        _tap(t, clk, E, gap_ms=5)
    assert t.muted
    clk.advance(310)                        # > burst_quiet_ms of silence
    assert not t.muted
    clk.advance(10)
    t.on_key(KeyEvent(R, True))
    assert R in t._pressed, "human key after the burst must work again"


def test_two_fast_keys_are_not_a_burst():
    # Rollover like "th" can put two keydowns < 25 ms apart; that's human.
    t, clk = _tracker()
    clk.advance(100)
    t.on_key(KeyEvent(T, True))
    clk.advance(10)
    t.on_key(KeyEvent(R, True))
    assert T in t._pressed and R in t._pressed
    assert not t.muted


def test_autorepeat_does_not_count_as_burst():
    t, clk = _tracker()
    t.on_key(KeyEvent(R, True))
    for _ in range(10):                     # kernel autorepeat (value=2)
        clk.advance(2)
        t.on_key(KeyEvent(R, True))
    assert not t.muted
    assert R in t._pressed


def test_filter_can_be_disabled():
    t, clk = _tracker(burst_filter=False)
    for code in (Q, W, E, R):
        clk.advance(2)
        t.on_key(KeyEvent(code, True))
    assert set(t._pressed) == {Q, W, E, R}
    assert t.suppressed == 0
