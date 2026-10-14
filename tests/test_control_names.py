"""Every form control carries its settings key as its wx name (gui.names).

Decision 3 of docs/e2e-tests.md: a GUI scenario finds a field the way the
settings file names it. Over the stand-in window: on every page, no key
names two controls, and every key of the shared form -- what a fresh form
holds (``formparams.defaults``), the materials of a two-layer board -- names
one on the primary page. A key whose value several controls make together
(a matrix of ticks) is the one kind allowed to name none.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402
from test_shared_form import _window  # noqa: E402

formparams = load("emkit.formparams")
names = load("emkit.gui.names")


def test_no_key_names_two_controls_on_a_page():
    for page in _window().pages():
        named = names.name_controls(page)
        doubled = {k: len(v) for k, v in named.items() if len(v) > 1}
        assert not doubled, (page.tab_label, doubled)


def test_every_key_of_the_shared_form_names_a_control():
    window = _window()
    named = names.name_controls(window.primary)
    wanted = set(formparams.defaults()) | {
        k for k in formparams.starter(("F_Cu", "B_Cu"), 1) if k.startswith("materials.")
    }
    missing = sorted(k for k in wanted if k in window.primary.settings_snapshot())
    missing = [k for k in missing if k not in named]
    assert not missing, missing


if __name__ == "__main__":
    run_module_tests(globals())
