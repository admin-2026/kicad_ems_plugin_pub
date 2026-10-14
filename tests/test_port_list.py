"""The core writer's port block (emkit/config.py: port_list, CFG-053).

Both flows write their ``feed_ports:`` through ``ConfigWriter.port_list``,
and both are held to the rule every multi-port run shares: the ports a solve
does not drive are terminated in ``port_resistance``, so it cannot be 'inf'.

    python3 tests/test_port_list.py   (or pytest)
"""

import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

core_config = load("emkit.config")


class _Writer(core_config.ConfigWriter):
    """A flow whose ports are ``params["ports"]``, each saying its number."""

    CONFIG_VERSION = "0.0.0"

    def port_count(self):
        return len(self.p["ports"])

    def ports(self):
        return self.port_list(
            self.p["ports"], lambda n, port, layer: (("tag", f"{n}{layer}"),)
        )


_STACK = [
    {"type": "copper", "name": "F_Cu", "thickness_mm": 0.035},
    {
        "type": "core",
        "name": "D1",
        "thickness_mm": 1.5,
        "eps": 4.5,
        "loss_tangent": 0.02,
    },
    {"type": "copper", "name": "B_Cu", "thickness_mm": 0.035},
]


def _port(x, **extra):
    return {"x": x, "y": -5.0, "dir_x": 1.0, "dir_y": 0.0, **extra}


def _write(ports, **params):
    merged = {
        "metal_layers": [{"sigma": 5.8e7}, {"sigma": 5.8e7}],
        "substrate_layers": [None],
        "ports": ports,
        **params,
    }
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        gerbers = {
            "edge": str(td / "edge.gbr"),
            "copper": [("F_Cu", str(td / "F.gbr")), ("B_Cu", str(td / "B.gbr"))],
        }
        _Writer(gerbers, {"stackup": _STACK}, merged).write(str(td / "pcb.yaml"))
        return (td / "pcb.yaml").read_text(encoding="utf-8")


def test_each_port_is_written_in_order_on_its_own_layer():
    text = _write([_port(1.0), _port(2.0, layer="B_Cu")], feed_layer="F_Cu")
    body = text[text.index("feed_ports:") :]
    assert body.index("x_mm: 1.0") < body.index("x_mm: 2.0")
    assert "tag: 1F_Cu" in body and "tag: 2B_Cu" in body
    assert "feed_snap_to_center: true" in text


def test_several_ports_need_a_finite_resistance():
    try:
        _write([_port(1.0), _port(2.0)], port_resistance="inf")
        raise AssertionError("expected CFG-053's refusal")
    except RuntimeError as exc:
        assert "Port impedance: 'inf'" in str(exc) and "2 ports" in str(exc)
    assert "port_resistance: inf" in _write([_port(1.0)], port_resistance="inf")


if __name__ == "__main__":
    run_module_tests(globals())
