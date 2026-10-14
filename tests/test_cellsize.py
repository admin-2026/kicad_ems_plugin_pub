"""The cell-size range: the rules a pair of the two knobs must satisfy.

``cell_mm`` and ``cell_max_mm`` are one control with two sides, and what the
window promises about them is text: four combinations mean four different
things, and two of them mean nothing the solver will accept. The rules are
pure (no wx, no board), so they are checked here rather than through a live
pane -- the pane's own coverage is tests/test_advanced_pane.py, which sees
these two fields like any other Advanced field.

    python3 tests/test_cellsize.py
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

knobs = load("emkit.cellsize.knobs")


def test_blank_zero_and_junk_all_mean_leave_it_to_the_solver():
    # 0 is how every mesh knob spells "auto", so a typed 0 and an empty field
    # are the same knob; a half-typed one is not an error while the caption is
    # being redrawn on it (the strict parse belongs to the run).
    for text in ("", "   ", "0", "0.0", "-1", "abc", "0.", None):
        assert knobs.value(text) is None, text
    assert knobs.value("0.2") == 0.2
    assert knobs.value(" 0.5 ") == 0.5


def test_a_start_above_the_ceiling_is_an_empty_range():
    # CFG-042: no cell satisfies both keys, so neither is the one that wins.
    problem = knobs.problem("0.4", "0.2")
    assert "cell_mm 0.4 mm" in problem and "cell_max_mm 0.2 mm" in problem
    assert "empty range" in problem
    # Equal is a range of exactly one cell; finer than the ceiling is the
    # ordinary case; and with no ceiling there is nothing to contradict.
    assert knobs.problem("0.2", "0.2") is None
    assert knobs.problem("0.1", "0.2") is None
    assert knobs.problem("0.4", "") is None


def test_a_floor_above_the_ceiling_can_never_bind():
    # CFG-043: the ceiling bounds every base cell the config permits, so a
    # coarser floor is a knob that would silently do nothing.
    problem = knobs.problem("", "0.2", floors=(("feature_min_cell_mm", "0.3"),))
    assert "feature_min_cell_mm 0.3 mm" in problem and "cell_max_mm 0.2 mm" in problem
    # An automatic floor (0) is derived from the cell and follows the ceiling.
    assert knobs.problem("", "0.2", floors=(("feature_min_cell_mm", "0"),)) is None
    # No ceiling: a floor has nothing to be above.
    assert knobs.problem("", "0", floors=(("via_min_cell_mm", "9"),)) is None


if __name__ == "__main__":
    run_module_tests(globals())
