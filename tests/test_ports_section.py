"""The core's Ports box (gui/sections/ports), bare, on the wx stand-in.

si's box is this one with an S-matrix and pairs on top, and its own suite is
the regression net for that (plugins/si/tests/test_multiport_section.py).
What is here is the box with no flow's parts at all: the count slider, a
numbered marker and a Drive per port -- and nothing else.

    python3 tests/test_ports_section.py   (or pytest)
"""

import contextlib
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: F401,E402  (installs the stand-in wx)
from bare_package import load, run_module_tests  # noqa: E402

feed_marker = load("emkit.markers.feed_marker")
portset = load("emkit.portset")
section_mod = load("emkit.gui.sections.ports.section")

wx = wx_stub.wx


class Four(portset.PortSet):
    MAX_PORTS = 4
    DEFAULT_PORTS = 2
    DEFAULT_DRIVEN = portset.ALL


class Box(section_mod.PortsSection):
    def make_ports(self):
        return Four()


class _Page:
    """Just what a Section reads off its page."""

    def __init__(self):
        self.scroll = wx.Panel()

    def register_wrap(self, label):
        pass

    def log(self, text):
        pass

    def _relayout_scroll(self):
        pass


def _box(cls=Box):
    box = cls(_Page(), wx.BoxSizer())
    box.build_layer_picker(box.scroll, wx.FlexGridSizer(2, 0, 0))
    return box


def _count(box, ports):
    box.count_slider.adjust(ports - box.count_slider.stops[0])


def _shown(box):
    return [row.n for row in box.rows if box._list.IsShown(row.sizer)]


@contextlib.contextmanager
def _board(box, *ports):
    """A board whose markers are the numbers written on them (0 = none), and
    whose redraws are recorded rather than made."""
    drawn = []
    board, pcbnew = object(), sys.modules["pcbnew"]
    was = (
        pcbnew.GetBoard,
        feed_marker.check_layer,
        feed_marker.update_marker,
        feed_marker.marker_port,
        feed_marker.describe_marker,
    )
    pcbnew.GetBoard = lambda: board
    feed_marker.check_layer = lambda board, n: n
    feed_marker.update_marker = lambda fp, layer, width, port=0: drawn.append(
        (fp, port)
    )
    feed_marker.marker_port = lambda fp: fp
    feed_marker.describe_marker = lambda fp: {
        "layer": "User.2",
        "x_mm": 5.0 * (fp or 9),
        "y_mm": 12.0,
        "width_mm": 1.0,
    }
    box._markers = lambda: list(ports)
    try:
        yield drawn
    finally:
        (
            pcbnew.GetBoard,
            feed_marker.check_layer,
            feed_marker.update_marker,
            feed_marker.marker_port,
            feed_marker.describe_marker,
        ) = was


def test_the_bare_box_has_no_flows_parts():
    """No matrix, no pairs: a row is a button, a layer and a Drive."""
    box = _box()
    assert not hasattr(box, "boxes") and not hasattr(box, "_pair_label")
    assert not hasattr(box.rows[0], "pair")
    assert box.rows[0].extra_controls() == ()


def test_the_count_slider_shows_and_hides_rows_without_destroying_them():
    box = _box()
    assert _shown(box) == [1, 2] and len(box.rows) == 4
    box.rows[3].layer.SetStringSelection("B_Cu")
    _count(box, 4)
    assert _shown(box) == [1, 2, 3, 4] and box.MARKER_LIMIT == 4
    _count(box, 1)
    _count(box, 4)
    assert box.rows[3].layer_name() == "B_Cu"


def test_the_count_box_and_the_slider_follow_each_other():
    box = _box()
    box.count_box.adjust(3)  # typed
    assert box.portset.count == 3 and box.count_slider.stop == 3
    assert _shown(box) == [1, 2, 3]
    _count(box, 4)  # slid
    assert box.count_box.GetValue() == 4


def test_typing_a_count_waits_for_enter_so_a_1_on_the_way_does_not_fold():
    # Typing 16 passes through 1; here the ceiling is 4, so "1" then "3".
    box = _box()
    for text in ("", "1"):
        box.count_box.type(text)
    assert box.portset.count == 2 and not box.folded()
    box.count_box.type("3")
    box.count_box.enter()
    assert box.portset.count == 3 and box.count_slider.stop == 3


