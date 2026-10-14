"""The area topic's flags, built from what the designs declare.

`design area` drops a rectangle, and what is drawn *in* that rectangle is the
flow's: the antenna marker carries a feed arrow, the coupler's carries nothing
but its corners. The flags for those extras used to be a list inside each
product's verb, which made a marker a thing only the verb could grow. Here they
are declared by the design and the parser is built from the declaration, so
these are the tests for the part that turns one into the other.

Text only -- nothing here loads a board or places a marker; the marker itself
is tested where it is drawn.

    python3 tests/test_areaverb.py   (or pytest)
"""

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

areaverb = load("emkit.agent.areaverb")
area_rect = load("emkit.markers.area_rect")

EDGES = ("bottom", "top", "left", "right")


# --------------------------------------------------------------------------- #
# Stand-ins for two topologies with different markers, which is the case the
# whole module exists for and neither product has yet.
# --------------------------------------------------------------------------- #
class _Plain:
    """A design whose marker is its rectangle and nothing else."""

    key = "plain"
    area_params = ()


class _Arrowed:
    """A design whose marker carries a feed arrow -- the antenna's shape, with
    its starting position a fact about the topology rather than a constant."""

    key = "arrowed"
    feed_frac = 0.3
    area_params = (
        areaverb.AreaParam(
            "feed_edge", "Feed edge", kind=str, choices=EDGES, default=EDGES[0]
        ),
        areaverb.AreaParam(
            "feed_frac", "Feed position", default=lambda design: design.feed_frac
        ),
    )


DESIGNS = (_Plain(), _Arrowed())


def _parsed(designs, argv):
    parser = argparse.ArgumentParser(prog="design area")
    areaverb.add_args(parser, designs)
    return parser.parse_args(argv)


# --------------------------------------------------------------------------- #
# The declaration
# --------------------------------------------------------------------------- #
class _Group:
    def __init__(self, label):
        self.label = label

    def GetName(self):
        return self.label


def test_an_untagged_marker_is_one_to_a_board():
    """A flow whose markers carry no tag (the antenna) keeps its rule: any
    marker on the board is the one a second would stand beside."""
    markers = [_Group(area_rect.label("M", None, "x"))]
    assert areaverb.same_tag(markers, "M", None) == markers


def test_a_tagged_marker_is_one_per_tag():
    a = _Group(area_rect.label("M", "a", "x"))
    b = _Group(area_rect.label("M", "a-2", "x"))
    loose = _Group(area_rect.label("M", None, "x"))
    assert areaverb.same_tag([a, b, loose], "M", "a-2") == [b]
    assert areaverb.same_tag([a, loose], "M", "a-2") == []


def test_a_knob_is_named_once_and_spelled_everywhere_from_that():
    """The key is the flag *and* the keyword ``place_marker`` is called with,
    so the command line and the marker cannot drift apart -- which is the whole
    reason a knob is one object rather than an add_argument plus a call."""
    param = _Arrowed.area_params[1]
    assert param.key == "feed_frac"
    assert param.flag == "--feed-frac"
    assert areaverb.knobs(_Arrowed(), _parsed(DESIGNS, []))["feed_frac"] == 0.3


def test_the_parser_is_every_designs_knobs_and_says_whose_each_one_is():
    """argparse builds before it parses, so the flags exist before --design has
    been read: every design's knobs are offered, and the help has to say which
    designs actually have them or it promises a knob that will be refused."""
    parser = argparse.ArgumentParser(prog="design area")
    areaverb.add_args(parser, DESIGNS)
    text = parser.format_help()
    assert "--at" in text and "--width" in text and "--layer" in text
    assert "--feed-frac" in text
    assert "(arrowed only)" in text
    # ...and a knob every design has is nobody's in particular.
    both = (_Arrowed(), _Arrowed())
    parser = argparse.ArgumentParser(prog="design area")
    areaverb.add_args(parser, both)
    assert "only)" not in parser.format_help()


def test_a_design_with_no_knobs_gets_the_rectangle_and_no_more():
    """The coupler's case: four flags, and `knobs` hands its marker an empty
    dict -- ``place_marker(board, n, w, h, at=centre, **{})`` is the call it
    already had."""
    assert areaverb.knobs(_Plain(), _parsed(DESIGNS, [])) == {}


def test_only_the_chosen_designs_knobs_may_be_given_to_it():
    """The cost of one parser for every design: --feed-frac parses cleanly
    against a design that has no arrow. Refused by name rather than dropped on
    the floor, which is the exact failure this surface exists to stop."""
    args = _parsed(DESIGNS, ["--feed-frac", "0.5"])
    try:
        areaverb.knobs(_Plain(), args)
    except RuntimeError as exc:
        assert "--feed-frac" in str(exc) and "plain" in str(exc)
        assert "arrowed" in str(exc)  # whose knob it is, so the fix is obvious
    else:
        raise AssertionError("a knob this design has no marker for is not its knob")


