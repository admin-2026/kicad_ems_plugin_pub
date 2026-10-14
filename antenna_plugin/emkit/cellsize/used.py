"""The cell a lattice was built at, read off its grid dump.

Every grid dump since solver 1.68.0 carries a ``"mesh"`` series beside
``"grid"`` (the format is the solver's, ``ems/src/ems/pcb/report/MeshSeries.hpp``):
the base cell the lattice was built at, whether the config pinned it, the cell
a memory-budget re-mesh started from, and the cell the automatic rule gives on
this board -- written even when the cell was pinned, so the window can show
where Auto would sit. The console's ``Auto mesh: cell`` line says the same and
is never parsed: its wording is the solver's to change.

Pure stdlib -- no wx, no pcbnew.
"""

from pathlib import Path
from typing import NamedTuple, Optional

from ..sim.runinfo import series

VERSION = 1


class Used(NamedTuple):
    cell_mm: float  # built at, after any re-mesh
    pinned: bool  # the config set cell_mm itself
    refit_from: Optional[float] = None  # the cell a MESH-028 re-mesh replaced
    auto_mm: Optional[float] = None  # what the automatic rule gives here
    bound: str = ""  # which term set it: wavelength | copper | ceiling
    terms: tuple = ()  # each term's text, for display only


def read(path):
    """The :class:`Used` in the grid dump at ``path``, or None -- for a dump
    without the series (one archived before solver 1.68.0, which a page can
    still re-open) or of another format version, which is not misread."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, TypeError):
        return None
    d = series(text, "mesh")
    if not d or d.get("version") != VERSION or not d.get("cell_mm"):
        return None
    rule = d.get("rule") or {}
    refit = d.get("refit") or {}
    return Used(
        cell_mm=float(d["cell_mm"]),
        pinned=bool(d.get("pinned")),
        refit_from=refit.get("asked_cell_mm"),
        auto_mm=rule.get("cell_mm"),
        bound=str(rule.get("bound") or ""),
        terms=tuple(str(t.get("text", "")) for t in rule.get("terms", ())),
    )