def test_the_caption_counts_the_driven_ports():
    box = _box()
    assert "2 ports — 2 solves" in box._count_label.GetLabel()
    box.rows[1].drive.SetValue(False)
    box.rows[1].drive.fire("EVT_CHECKBOX")
    assert "2 ports — 1 solve " in box._count_label.GetLabel()
    assert box.portset.driven() == [1]


def test_a_count_or_drive_change_tells_the_listeners():
    box = _box()
    heard = []
    box.listeners.append(lambda: heard.append(box.portset.count))
    _count(box, 3)
    assert heard and heard[-1] == 3


def test_the_button_places_its_own_port():
    box = _box()
    _count(box, 4)
    with _board(box, 1):
        box.rows[2].button.fire("EVT_BUTTON")  # port 3, only port 1 marked
    assert box._marker_port([1]) == 3


def test_an_unnumbered_marker_is_numbered_once():
    box = _box()
    with _board(box, 1, 0) as drawn:
        box.refresh_status()
    assert drawn == [(0, 2)]  # the free port 2
    with _board(box, 1, 2) as drawn:
        box.refresh_status()
    assert drawn == []  # a number is never rewritten


def test_the_snapshot_round_trips():
    box = _box()
    _count(box, 3)
    box.rows[2].drive.SetValue(False)
    box.rows[2].drive.fire("EVT_CHECKBOX")
    snap = box.snapshot()
    assert snap["port_count"] == "3" and snap["driven_ports"] == "1 2 4"
    back = _box()
    back.restore(snap)
    assert (back.portset.count, back.portset.driven()) == (3, [1, 2])
    assert _shown(back) == [1, 2, 3]


# --- the fold: one port is the one-marker box -----------------------------
class Folding(Box):
    FOLD_SINGLE = True

    def make_ports(self):
        ports = Four()
        ports.set_count(1)
        return ports


def _visible(box):
    """What the folded box shows, as far as the fold decides it."""
    row = box.rows[0]
    return {
        "title": box._box.heading.GetLabel(),
        "slider": box._box.IsShown(box._count_row),
        "caption": getattr(box._count_label, "shown", True),
        "number": getattr(row.sizer.heading, "shown", True),
        "drive": getattr(row.drive, "shown", True)
        and getattr(row.drive_label, "shown", True),
        "add": box._box.IsShown(box._add_row),
        "rows": _shown(box),
    }


FOLDED = {
    "title": "Feed marker",
    "slider": False,
    "caption": False,
    "number": False,
    "drive": False,
    "add": True,
    "rows": [1],
}


def test_one_port_is_the_one_marker_box():
    box = _box(Folding)
    assert _visible(box) == FOLDED
    row = box.rows[0]
    assert row.button.icon == "marker_feed.png"
    assert row.button.GetLabel() == "Generate\nfeed marker"
    assert box._marker_port([]) == 0  # the unnumbered feed marker


def test_add_a_port_unfolds_it_once():
    box = _box(Folding)
    heard = []
    box.listeners.append(lambda: heard.append(box.portset.count))
    box._add_btn.fire("EVT_BUTTON")
    assert box.portset.count == 2 and box.count_slider.stop == 2
    assert _visible(box) == {
        "title": "Ports",
        "slider": True,
        "caption": True,
        "number": True,
        "drive": True,
        "add": False,
        "rows": [1, 2],
    }
    assert box.rows[0].button.icon == "marker_port_1.png"
    assert heard and set(heard) == {2}


def test_the_slider_back_to_one_folds_it_and_leaves_the_board_alone():
    box = _box(Folding)
    box.add_port()
    with _board(box, 1, 2) as drawn:
        _count(box, 1)
        assert _visible(box) == FOLDED
        status = box._status_label.GetLabel()
    assert drawn == []  # nothing renumbered, nothing removed
    assert "Port marker 2 is on the board too" in status and "Add a port" in status


def test_a_box_that_does_not_fold_keeps_its_slider_at_one_port():
    box = _box()
    _count(box, 1)
    assert box._box.IsShown(box._count_row) and not hasattr(box, "_add_row")
    assert box.rows[0].button.icon == "marker_port_1.png"


if __name__ == "__main__":
    run_module_tests(globals())
