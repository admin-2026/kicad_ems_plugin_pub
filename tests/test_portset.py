"""The port count and the drive (emkit/portset.py), at a flow's own bounds.

Each flow sets its bounds on a subclass (si's matrix 1..4, an antenna array
1..8); these run against one with other bounds again, so a method that read a
module constant instead of its class would fail here.

    python3 tests/test_portset.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

portset = load("emkit.portset")


class Six(portset.PortSet):
    MIN_PORTS = 2
    MAX_PORTS = 6
    DEFAULT_PORTS = 3
    DEFAULT_DRIVEN = (2,)


class Every(portset.PortSet):
    MAX_PORTS = 8
    DEFAULT_DRIVEN = portset.ALL


def test_the_bounds_are_the_classs():
    assert Six().count == 3
    assert [Six.clamp(n) for n in (0, 4, 9, "x", "5")] == [2, 4, 6, 3, 5]


def test_a_count_that_did_not_change_says_so():
    ports = Six()
    assert ports.set_count(3) is False
    assert ports.set_count(5) is True and ports.count == 5


def test_the_default_drive_is_the_classs():
    assert Six().driven() == [2]
    every = Every(count=4)
    assert every.driven() == [1, 2, 3, 4]
    every.set_count(8)
    assert every.driven() == list(range(1, 9))  # the count reaches them all


def test_a_port_past_the_count_is_kept_and_not_driven():
    ports = Six(count=4, driven={1, 4})
    ports.set_count(2)
    assert ports.driven() == [1] and ports.drives(4)
    ports.set_count(4)
    assert ports.driven() == [1, 4]


def test_the_drive_list_is_read_forgivingly():
    assert Six.parse_driven("1, 3 x 9") == {1, 3}
    assert Six.parse_driven("") == {2}
    assert Every.parse_driven(" ") == set(range(1, 9))
    assert Six.parse_driven("x") == set()  # drives nothing: refused by name


def test_a_snapshot_restores_the_same_ports():
    ports = Six(count=5)
    ports.set_drive(5, True)
    ports.set_drive(2, False)
    snap = ports.snapshot()
    assert snap == {"port_count": "5", "driven_ports": "5"}
    back = Six()
    back.restore(snap)
    assert (back.count, back.driven()) == (5, [5])


def test_a_form_without_the_keys_leaves_the_defaults():
    ports = Six()
    ports.restore({})
    assert (ports.count, ports.driven()) == (3, [2])


if __name__ == "__main__":
    run_module_tests(globals())
