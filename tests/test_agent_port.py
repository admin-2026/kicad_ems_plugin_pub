"""``port`` -- the marker a run is driven through, placed from argv.

A real board and a real pcbnew, because the whole of what this verb does is
put a footprint on one and the decode read it back: a stub would be testing
the stub. The board is a *copy* with its markers stripped, which is the state
this verb exists for -- copper drawn, nothing marked.

Three things are worth a check here, and they are the three that are silently
wrong rather than loudly broken:

* the marker lands where ``--at`` said, and a second run **moves** it rather
  than leaving two on the board (two is a run the flow refuses, and the caller
  who ran the command twice is the least likely person to look);
* the arrow points where ``--toward`` said, read back through the same decode
  the runner uses -- the sign, in other words, which is the reason the verb
  takes two points instead of a direction;
* a board with no settings file is enough. That is the promise the verb is
  for: nothing here writes a form, and the marker still goes down.

    python3 tests/test_agent_port.py   (or pytest)
"""

import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import clirun  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from kicad_board import fixture, pcbnew  # noqa: E402

feed_marker = load("emkit.markers.feed_marker")

# Any board with an outline and copper on it; the markers it arrives with are
# stripped, so which fixture this is does not matter to anything below.
BOARD = "patch_antenna"


def _bare_board():
    """A writable copy of the fixture with every port marker taken off it --
    the board this verb is for, and the one state no fixture is checked in as.

    ``DeleteNative`` rather than ``Remove``: ``Remove`` hands the footprint's
    ownership to Python, which has no destructor for a ``FOOTPRINT *``, and
    SWIG then leaks it and loses its proxy registry -- after which every
    ``LoadBoard`` in this process answers a bare ``SwigPyObject`` and every
    test below it fails somewhere unrelated. The plugin itself never removes a
    placed footprint at all (feed_marker._detach_item says why); this is a
    fixture being built, not a board being edited, so deleting is fair -- but
    it is the same C++-keeps-it rule either way."""
    board = fixture(BOARD, into=tempfile.mkdtemp(prefix="agent_port_"))
    for fp in list(feed_marker.marker_footprints(board)):
        board.DeleteNative(fp)
    path = board.GetFileName()
    pcbnew().SaveBoard(path, board)
    return path


def _payload(argv):
    """``(exit code, payload)`` for one command, through the real entry point."""
    return clirun.payload(*argv)


def _markers(path):
    return feed_marker.find_markers(pcbnew().LoadBoard(path))


def test_a_board_with_no_form_is_enough():
    """The point of the verb: no settings file, no marked area, no design --
    a board and two coordinates."""
    path = _bare_board()
    assert not _markers(path)
    code, payload = _payload(
        ["port", "--board", path, "--at", "120,100", "--toward", "120,90"]
    )
    assert code == 0, payload
    assert payload["at_mm"] == [120.0, 100.0]
    assert payload["moved"] is False
    assert len(_markers(path)) == 1


def test_the_arrow_points_at_toward():
    """The sign, all the way through: a marker aimed up the page in KiCad's
    Y-down frame decodes as +Y in the gerber frame the runner reads, because
    the decode negates it. This is the one number the verb's two-point spelling
    exists to get right."""
    path = _bare_board()
    _payload(["port", "--board", path, "--at", "120,100", "--toward", "120,90"])
    up = _markers(path)[0]
    assert (up["dir_x"], up["dir_y"]) == (0.0, 1.0)
    # ...and across the page, where Y plays no part at all.
    _payload(["port", "--board", path, "--at", "120,100", "--toward", "130,100"])
    across = _markers(path)[0]
    assert (across["dir_x"], across["dir_y"]) == (1.0, -0.0)


def test_running_it_again_moves_the_marker_rather_than_adding_one():
    """Two markers is a run this flow refuses (single_marker), so the second
    command has to move the first marker -- and say that it did."""
    path = _bare_board()
    _payload(["port", "--board", path, "--at", "120,100", "--toward", "120,90"])
    code, payload = _payload(
        ["port", "--board", path, "--at", "125,102", "--toward", "125,92"]
    )
    assert code == 0, payload
    assert payload["moved"] is True
    markers = _markers(path)
    assert len(markers) == 1
    assert (markers[0]["x_mm"], markers[0]["y_mm"]) == (125.0, -102.0)
    # Moved *and* re-aimed: a marker that kept its old direction would be a
    # port driving the wrong way from the right place.
    assert (markers[0]["dir_x"], markers[0]["dir_y"]) == (0.0, 1.0)


def test_a_numbered_port_leaves_the_others_alone():
    """The port number is the marker's identity, which is what makes one verb
    right for a flow driving several: --port 2 moves port 2."""
    path = _bare_board()
    _payload(
        [
            "port",
            "--board",
            path,
            "--port",
            "1",
            "--at",
            "120,100",
            "--toward",
            "120,90",
        ]
    )
    _payload(
        [
            "port",
            "--board",
            path,
            "--port",
            "2",
            "--at",
            "130,100",
            "--toward",
            "130,90",
        ]
    )
    code, payload = _payload(
        [
            "port",
            "--board",
            path,
            "--port",
            "2",
            "--at",
            "135,100",
            "--toward",
            "135,90",
        ]
    )
    assert code == 0, payload
    assert payload["moved"] is True
    placed = sorted(m["x_mm"] for m in _markers(path))
    assert placed == [120.0, 135.0]


def test_no_at_reports_the_board_rather_than_guessing_one():
    """Never defaulted: a port nobody chose is a run measured somewhere nobody
    chose. The refusal carries what a caller with no window cannot otherwise
    learn -- where this board is."""
    path = _bare_board()
    code, payload = _payload(["port", "--board", path])
    assert code == 1
    assert "--at" in payload["error"]
    assert "outline runs" in payload["error"]
    assert not _markers(path)


def test_a_marker_aimed_at_its_own_point_is_refused():
    """Zero length is no direction. Refused by name, before anything is
    written, rather than raised out of the geometry."""
    path = _bare_board()
    code, payload = _payload(
        ["port", "--board", path, "--at", "120,100", "--toward", "120,100"]
    )
    assert code == 1
    assert "same point" in payload["error"]
    assert not _markers(path)


if __name__ == "__main__":
    run_module_tests(globals())
