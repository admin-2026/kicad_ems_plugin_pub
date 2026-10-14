"""Every antenna design, over frequencies nobody picked.

test_designs.py holds every design to its contract at 2.45 GHz; this walks a
seeded random frequency, log-uniform over 0.4-10 GHz, and asks what must hold
at any of them:

- the starter area a design asks for holds the geometry its own seeds
  describe, and every number in that geometry is finite;
- fed from each of the four edges of a square that size, the copper stays
  inside the area it was given;
- twice the frequency is a smaller starter area and a shorter antenna.

The seed is printed on failure: ``SEED=<n> pytest ...``.
"""

import math
import os
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import expected_failure, load, run_module_tests  # noqa: E402

registry = load("design.registry")

SEED = int(os.environ.get("SEED", "20261007"))
CASES = 30
EDGES = ("bottom", "top", "left", "right")


def _frequencies():
    rng = random.Random(SEED)
    return [math.exp(rng.uniform(math.log(0.4), math.log(10.0))) for _ in range(CASES)]


def _solve(design, f0, area, edge):
    return design.solve(area, edge, design.feed_frac, design.default_values(f0))


@expected_failure("F32")
def test_the_starter_area_holds_the_seeded_antenna_at_any_frequency():
    for f0 in _frequencies():
        for design in registry.DESIGNS:
            w, h = design.area_hint_mm(f0)
            geo = _solve(design, f0, (0.0, 0.0, w, h), "bottom")
            for path in geo.paths:
                for x, y in path.points:
                    assert math.isfinite(x) and math.isfinite(y), (SEED, f0, design.key)


def test_the_copper_stays_inside_the_area_from_every_edge():
    for f0 in _frequencies():
        for design in registry.DESIGNS:
            side = max(design.area_hint_mm(f0))
            values = design.default_values(f0)
            width = values[design.WIDTH_KEY]
            for edge in EDGES:
                try:
                    geo = _solve(design, f0, (0.0, 0.0, side, side), edge)
                except ValueError:
                    continue  # the seeds not fitting is the test above's
                for x0, y0, x1, y1 in geo.copper_rects(width, 0.0, include_stub=False):
                    slack = 1e-6
                    assert -slack <= x0 and x1 <= side + slack, (
                        SEED,
                        f0,
                        design.key,
                        edge,
                    )
                    assert -slack <= y0 and y1 <= side + slack, (
                        SEED,
                        f0,
                        design.key,
                        edge,
                    )


def test_twice_the_frequency_is_a_smaller_area_and_a_shorter_antenna():
    for f0 in _frequencies():
        for design in registry.DESIGNS:
            low, high = design.area_hint_mm(f0), design.area_hint_mm(2 * f0)
            assert high[0] * high[1] < low[0] * low[1], (SEED, f0, design.key)
            length = design.LENGTH_KEY
            assert (
                design.default_values(2 * f0)[length]
                < design.default_values(f0)[length]
            ), (SEED, f0, design.key)


if __name__ == "__main__":
    run_module_tests(globals())
