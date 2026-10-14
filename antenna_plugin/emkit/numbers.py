"""What counts as a number, in the one place that decides it.

Every value a user types -- a settings line, a field in the window, a flag on
the command line, a design's knob -- is text, and every reader of it used to
decide on its own what a number is. Each one asked ``float()``, and
``float()`` says yes to ``nan``, ``inf`` and ``1e309``: values no knob means,
which then sailed past every ``<= 0`` check (``nan <= 0`` is False) into the
config, the sizing loops and pcbnew. So the answer is here, once: a number is
a *finite* float, and anything else is not one.

Pure stdlib, like everything the command line reads.
"""

import argparse
import math


def finite(text, fallback=None):
    """``text`` as a finite float, or ``fallback`` when it is not one -- blank,
    a word, ``nan``, ``inf``, or too big to be anything but ``inf``."""
    try:
        value = float(str(text).strip())
    except (TypeError, ValueError):
        return fallback
    return value if math.isfinite(value) else fallback


def positive(values, key, label):
    """``values[key]`` as a positive finite number, or a ``ValueError`` naming
    its user-facing ``label`` -- the guard every design's ``solve`` opens
    with, so a blank or nonsensical knob fails the same way whatever the
    topology."""
    v = values.get(key)
    if v is None or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
        raise ValueError(f"{label} must be positive")
    return float(v)


def mm(value):
    """A millimetre number for a status line or a table cell: two decimals at
    most, trailing zeros dropped. Geometry is kept at full precision
    internally and rounded only where a human reads it."""
    return f"{round(value, 2):g}"


def flag(text):
    """An argparse ``type=`` for a number-taking flag: a finite float, or the
    usage error that names the flag (argparse adds the flag's name)."""
    value = finite(text)
    if value is None:
        raise argparse.ArgumentTypeError(f"'{text}' is not a number")
    return value
