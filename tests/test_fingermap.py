"""Finger-mapping tests: the core feature's data is correct."""

from nerdatrack import fingermap as fm


def test_r_is_left_index():
    # The user's worked example: R -> left index finger.
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.R) == fm.LEFT_INDEX


def test_home_row_anchors():
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.F) == fm.LEFT_INDEX
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.J) == fm.RIGHT_INDEX
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.D) == fm.LEFT_MIDDLE
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.K) == fm.RIGHT_MIDDLE


def test_pinky_corners():
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.Q) == fm.LEFT_PINKY
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.A) == fm.LEFT_PINKY
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.Z) == fm.LEFT_PINKY
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.P) == fm.RIGHT_PINKY
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.SEMICOLON) == fm.RIGHT_PINKY
    assert fm.LAYOUTS["us-ansi"].finger_for(fm.SLASH) == fm.RIGHT_PINKY


def test_every_mapped_key_is_a_valid_finger():
    layout = fm.LAYOUTS["us-ansi"]
    for code, finger in layout.table.items():
        assert finger in fm.FINGERS or finger == fm.NONE, (code, finger)


def test_no_key_mapped_to_two_fingers():
    layout = fm.LAYOUTS["us-ansi"]
    # table is a dict so keys are unique by construction; assert coverage count
    assert len(layout.table) >= 50  # a full alpha + number + symbol set


def test_unmapped_key_is_none():
    layout = fm.LAYOUTS["us-ansi"]
    assert layout.finger_for(999) == fm.NONE


def test_overrides_win():
    layout = fm.LAYOUTS["us-ansi"]
    # default Y is right_index (center-gap split)
    assert layout.finger_for(fm.Y) == fm.RIGHT_INDEX
    layout.overrides[fm.Y] = fm.LEFT_INDEX
    assert layout.finger_for(fm.Y) == fm.LEFT_INDEX


def test_hand_of_finger():
    assert fm.HANDS[fm.LEFT_INDEX] == "left"
    assert fm.HANDS[fm.RIGHT_PINKY] == "right"


def test_key_labels():
    assert fm.key_label(fm.R) == "R"
    assert fm.key_label(fm.SPACE) == "Space"


def test_get_layout_unknown_raises():
    import pytest
    with pytest.raises(KeyError):
        fm.get_layout("does-not-exist")
