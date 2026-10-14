"""The area marker's label: an identity, an optional tag, a caption.

The tag is what a flow with several markers on one board tells them apart by
(the coupler designer's parts); a flow with one to a board leaves it out and
its label is what it always was. Pure text, plus the fake board's group rule
the tag depends on: an item is in one group at most.

    python3 tests/test_area_rect.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fake_pcbnew  # noqa: E402
import wx_stub  # noqa: F401,E402  (installs the stand-in pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

area_rect = load("emkit.markers.area_rect")
boardshapes = load("emkit.markers.boardshapes")


def _group(name):
    group = fake_pcbnew.Group()
    group.SetName(name)
    return group


def test_a_tag_goes_in_brackets_between_the_name_and_the_caption():
    assert area_rect.label("M", "a-2", "drag me") == "M[a-2]: drag me"
    assert area_rect.label("M", None, "drag me") == "M: drag me"


def test_the_tag_reads_back_and_an_untagged_label_has_none():
    assert area_rect.tag_of(_group(area_rect.label("M", "a-2", "x: y")), "M") == "a-2"
    assert area_rect.tag_of(_group(area_rect.label("M", None, "x")), "M") is None
    assert area_rect.tag_of(_group("M"), "M") is None
    # Another product's marker is no business of this name's.
    assert area_rect.tag_of(_group("AntennaAreaMarker: drag it"), "M") is None


def test_a_label_that_is_not_one_tag_comes_back_raw_for_the_flow_to_refuse():
    assert area_rect.tag_of(_group("M[a-2: x"), "M") == "[a-2"
    assert area_rect.tag_of(_group("MX: x"), "M") == "X"
    assert area_rect.tag_of(_group("M[]: x"), "M") == "[]"


def test_a_tagged_marker_is_still_found_by_its_name():
    board = fake_pcbnew.Board()
    tagged = _group(area_rect.label("M", "a", "x"))
    board.Add(tagged)
    board.Add(_group("Other: x"))
    assert area_rect.placed_markers(board, "M") == [tagged]


def test_an_item_is_in_one_group_at_most():
    """KiCad's own rule (``EDA_GROUP::AddItem``), which the fake board keeps:
    adopting an item into a second group takes it out of the first -- the
    reason one part's sketch must never adopt another part's arrows."""
    a, b, item = _group("A"), _group("B"), fake_pcbnew.Footprint()
    boardshapes.add_to_group(a, item)
    boardshapes.add_to_group(b, item)
    boardshapes.add_to_group(b, item)
    assert boardshapes.group_items(a) == []
    assert boardshapes.group_items(b) == [item]
    assert item.GetParentGroup() is b


if __name__ == "__main__":
    run_module_tests(globals())
