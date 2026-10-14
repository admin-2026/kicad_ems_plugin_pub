"""The wizard's Results box: this board's scans, one entry per scan.

The shape -- a row of view buttons over a status line that says why a view is
not there yet, each button asking which scan when there is more than one -- is
the core's ``PassResultsSection``, which both products' designers share. What is
here is what this one is called.

A scan is a folder of runs, and what it leaves beside them is a manifest naming
every candidate (design.scan_views): picking a scan opens that manifest, where
the viewer's own run switcher steps through the whole sweep in one page -- which
is what a scan is for. Every scan this board has run stays in the list, so one
from weeks ago is read back the same way as this morning's.

Both of this flow's pages carry that switcher, so either view can be opened over
the whole set -- except after a grid-only pass (Generate grids), which writes
the grid manifest alone and removes the report's: the report button then says
there is none rather than opening the previous scan's data under freshly meshed
candidates.
"""

from ...emkit.gui import viewers
from ...emkit.gui.sections.results import PassResultsSection
from ...emkit.sim import simulate


class ScanResultsSection(PassResultsSection):
    _TITLE = "Scan results"
    _NOTE = (
        "Every scan this board kept — the whole sweep in one page, stepped "
        "through from the viewer's own run list."
    )
    _TIP = "Open the scan's {key}"
    _MISSING = "No scan {key} yet — run a scan first."

    # The keys are simulate's own kinds; the report shares the results window
    # with a run's pages, and the grids get their own so a finished scan can
    # show both at once.
    _VIEWS = (
        ("Show report", simulate.REPORT, "Scan — report", viewers.RESULTS),
        ("Show grid", simulate.GRID, "Scan — grid views", viewers.SCAN_GRID),
    )

    # Both of this product's pages have a run switcher, so either view can be
    # opened over the whole scan at once.
    _MANIFESTS = (simulate.REPORT, simulate.GRID)
