"""The air around the board: ``margin_mm`` and the six faces overriding it.

The faces are the one Advanced block whose blank is not the config's 0 -- 0 is
a real face, the absorber against the board -- so what is pinned here is that
a blank face never reaches the config, that a set one (0 included) does, under
the key the solver reads, and that the command line's form spells them the
way the window saves them.

No wx, no board.

    python3 tests/test_airfaces.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

airfaces = load("emkit.airfaces")
formparams = load("emkit.formparams")
guide = load("emkit.agent.guide")
options = load("emkit.options")


def _form(**faces):
    """A starter form with the given faces typed into it, as a settings file
    or the window's snapshot would hold them."""
    form = formparams.starter(("F_Cu", "B_Cu"), 1)
    form["freq"] = "2.44"
    form["impedance"] = form.get("impedance") or "50"
    form.update({options.adv_key(airfaces.face_key(f)): v for f, v in faces.items()})
    return form


# --------------------------------------------------------------------------- #
# the table
# --------------------------------------------------------------------------- #
def test_the_faces_are_the_solvers_six_in_its_order():
    # include/fdtd/ems/pcb/board/AirFace.hpp's kKeys: low then high per axis.
    assert [face for face, _where in airfaces.FACES] == [
        "x_lo",
        "x_hi",
        "y_lo",
        "y_hi",
        "z_lo",
        "z_hi",
    ]


def test_the_group_is_the_margin_then_its_faces():
    keys = [key for key, _label, _hint in options.ADV_GROUPS["air"].fields]
    assert keys == ["margin_mm"] + [f"margin_faces_mm.{f}" for f, _ in airfaces.FACES]
    # Every face says what its blank is, since it is not "0 = auto".
    for _key, _label, hint in airfaces.FACE_FIELDS:
        assert "margin_mm" in hint, hint


# --------------------------------------------------------------------------- #
# the YAML block
# --------------------------------------------------------------------------- #
def test_no_face_is_no_block():
    assert airfaces.lines({}) == []


def test_the_block_is_in_face_order_whatever_order_it_was_given():
    assert airfaces.lines({"z_hi": 5, "x_lo": 0, "y_hi": 2.5}) == [
        "margin_faces_mm:",
        "  x_lo: 0.0",
        "  y_hi: 2.5",
        "  z_hi: 5.0",
    ]


def test_a_face_the_solver_has_not_got_is_refused_naming_the_faces():
    try:
        airfaces.lines({"x_up": 3})
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "x_up" in str(exc) and "x_lo x_hi y_lo y_hi z_lo z_hi" in str(exc)


def test_a_negative_face_is_refused():
    try:
        airfaces.lines({"z_lo": -1})
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "z_lo" in str(exc)


# --------------------------------------------------------------------------- #
# the form (window and command line alike)
# --------------------------------------------------------------------------- #
def test_a_blank_face_stays_out_of_the_params():
    # Blank means "takes margin_mm" -- which is the face not being written.
    assert "margin_faces_mm" not in formparams.params(_form())
    assert "margin_faces_mm" not in formparams.params(_form(x_lo="  "))


def test_typed_faces_nest_under_the_block_and_zero_is_kept():
    params = formparams.params(_form(x_hi="40", z_lo="0"))
    assert params["margin_faces_mm"] == {"x_hi": 40.0, "z_lo": 0.0}


def test_a_face_that_is_not_a_length_is_refused_naming_its_field():
    label = dict((k, lbl) for k, lbl, _h in airfaces.FACE_FIELDS)[
        airfaces.face_key("y_lo")
    ]
    for text in ("wide", "-3"):
        try:
            formparams.params(_form(y_lo=text))
            assert False, f"expected RuntimeError for {text!r}"
        except RuntimeError as exc:
            assert label in str(exc), exc


def test_a_starter_form_holds_every_face_blank():
    # What `settings init` writes: the six keys are there to fill in.
    form = formparams.starter(("F_Cu",), 1)
    for face, _where in airfaces.FACES:
        assert form[f"adv.margin_faces_mm.{face}"] == ""


def test_the_config_spellings_are_refused_with_the_forms():
    # A caller who read pcb.yaml writes the block or a dotted face -- both
    # would be ignored, so both are refused, saying how a form spells them.
    for wrong in ("margin_faces_mm", "margin_faces_mm.x_lo"):
        form = _form()
        form[wrong] = "3"
        try:
            formparams.params(form)
            assert False, f"expected RuntimeError for {wrong}"
        except RuntimeError as exc:
            assert "adv.margin_faces_mm." in str(exc), exc


def test_a_misspelt_face_is_refused_naming_the_face_it_meant():
    form = _form()
    form["adv.margin_faces_mm.x_low"] = "3"
    try:
        formparams.params(form)
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "adv.margin_faces_mm.x_lo" in str(exc), exc


def test_the_guide_explains_every_face_key():
    # `<cmd> guide` prints each form key with its label and what blank means.
    notes = guide.key_notes()
    for key, label, hint in airfaces.FACE_FIELDS:
        assert notes[options.adv_key(key)] == f"{label} — {hint}"


if __name__ == "__main__":
    run_module_tests(globals())
