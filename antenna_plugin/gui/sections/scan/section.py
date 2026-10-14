"""ScanSection: the box itself and the pass it starts.

Composed of the mixins beside it -- the parameter rows (``rows``) and the
candidate drawn on the board (``preview``) -- over the core's pass life cycle
(``emkit.gui.sections.candidatepass``). What is here is what an antenna scan
is: the spec the rows make, the plan and its gauge, and the splice the overlap
check judges. See the package docstring for the whole box.
"""

import pcbnew
import wx

from ....design import sizing
from ....emkit.gui import paramrow
from ....emkit.gui.sections.candidatepass import READY, CandidatePass
from ....emkit.gui.widgets import to_float
from ....emkit.markers import preview
from .rows import COUNT_DEFAULT, COUNT_RANGE, ScanRows
from .sketch import ScanPreview


class ScanSection(ScanRows, ScanPreview, CandidatePass):
    _TITLE = "Scan"
    _NOUN = "scan"
    COUNT_RANGE = COUNT_RANGE
    COUNT_DEFAULT = COUNT_DEFAULT

    # Why Generate grids is unavailable while a pass is on (SolverSection).
    _BUSY_TIP = "Available when no scan or grid pass is in flight"

    def __init__(self, page, body, step=None):
        super().__init__(page, step)  # the pass state (CandidatePass)
        self.design = page.design  # the topology this page designs
        # What the last started pass splices into the feed layer, and the spec
        # it was solved in: (frame, rects), None until a pass is started and
        # None again once a placement has consumed it (forget_splice). The
        # advisory overlap check reads it -- see spliced_copper.
        self._spliced = None
        # A preview is *wanted* on the marker. Sticky, because a redraw that
        # can't be made at all wipes the drawn shape (_preview_failed):
        # without this the board alone would say "no preview", and fixing the
        # inputs would never bring the antenna back (see refresh_preview).
        self._preview_on = False
        # Row values (mm) that came back from the settings file and haven't met
        # the frequency seeding yet, which would otherwise overwrite them --
        # see restore / seed_from_freq.
        self._restored = {}
        self._build_scan(body)

    @property
    def busy_label(self):
        """How another section names this one's pass when it warns about
        starting a second (SolverSection.confirm_concurrent) -- named by its
        design, since that is the tab to go to. Only read while this pass is in
        flight, so ``_grid_only`` is its own."""
        kind = "grid pass" if self._grid_only else "scan"
        return f"the {self.design.name} {kind}"

    # --- construction ---------------------------------------------------------
    def _build_scan(self, body):
        p = self.scroll
        box = self.box(self._TITLE)

        # One row per geometry parameter of the design: the radio picks the
        # swept one, whose min/max bound the sweep and whose slider previews a
        # candidate inside them; the other rows grey out all but their value
        # box, which is typed with the fixed value every candidate shares. The
        # feed gap is fixed at the runner's default (section 1,
        # AreaSection.FEED_GAP_MM).
        #
        # The table itself is the core's (emkit.gui.paramrow) -- radio,
        # picture, min, slider, max, value -- because the coupler designer's
        # sweep sets its geometry in the same one. What is this section's is
        # what the numbers in it mean: see _value and _range.
        grid = paramrow.table(p)
        self._rows = {}  # key -> paramrow.ParamRow
        # ... and its columns, under the names this section reads them by.
        self._radio, self._lo, self._hi = {}, {}, {}
        self._sl, self._val = {}, {}
        for i, param in enumerate(self.design.params):
            self._param_row(grid, param, rb_group=(i == 0))
        box.Add(grid, 0)
        self._radio[self.design.LENGTH_KEY].SetValue(True)
        self._seed_absolute()

        # The copper layer the preview is drawn on and the scan splices
        # candidates into is the main dialog's Feed layer pick, not a field
        # here (see _feed_layer_name). How many candidates are asked for is
        # half of "the area holds only 2 of the 5 you asked for", so the
        # banner re-reads the plan when it changes (a re-check is idempotent:
        # the banner skips an unchanged rebuild).
        self._build_pass(
            box,
            "How many values of the swept parameter are simulated. 1 runs a "
            "single candidate, in the middle of the row's range — the λ/4 "
            "estimate on the automatic length ladder",
            self.page.refresh_area_checks,
            wx.TOP,
        )
        self.add_to_body(body, box)
        self._on_scan_param()  # grey out the fixed rows
        self._sync_buttons()  # the at-rest labels and tooltips

    # --- the last scan ---------------------------------------------------------
    def _store(self):
        from ....design import scan_store

        return scan_store

    def _pass_dir(self, board):
        from ....emkit.sim import simulate

        return simulate.scan_dir(board, self.design.key)

    def _loaded(self, saved):
        """The footprint section is what a saved scan is for: it says so on
        its own status line, which is where "what can I place right now?" is
        answered."""
        self.page.footprint.note_saved_scan(saved)

    # --- scan flow ------------------------------------------------------------
    def _plan(self, board, grid_only):
        from ....design import wizard_scan

        spec = self._spec()
        planned = wizard_scan.plan(spec)  # raises on an infeasible sweep
        # Gauge range: one step per planned candidate, plus one for the
        # auto-length refine run the driver may append to a real scan (skipped
        # when the fit lands on an already-scanned length -- the gauge is
        # snapped to full on finish either way). A grid pass never refines.
        total = len(planned)
        if (
            not grid_only
            and spec["scan_param"] == self.design.LENGTH_KEY
            and spec.get("sweep_lo") is None
        ):
            total += 1
        return spec, planned, total

    def _engine(self):
        from ....design import wizard_scan

        return wizard_scan.run_scan, wizard_scan.ScanCancelled

    def _run_params(self, folder):
        return self.page.host.run_params(folder)

    def _started(self, spec, planned):
        """This pass is going ahead, so its copper is now the copper the
        advisory overlap check judges (``spliced_copper``); a pass that failed
        to prepare splices nothing and leaves the last one's standing."""
        from ....design import wizard_scan

        self._spliced = (spec, wizard_scan.spliced_rects(spec, planned))
        self.page.refresh_area_checks()

    def _clear_sketch(self):
        """The drawn candidate, off the board for the plot: while it fits the
        area it is real copper on the feed layer (one that doesn't sits on the
        marker layer and plots nothing, but it costs nothing to treat both
        alike)."""
        board = pcbnew.GetBoard()
        return 0 if board is None else preview.clear(board)

    def _redraw_sketch(self):
        """...and back, from the rows, once the plot is done. A redraw that
        can't be made leaves the marker without it rather than taking the pass
        down: the candidate comes back on the next slider move."""
        try:
            self._draw_preview()
        except Exception:
            pcbnew.Refresh()  # show the marker without it

    def _spec(self):
        """The scan spec: the design, the area section's decoded marker and
        this section's rows — the swept row's min/max become the sweep bounds
        (blank bounds on the resonant length = automatic λ/4 ladder) and the
        greyed rows' value boxes the fixed values. The target frequency comes
        from the parent dialog (the run length is this section's own row, and
        travels with the run params rather than the spec). The geometry is
        dry-solved
        so an unusable area or length fails here, in one readable message,
        instead of on every candidate."""
        param = self._swept_param()
        label = self.design.param_label(param).lower()
        n = int(self.count.GetValue())

        # The swept row's min/max (blank bounds on the resonant length mean
        # the automatic λ/4 ladder).
        lo = to_float(self._lo[param].GetValue(), None)
        hi = to_float(self._hi[param].GetValue(), None)
        sweep_lo = sweep_hi = None
        auto = param == self.design.LENGTH_KEY and lo is None and hi is None
        # The same reading of the two boxes the rows themselves use, so the
        # bounds a pass runs between are the bounds the slider walked -- in
        # order, too, since a pair typed the wrong way round is the span it
        # obviously means and was passed straight through to the sweep before.
        pair = paramrow.span(lo, hi)
        if auto:
            pass  # automatic λ/4 ladder
        elif pair is None:
            raise RuntimeError(f"the {label} min/max must be two positive numbers (mm)")
        elif pair[1] - pair[0] < 1e-6 and n > 1:
            # Equal bounds are a sweep of one value: several candidates would
            # dedup down to that one (sizing.sweep_values), which is not the
            # scan that was asked for. At one candidate it *is* the scan --
            # the way to pin the single run to an exact value rather than to
            # the middle of a range.
            raise RuntimeError(
                "the sweep range is a single value — set min and max apart, "
                "or ask for a single candidate"
            )
        else:
            sweep_lo, sweep_hi = pair

        # The held rows read their value boxes; the swept one gets the sweep's
        # low end as the placeholder the driver overrides per candidate.
        values = self._values()
        if not auto:
            values[param] = sweep_lo
            length = values[self.design.LENGTH_KEY]
            if length < sizing.MIN_TOTAL_MM:
                raise RuntimeError(
                    f"{self.design.param_label(self.design.LENGTH_KEY).lower()}"
                    f" must be at least {sizing.MIN_TOTAL_MM:g} mm"
                )

        # The candidate's own context -- the marker, the target frequency, the
        # Feed layer the candidates are spliced into and the Area box's Ground
        # layer the plane is spliced onto ("" for the designs that splice
        # none) -- plus what only a sweep has: which row is swept, between
        # which bounds, and how many candidates.
        spec = self._context(self.page.area.spec())
        spec.update(
            {
                "scan_param": param,
                "values": values,
                "sweep_lo": sweep_lo,
                "sweep_hi": sweep_hi,
                "n": n,
            }
        )
        return spec

    def _report(self, results):
        best = results[0]  # results come back sorted best-first
        if best["error"] is not None:
            self._set_status("✗ every candidate failed — see the log")
            self._report_failure(
                "Every candidate in the sweep failed.\n\n"
                "See the run log below for each candidate's error."
            )
            return
        # Nothing to announce: the results page just opened with every
        # candidate on it, the winner's length and match included, so the
        # status line goes back to rest instead of reading them out again.
        self._set_status(READY)
