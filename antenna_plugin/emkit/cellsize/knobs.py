"""The two cell-size knobs as data, and the rules a pair of them must satisfy.

Pure stdlib -- no wx, no pcbnew -- because three places read it: the form's
field table (``options``), the Cell size slider under Speed / optimization
(``gui.sections.cellslider``) and the config writer (``sim.config``). A key,
a label and what makes two of them contradictory are written once, here.

Both knobs spell "leave it to the solver" as 0, like every other mesh knob, so
a blank field and a typed 0 mean the same thing -- see ``value``.
"""

from ..numbers import finite

CELL = "cell_mm"
CELL_MAX = "cell_max_mm"

# (config key, field label, what a blank field resolves to) -- the ADV_FIELDS
# row shape, so the Advanced pane (snapshot, restore, contribute) handles these
# two like any other numeric field. The cell is drawn by the Cell size slider,
# beside its Auto tick; the ceiling is a field of Advanced > Mesh.
CELL_FIELD = (CELL, "Cell size (mm)", "blank = Auto")
CELL_MAX_FIELD = (CELL_MAX, "Never coarser than (mm)", "0 = no ceiling")


def value(text):
    """One field's value as a positive float, or ``None`` for "left to the
    solver" -- blank, 0, or something that is not a number at all.

    A half-typed field ("0.", "-") is not an error here: the caption is redrawn
    on every keystroke, and the strict parse that names the field belongs to
    the run (formparams.adv_value), not to the sentence under it.
    """
    num = finite(text)
    return num if num is not None and num > 0 else None


def mm(num):
    """A cell size the way the box and the messages write it: ``0.2 mm``."""
    return f"{num:g} mm"


def problem(cell_mm, cell_max_mm, floors=()):
    """The message for a pair the solver would refuse at config load, or
    ``None`` when there is nothing wrong with it.

    Two rules, both the solver's, checked here so the window can say it while
    the number is being typed instead of after a run has been prepared:

    * an empty range (CFG-042) -- a run asked to start above its own ceiling.
      There is no cell that satisfies both keys, so neither key can be the one
      that wins;
    * a floor above the ceiling (CFG-043) -- ``feature_min_cell_mm`` or
      ``via_min_cell_mm`` typed coarser than the ceiling. Because the ceiling
      bounds every base cell the config permits, such a floor can never bind on
      any lattice this run could build; it is a knob that silently does
      nothing, which this project refuses on sight.

    ``floors`` is ``(key, value)`` pairs, so the caller decides which floors it
    has in hand: the slider's caption has none, the config writer has both.
    Only an explicit floor is checked -- the automatic ones derive from the
    cell and follow the ceiling for free.
    """
    ceiling = value(cell_max_mm)
    if ceiling is None:  # no ceiling: nothing to contradict
        return None
    cell = value(cell_mm)
    if cell is not None and cell > ceiling:
        return (
            f"{CELL} {mm(cell)} is above {CELL_MAX} {mm(ceiling)} -- an empty "
            "range: the run would start coarser than its own ceiling."
        )
    for key, floor_text in floors:
        floor = value(floor_text)
        if floor is not None and floor > ceiling:
            return (
                f"{key} {mm(floor)} is above {CELL_MAX} {mm(ceiling)} -- a "
                "floor above the ceiling can never bind, on any lattice this "
                "config permits."
            )
    return None
