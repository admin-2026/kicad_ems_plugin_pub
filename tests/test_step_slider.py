"""widgets.StepSlider: a slider over a list of stops, read as stops.

python3 tests/test_step_slider.py
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: F401,E402  (installs wx / pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

widgets = load("emkit.gui.widgets")


def _slider(stops, value=None):
    return widgets.StepSlider(object(), ("◀ a", "b ▶"), stops, value)


def test_a_pick_is_heard_as_the_stop_picked():
    slider = _slider(["fast", "mid", "slow"], "mid")
    assert slider.stop == "mid"
    picked = []
    slider.bind_pick(picked.append)
    slider.adjust(2)
    assert picked == ["slow"] and slider.stop == "slow"


def test_show_moves_the_thumb_to_a_stop_and_ignores_one_that_is_not():
    slider = _slider([1, 2, 3, 4], 2)
    assert slider.show(4) and slider.stop == 4
    assert not slider.show(9) and slider.stop == 4


def test_an_empty_list_is_no_stop_and_a_new_list_re_ranges():
    slider = _slider(())
    picked = []
    slider.bind_pick(picked.append)
    slider.adjust(1)
    assert slider.stop is None and picked == []
    slider.set_stops([0.5, 0.4, 0.3])
    assert slider.GetMax() == 2
    slider.adjust(2)
    assert picked == [0.3]


if __name__ == "__main__":
    run_module_tests(globals())
