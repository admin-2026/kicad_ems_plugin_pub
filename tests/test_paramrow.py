"""The parameter table both designers set their geometry in (no KiCad, real wx
stubbed).

``gui/paramrow.py`` is what two flows' rows have in common -- the six controls,
the greying, the picture and the arithmetic of the thumb -- and the reason it
is one module is that the antenna wizard's scan and the coupler designer's
sweep had each written it once and drifted. So what is pinned here is the part
neither of them may disagree about:

  * a row is seven cells, in one order, whatever the flow;
  * a knob the pass may not move is its drawing and its value box and nothing
    else -- no radio, no slider, no min/max, and not greyed ones either -- and
    it is never faded, since it is not competing to be the swept row;
  * greying a held row takes its bounds, its slider and the brightness of its
    picture together, so a table never says one thing with its controls and
    another with its drawings;
  * the thumb and the millimetre it stands for are the same number read two
    ways, and a value outside the span sits on the end nearest it.

What a row *means* is not here and is not tested here: the two flows answer
that differently on purpose (see each section's own suite).

    python3 tests/test_paramrow.py   (or pytest)
"""

import pathlib
import sys
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: F401,E402  (installs wx)
from bare_package import load, run_module_tests  # noqa: E402

paramrow = load("emkit.gui.paramrow")
wx = wx_stub.wx

# A parameter, as much of one as a row reads: a key, a label and the file name
# of its drawing. The core ships no design artwork -- that is a product's --
# so the picture here is one of the core's own marker pictures, which is a
# bundled PNG the loader really finds.
DRAWN = SimpleNamespace(key="length", label="Arm length", icon="marker_feed.png")
UNDRAWN = SimpleNamespace(key="width", label="Track width", icon="")


class _Grid:
    """The FlexGridSizer a row adds its cells to, remembering them in order."""

    def __init__(self):
        self.cells = []

    def Add(self, item, *args, **kwargs):
        self.cells.append(item)


def _row(param=DRAWN, sweepable=True, **kwargs):
    grid = _Grid()
    calls = []
    row = paramrow.ParamRow(
        wx.Panel(),
        grid,
        param,
        sweepable=sweepable,
        on_pick=lambda key: calls.append(("pick", key)),
        on_bound=lambda key: calls.append(("bound", key)),
        on_value=lambda key: calls.append(("value", key)),
        on_slide=lambda key: calls.append(("slide", key)),
        **kwargs,
    )
    return row, grid, calls


# --------------------------------------------------------------------------- #
# the seven cells
# --------------------------------------------------------------------------- #
def test_a_row_is_seven_cells_in_the_tables_own_order():
    row, grid, _ = _row()
    assert len(grid.cells) == paramrow.COLUMNS
    assert grid.cells == [
        row.radio, row.picture, row.lo, row.slider, row.hi, row.value, row.unit
    ]


def test_a_row_says_its_own_unit_and_mm_when_the_knob_does_not():
    """A table may hold millimetres and degrees at once, so the unit is the
    row's, not a heading's."""
    assert _row()[0].unit.GetLabel() == "mm"
    angle = SimpleNamespace(key="arm", label="Arm", icon="", unit="°")
    assert _row(param=angle)[0].unit.GetLabel() == "°"


def test_the_table_opens_with_one_heading_per_column():
    """Including the two blank ones: the radio and the picture go unheaded,
    but their columns still have to be stepped over or every heading after
    them sits over the wrong thing."""
    grid = paramrow.table(wx.Panel())
    assert len(paramrow.HEADINGS) == paramrow.COLUMNS
    assert [item.GetLabel() for item in grid.items] == list(paramrow.HEADINGS)


def test_a_knob_the_pass_cannot_move_is_a_picture_and_a_value():
    """Not greyed controls -- none at all. A range means nothing without a pass
    to run over it, so the four cells that describe one stay empty; the value
    is still typed, so that box stays. The row still fills its seven cells, so
    the table stays a grid."""
    row, grid, _ = _row(param=UNDRAWN, sweepable=False)
    assert row.radio is None and row.slider is None
    assert row.lo is None and row.hi is None
    assert len(grid.cells) == paramrow.COLUMNS
    assert row.value is not None


# --------------------------------------------------------------------------- #
# the label cell
# --------------------------------------------------------------------------- #
def test_the_picture_is_the_label_and_is_loaded_lit_and_faded():
    row, _, _ = _row(name_tip="Arm length")
    assert row.name is None
    assert row.lit.image.path.endswith(DRAWN.icon)
    assert row.lit.image.size == (paramrow.ICON_SIZE,) * 2
    assert row.faded.image.alpha == paramrow.ICON_FADED_ALPHA
    assert row.picture.tooltip == "Arm length"


