"""Whose a port marker is: ``put_marker``'s ``owner``, on a fake board.

A flow with one structure to a board identifies a marker by its number, as it
always has (the antenna, the simulate view's Ports box). A flow with several
-- each with its own port 1 -- identifies it by an owner written into the
marker's hidden Value field, and the number becomes the board's indexing,
which the user may change.

    python3 tests/test_marker_owner.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fake_pcbnew  # noqa: E402
import wx_stub  # noqa: F401,E402  (installs the stand-in pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

feed_marker = load("emkit.markers.feed_marker")


def _put(board, at, port=0, owner=""):
    return fake_pcbnew.with_kicad(
        board,
        lambda: feed_marker.put_marker(
            board, 1, 1.0, at, (at[0] + 1.0, at[1]), port=port, owner=owner
        ),
    )


def _markers(board):
    """``{(number, owner): x}`` for every placed marker."""
    return {
        (feed_marker.marker_port(fp), feed_marker.marker_owner(fp)): round(
            fp.GetPosition().x / 1e6, 3
        )
        for fp in feed_marker.marker_footprints(board)
    }


def test_without_an_owner_a_marker_is_its_number():
    board = fake_pcbnew.Board()
    _put(board, (10.0, 5.0), port=2)
    _put(board, (20.0, 5.0), port=2)
    assert _markers(board) == {(2, ""): 20.0}


def test_a_hand_placed_marker_has_no_owner():
    board = fake_pcbnew.Board()
    _put(board, (10.0, 5.0), port=1)
    (fp,) = feed_marker.marker_footprints(board)
    assert feed_marker.marker_owner(fp) == ""


def test_with_an_owner_a_marker_is_found_by_it_and_keeps_its_number():
    """Another owner's marker of the same number is never touched, and a
    marker the user renumbered keeps the number it was given."""
    board = fake_pcbnew.Board()
    _put(board, (10.0, 5.0), port=1, owner="a:1")
    _put(board, (30.0, 5.0), port=1, owner="b:1")
    assert _markers(board) == {(1, "a:1"): 10.0, (1, "b:1"): 30.0}
    (mine,) = [
        fp
        for fp in feed_marker.marker_footprints(board)
        if feed_marker.marker_owner(fp) == "a:1"
    ]
    mine.reference.SetText("7")  # renumbered in KiCad
    _put(board, (12.0, 5.0), port=1, owner="a:1")
    assert _markers(board) == {(7, "a:1"): 12.0, (1, "b:1"): 30.0}


if __name__ == "__main__":
    run_module_tests(globals())
