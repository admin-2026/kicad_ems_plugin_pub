"""The board tier runs somewhere (F11).

The board tests used to skip in every run there was: one pytest process held
the pcbnew stand-in, and KiCad's own Python had no pytest. Under
``make test-kicad`` this file runs, and the one thing it asks is the one thing
that tier exists for -- KiCad's own library, not the stand-in. Under
``make test`` it skips with the reason, like every board test.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import run_module_tests  # noqa: E402
from kicad_board import pcbnew  # noqa: E402


def test_the_board_tier_loads_kicads_own_pcbnew():
    assert pcbnew().GetBuildVersion()


if __name__ == "__main__":
    run_module_tests(globals())
