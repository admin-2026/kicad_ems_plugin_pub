"""The Simulate page folded at one port and unfolded from two, in real KiCad,
and an array simulated from it.

A new user's page is the one-marker box plus Add a port; four ports show the
count, the rows and a live Beam box; back to one folds it to exactly the page
it started as. Screenshots of each are kept in the sandbox's artifacts for the
look the stubbed suite cannot judge (docs/phased-array.md, step 12). The
Beam box is then worked by hand -- real clicks and keystrokes through X, so
GTK's own handling of each control is what is tested -- and judged off the
screen after every step, through a close and reopen. Then a two-element
array is run from the window -- two, because the pair is already
~4 minutes held to 5 ns, and nothing the window does changes past two.

    pytest -o python_files='e2e_*.py' tests/e2e/e2e_gui_array.py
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


def test_the_page_folds_and_unfolds():
    sb = Sandbox.make("gui-array", "patch_antenna")
    try:
        gui.run(sb, f"{HERE / 'array_scenarios.py'}:fold_and_unfold", timeout=300)
        seen = json.loads(sb.artifacts.joinpath("array.json").read_text())
        new, four, back = seen["new"], seen["four"], seen["refolded"]
        assert new["folded"] and new["title"] == "Feed marker" and new["add"]
        assert not new["slider"] and not new["beam_shown"]
        assert four["rows"] == [1, 2, 3, 4] and four["slider"] and not four["add"]
        assert four["beam_live"]
        assert four["settings"]["port_count"] == "4"
        assert four["settings"]["beam_theta_deg"] == "-30:15:30"
        assert four["settings"]["beam_phi_deg"] == "90:90:180"
        assert not seen["scan_on_screen_none"] and not seen["scan_on_screen_weights"]
        assert back["settings"] == new["settings"]
        assert {k: v for k, v in back.items() if k != "settings"} == {
            k: v for k, v in new.items() if k != "settings"
        }
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    print(f"\nscreenshots in {sb.artifacts}")


def test_the_beam_box_by_hand():
    """Every control of the Beam box worked with the mouse and the keyboard,
    as a user does, and what it shows judged after each step."""
    sb = Sandbox.make("gui-beam", "patch_antenna")
    try:
        gui.run(sb, f"{HERE / 'array_scenarios.py'}:beam_by_hand", timeout=300)
        seen = json.loads(sb.artifacts.joinpath("beam.json").read_text())
        four = seen["four"]
        assert (four["count"], four["count_box"], four["slider"]) == (4, 4, 4)
        assert four["mode"] == "none" and four["picture"] and not four["steer"]
        assert four["dialogs"] == []  # Enter committed the count, ran nothing

        steer = seen["steer"]
        assert steer["mode"] == "steer" and steer["picture"] and steer["steer"]
        assert steer["mode_text"].startswith("Steer:")
        assert not any(scan["on"] for scan in steer["scans"].values())
        assert steer["beams"] is None and steer["phases"] == []

        theta = seen["theta_scan"]
        assert theta["scans"]["beam_theta_deg"] == {"on": True, "from": "from -30° to"}
        assert not theta["scans"]["beam_phi_deg"]["on"]
        assert theta["beams"] == "5 beams"
        assert theta["settings"]["beam_theta_deg"] == "-30:15:30"
        assert theta["settings"]["beam_phi_deg"] == "0"

        both = seen["both_scans"]
        assert both["scans"]["beam_phi_deg"] == {"on": True, "from": "from 0° to"}
        assert both["beams"] == "10 beams, one per θ, φ pair"
        assert both["settings"]["beam_phi_deg"] == "0:90:90"

        backwards = seen["backwards"]
        assert backwards["beams"] == ""  # the run will name it; no count
        assert backwards["settings"]["beam_phi_deg"] == "0:90:-90"

        off = seen["one_off"]  # three still driven: live, port 2 written 0
        assert not off["reason"] and off["theta_live"] and not off["amp2_live"]
        assert off["settings"]["driven_ports"] == "1 3 4"
        assert off["settings"]["beam_amplitude"] == "1 0 1 1"

        alone = seen["one_driven"]  # nothing to combine: greyed, with why
        assert alone["reason"] and not alone["theta_live"]
        assert alone["settings"]["driven_ports"] == "1"
        assert not any(k.startswith("beam") for k in alone["settings"])

        weights = seen["weights"]
        assert weights["mode"] == "weights" and weights["picture"]
        assert not weights["steer"] and weights["phases"] == [1, 2, 3, 4]
        assert not any(scan["on"] for scan in weights["scans"].values())
        assert weights["settings"]["beam_phase_deg"] == "0 -90 -180 -270"
        assert weights["settings"]["driven_ports"] == ""

        back = seen["reopened"]
        assert back["settings"] == weights["settings"]
        assert back["mode"] == "weights" and back["phases"] == [1, 2, 3, 4]
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    print(f"\nscreenshots in {sb.artifacts}")


def test_the_window_simulates_a_steered_pair():
    """Two elements marked, a one-port form: the window adds the port, steers
    the beam with φ scanned and runs it. The config it wrote has both ports
    and the steer, and the run's dump has a beam per φ, matched by its TARC."""
    flow = flows.FLOWS["array_pair"]
    sb = flow.run(until="clean", sandbox=Sandbox.make("gui-array-run", flow.board))
    try:
        gui.run(sb, f"{HERE / 'array_scenarios.py'}:simulate_a_pair", timeout=1200)
        seen = json.loads(sb.artifacts.joinpath("array-run.json").read_text())
        assert seen["form"]["rows"] == [1, 2] and seen["form"]["beam_live"]
        config = seen["config"]
        assert config.count("  - x_mm:") == 2 and "\nflow: antenna\n" in config
        assert "steer_theta_deg: 30" in config
        assert "steer_phi_deg: 0:90:90" in config
        # The φ scan, one beam per angle, each matched by its TARC.
        steers = [b["steer"][:2] for b in seen["beams"]]
        assert steers == [[30, 0], [30, 90]], seen["beams"]
        for b in seen["beams"]:
            assert {"tarc", "active"} <= set(b["sweep"]), seen["beams"]
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


if __name__ == "__main__":
    run_module_tests(globals())
