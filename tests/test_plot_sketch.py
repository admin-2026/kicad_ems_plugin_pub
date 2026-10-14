"""Plotting the gerbers with a designer's sketch off the board.

Every designer draws its candidate on the board as the copper it would be, on
the layer it would be etched on -- which is real copper as far as the plotter
is concerned. So a pass strips it before it plots and hands it back afterwards
(SolverSection.plot_gerbers), and the half worth holding shut is the second
one: a plot that *raised* is exactly when the sketch has to come back, because
the pass is over, the form is still on screen, and nothing else is coming to
redraw the board.

    python3 tests/test_plot_sketch.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: F401,E402  (installs the empty wx / pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

solver = load("emkit.gui.sections.solver")
simulate = load("emkit.sim.simulate")


class _Section(solver.SolverSection):
    """A section that drives no solver: the two sketch hooks, counted."""

    def __init__(self, drawn=1):
        super().__init__(None)  # no page: nothing here reaches one
        self.drawn = drawn
        self.redrawn = 0

    def _clear_sketch(self):
        return self.drawn

    def _redraw_sketch(self):
        self.redrawn += 1


def _run(section, fn):
    saved = simulate.plot_gerbers
    simulate.plot_gerbers = fn
    try:
        return section.plot_gerbers(object(), "/tmp/gerbers")
    finally:
        simulate.plot_gerbers = saved


def test_the_sketch_comes_back_after_the_plot():
    section = _Section()
    assert _run(section, lambda board, out: {"copper": out}) == {
        "copper": "/tmp/gerbers"
    }
    assert section.redrawn == 1


def test_the_sketch_comes_back_when_the_plot_fails():
    """The case the flows used to get wrong on their own: the pass is over and
    the board would be left blank until the window next lost the focus."""
    section = _Section()

    def boom(board, out):
        raise RuntimeError("no plotter")

    try:
        _run(section, boom)
    except RuntimeError:
        pass
    else:
        raise AssertionError("the plot's failure must reach the caller")
    assert section.redrawn == 1


def test_nothing_drawn_is_nothing_to_put_back():
    """A flow with no sketch at all (the simulate view's run) overrides neither
    hook, and this is a plot."""
    section = _Section(drawn=0)
    _run(section, lambda board, out: {})
    assert section.redrawn == 0


if __name__ == "__main__":
    run_module_tests(globals())
