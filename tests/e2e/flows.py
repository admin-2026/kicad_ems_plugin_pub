"""The antenna flows, as a caller with no window walks them.

Each is the guide's loop on one design: a form, an area, the knobs the
refusal prints pasted in, the footprint placed, preflight, a grid-only pass,
and -- for the L-monopole, the cheapest solve (~25 s) -- a run and its
verdict. The other designs stop at the mesh: what they add is the placement,
and a solve each would put minutes on every publish.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from sandbox import Failed, Flow, cli, pasted, run, settings  # noqa: E402

FORM = {"freq": "2.45", "impedance": "50"}


def no_blockers(payload, _sb):
    if not payload["ok"]:
        raise Failed(f"preflight blocks: {payload['problems']}")


def one_port_at_the_form_frequency(status, sb):
    config = (
        sb.project / "simulation" / "results" / status["id"] / "pcb.yaml"
    ).read_text()
    if "fpattern_ghz: 2.45" not in config:
        raise Failed("the config does not solve at the form's 2.45 GHz")


def judged(payload, _sb):
    verdicts = payload.get("verdicts") or {}
    if verdicts.get("overall") not in ("pass", "warn", "fail") or not verdicts.get(
        "props"
    ):
        raise Failed(f"no verdict: {verdicts}")


def designed(name, design, board, at=None, solve=False):
    area = {"design": design} if at is None else {"design": design, "at": at}
    steps = [
        ("settings", cli("settings", "init")),
        ("form", settings(**FORM)),
        ("area", cli("design", "area", **area)),
        ("knobs", pasted("design", "show", design=design)),
        ("placed", cli("design", "place", design=design)),
        ("clean", cli("preflight", then=no_blockers)),
        ("meshed", run(grid_only=True, timeout=300)),
    ]
    if solve:
        steps += [
            ("solved", run(then=one_port_at_the_form_frequency, timeout=900)),
            ("judged", cli("results", "show", then=judged)),
        ]
    return Flow(name, board, steps)


# The 1x4 patch array (boards/patch_array_1x4): four elements at this pitch
# along Y, each fed from x = 100 toward +x. The patch needs a finer cell than
# its auto one (its feed stub falls off the lattice) and a laminate, since the
# fixture's stackup states no loss tangent.
PITCH = 61.4
ARRAY = dict(
    FORM,
    port_count=4,
    beam="steer",
    beam_theta_deg="-30:15:30",
    beam_phi_deg=90,
    adv__cell_mm=0.5,
    materials__sub0__choice="FR-4",
)


# What the array's form says before the window adds a port: the board's
# needs (ARRAY's cell and laminate) and nothing about ports or a beam.
ARRAY_PAIR_FORM = {
    k: v for k, v in ARRAY.items() if k != "port_count" and not k.startswith("beam")
}


def four_ports_and_a_steered_scan(status, sb):
    config = (
        sb.project / "simulation" / "results" / status["id"] / "pcb.yaml"
    ).read_text()
    if config.count("  - x_mm:") != 4 or "\nflow: antenna\n" not in config:
        raise Failed("the config does not write the array's four ports")
    if "steer_theta_deg: -30:15:30" not in config:
        raise Failed("the config does not write the steered scan")


def marked(count):
    """Steps: the first ``count`` elements' markers, each placed by number."""
    return [
        (
            f"port {n}",
            cli(
                "port",
                port=n,
                at=f"100,{100 + PITCH * (n - 1):g}",
                toward=f"110,{100 + PITCH * (n - 1):g}",
            ),
        )
        for n in range(1, count + 1)
    ]


def array():
    """An array through the command line: the form's port count and beam,
    each element's marker placed by number, preflight, a grid-only pass."""
    steps = [
        ("settings", cli("settings", "init")),
        ("form", settings(**ARRAY)),
        *marked(4),
        ("clean", cli("preflight", then=no_blockers)),
        (
            "meshed",
            run(grid_only=True, then=four_ports_and_a_steered_scan, timeout=300),
        ),
    ]
    return Flow("array", "patch_array_1x4", steps)


def array_pair():
    """Two elements of the array marked and a one-port form: where the window
    takes over (e2e_gui_array.py) to add the port, steer and run. The run is
    held to a fixed 5 ns -- a truncated solve, but a whole one, beams and all
    -- since ringing a patch down costs ~4 minutes per port."""
    steps = [
        ("settings", cli("settings", "init")),
        ("form", settings(**ARRAY_PAIR_FORM, time_auto="false", time=5)),
        *marked(2),
        ("clean", cli("preflight", then=no_blockers)),
    ]
    return Flow("array_pair", "patch_array_1x4", steps)


FLOWS = {
    flow.name: flow
    for flow in (
        # The fixture carries an area marker an older plugin drew: `design
        # area` converts it, and the board has the ground pour a monopole
        # radiates against.
        designed("lmonopole", "lmonopole", "lmonopole_area", solve=True),
        designed("ifa", "ifa", "lmonopole_area"),
        designed("meander", "meander", "lmonopole_area"),
        designed("patch", "patch", "blank_2layer", at="145,132"),
        array(),
        array_pair(),
    )
}

# The flow the core's fault tests start their runs from, and the state its
# board is ready to run at (emkit/tests/e2e/e2e_run_faults.py).
RUNNABLE = ("lmonopole", "clean")
DESIGN = "lmonopole"
# How many port markers a board may carry (one feed here), which is what the
# core's parallel-writer test spreads its writers over.
PORTS = 1

# Dogfood missions (`make dogfood MISSION=<name>`, tests/e2e/dogfood.py):
# where a session starts, through which frontend, what it is after, what
# counts as done, and how long it should take. Past runs: docs/dogfood/.
MISSIONS = {
    "lmonopole-cli": dict(
        flow="lmonopole",
        until="form",
        gui=False,
        minutes=30,
        goal="a 2.45 GHz 50 Ω L-monopole from a filled form, through the command line",
        done="a solved run whose verdict you can explain, and the line to change next",
    ),
    "ifa-gui": dict(
        flow="ifa",
        until="area",
        gui=True,
        minutes=45,
        goal="tune the inverted-F in the window: scan, pick a winner, place it",
        done="a placed footprint and a run of it, judged",
    ),
    "meander-gui": dict(
        flow="meander",
        until="area",
        gui=True,
        minutes=45,
        goal="the meandered monopole through its wizard page, first open to verdict",
        done="a run of the placed winner, judged",
    ),
    "patch-blank": dict(
        flow="patch",
        until="form",
        gui=True,
        minutes=45,
        goal="a 2.45 GHz inset patch on a blank two-layer board",
        done="a run that meshes and solves, or a clear account of what stopped it",
    ),
    "first-open": dict(
        flow="lmonopole",
        until=None,
        gui=True,
        minutes=20,
        fresh=True,
        goal="open the plugin on a board with no stackup and no form, as a newcomer",
        done="every refusal on the way said what to do next",
    ),
    "lmonopole-results": dict(
        flow="lmonopole",
        until="judged",
        gui=True,
        minutes=30,
        goal="read a finished run the way a user does: the report, the grid, the log",
        done="every number on the report explained, or marked as a question",
    ),
}
