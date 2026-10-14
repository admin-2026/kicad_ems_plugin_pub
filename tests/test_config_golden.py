"""A one-port antenna config, byte for byte (tests/golden/).

The tripwire under every refactor of the port writer: an antenna board with
one feed marker must write exactly what it wrote before arrays existed.

    python3 tests/test_config_golden.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import run_module_tests  # noqa: E402
from golden import check  # noqa: E402
from test_config_overrides import _FEED, _write  # noqa: E402


def test_a_one_port_config_is_what_it_was():
    check("antenna_one_port.yaml", _write({"ports": [dict(_FEED)]}))


def test_a_recorded_cw_port_is_what_it_was():
    check(
        "antenna_one_port_wave.yaml",
        _write(
            {
                "ports": [dict(_FEED)],
                "wave": True,
                "wave_region": "along",
                "wave_field": "ez",
                "excitation": "cw",
                "feed_layer": "F_Cu",
                "port_resistance": "50",
            }
        ),
    )


if __name__ == "__main__":
    run_module_tests(globals())
