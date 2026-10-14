"""Hostile numbers in the antenna's own half of a form: the design target.

The core's half is test_hostile_numbers; this is the four keys only an
antenna has (``runjob.form_starter``), read the two ways a run reads them --
into the run's parameters, and into the target the result is judged against
(``runjob.form_target``). A value that is not one is refused naming the
field, by either.

``bandwidth`` and ``return_loss`` are read only by the judge, which once
dropped what it could not parse: a typo'd return loss was a run quietly not
judged (F26).
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hostile  # noqa: E402
import wx_stub  # noqa: F401,E402
from bare_package import load, run_module_tests  # noqa: E402

runjob = load("runjob")

KEYS = list(hostile.numeric_keys(runjob.form_starter()))
STRICT = ("freq", "impedance")
JUDGED = ("bandwidth", "return_loss")


def _unrefused(keys, values):
    return hostile.unrefused(keys, values, also=runjob.form_target)


def test_the_generator_finds_the_target():
    assert set(STRICT + JUDGED) <= set(KEYS), KEYS


def test_the_starter_target_is_a_run():
    assert hostile.refusal(hostile.form(), also=runjob.form_target) is None


def test_frequency_and_impedance_refuse_words_and_negatives():
    assert _unrefused(STRICT, hostile.WORDS + hostile.NEGATIVE) == []


def test_frequency_and_impedance_refuse_what_no_number_is():
    assert _unrefused(STRICT, hostile.NON_FINITE) == []


def test_band_and_return_loss_refuse_what_is_not_a_target():
    bad = hostile.WORDS + hostile.NEGATIVE + hostile.NON_FINITE
    assert _unrefused(JUDGED, bad) == []


if __name__ == "__main__":
    run_module_tests(globals())
