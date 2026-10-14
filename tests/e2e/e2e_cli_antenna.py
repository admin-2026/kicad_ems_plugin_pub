"""The antenna flows end to end, through the installed command line.

make e2e                      (or: pytest -o python_files='e2e_*.py' tests/e2e)
KEEP=always make e2e          keep every sandbox, not only the failed ones
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from bare_package import expected_failure, run_module_tests  # noqa: E402
from flows import FLOWS  # noqa: E402
from sandbox import run_test  # noqa: E402


def test_lmonopole_from_a_form_to_a_verdict():
    run_test(FLOWS["lmonopole"])


def test_ifa_places_and_meshes():
    run_test(FLOWS["ifa"])


@expected_failure("F33")
def test_meander_places_and_meshes():
    run_test(FLOWS["meander"])


@expected_failure("F34")
def test_patch_on_a_blank_board_is_stopped_before_the_solver():
    """A patch radiates against a plane on its ground layer; on a board with
    none, preflight says ok and the solver refuses at the mesh. Either the
    plane comes with the placement, or preflight says it is missing."""
    run_test(FLOWS["patch"])


def test_an_array_meshes_with_its_ports_and_its_beam():
    run_test(FLOWS["array"])


if __name__ == "__main__":
    run_module_tests(globals())
