"""A real array board, end to end short of the solve (board tier).

``boards/patch_array_1x4.kicad_pcb`` is the 2440 MHz patch fixture four
times at lambda/2 pitch along Y, each element with its numbered port marker.
Its markers are read as four ports in number order, the pre-flight is clean at
``port_count: 4``, and the config ``run start`` writes -- ports, `flow:` and a
steered scan -- is one the bundled solver loads and meshes (``--grid-only``,
under a second: the solve itself is the manual tier, docs/phased-array.md
"As built").

    /usr/bin/python3 tests/test_patch_array.py   (or make test-kicad)
"""

import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import clirun  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from kicad_board import fixture  # noqa: E402

formparams = load("emkit.formparams")
run_verb = load("emkit.agent.verbs.run")
runjob = load("runjob")
settings = load("emkit.settings")
simulate = load("emkit.sim.simulate")

BOARD = "patch_array_1x4"
PITCH = 61.4

# test_agent_start's form for the single patch (its cell and its laminate),
# with the array's two keys and a steered scan.
FORM = dict(
    formparams.starter(("F_Cu", "B_Cu"), 1),
    freq="2.44",
    impedance="50",
    port_count="4",
    beam="steer",
    beam_theta_deg="-30:15:30",
    beam_phi_deg="90",
    **{"adv.cell_mm": "0.5", "materials.sub0.choice": "FR-4"},
)


def test_the_four_markers_are_four_ports_in_number_order():
    params = runjob.apply_ports(fixture(BOARD), {"port_count": "4"})
    ports = params["ports"]
    assert [port["n"] for port in ports] == [1, 2, 3, 4]
    assert [round(-port["y"], 3) for port in ports] == [
        round(100 + PITCH * k, 3) for k in range(4)
    ]
    assert "rotation_deg" not in params  # all four on the grid already


def test_the_pre_flight_is_clean_at_four_ports():
    assert simulate.preflight(fixture(BOARD), {"port_count": "4"}) == []
    # ...and at one port the three left over are named, not refused.
    (warned,) = simulate.preflight(fixture(BOARD), {})
    assert warned.severity == "warn" and "2, 3, 4 are not in this run" in warned.message


def test_the_solver_loads_and_meshes_the_written_config():
    path = fixture(BOARD, into=tempfile.mkdtemp(prefix="array_")).GetFileName()
    sim_dir = os.path.join(os.path.dirname(path), "simulation")
    settings.save(sim_dir, FORM)
    real, run_verb.spawn_worker = run_verb.spawn_worker, lambda *args: None
    try:
        code, payload = clirun.payload("run", "start", "--board", path)
    finally:
        run_verb.spawn_worker = real
    assert code == 0, payload
    text = open(payload["config"], encoding="utf-8").read()
    assert "\nflow: antenna\n" in text and "steer_theta_deg: -30:15:30" in text
    done = subprocess.run(
        [payload["solver"], payload["config"], "--grid-only"],
        cwd=os.path.dirname(payload["config"]),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    assert "4 excitations" in done.stdout


if __name__ == "__main__":
    run_module_tests(globals())
