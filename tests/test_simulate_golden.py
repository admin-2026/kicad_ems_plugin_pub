"""What a new user's Simulate page writes, byte for byte (tests/golden/).

The one-port page must stay ``main``'s: the same settings.yaml keys with the
same values, and the same run parameters of its own. Phased arrays add keys
only from a second port (docs/phased-array.md, "Simple until two ports"), so a
port or beam key turning up here is the page leaking an array into a one-port
run.

    python3 tests/test_simulate_golden.py   (or pytest)
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import run_module_tests  # noqa: E402
from golden import check  # noqa: E402
from test_shared_form import _window  # noqa: E402  (the real window, stubbed)


def _written(page):
    """The page's settings file and its own run parameters, as one text."""
    params = {}
    page.contribute(params)
    return (
        json.dumps(
            {"settings": page.settings_snapshot(), "contribute": params},
            indent=1,
            sort_keys=True,
            default=str,
        )
        + "\n"
    )


def test_a_new_page_writes_what_it_always_did():
    check("antenna_simulate_page.json", _written(_window().simulate))


if __name__ == "__main__":
    run_module_tests(globals())
