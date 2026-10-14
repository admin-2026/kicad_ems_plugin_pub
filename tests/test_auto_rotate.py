"""The board is turned for its feed, unless the form says not to.

A marker the user aimed off a grid axis makes the run simulate the whole board
turned, so the driven trace is a straight line in the lattice instead of a
staircase (``markergeom.align_rotation_deg``, covered in the core's
test_feed_marker.py). What is here is the switch over it -- the Advanced
pane's ``auto_rotate`` -- and that this flow asks the question at all.

Off is not "rotate by zero": the key stays out of the config, exactly as it
does for a board there was no turn for, so a run that never rotated and one
that decided against it write the same YAML.

    python3 tests/test_auto_rotate.py   (or pytest)
"""

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402
from test_ports import _board  # noqa: E402  (the core's stubbed board)
from test_ports import _marker as _decoded  # noqa: E402

config = load("config")
feed_marker = load("emkit.markers.feed_marker")
formparams = load("emkit.formparams")
runjob = load("runjob")


def _marker(deg):
    """A board whose one feed marker points ``deg`` CCW from +X (gerber mm).
    Decoding a footprint is the core's, covered beside it; what this flow does
    with the direction is what is under test."""
    return _board(_decoded(12.0, 8.0, deg=deg))


def _applied(deg, **params):
    notes = []
    with _marker(deg):
        applied = runjob.apply_ports(None, dict(params), notes.append)
    return applied, notes


def test_two_ports_on_two_axes_are_simulated_as_drawn():
    """An array fed from two sides at once: no one turn suits both ports."""
    with _board(
        _decoded(5.0, 8.0, port=1, deg=10.0), _decoded(30.0, 8.0, port=2, deg=100.0)
    ):
        applied = runjob.apply_ports(None, {"port_count": "2"})
    assert "rotation_deg" not in applied and len(applied["ports"]) == 2


# --------------------------------------------------------------------------- #
# the turn itself
# --------------------------------------------------------------------------- #
def test_an_off_grid_feed_turns_the_board():
    applied, notes = _applied(10.0)
    assert math.isclose(applied["rotation_deg"], -10.0, abs_tol=1e-2)
    assert any("off-grid" in line and "rotated" in line for line in notes)


def test_a_feed_on_the_grid_is_not_turned():
    # Absent, not 0.0: the config's own default is what an untouched board
    # gets, and there is nothing here to override it with.
    applied, _ = _applied(90.0)
    assert "rotation_deg" not in applied


def test_a_diagonal_feed_turns_the_full_45_degrees():
    # Every direction is within 45° of an axis, so this is as far as the turn
    # ever goes -- the worst case, and the one a staircase is worst for.
    applied, _ = _applied(45.0)
    assert math.isclose(abs(applied["rotation_deg"]), 45.0, abs_tol=1e-6)


# --------------------------------------------------------------------------- #
# the switch over it
# --------------------------------------------------------------------------- #
def test_auto_rotation_off_leaves_the_board_as_drawn():
    applied, _ = _applied(10.0, auto_rotate=False)
    assert "rotation_deg" not in applied


def test_auto_rotation_off_says_why_the_board_was_not_turned():
    # The user drew the feed at an angle and the mesh will staircase it; the
    # log is the only place that can be traced back to a tick.
    _, notes = _applied(10.0, auto_rotate=False)
    assert any("off-grid" in line and "as drawn" in line for line in notes)


def test_auto_rotation_on_is_what_a_form_that_never_heard_of_it_gets():
    # An older settings file has no such key, and a caller who built the
    # params by hand has none either: both keep the behaviour that predates
    # the tick.
    applied, _ = _applied(10.0)
    assert math.isclose(applied["rotation_deg"], -10.0, abs_tol=1e-2)


# --------------------------------------------------------------------------- #
# the form and the writer
# --------------------------------------------------------------------------- #
def test_the_tick_is_on_in_a_fresh_form_and_reaches_the_run():
    form = formparams.starter(("F_Cu", "B_Cu"), 1)
    assert form["auto_rotate"] == "true"
    form.update(freq="2.44", impedance="50")
    form["materials.sub0.choice"] = "FR-4"
    assert formparams.params(form)["auto_rotate"] is True
    form["auto_rotate"] = "false"
    assert formparams.params(form)["auto_rotate"] is False


def test_the_writer_defaults_it_on():
    # It is the one knob in DEFAULTS the runner never reads -- it decides the
    # rotation_deg this side derives -- so it is also the one the YAML must
    # not carry (test_config_overrides.test_yaml_never_carries_auto_rotate).
    assert config.AntennaConfig.DEFAULTS["auto_rotate"] is True


if __name__ == "__main__":
    run_module_tests(globals())
