"""The cell-size scan read back: what each cell would cost, and how it draws
the copper.

``--cell-scan`` (solver 1.67.0+) plans the board at a range of base cells and
solves nothing; its ``<stem>_cellscan.js`` is the table this reads (the format
is the solver's, ``ems/src/ems/cellscan/Output.hpp``). Both frontends say what
they say about a scan from here -- the window's Cell size slider and
``results cells`` -- so the slider's caption and the command line's table
cannot disagree.

A scan is always planned with ``cell_mm`` left to the solver (``planned``), so
the row it marks as the config's own cell is the cell Auto resolves to: the
slider's Auto position.

Pure stdlib -- no wx, no pcbnew.
"""

import math
import os
from typing import NamedTuple, Optional

from ..sim import diagnostics
from ..sim.runinfo import series
from .knobs import CELL, mm

# The format this reads; a scan of any other version is not misread, it is
# not read (``parse`` answers None).
VERSION = 1


class Row(NamedTuple):
    cell_mm: float
    auto: bool  # the config's own cell, which a planned scan leaves to the rule
    refused: bool  # over the memory budget: priced, never planned
    data: dict  # the row as the solver stored it


class Scan(NamedTuple):
    rows: tuple  # ascending cell_mm, as stored
    range: dict  # the solver's "range" object, as stored
    written: float = 0.0  # the file's mtime: when this scan was made

    @property
    def auto(self) -> Optional[Row]:
        return next((row for row in self.rows if row.auto), None)


def planned(params):
    """The run parameters a scan is made from: the run's own, with ``cell_mm``
    left to the solver, so the automatic cell is always one of the rows. A
    typed ``cell_max_mm`` stays -- it is part of what Auto resolves to."""
    return dict(params, **{CELL: 0})


def read(path):
    """The :class:`Scan` in the dump at ``path``, or None when there is none
    (missing, unreadable, not a scan, or another format version)."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        written = os.path.getmtime(path)
    except OSError:
        return None
    return parse(text, written)


def parse(text, written=0.0):
    d = series(text, "cellscan")
    if not d or d.get("version") != VERSION:
        return None
    rows = tuple(
        Row(float(r["cell_mm"]), bool(r.get("config")), bool(r.get("refused")), r)
        for r in d.get("rows", ())
        if isinstance(r, dict) and r.get("cell_mm")
    )
    return Scan(rows, d.get("range") or {}, written)


def stops(scan, ceiling=None):
    """The slider's stops, **coarsest first** -- the speed slider reads fast to
    accurate left to right, and so does this one.

    A refused row is not a stop (a run there is over the memory budget), but
    the Auto row always is: a run at the automatic cell re-meshes rather than
    failing. A row coarser than a typed ``cell_max_mm`` is not one either:
    picking it would be an empty range (CFG-042)."""
    return [
        row
        for row in reversed(scan.rows)
        if row.auto or (not row.refused and (ceiling is None or row.cell_mm <= ceiling))
    ]


def nearest(rows, cell_mm):
    """The index in ``rows`` of the stop nearest ``cell_mm``, or None for no
    rows. Nearest by ratio, since the stops are spaced geometrically."""
    if not rows or not cell_mm:
        return None
    return min(range(len(rows)), key=lambda i: abs(math.log(rows[i].cell_mm / cell_mm)))


def caption(row, scan=None):
    """One stop in a line, led by its cell (:func:`facts`)."""
    return " · ".join([mm(row.cell_mm), *facts(row, scan)])


def facts(row, scan=None):
    """What one row says, as phrases: its lattice, its memory, how it draws the
    driven copper and what it costs to step, then the warnings this cell raises
    that the Auto cell does not (``scan`` is where Auto is found; without it,
    or on the Auto row, the board's own warnings are the run log's business).
    """
    d = row.data
    gb = _gb(d.get("bytes"))
    if row.refused:
        # Over the memory budget, or a cell the board cannot be meshed at
        # (an error the row's notes name).
        why = ", ".join(sorted(_loud(row))) or "over the memory budget"
        return [f"{gb} — refused ({why})"]
    parts = [
        f"{d['nx']} × {d['ny']} × {d['nz']} = {_n(d['cells'] / 1e6)} M cells",
        gb,
        f"{d['cells_across_trace']:.3g} cells across the driven copper",
    ]
    if d.get("width_err_pct") is not None:
        parts.append(f"width error {d['width_err_pct']:.2g} %")
    work = d.get("work", d.get("work_max"))
    if work:
        parts.append(
            f"{'up to ' if 'work' not in d else ''}{_n(work / 1e9)} Gcell-steps"
        )
    return parts + _warnings(row, scan)


def row_at(scan, cell_mm):
    """The row scanned at exactly ``cell_mm`` (to the solver's own rounding),
    or None."""
    return next(
        (row for row in scan.rows if cell_mm and abs(row.cell_mm - cell_mm) < 1e-6),
        None,
    )


def _n(num):
    """Three figures, without an exponent: ``0.84``, ``6.92``, ``1,140``."""
    return f"{num:,.0f}" if num >= 1000 else f"{num:.3g}"


def _gb(num):
    return f"{(num or 0) / 2**30:.2g} GB"


def _warnings(row, scan):
    d = row.data
    out = []
    if d.get("gap_shorted"):
        out.append("⚠ the lattice shorts a feed gap")
    if d.get("joined"):
        out.append(f"⚠ {d['joined']} copper fusion(s) near the feed")
    if d.get("split"):
        out.append(f"⚠ copper split into {d['split']} extra piece(s)")
    auto = scan.auto if scan is not None else None
    if auto is not None:
        out += [f"⚠ {note}" for note in sorted(_loud(row) - _loud(auto))]
    return out


def _loud(row):
    """The ids of the warnings and errors a row raised (``WARNING [MESH-014]:
    ...`` -> ``MESH-014``), read the way the run log is (sim.diagnostics)."""
    found = diagnostics.scan(row.data.get("notes", ()), minimum=diagnostics.WARNING)
    return {one.id for one in found if one.id}


def describe(scan):
    """The scan's range in a line: ``9 sizes, 0.035 .. 1 mm, 2 refused``."""
    if not scan.rows:
        return "no sizes"
    refused = sum(row.refused for row in scan.rows)
    return (
        f"{len(scan.rows)} sizes, "
        f"{scan.rows[0].cell_mm:g} .. {scan.rows[-1].cell_mm:g} mm"
        + (f", {refused} refused" if refused else "")
    )
