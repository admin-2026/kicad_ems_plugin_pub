"""What counts as a number (emkit/numbers.py): a finite float, nothing else."""

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

numbers = load("emkit.numbers")


def test_finite_takes_numbers_and_nothing_else():
    assert numbers.finite(" 2.44 ") == 2.44 and numbers.finite("-0.5") == -0.5
    for text in ("", "two", "2,44", "nan", "inf", "-inf", "1e309", "9" * 400, None):
        assert numbers.finite(text) is None, text
    assert numbers.finite("nan", 0.0) == 0.0


def test_positive_refuses_what_is_not_a_length():
    assert numbers.positive({"w": 1.5}, "w", "Width") == 1.5
    for v in (None, 0, -1.0, float("nan"), float("inf"), True):
        try:
            numbers.positive({"w": v}, "w", "Width")
        except ValueError as exc:
            assert "Width" in str(exc)
        else:
            raise AssertionError(f"{v!r} passed")


def test_flag_is_a_usage_error_naming_the_flag():
    parser = argparse.ArgumentParser(exit_on_error=False)
    parser.add_argument("--width", type=numbers.flag)
    assert parser.parse_args(["--width", "1.5"]).width == 1.5
    try:
        parser.parse_args(["--width", "nan"])
    except argparse.ArgumentError as exc:
        assert "--width" in str(exc) and "nan" in str(exc)
    else:
        raise AssertionError("nan passed")


if __name__ == "__main__":
    run_module_tests(globals())