def test_the_refusal_is_measured_against_the_designs_the_flags_came_from():
    """``add_args`` leaves the design list on the parsed arguments, so what a
    flag is refused against is the list the flag was built from. A verb that
    had to hand the list in a second time could hand in a different one and
    refuse the wrong things."""
    args = _parsed(DESIGNS, ["--feed-frac", "0.5"])
    assert getattr(args, areaverb.DESIGNS_DEST) == DESIGNS
    # ...and with nothing stashed (a parser built by hand), a design is judged
    # against itself: its own knobs work, and there is nobody else's to refuse.
    import types

    bare = types.SimpleNamespace(feed_frac=0.5, feed_edge=None)
    assert areaverb.knobs(_Arrowed(), bare)["feed_frac"] == 0.5


def test_what_the_caller_typed_wins_over_what_the_design_would_have():
    args = _parsed(DESIGNS, ["--feed-edge", "left", "--feed-frac", "0.75"])
    assert areaverb.knobs(_Arrowed(), args) == {
        "feed_edge": "left",
        "feed_frac": 0.75,
    }
    # 0 is a position on the edge, not a missing one: the default may only
    # stand in for a flag that was never passed.
    args = _parsed(DESIGNS, ["--feed-frac", "0"])
    assert areaverb.knobs(_Arrowed(), args)["feed_frac"] == 0.0


def test_a_designs_own_default_comes_from_the_design():
    """A patch is centred on its feed and an L wants a third along, so the
    starting position is a fact about the topology -- a callable default, not a
    number the core could hold."""

    class _Centred(_Arrowed):
        key = "centred"
        feed_frac = 0.5

    assert areaverb.knobs(_Centred(), _parsed(DESIGNS, []))["feed_frac"] == 0.5


def test_a_closed_set_stays_closed_on_the_command_line():
    parser = argparse.ArgumentParser(prog="design area")
    areaverb.add_args(parser, DESIGNS)
    parser.exit_on_error = False
    try:
        parser.parse_args(["--feed-edge", "diagonal"])
    except (argparse.ArgumentError, SystemExit):
        pass
    else:
        raise AssertionError("'diagonal' is not an edge of a rectangle")


def test_one_flag_is_one_knob_and_two_designs_may_not_disagree():
    """Two designs spelling the same key differently would each get the other's
    parsing, and one of them would silently win. A load-time failure with both
    names in it instead."""

    class _Odd:
        key = "odd"
        area_params = (areaverb.AreaParam("feed_edge", "Edge", kind=float),)

    try:
        areaverb.declared((_Arrowed(), _Odd()))
    except ValueError as exc:
        assert "'feed_edge'" in str(exc) and "arrowed" in str(exc) and "odd" in str(exc)
    else:
        raise AssertionError("one flag cannot be parsed two ways")
    # Declaring it the *same* way is what a shared marker looks like, and is
    # fine: the owners simply both get named.
    assert areaverb.declared((_Arrowed(), _Arrowed())) == [
        (_Arrowed.area_params[0], ("arrowed", "arrowed")),
        (_Arrowed.area_params[1], ("arrowed", "arrowed")),
    ]


# --------------------------------------------------------------------------- #
# The rectangle, which is every marker's
# --------------------------------------------------------------------------- #
OUTLINE = [10.0, 20.0, 110.0, 80.0]


def test_a_missing_position_is_refused_with_the_board_to_aim_by():
    """The one place on this surface that refuses rather than defaults: the
    window's answer is to drop it and let the user drag, and a caller with no
    mouse cannot take that up. So the refusal prints what they cannot otherwise
    learn -- where this board is, and a --at they can paste."""
    try:
        areaverb.centre(None, OUTLINE, 20.0, 10.0, "It belongs over board.")
    except RuntimeError as exc:
        assert "--at 60,50" in str(exc)  # the outline's own middle
        assert "20 × 10 mm" in str(exc)
        assert "It belongs over board." in str(exc)  # the flow's own half
    else:
        raise AssertionError("a marker has to go somewhere somebody chose")


def test_a_board_with_no_outline_says_that_instead_of_a_number():
    try:
        areaverb.centre(None, [], 20.0, 10.0, "belongs")
    except RuntimeError as exc:
        assert "no outline (no Edge.Cuts)" in str(exc)
    else:
        raise AssertionError("no outline is still no position")


def test_a_position_that_was_given_is_simply_parsed():
    assert areaverb.centre("60,50", OUTLINE, 20.0, 10.0, "x") == (60.0, 50.0)


def test_the_rectangle_is_the_centre_and_the_size_and_is_reported_not_judged():
    placed = area_rect.centred_rect((60.0, 50.0), 20.0, 10.0)
    assert placed == [50.0, 45.0, 70.0, 55.0]
    assert areaverb.inside(placed, OUTLINE) is True
    # Hanging off the edge is a thing to say plainly, not to refuse: the
    # window's own default drop is outside the outline.
    assert (
        areaverb.inside(area_rect.centred_rect((5.0, 50.0), 20.0, 10.0), OUTLINE)
        is False
    )
    # ...and with no outline there is nothing to be inside of.
    assert areaverb.inside(placed, []) is None


def test_every_rectangle_asks_for_its_position_in_the_same_words():
    """Both flows' `design area` is the same topic with a different drawing in
    it, and a caller who has read one help page has read the other."""
    assert "X,Y in KiCad mm" in areaverb.AT_HELP
    assert "User.1 … User.9" in areaverb.LAYER_HELP


if __name__ == "__main__":
    run_module_tests(globals())
