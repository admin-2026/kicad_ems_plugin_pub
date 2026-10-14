"""Writing a physical stackup into a board that has none (``board stackup``).

The block is written in KiCad's own shape and read back by the same reader a
run uses, so what this writes is what pre-flight and the config see.

    python3 tests/test_stackup_write.py   (or pytest)
"""

import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

stackup = load("emkit.kicad.stackup")
simulate = load("emkit.sim.simulate")

BOARD = """(kicad_pcb
\t(version 20241229)
\t(setup
\t\t(pad_to_mask_clearance 0)
\t)
)
"""


def _written(copper, gaps):
    text = stackup.with_stackup(BOARD, stackup.stackup_sexpr(copper, 0.035, gaps))
    path = os.path.join(tempfile.mkdtemp(prefix="stackup_"), "b.kicad_pcb")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path, text


def test_what_is_written_is_what_a_run_reads():
    path, _text = _written(
        ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"],
        [(0.2, 4.3, 0.02), (1.1, 4.6, 0.02), (0.2, 4.3, 0.02)],
    )
    entries = stackup.read_stackup(path)
    copper = [e for e in entries if e["kind"] == "copper"]
    gaps = [e for e in entries if e["kind"] == "dielectric"]
    assert [e["name"] for e in copper] == ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    assert [g["sublayers"] for g in gaps] == [
        [(0.2, 4.3, 0.02)],
        [(1.1, 4.6, 0.02)],
        [(0.2, 4.3, 0.02)],
    ]
    assert (
        simulate.stackup_problems(entries, ["F_Cu", "In1_Cu", "In2_Cu", "B_Cu"]) == []
    )


def test_a_board_that_has_one_is_refused_and_so_is_a_wrong_gap_count():
    _path, text = _written(["F.Cu", "B.Cu"], [(1.5, 4.5, 0.02)])
    for call in (
        lambda: stackup.with_stackup(text, "(stackup)"),
        lambda: stackup.stackup_sexpr(["F.Cu", "B.Cu"], 0.035, []),
        lambda: stackup.with_stackup("(kicad_pcb)", "(stackup)"),
    ):
        try:
            call()
        except ValueError:
            continue
        raise AssertionError("refusal expected")


if __name__ == "__main__":
    run_module_tests(globals())
