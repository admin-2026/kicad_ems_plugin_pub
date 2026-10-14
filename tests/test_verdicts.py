"""The shared verdict row (``emkit/verdicts.py``): its display and its data.

    python3 tests/test_verdicts.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

verdicts = load("emkit.verdicts")


def test_a_row_is_its_display_and_its_numbers():
    """``text`` is what every table prints, note and advice worked in; the
    same row carries its number, unit, note and advice apart for a caller that
    parses rather than reads."""
    said = verdicts.Verdict(
        verdicts.WARN, "+3.6 %", 3.6, "%", note="from f0", advice="raise it"
    )
    (row,) = verdicts.serialize([("centre", "Centred at", said, "")])["props"]
    assert row["text"] == "+3.6 % (from f0) — raise it"
    assert (row["value"], row["unit"], row["note"], row["advice"]) == (
        3.6,
        "%",
        "from f0",
        "raise it",
    )
    bare = verdicts.Verdict(verdicts.PASS, "-22 dB")
    assert bare.display == "-22 dB" and bare.value is None


if __name__ == "__main__":
    run_module_tests(globals())
