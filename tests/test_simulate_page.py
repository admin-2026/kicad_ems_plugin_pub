"""The Simulate page's Feed marker box, which is the Ports box from a second
port (gui/sections/ports.py, docs/phased-array.md "Simple until two ports").

A new user's page is the one-marker box plus Add a port, and writes what it
always did (test_simulate_golden.py holds the bytes). The port keys appear
from two ports, and a settings file carrying them opens the box unfolded.

    python3 tests/test_simulate_page.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import run_module_tests  # noqa: E402
from test_shared_form import _window  # noqa: E402  (the real window, stubbed)

PORT_KEYS = {"port_count", "driven_ports"}


def _own(page):
    params = {}
    page.contribute(params)
    return params


def test_a_new_page_is_folded_and_writes_no_port_key():
    page = _window().simulate
    assert page.feed.folded()
    assert not PORT_KEYS & set(page.settings_snapshot())
    assert not PORT_KEYS & set(_own(page))
    assert not any(key.startswith("port1_") for key in page.settings_snapshot())


def test_add_a_port_writes_the_port_keys():
    page = _window().simulate
    page.feed.add_port()
    snap = page.settings_snapshot()
    assert snap["port_count"] == "2" and snap["driven_ports"] == ""
    assert _own(page)["port_count"] == "2"
    # ...and the shared form a designer reads carries none of them.
    assert not PORT_KEYS & set(page.shared_snapshot())


def test_a_settings_file_with_three_ports_opens_unfolded():
    page = _window().simulate
    page.settings_restore(
        {**page.settings_snapshot(), "port_count": "3", "driven_ports": "1 3"}
    )
    assert not page.feed.folded()
    assert [row.n for row in page.feed.visible_rows()] == [1, 2, 3]
    snap = page.settings_snapshot()
    assert (snap["port_count"], snap["driven_ports"]) == ("3", "1 3")
    back = _window().simulate
    back.settings_restore(snap)
    assert back.feed.portset.driven() == [1, 3]


def test_an_older_settings_file_opens_on_one_port_folded():
    page = _window().simulate
    page.feed.add_port()  # whatever the box showed before
    old = {k: v for k, v in page.settings_snapshot().items() if k not in PORT_KEYS}
    old = {k: v for k, v in old.items() if not k.startswith("port")}
    old["feed_layer"] = "B_Cu"
    page.settings_restore(old)
    assert page.feed.folded()
    assert page.feed.feed_layer_name() == "B_Cu"


if __name__ == "__main__":
    run_module_tests(globals())
