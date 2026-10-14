"""Hostile values in a design's knobs (``scan.<design>.<knob>``), through
``design show``, for every design the registry has.

A knob that is a word, negative, ``nan`` or blank is refused naming it, with
the lines to paste. ``inf`` was taken (F2) -- and on most designs it sent the
area fit (``design.fit._overflow``) doubling a margin toward an infinite
ceiling, which never ended (F28). Each ``show`` gets a few seconds, so a
hang costs the suite seconds rather than forever.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hostile  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from kicad_board import pcbnew  # noqa: F401,E402  (the board tier)

registry = load("design.registry")


def _every(values, budget_s=10):
    return [
        bad
        for d in registry.DESIGNS
        for bad in hostile.knob_unrefused(d, values, budget_s)
    ]


def test_every_design_takes_the_lines_its_refusal_prints():
    for design in registry.DESIGNS:
        hostile.design_board(design)


def test_a_knob_refuses_words_negatives_and_nan_by_name():
    assert _every(hostile.WORDS[:3] + hostile.NEGATIVE + ("nan",)) == []


def test_an_infinite_knob_is_refused_rather_than_hung_on():
    assert _every(("inf",), budget_s=2) == []


if __name__ == "__main__":
    run_module_tests(globals())
