"""Hostile numbers in the shared half of a form: refused by name, every one.

Every numeric key the core owns -- the Advanced pane, the pass knobs, the
animation memory, the cells across copper, a Custom material's constants --
gets the hostile tables of ``hostile.py`` through ``formparams.params``, the
one translation both frontends use. Generated: the keys are whatever a starter
form holds that is a number, minus the product's own half (which each product
tests beside its code), so a knob added to the pane is covered the day it
lands.

A value that is not a number is refused naming the field; so is a negative
size; so is a number no knob means -- ``nan``, ``inf``, an overflow (F2: once
nothing checked for finiteness, so ``nan`` reached the config and the solver
refused it, and ``inf`` in ``copper_cells`` was a Python message).
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hostile  # noqa: E402
import wx_stub  # noqa: F401,E402  (a product's runjob may import wx-shaped modules)
from bare_package import load, run_module_tests  # noqa: E402

runjob = load("runjob")
catalog = load("emkit.materials.catalog")


def core_keys():
    own = set(runjob.form_starter())
    keys = [k for k in hostile.formparams.starter(hostile.LAYERS, 1) if k not in own]
    return list(hostile.numeric_keys(keys))


def test_the_starter_form_is_a_run():
    """The base every hostile value is put into is itself accepted -- or every
    refusal below would be this form's, not the value's."""
    assert hostile.refusal(hostile.form()) is None


def test_the_generator_finds_the_pane():
    keys = core_keys()
    assert "copper_cells" in keys and "time" in keys and "wave_budget_mb" in keys
    assert sum(k.startswith("adv.") for k in keys) >= 10, keys


def test_a_word_is_refused_by_name():
    assert hostile.unrefused(core_keys(), hostile.WORDS) == []


def test_a_negative_is_refused_by_name():
    assert hostile.unrefused(core_keys(), hostile.NEGATIVE) == []


# The one documented exception: a port resistance of ``inf`` is an ideal
# current source rather than a resistor (formparams.adv_value).
MEANT = {("adv.port_resistance", "inf")}


def test_a_number_no_knob_means_is_refused_by_name():
    bad = hostile.unrefused(core_keys(), hostile.NON_FINITE)
    assert [b for b in bad if b[:2] not in MEANT] == []


# --------------------------------------------------------------------------- #
# a Custom material's constants
# --------------------------------------------------------------------------- #
ROWS = (
    ("metal0", catalog.MetalCatalog, ("sigma",)),
    ("sub0", catalog.SubstrateCatalog, ("eps", "tand")),
    ("mask", catalog.MaskCatalog, ("eps", "tand")),
)
GOOD = {"sigma": "5.8e7", "eps": "4.4", "tand": "0.02"}


def _custom(prefix, kind, fields, field, value):
    edits = {f"materials.{prefix}.choice": kind.CUSTOM}
    edits.update({f"materials.{prefix}.{f}": GOOD[f] for f in fields})
    edits[f"materials.{prefix}.{field}"] = value
    # the coating is only read when it is part of the run
    edits["include_mask"] = "true" if prefix == "mask" else "false"
    return hostile.form(**edits)


def _material_unrefused(values):
    bad = []
    for prefix, kind, fields in ROWS:
        for field in fields:
            for value in values:
                said = hostile.refusal(_custom(prefix, kind, fields, field, value))
                if said is None or any(p in said for p in hostile.PYTHON_SAYS):
                    bad.append((prefix, field, value[:12], said))
    return bad


def test_a_custom_material_is_a_run():
    for prefix, kind, fields in ROWS:
        good = _custom(prefix, kind, fields, fields[0], GOOD[fields[0]])
        assert hostile.refusal(good) is None, prefix


def test_a_custom_material_refuses_a_word():
    assert _material_unrefused(hostile.WORDS) == []


def test_a_custom_material_refuses_what_no_material_is():
    assert _material_unrefused(hostile.NON_FINITE + hostile.NEGATIVE) == []


if __name__ == "__main__":
    run_module_tests(globals())