def test_a_knob_nobody_has_drawn_keeps_its_words():
    row, _, _ = _row(param=UNDRAWN)
    assert row.picture is None
    assert row.name.GetLabel() == UNDRAWN.label


def test_clicking_the_picture_picks_the_row():
    row, _, calls = _row()
    row.picture.fire("EVT_LEFT_DOWN")
    assert calls == [("pick", DRAWN.key)]


def test_every_control_reports_the_row_it_belongs_to():
    """One key per row, so a section can wire one handler for the whole
    table."""
    row, _, calls = _row()
    row.radio.fire("EVT_RADIOBUTTON")
    row.lo.type("1")
    row.hi.type("2")
    row.value.type("3")
    row.slider.adjust(70)
    assert calls == [
        ("pick", DRAWN.key),
        ("bound", DRAWN.key),
        ("bound", DRAWN.key),
        ("value", DRAWN.key),
        ("slide", DRAWN.key),
    ]


# --------------------------------------------------------------------------- #
# holding a row
# --------------------------------------------------------------------------- #
def test_a_held_row_greys_its_range_and_fades_its_picture_together():
    row, _, _ = _row()
    row.enable(False)
    assert row.lo.enabled is False
    assert row.slider.enabled is False
    assert row.hi.enabled is False
    assert row.picture.bitmap is row.faded
    row.enable(True)
    assert row.lo.enabled and row.slider.enabled and row.hi.enabled
    assert row.picture.bitmap is row.lit


def test_the_value_box_is_left_to_the_flow():
    """The one thing about these rows the two designers disagree on: one reads
    the box as the slider's readout, the other as the number to type. So the
    shared greying does not touch it."""
    row, _, _ = _row()
    before = row.value.enabled
    row.enable(False)
    assert row.value.enabled is before


def test_a_row_the_pass_cannot_move_is_never_held():
    """It has nothing to grey, and fading its picture would say it lost a
    competition it was never in."""
    row, _, _ = _row(sweepable=False)
    row.enable(False)
    assert row.picture.bitmap is row.lit


# --------------------------------------------------------------------------- #
# the thumb
# --------------------------------------------------------------------------- #
def test_the_thumb_and_its_millimetre_are_one_number_read_two_ways():
    row, _, _ = _row()
    for value in (10.0, 12.5, 15.0, 20.0):
        row.point_at(value, 10.0, 20.0)
        assert abs(row.value_in(10.0, 20.0) - value) < 1e-9, value


def test_a_value_outside_the_span_sits_on_the_end_nearest_it():
    row, _, _ = _row()
    row.point_at(4.0, 10.0, 20.0)
    assert row.slider.GetValue() == 0
    row.point_at(99.0, 10.0, 20.0)
    assert row.slider.GetValue() == paramrow.STEPS


def test_a_span_of_one_value_leaves_the_thumb_in_the_middle():
    """A degenerate range is a row with nothing to walk; the thumb says so by
    sitting in the middle rather than on an end that means nothing."""
    row, _, _ = _row()
    row.point_at(10.0, 10.0, 10.0)
    assert row.slider.GetValue() == paramrow.STEPS // 2


def test_pointing_a_row_that_has_no_slider_is_not_an_error():
    row, _, _ = _row(param=UNDRAWN, sweepable=False)
    row.point_at(3.0, 1.0, 5.0)  # nothing to move, nothing to raise


# --------------------------------------------------------------------------- #
# whether two boxes hold a span at all
# --------------------------------------------------------------------------- #
def test_a_pair_of_positive_numbers_is_a_span_either_way_round():
    """Typed the wrong way round is the span it obviously means, sorted here so
    that no caller sorts it again -- one of them used to and the other didn't,
    and the one that didn't handed a backwards pair to its sweep."""
    assert paramrow.span(10.0, 20.0) == (10.0, 20.0)
    assert paramrow.span(20.0, 10.0) == (10.0, 20.0)


def test_half_a_pair_is_not_a_span():
    """The case both designers got wrong in opposite directions: a lone min is
    not a range, and a flow that reads it as one is running a sweep the row
    does not describe."""
    assert paramrow.span(10.0, None) is None
    assert paramrow.span(None, 20.0) is None
    assert paramrow.span(None, None) is None


def test_a_bound_at_or_below_zero_is_not_a_span():
    assert paramrow.span(0.0, 20.0) is None
    assert paramrow.span(10.0, -1.0) is None


def test_equal_ends_are_a_span_and_the_flow_decides_what_that_means():
    """One value is a legitimate thing to pin a single candidate to, so it is
    not refused here; a flow that needs the ends apart (a slider to walk, more
    than one candidate to put between them) knows that and this module does
    not."""
    assert paramrow.span(10.0, 10.0) == (10.0, 10.0)


if __name__ == "__main__":
    run_module_tests(globals())
