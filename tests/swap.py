"""Stand fakes in for a package's names, wherever they are looked up.

A package that re-exports its submodules' names (``design.placement``) is
looked up two ways: from outside as ``placement.place``, and inside as the
submodule's own global. A test that stands a fake in for one has to reach
both, or it fakes half the calls:

    with swapped(placement, place=fake, clear_preview=lambda b, p: 0):
        ...
"""

import contextlib
import sys


@contextlib.contextmanager
def swapped(package, **fakes):
    homes = []
    for name, fake in fakes.items():
        real = getattr(package, name)
        defined = sys.modules.get(getattr(real, "__module__", ""), None)
        for home in {package, defined} - {None}:
            if getattr(home, name, None) is real:
                homes.append((home, name, real))
                setattr(home, name, fake)
    try:
        yield
    finally:
        for home, name, real in reversed(homes):
            setattr(home, name, real)
