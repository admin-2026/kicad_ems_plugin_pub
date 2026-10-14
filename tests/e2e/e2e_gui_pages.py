"""The pages a finished run is read on, in the plugin's own browser.

No other test opens one, and the blank report a ``port_resistance: inf``
run once gave (solver 1.25.0) shipped that way. From a solved state (the
product's flow to ``judged``), the report page and the grid page load in
wx.html2 inside KiCad, with every script error and console.error collected:
none is allowed, and each page must draw something (text, a table or a
canvas).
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


def test_a_runs_pages_load_clean_and_draw_something():
    flow = flows.FLOWS[FLOW]
    sb = flow.run(until="judged", sandbox=Sandbox.make(f"pages-{FLOW}", flow.board))
    try:
        gui.run(sb, f"{HERE / 'scenarios.py'}:report_pages", timeout=300)
        pages = json.loads(sb.artifacts.joinpath("pages.json").read_text())
        for name, read in pages.items():
            assert not read["errors"], f"{name}: {read['errors']}"
            drew = read["text"] > 200 or read["canvases"] or read["tables"]
            assert drew, f"{name} drew nothing: {read}"
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


if __name__ == "__main__":
    run_module_tests(globals())
