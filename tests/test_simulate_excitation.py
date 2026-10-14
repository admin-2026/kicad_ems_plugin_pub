"""The Simulate page's Advanced ▸ Excitation (emkit.gui.sections.excitation).

One pick for the one feed. A continuous wave ends a run on the steady state,
not the ring-down, so the pick relabels the Run section's Auto time too.

    python3 tests/test_simulate_excitation.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import run_module_tests  # noqa: E402
from test_shared_form import _window  # noqa: E402  (the real window, stubbed)


def test_the_pick_is_saved_run_with_and_relabels_auto_time():
    page = _window().simulate
    time = page.pass_knobs.time
    assert page.settings_snapshot()["excitation"] == "pulse"
    assert time.auto.GetLabel() == "Auto (ring-down)"
    page.excitation.restore({"excitation": "cw"})
    assert page.settings_snapshot()["excitation"] == "cw"
    assert time.auto.GetLabel() == "Auto (steady state)"
    params = {}
    page.contribute(params)
    assert params["excitation"] == "cw"


if __name__ == "__main__":
    run_module_tests(globals())
