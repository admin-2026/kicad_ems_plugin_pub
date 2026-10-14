"""The window's own life, in real KiCad: what only the window has.

From the CLI-built placed state: a second toolbar press raises the one
window rather than opening another; closing and reopening it puts every
control back where it was left; and the handlers a user waits on -- the
refresh on activate, a page switch -- stay inside a budget (the 390 ms
post-scan lag of an earlier review was found by hand; this finds the next).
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
# Seconds a handler a user waits on may take, on this sandbox.
BUDGET_S = 0.25


def test_the_window_comes_back_as_it_was_left_and_answers_quickly():
    flow = flows.FLOWS[FLOW]
    sb = flow.run(until="placed", sandbox=Sandbox.make(f"window-{FLOW}", flow.board))
    try:
        gui.run(sb, f"{HERE / 'scenarios.py'}:window_life", timeout=300)
        life = json.loads(sb.artifacts.joinpath("window-life.json").read_text())
        assert not life["moved"], f"reopened elsewhere: {life['moved']}"
        assert not life["unnamed"], f"no control named for: {life['unnamed']}"
        slow = {k: round(v, 3) for k, v in life["timings"].items() if v > BUDGET_S}
        assert not slow, f"over the {BUDGET_S} s budget: {slow}"
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


if __name__ == "__main__":
    run_module_tests(globals())
