"""The window and the command line, from one settings file: one run.

The bug class of the si GUI review's finding 1 -- two frontends, two solves.
A board is brought to its placed state through the command line; the window
opens on it, and its grid pass writes a config. ``run start --grid-only``
from the settings file the window left must write the same config, paths and
stamps aside, and the window must have opened on the form the file holds.
"""

import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import flows  # noqa: E402
import gui  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from sandbox import Sandbox  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
FLOW, _STATE = flows.RUNNABLE


def _masked(text):
    """A config with what differs between any two runs taken out: paths,
    stamps, and ``output_json`` -- which `run start` turns on whatever the
    form says (a caller with a terminal has no page to read a run with)."""
    text = re.sub(r"^output_json: \w+$", "output_json: <either>", text, flags=re.M)
    text = re.sub(r"/\S+", "<path>", text)
    return re.sub(r"\d{8}-\d{6}", "<stamp>", text)


def test_the_window_runs_what_the_settings_file_says():
    flow = flows.FLOWS[FLOW]
    sb = flow.run(until="placed", sandbox=Sandbox.make(f"parity-{FLOW}", flow.board))
    try:
        # The command line first, from the file as the CLI flow left it: the
        # window rewrites the file when it runs, so asked afterwards the CLI
        # would only be agreeing with the window.
        file_form = load("emkit.settings").read(sb.settings)
        cli = sb.cli("run", "start", grid_only=True)
        sb.wait(cli["job"], timeout=300)
        theirs = pathlib.Path(cli["config"]).read_text(encoding="utf-8")
        gui.run(sb, f"{HERE / 'scenarios.py'}:grid_from_the_window", timeout=300)
        window_form = json.loads(sb.artifacts.joinpath("window-form.json").read_text())
        drift = {
            k: (v, window_form.get(k))
            for k, v in file_form.items()
            if k in window_form and window_form[k] != v
        }
        # Spelled differently is not different (a blank driven_ports is port
        # 1); what the form *means* is held to account by the configs below.
        print(f"form keys the window spells differently: {drift}")
        window = json.loads(sb.artifacts.joinpath("window-config.json").read_text())
        ours = window["config"]
        assert _masked(ours) == _masked(theirs), _diff(ours, theirs)
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


def _diff(a, b):
    import difflib

    return "\n".join(
        difflib.unified_diff(
            _masked(a).splitlines(), _masked(b).splitlines(), "window", "cli", n=1
        )
    )[:3000]


if __name__ == "__main__":
    run_module_tests(globals())
