"""``board stackup`` -- a physical stackup for a board that has none, from a
shell. The board tier: a real fixture with its stackup block cut out, written
back by the verb, and read by the same checks pre-flight runs.

    python3 tests/test_agent_stackup.py   (or pytest)
"""

import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import clirun  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from kicad_board import fixture, pcbnew, unstacked  # noqa: E402

simulate = load("emkit.sim.simulate")
stackup = load("emkit.kicad.stackup")

BOARD = "patch_antenna"
ARGS = ("--copper-um", "35", "--dielectric-mm", "1.51", "--er", "4.5", "--tand", "0.02")


def _unstacked():
    """A board Board Setup was never opened on."""
    return unstacked(BOARD, tempfile.mkdtemp(prefix="agent_stackup_"))


_run = clirun.payload


def test_a_board_with_none_gets_one_and_preflight_is_satisfied():
    path = _unstacked()
    assert stackup.read_stackup(path) is None
    code, payload = _run("board", "stackup", "--board", path, *ARGS)
    assert code == 0, payload
    assert payload["problems"] == [], payload
    assert pcbnew().LoadBoard(path) is not None, "KiCad no longer reads the file"
    board = pcbnew().LoadBoard(path)
    assert simulate.collect_stackup(board)["stackup"], "no stackup a run can read"


def test_a_board_that_has_one_is_refused_and_left_alone():
    path = fixture(BOARD, into=tempfile.mkdtemp(prefix="agent_stackup_")).GetFileName()
    before = pathlib.Path(path).read_text(encoding="utf-8")
    code, payload = _run("board", "stackup", "--board", path, *ARGS)
    assert code != 0 and "Board Setup" in payload["error"], payload
    assert pathlib.Path(path).read_text(encoding="utf-8") == before


def test_every_number_is_required():
    path = _unstacked()
    _run("board", "stackup", "--board", path, "--copper-um", "35")
    assert stackup.read_stackup(path) is None, "a stackup was guessed"


if __name__ == "__main__":
    run_module_tests(globals())
