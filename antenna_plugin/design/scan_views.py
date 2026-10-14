"""What a finished scan's view manifests say -- the antenna half of them.

The manifest itself (the ``window.FDTD_SCAN`` assignment the viewer's run
switcher loads, and the file it goes in) is the core's, shared with the coupler
designer's sweep: ``emkit/sim/passfolder.py``. What is here is what a *scan* is
-- which candidate is the winner, what each row is called, and the verdicts
painted beside it:

    scan_report.js   opened by report.html, over each cand-NN/pcb_data.js
    scan_grid.js     opened by grid.html,   over each cand-NN/pcb_grid.js

A grid-only pass (the wizard's "Generate grids": every candidate meshed, none
solved) writes ``scan_grid.js`` alone -- there is nothing to report on -- and
removes the report manifest, so the folder's views always describe the runs
actually in it.

Nothing is judged here either: ``scoring.serialize`` turns a result into
pass/warn/fail glyphs in Python, and the page paints what it is given.

Pure stdlib -- no wx, no pcbnew -- so the scan stays testable headless.
"""

import time
from pathlib import Path

from ..emkit.sim import passfolder, simulate
from . import scoring

# The two kinds of view, named once (sim.simulate) so the scan that writes a
# manifest, the GUI box that opens it and the archive of a single run all use
# one vocabulary; the manifest each kind is written into is the core's.
GRID, REPORT = simulate.GRID, simulate.REPORT
MANIFEST_FILES = passfolder.MANIFEST_FILES

# The title each page takes while showing one of them.
_TITLES = {REPORT: "Antenna scan — report", GRID: "Antenna scan — grids"}


def _design_name(spec):
    """The topology the scan designed, for the page header."""
    from . import wizard_scan  # local: wizard_scan imports this module

    return wizard_scan.design_of(spec).name


def _swept(spec):
    """The parameter this scan swept, as ``(key, label)`` -- read off the
    spec's design, so a new topology labels its own pages."""
    from . import wizard_scan  # local: wizard_scan imports this module

    design = wizard_scan.design_of(spec)
    key = spec.get("scan_param") or design.LENGTH_KEY
    return key, design.param_label(key).lower()


def write_manifests(workdir, results, spec, kinds=None):
    """Write the scan's manifests; returns the paths written. ``results`` is
    ``run_scan``'s best-first list (the first error-free row is the winner);
    ``spec`` the scan spec (swept parameter and target frequency feed the
    subtitle).

    ``kinds`` selects which views to write (default both). A grid-only pass
    asks for ``(GRID,)``: its candidates were meshed, not solved, so there is
    nothing to report on. Any manifest NOT written is removed, so the folder
    never keeps a view describing runs that are no longer the ones on disk (a
    stale scan_report.js beside freshly meshed candidates would plot the
    previous scan's data under this pass's geometry)."""
    workdir = Path(workdir)
    runs = _run_meta(workdir, results, spec)
    kinds = tuple(kinds) if kinds else tuple(MANIFEST_FILES)
    _key, label = _swept(spec)
    subtitle = (
        f"{_design_name(spec)} · {label} sweep · "
        f"target {spec['f0_ghz']:g} GHz · "
        f"{sum(1 for r in runs if not r['error'])} run(s) · "
        f"generated {time.strftime('%Y-%m-%d %H:%M:%S')}"
    )
    if REPORT not in kinds:
        subtitle += " · grids only (not solved)"

    written = []
    for kind in MANIFEST_FILES:
        if kind not in kinds:
            remove_manifest(workdir, kind)
            continue
        written.append(
            passfolder.write_manifest(workdir, kind, runs, _TITLES[kind], subtitle)
        )
    return written


def remove_manifest(workdir, kind):
    """Delete a manifest if it is there (the core's; re-exported so a reader of
    the scan looks in one place for both halves)."""
    passfolder.remove_manifest(workdir, kind)


def _run_meta(workdir, results, spec):
    """One meta dict per candidate, in ascending swept-value order (so the list
    follows the geometry, not the ranking). ``best`` marks the scan's winner --
    the first row of the best-first ``results``.

    Only what the switcher paints goes in here: the label, the star, the error
    and the scored verdicts. What each candidate *was* is the scan's record,
    and that has one home already (``scan_store``)."""
    from . import wizard_scan  # local: wizard_scan imports this module

    key, _label = _swept(spec)
    # The winner, when there is one to have: a grid-only pass measured nothing,
    # so no candidate is starred rather than the first one being crowned on
    # equal (absent) numbers.
    scored = any(r["s11_db"] is not None for r in results)
    best = wizard_scan.best_result(results) if scored else None
    target = scoring.target_from_spec(spec)
    runs = []
    for r in sorted(results, key=lambda r: r["values"].get(key) or 0.0):
        swept = r["values"].get(key)
        label = f"{swept:g} mm" if swept is not None else "—"
        if r["kind"] == "refine":
            label += " · refined"
        run = {
            "dir": Path(r["outdir"]).name if r["outdir"] else "",
            "label": label,
            "best": r is best,
            "error": r["error"],
        }
        # The candidate's pass/warn/fail verdicts, scored + glyphed here so the
        # switcher's strip and detail table just paint them (viewer/js/runs.js).
        run.update(scoring.serialize(r, target))
        runs.append(run)
    return runs
