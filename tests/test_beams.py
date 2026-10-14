"""The Beam box's keys, read and written (beams.py, pure).

One assert per refusal, and each mode's block compared as text against the
YAML the proposal shows (docs/phased-array.md, "The Beam box").

    python3 tests/test_beams.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

beams = load("beams")
ports_mod = load("ports")


def _ports(count=4, driven="1 2 3"):
    ports = ports_mod.AntennaPorts()
    ports.restore({"port_count": str(count), "driven_ports": driven})
    return ports


def _refused(form, ports=None):
    try:
        beams.read(form, ports or _ports())
    except RuntimeError as exc:
        return str(exc)
    raise AssertionError(f"expected a refusal for {form}")


STEER = {"beam": "steer", "beam_theta_deg": "-30:15:30", "beam_phi_deg": "90"}


def test_none_is_no_beam_and_no_block():
    assert beams.read({}, _ports()) is None
    assert beams.read({"beam": "none"}, _ports(driven="1")) is None
    assert beams.lines(None) == []


def test_a_steered_scan_is_the_proposals_block():
    beam = beams.read({**STEER, "beam_amplitude": "0.5 1 1 0.5"}, _ports())
    assert "\n".join(beams.lines(beam)) == (
        "beams:\n"
        "  - name: steer\n"
        "    steer_theta_deg: -30:15:30\n"
        "    steer_phi_deg: 90\n"
        "    ports: 0.5, 1, 1, 0"
    )


def test_a_blank_amplitude_list_is_untapered():
    beam = beams.read({**STEER, "beam_theta_deg": "30"}, _ports(driven=""))
    assert beam.amplitudes == (1.0,) * 4 and beam.theta == "30"


def test_fixed_weights_are_the_proposals_block():
    beam = beams.read(
        {
            "beam": "weights",
            "beam_amplitude": "0.5 1 1 0.5",
            "beam_phase_deg": "0 -90 -180 -270",
        },
        _ports(),
    )
    assert "\n".join(beams.lines(beam)) == (
        "beams:\n  - name: weights\n    ports: 0.5@0, 1@-90, 1@-180, 0"
    )


def test_the_refusals_name_the_field():
    assert "Beam amplitude: 3 value(s) for 4 ports" in _refused(
        {**STEER, "beam_amplitude": "1 1 1"}
    )
    assert "Beam amplitude: port 2 is 0" in _refused(
        {**STEER, "beam_amplitude": "1 0 1 1"}
    )
    assert "Beam θ: blank" in _refused({**STEER, "beam_theta_deg": ""})
    assert "Beam φ: blank" in _refused({**STEER, "beam_phi_deg": " "})
    assert "Beam phase: blank" in _refused({"beam": "weights"})
    assert "Beam phase: 2 value(s)" in _refused(
        {"beam": "weights", "beam_phase_deg": "0 90"}
    )
    assert "step is above 0" in _refused({**STEER, "beam_theta_deg": "-30:0:30"})
    # The solver's own refusals, said here first, naming the field.
    assert "step is above 0" in _refused({**STEER, "beam_theta_deg": "30:-15:-30"})
    assert "runs up" in _refused({**STEER, "beam_phi_deg": "90:10:0"})
    assert "more than 3601 angles" in _refused({**STEER, "beam_phi_deg": "0:0.01:90"})
    assert "from:step:to" in _refused({**STEER, "beam_theta_deg": "-30::30"})
    assert "not a number" in _refused({**STEER, "beam_theta_deg": "up"})
    assert "not one of none, steer, weights" in _refused({"beam": "sideways"})


def test_phi_scans_too_and_the_count_is_the_solvers():
    lines = beams.lines(beams.read({**STEER, "beam_phi_deg": "0:45:315"}, _ports()))
    assert "    steer_phi_deg: 0:45:315" in lines
    assert [beams.angles(t) for t in ("30", "-30:15:30", "0:45:315", "0:7:20")] == [
        1,
        5,
        8,
        3,
    ]
    assert beams.angles("") is None and beams.angles("90:10:0") is None


def test_the_drive_is_written_over_the_counted_ports_only():
    # Not "1 3 4 5 ... 64": the ports past the count are not in the run.
    ports = ports_mod.AntennaPorts()
    ports.set_count(4)
    ports.drive.discard(2)
    assert ports.snapshot()["driven_ports"] == "1 3 4"
    back = ports_mod.AntennaPorts()
    back.restore(ports.snapshot())
    assert back.driven() == [1, 3, 4]
    back.set_count(5)  # a port the count reaches later is driven, as ever
    assert back.driven() == [1, 3, 4, 5]


def test_a_beam_needs_two_driven_ports_naming_both_fields():
    why = _refused(STEER, _ports(driven="2"))
    assert "Beam: steer needs two driven ports" in why and "driven_ports" in why


if __name__ == "__main__":
    run_module_tests(globals())
