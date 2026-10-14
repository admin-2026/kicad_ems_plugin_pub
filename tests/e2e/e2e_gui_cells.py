"""The Cell size slider in real KiCad: Scan, pin, Generate grid.

From the CLI-built placed state the window's Scan button runs the solver's
``--cell-scan`` (solver 1.67.0+; the grid's ``"mesh"`` series is 1.68.0, so
this holds where the bundled build is that new -- aarch64 only so far, see
docs/cell-size-slider.md). The slider must then have stops, Auto must be the
blank box with the Auto cell as its placeholder, unticking must pin that
cell, and a grid generation must say which cell its lattice was built at.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import flows  # noqa: E402
import gui  # noqa: E402
from bare_package import run_module_tests  # noqa: E402
from sandbox import Sandbox  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
FLOW, _STATE = flows.RUNNABLE


def test_scan_pin_and_grid_from_the_window():
    flow = flows.FLOWS[FLOW]
    sb = flow.run(until="placed", sandbox=Sandbox.make(f"cells-{FLOW}", flow.board))
    try:
        gui.run(sb, f"{HERE / 'scenarios.py'}:cells_from_the_window", timeout=400)
        seen = json.loads(sb.artifacts.joinpath("cells.json").read_text())
        print(json.dumps(seen, indent=1))
        before, scanned = seen["before"], seen["scanned"]
        assert before["stops"] == [] and "Scan to see" in before["caption"]
        assert len(scanned["stops"]) >= 3, scanned
        assert scanned["stops"] == sorted(scanned["stops"], reverse=True)
        assert scanned["auto"] and scanned["box"] == ""
        auto = scanned["hint"].split()[0]
        assert scanned["caption"].startswith(f"Auto: {auto} mm"), scanned
        assert seen["pinned"]["box"] == auto and not seen["pinned"]["auto"]
        gridded = seen["gridded"]
        assert gridded["auto"] and gridded["used"], gridded
        assert "(" in gridded["caption"], "the rule's terms, from the grid"
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


if __name__ == "__main__":
    run_module_tests(globals())
