"""Port order: which marker on the board is port 1 (no KiCad).

The one thing ``markers.ports.read_ports`` decides for itself. Everything else
about a marker -- finding the footprints, decoding the arrow, reading the
number written on it -- is ``feed_marker``, covered beside it; what is here is
the sort, because the runner indexes its ports in this order and a mirrored
S21 (or a beam steered the wrong way) is what getting it wrong looks like.

Two rules, in this order: **the number a marker carries is its port**, and a
marker carrying none falls in behind by position (leftmost, then lowest) -- the
only rule there was before the numbers existed, and still the whole rule for a
board drawn by an older plugin.

The board is stubbed at ``feed_marker.marker_footprints`` / ``decode_marker`` /
``marker_port``, with each "footprint" standing in for what it decodes to and
carrying the port number written on it: the sort is about those two facts, so a
board that would decode into them adds nothing to the question.

    python3 tests/test_ports.py   (or pytest)
"""

import contextlib
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

ports = load("emkit.markers.ports")
feed_marker = load("emkit.markers.feed_marker")


def _marker(x, y, port=0, deg=0.0):
    """A decoded marker, standing in for the footprint it came off -- ``port``
    is the number written on that footprint (0 = none written) and ``deg`` the
    direction its arrow points, CCW from +X in gerber mm."""
    return {
        "x_mm": x,
        "y_mm": y,
        "width_mm": 0.5,
        "dir_x": math.cos(math.radians(deg)),
        "dir_y": math.sin(math.radians(deg)),
        "port": port,
    }


@contextlib.contextmanager
def _board(*markers):
    """A board whose marker footprints decode into exactly these -- each
    footprint *is* its decoded marker, which is all either call reads."""
    was = (
        feed_marker.marker_footprints,
        feed_marker.decode_marker,
        feed_marker.marker_port,
    )
    feed_marker.marker_footprints = lambda board: list(markers)
    feed_marker.decode_marker = lambda fp: fp
    feed_marker.marker_port = lambda fp: fp["port"]
    try:
        yield
    finally:
        (
            feed_marker.marker_footprints,
            feed_marker.decode_marker,
            feed_marker.marker_port,
        ) = was


def _read(*markers):
    """``read_ports`` over such a board."""
    with _board(*markers):
        return ports.read_ports(None)


def test_a_marker_is_the_port_written_on_it():
    """The number a marker carries is its port, wherever the marker sits: mark
    port 2 to the left of port 1 and the two are still 1 and 2."""
    read = _read(_marker(35.0, 12.0, port=1), _marker(5.0, 12.0, port=2))
    assert [port["x"] for port in read] == [35.0, 5.0]


def test_an_unnumbered_marker_falls_in_behind_the_numbered_ones():
    """A marker from before the numbers existed still has a place in the
    order -- after everything that says which port it is."""
    read = _read(_marker(5.0, 12.0), _marker(35.0, 12.0, port=1))
    assert [port["x"] for port in read] == [35.0, 5.0]


def test_port_one_is_the_leftmost_unnumbered_marker():
    """With nothing numbered -- a board an older plugin drew -- the old rule
    is the whole rule: left to right, whatever order KiCad returned the
    footprints in."""
    read = _read(_marker(35.0, 12.0), _marker(5.0, 12.0))
    assert [port["x"] for port in read] == [5.0, 35.0]


def test_two_markers_on_the_same_x_go_lowest_first():
    """The tie-break, which is the half a single-row board never exercises.
    Lowest is smallest y in gerber mm, the coordinates a marker decodes into."""
    read = _read(_marker(5.0, 40.0), _marker(5.0, 12.0))
    assert [port["y"] for port in read] == [12.0, 40.0]


def test_a_board_with_one_marker_gives_one_port():
    """Not refused here: the config writer refuses too few, in one message
    for every caller. This says so in a test because "returns fewer than the
    run wants" is a contract, not an accident."""
    assert len(_read(_marker(5.0, 12.0))) == 1


def test_the_window_gets_the_footprints_in_the_same_order():
    """``ordered_markers`` is the seam the Ports box numbers its markers
    through -- the footprint comes back with the feed it decoded to, so the
    number the window writes on a marker is the port a run reads it as."""
    left, right = _marker(5.0, 12.0, port=1), _marker(35.0, 12.0, port=2)
    with _board(right, left):
        assert [fp for fp, _ in ports.ordered_markers(None)] == [left, right]


def test_each_port_keeps_the_number_written_on_it():
    read = _read(_marker(35.0, 12.0, port=2), _marker(5.0, 12.0), _marker(9.0, 1.0, 1))
    assert [port["n"] for port in read] == [1, 2, 0]


def test_a_port_is_a_feed_the_config_writer_can_use():
    """Decoded markers go out as feed dicts, not as themselves -- the keys the
    YAML is written from."""
    (port,) = _read(_marker(5.0, 12.0))
    assert set(port) >= {"x", "y", "dir_x", "dir_y"}


# --- the run's ports: the first ``count`` markers, turned together --------
def test_the_run_takes_the_first_count_ports_and_says_the_rest():
    notes, warned = [], []
    markers = [_marker(5.0 * n, 12.0, port=n, deg=10.0) for n in (1, 2, 3)]
    with _board(*markers):
        params = ports.apply_ports(None, {}, 2, notes.append, warned.append)
    assert len(params["ports"]) == 3
    assert [line.split()[1] for line in notes[:2]] == ["1", "2"]
    assert warned == ["marker 3 is not in this run: port_count is 2"]
    assert math.isclose(params["rotation_deg"], -10.0, abs_tol=1e-2)


def test_too_few_markers_are_warned_about_and_not_refused():
    warned = []
    with _board(_marker(5.0, 12.0, port=1)):
        ports.apply_ports(None, {}, 4, lambda text: None, warned.append)
    assert warned == ["only 1 of 4 ports are marked"]


# --- the numbers must say which port is which ------------------------------
def _at(n, x):
    return {"x": x, "y": -12.0, "dir_x": 1.0, "dir_y": 0.0, "n": n}


def test_contiguous_numbers_and_unnumbered_ones_say_which_port_is_which():
    assert ports.numbering_refusal([_at(1, 0), _at(2, 5), _at(0, 9)]) is None


def test_two_markers_with_one_number_are_refused_naming_both():
    why = ports.numbering_refusal([_at(1, 0), _at(3, 5), _at(3, 9)])
    assert "2 port markers are numbered 3, at (5, 12) mm and (9, 12) mm" in why


def test_numbers_that_skip_are_refused_naming_the_gap():
    why = ports.numbering_refusal([_at(n, n) for n in (1, 2, 5, 6)])
    assert "numbered 1, 2, 5, 6" in why and "renumber 5 and 6 to 3 and 4" in why


if __name__ == "__main__":
    run_module_tests(globals())
