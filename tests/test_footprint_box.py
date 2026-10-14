"""The shared placement box (gui.sections.footprint), on the wx stand-in.

Two designers end in this box, and what it owes both of them is here:

* **the sketch goes when the copper lands, once.** Every designer draws its
  proposal on the board while its rows move, and the moment the real copper is
  down that drawing is a second picture of the same part standing on top of it.
  A placement that did *not* happen leaves the sketch alone -- the user is
  still designing.
* **the overlap check is advisory**: it names the metal in the way and asks;
  a check that could not run never stands between the user and a placement.

    python3 tests/test_footprint_box.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: F401,E402  (installs the stand-in wx / pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

footprint = load("emkit.gui.sections.footprint")
preview = load("emkit.markers.preview")

wx = wx_stub.wx
pcbnew = sys.modules["pcbnew"]

BOARD = object()


class _Page:
    """Just what a Section reads off its page."""

    design = object()

    def __init__(self):
        self.scroll = object()
        self.lines = []

    def register_wrap(self, label):
        pass

    def _relayout_scroll(self):
        pass

    def log(self, text):
        self.lines.append(text)


JOB = "the job"


class _Section(footprint.FootprintSection):
    """A product's box: one that has something to place (or hasn't), and says
    what it found in the way."""

    def __init__(self, job=JOB, conflict="", raises=None):
        self._job, self._conflict, self._raises = job, conflict, raises
        self.calls = []
        super().__init__(_Page(), wx.BoxSizer())

    def prepare(self, board):
        self.calls.append(("prepare", board))
        if self._raises is not None:
            raise self._raises
        return self._job

    def lay_copper(self, board, job):
        self.calls.append(("lay", job))
        return "Placed it."

    def copper_conflict(self, board, job):
        if isinstance(self._conflict, Exception):
            raise self._conflict
        return self._conflict


def _cleared(section):
    """Which boards this section was asked to take a sketch off."""
    return [board for name, board in section.calls if name == "clear"]


def _watch_preview(section):
    """Record the preview clearing instead of touching a board: what is under
    test is *when* it happens, and both products' own clearing is covered by
    their own suites."""
    section.clear_preview = lambda board: section.calls.append(("clear", board)) or 1


def _with_board(board, fn):
    saved = pcbnew.GetBoard
    pcbnew.GetBoard = lambda: board
    try:
        return fn()
    finally:
        pcbnew.GetBoard = saved


def test_a_placement_takes_the_sketch_off_the_board():
    """The drawn proposal *is* this copper now: the board must not hold both,
    and the deletion is the box's own rather than every product's."""
    section = _Section()
    _watch_preview(section)
    _with_board(BOARD, section.on_place)
    assert ("lay", JOB) in section.calls
    assert _cleared(section) == [BOARD]
    assert section._status_label.GetLabel() == "Placed it."


def test_nothing_to_place_lays_no_copper_and_leaves_the_sketch_alone():
    """The user cancelled the chooser (or the rows describe nothing placeable):
    nothing was superseded, so nothing is deleted."""
    section = _Section(job=None)
    _watch_preview(section)
    _with_board(BOARD, section.on_place)
    assert [name for name, _ in section.calls] == ["prepare"]
    assert _cleared(section) == []


def test_the_overlap_warning_answered_no_places_nothing():
    section = _Section(conflict="⚠ a pad is under it")
    _watch_preview(section)
    saved = wx.MessageBox
    wx.MessageBox = lambda *a, **k: wx.NO
    try:
        _with_board(BOARD, section.on_place)
    finally:
        wx.MessageBox = saved
    assert [name for name, _ in section.calls] == ["prepare"]
    assert _cleared(section) == []
    assert section._status_label.GetLabel() == footprint.FootprintSection._REFUSED


def test_a_step_that_raises_is_the_message():
    """Both steps are inside one try: a geometry that won't solve says so on
    the status line and in the log, and nothing is placed."""
    section = _Section(raises=ValueError("the area is too small"))
    _watch_preview(section)
    _with_board(BOARD, section.on_place)
    assert "the area is too small" in section._status_label.GetLabel()
    assert any("ERROR" in line for line in section.page.lines)
    assert _cleared(section) == []


def test_no_board_open_places_nothing():
    section = _Section()
    _watch_preview(section)
    _with_board(None, section.on_place)
    assert section.calls == []
    assert "No board is open." in section._status_label.GetLabel()


def test_the_default_sketch_is_the_shared_preview():
    """A product that draws the core's one preview footprint says nothing: the
    box clears it (markers.preview), and only a product whose sketch is more
    than that -- port arrows beside the copper -- overrides."""
    section = _Section()
    boards = []
    saved = preview.clear
    preview.clear = lambda board: boards.append(board) or 0
    try:
        section.clear_preview(BOARD)
    finally:
        preview.clear = saved
    assert boards == [BOARD]


def test_a_clear_spot_is_never_asked_about():
    section = _Section(conflict="")
    assert section.overlap_ok(BOARD, JOB) is True


def test_metal_in_the_way_is_a_question_and_not_a_refusal():
    """The sentence the product wrote, the noun the box names, and the user's
    answer -- placing anyway is an ordinary way to work."""
    asked = []
    saved = wx.MessageBox
    wx.MessageBox = lambda *a, **k: asked.append(a) or wx.YES
    try:
        section = _Section(conflict="⚠ a pad is under it")
        assert section.overlap_ok(BOARD, JOB) is True
        wx.MessageBox = lambda *a, **k: wx.NO
        assert section.overlap_ok(BOARD, JOB) is False
    finally:
        wx.MessageBox = saved
    assert "a pad is under it" in asked[0][0]
    assert f"Place {footprint.FootprintSection._THING} anyway?" in asked[0][0]


def test_a_check_that_could_not_run_never_blocks_a_placement():
    """The checks are advisory end to end: an odd KiCad binding loses the
    warning, not the placement."""
    section = _Section(conflict=RuntimeError("no such method"))
    assert section.overlap_ok(BOARD, JOB) is True
    assert any("no such method" in line for line in section.page.lines)


def test_the_net_note_is_said_for_zones_and_for_the_plane_only():
    """Copper on an inner layer is zones, which carry the net the form picked
    (or none, said out loud). Copper on a face is a pad: the board's net to
    give, which is worth saying for the plane a user has to net and not for the
    structure, whose pad takes the net of the track routed to it."""
    section = _Section()
    assert section.copper_note(("The antenna", "F_Cu", "", "feed")) == ""
    netless = section.copper_note(("The antenna", "In1_Cu", "", "feed"))
    assert "In1_Cu" in netless and "no net" in netless
    picked = section.copper_note(("The antenna", "In1_Cu", "GND", "feed"))
    assert "GND" in picked
    plane = section.copper_note(
        ("The antenna", "F_Cu", "", "feed"), ("The ground plane", "B_Cu", "", "ground")
    )
    assert "pad" in plane and "ground net" in plane
    assert section.copper_note(("The antenna", "F_Cu", "", "feed"), None) == ""


if __name__ == "__main__":
    run_module_tests(globals())
