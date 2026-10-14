"""CandidatePass: a designer's pass over one knob -- a scan, a sweep.

Every designer page has the same box under its rows: how many candidates, the
pass knobs, two buttons (Start, and Generate grids -- the same pass meshing
every candidate and solving none), a status line and a gauge. Behind it is
one life cycle, whichever product runs it:

    _start        on the main thread: the product's plan (``_plan``), then
                  the board -- saved, stackup read, gerbers plotted with the
                  sketch off (``SolverSection.plot_gerbers``) -- into a
                  stamped pass folder of its own (``emkit.sim.passfolder``)
    _worker       on a thread: the launcher, then the product's engine
                  (``_engine``), one solver session for every candidate so
                  Cancel always reaches the live process
    _finish       back on the main thread: the gauge put away, and the rows
                  -- a finished pass's, or the candidates a cancelled one had
                  finished, which are measured and kept rather than thrown
                  away -- handed to the product (``_report``)
    load_saved    the last finished pass read back out of its folder, so a
                  pass outlives the window that ran it

A grid pass measures nothing, so it never replaces the rows a real pass left
(the footprint box places from those, in the frame they were measured in).

What a product brings is what its pass *is*: the rows above the box, the spec
they make (``_plan``), the engine and its store, and what to say about the
answer (``_report``). ``_NOUN`` names the pass in every sentence here.
"""

import wx

from ..theme import PAD, ROW
from ..widgets import SPIN_W, SpinCtrl, emphasize, enable, muted, set_tip
from .passknobs import PassKnobs
from .solver import SolverSection

READY = "Ready."


class CandidatePass(SolverSection):
    _NOUN = "pass"  # "scan", "sweep": the word on the buttons and the lines
    _BUSY_TIP = "Available when nothing is running"
    COUNT_RANGE = (1, 50)
    COUNT_DEFAULT = 5
    # Where a cancelled pass's finished candidates went, after "✗ scan
    # cancelled after 3 candidate(s) — ".
    _PARTIAL = "the results page has them."

    def __init__(self, page, step=None):
        super().__init__(page, step)  # _session / _running / _cancelled
        self._results = []  # every row of the last finished pass
        self._ctx = None  # the spec those rows were measured under
        # The saved pass those rows were read back from (``load_saved``),
        # None while they are this session's own.
        self._saved = None
        self._total = 1  # candidates the running pass will produce
        self._done = 0  # candidates it has finished (gauge)
        self._grid_only = False  # this pass meshes candidates, solves none

    # --- construction ---------------------------------------------------------
    def _build_pass(self, box, count_tip, on_count, count_flag=0):
        """The box's controls under the product's rows: the candidate count
        (``on_count`` re-reads whatever depends on it), the pass knobs -- how
        long each candidate is solved for, paid once per candidate, so they
        sit with the buttons that spend them (``sections.passknobs``) -- the
        two buttons, the status line and the gauge (hidden at rest)."""
        p = self.scroll
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(p, label="Candidates"), 0, wx.ALIGN_CENTER_VERTICAL)
        lo, hi = self.COUNT_RANGE
        self.count = SpinCtrl(
            p, min=lo, max=hi, initial=self.COUNT_DEFAULT, size=(SPIN_W, -1)
        )
        set_tip(self.count, f"{count_tip} ({lo}–{hi})")
        # Arrows and typing both land here (widgets.SpinCtrl covers
        # EVT_SPINCTRL and EVT_TEXT).
        self.count.bind_change(lambda event: on_count())
        row.Add(self.count, 0, wx.LEFT, ROW)
        box.Add(row, 0, count_flag, PAD)

        self.knobs = PassKnobs(p, self._relayout)
        box.Add(self.knobs.sizer, 0, wx.TOP, ROW)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.start_btn = self.row_button(buttons, f"Start {self._NOUN}", self.on_start)
        self.grids_btn = self.row_button(buttons, "Generate grids", self.on_grids)
        box.Add(buttons, 0, wx.EXPAND | wx.TOP, PAD)
        # Full width: a long line wraps into the section instead of being
        # cut off by the buttons beside it.
        self._status_label = self.wrap_label(p, READY, mute=True)
        box.Add(self._status_label, 0, wx.EXPAND | wx.TOP, PAD)
        self._gauge = wx.Gauge(p, range=1, size=(-1, ROW))
        self._gauge.Hide()
        box.Add(self._gauge, 0, wx.EXPAND | wx.TOP, ROW)

    def _sync_buttons(self):
        """The two buttons in step with the run state -- the one place that
        decides what they mean right now:

            at rest      Start <noun> + Generate grids
            running      Cancel <noun> + Generate grids disabled
            meshing      Cancel grids  + Generate grids disabled

        One pass at a time, whichever kind: the first button cancels the live
        one (naming it), and the second can't start a second pass over the
        same folder. Greyed with ``widgets.enable``, never ``Enable(False)``,
        which freezes the page's wheel on macOS."""
        if self._running:
            label = "Cancel grids" if self._grid_only else f"Cancel {self._NOUN}"
            tip = "Stop the pass; the candidates it finished are kept"
        else:
            label = f"Start {self._NOUN}"
            tip = f"Simulate every candidate of the {self._NOUN} and rank them"
        self.start_btn.SetLabel(label)
        set_tip(self.start_btn, tip)
        enable(self.grids_btn, not self._running)
        set_tip(
            self.grids_btn,
            self._start_tip(
                "Mesh every candidate and show the combined grid view, without "
                "solving any of them"
            ),
        )

    def _set_status(self, text, alert=False):
        """The status line. ``alert`` shows it in full contrast instead of the
        running commentary's muted grey -- for a line that explains why
        something on the board just changed, which is exactly the line an eye
        skips when it is grey."""
        if not self.page:
            return
        (emphasize if alert else muted)(self._status_label)
        super()._set_status(text)
        self._status_label.Refresh()

    # --- the product's half ---------------------------------------------------
    def _plan(self, board, grid_only):
        """``(spec, planned candidates, gauge steps)``, raising with one
        readable sentence when the form cannot describe a pass."""
        raise NotImplementedError

    def _engine(self):
        """``(run, Cancelled)``: the engine that runs the candidates, called
        ``run(launcher, gerbers, stack, params, spec, work, **hooks)``, and the
        exception it raises on a cancel, carrying the rows that finished."""
        raise NotImplementedError

    def _store(self):
        """The module that reads a finished pass back (``load(folder, key)``)."""
        raise NotImplementedError

    def _pass_dir(self, board):
        """The folder this design's passes are stamped into."""
        raise NotImplementedError

    def _run_params(self, folder):
        """The run params every candidate shares, writing into ``folder``."""
        raise NotImplementedError

    def _log_policy(self):
        """How the pass's log is read (``emkit.sim.diagnostics``)."""
        from ...sim import diagnostics

        return diagnostics.AS_WRITTEN

    def _started(self, spec, planned):
        """The pass is going ahead (the log is fresh): what the product says
        or records about it."""

    def _report(self, results):
        """A real pass finished with ``results``, now this section's rows."""

    def _report_partial(self, results):
        """A cancelled pass kept ``results``, now this section's rows."""

    def _loaded(self, saved):
        """A saved pass was read back into this section's rows."""

    # --- the buttons ----------------------------------------------------------
    def on_start(self, event=None):
        """Start <noun>: simulate every candidate and rank it -- or, while a
        pass is in flight, cancel it. The hard stop, deliberately: the
        solver's "stop early but still write the outputs" would hand the pass
        a partial record to score as a complete one."""
        if self._running:
            self._request_cancel()
            self._set_status("Cancelling…")
            self._sync_buttons()
            return
        self._start(grid_only=False)

    def on_grids(self, event=None):
        """Generate grids: every candidate planned, spliced and meshed exactly
        as the pass would, and none solved -- the meshes it would pay for, in
        the time one mesh takes."""
        if not self._running:
            self._start(grid_only=True)

    def _start(self, grid_only):
        """Prepare on the main thread (pcbnew objects are not thread-safe),
        then run the candidates on a worker. Concurrency is asked about first,
        so a declined pass plots nothing and leaves the sketch alone."""
        import pcbnew

        if not self.confirm_concurrent():
            return
        board = pcbnew.GetBoard()
        if board is None:
            self._set_status("No board is open.")
            self._report_failure("No board is open.")
            return
        try:
            spec, planned, total = self._plan(board, grid_only)
            work, launch = self._board_inputs(board)
        except Exception as exc:
            self._set_status(f"✗ {exc}")
            self.log(f"ERROR: {exc}")
            self._report_failure(f"The {self._NOUN} did not start.\n\n{exc}")
            return

        self._claim()
        self._cancelled = False
        self._grid_only = grid_only
        if not grid_only:
            self._results, self._ctx, self._saved = [], spec, None
        self._total = max(total, 1)
        self._done = 0
        self._gauge.SetRange(self._total)
        self._gauge.SetValue(0)
        self._gauge.Show()
        self._sync_buttons()
        self.page.log_ctrl.Clear(self._log_policy())
        self.log(f"{self._NOUN.capitalize()} folder: {work}")
        self._started(spec, planned)
        if grid_only:
            self.log("Grids only — no candidate will be solved.")
        self._relayout()
        self._begin_session()
        self._start_worker(*launch, spec, work, grid_only)

    def _board_inputs(self, board):
        """The board half of a pass, on the main thread: the pass folder and
        ``(kicad version, gerbers, stack, params, project)`` for the worker.
        Not the launcher: deciding native-or-container asks the container
        engine, which a Docker Desktop still waking up answers slowly -- the
        worker does that."""
        from ...kicad.version import get_kicad_version
        from ...sim import passfolder, simulate

        kicad_version = get_kicad_version()
        self._ensure_board_saved(board)
        stack = simulate.collect_stackup(board)
        work = passfolder.new_pass(self._pass_dir(board))
        gerbers = self.plot_gerbers(board, simulate.gerber_dir(work))
        params = self._run_params(str(work))
        # A project keeping a Dockerfile of its own runs its candidates in
        # that image, and the worker cannot ask the board.
        project = str(simulate.project_dir(board))
        return work, (kicad_version, gerbers, stack, params, project)

    # --- the worker -----------------------------------------------------------
    def _worker(
        self, kicad_version, gerbers, stack, params, project, spec, work, grid_only
    ):
        from ...sim import launch

        run, cancelled = self._engine()
        try:
            self.log("Starting the solver…")
            launcher = launch.prepare(kicad_version=kicad_version, project=project)
            results = run(
                launcher,
                gerbers,
                stack,
                params,
                spec,
                work,
                on_line=self.log,
                on_status=lambda t: wx.CallAfter(self._set_status, t),
                on_result=lambda r: wx.CallAfter(self._on_result, r),
                should_stop=lambda: self._cancelled,
                on_proc=self._session.attach,
                grid_only=grid_only,
            )
            wx.CallAfter(self._finish, results, None)
        except cancelled as stop:
            word = "grids" if grid_only else self._NOUN
            wx.CallAfter(self._finish, stop.results, f"{word} cancelled")
        except Exception as exc:
            wx.CallAfter(self._finish, None, str(exc))

    def _on_result(self, result):
        """One candidate finished (marshalled from the worker): advance the
        gauge. The rows themselves arrive together in ``_finish``."""
        if not self.page or not self._running:
            return
        self._done += 1
        self._gauge.SetValue(min(self._done, self._total))

    def _finish(self, results, error):
        if not self.page:
            return
        self._release()
        self._end_session()
        self._sync_buttons()
        # Snapped full (an engine may plan a step it then skips) and put away.
        self._gauge.SetValue(self._total)
        self._gauge.Hide()
        self._relayout()
        if error and results:
            finished = sum(row.get("error") is None for row in results)
            if self._grid_only:
                where = "the grid view has them."
            else:
                self._results = results
                self._report_partial(results)
                where = self._PARTIAL
            self.page.results.show_all()
            self._set_status(f"✗ {error} after {finished} candidate(s) — {where}")
            return
        if error:
            self._set_status(f"✗ {error}")
            self.log(f"ERROR: {error}")
            self._report_failure(
                f"The {self._NOUN} did not complete.\n\n"
                "See the run log below for what went wrong."
            )
            return
        # A fresh set of combined views is on disk: the Results box opens
        # whichever ones the pass managed to write.
        self.page.results.show_all()
        if self._grid_only:
            # Nothing was solved, and the grid view alone doesn't say so.
            failed = sum(row.get("error") is not None for row in results)
            text = f"Grids ready for {len(results) - failed} candidate(s)"
            if failed:
                text += f" ({failed} failed — see the log)"
            self._set_status(f"{text} — no candidate was solved.")
            return
        self._results = results
        self._report(results)

    # --- the last pass, whoever ran it ----------------------------------------
    def results(self):
        """Every row of the last finished pass with the spec they were measured
        under: ``(results, spec)``, empty/None before one has finished. A row
        may carry an ``error`` (no readings) and is still a geometry that laid
        out. These are this session's rows or the ones ``load_saved`` read
        back -- the same shape, so the footprint box never tells them apart."""
        return self._results, self._ctx

    def saved(self):
        """The stored pass the current rows were read back from, or None when
        this session measured them. Only the wording depends on it: a restored
        candidate is placed exactly as a fresh one is."""
        return self._saved

    def load_saved(self):
        """Take back the last pass this board recorded for this design, so its
        numbers survive the window that measured them; True when one was read.

        Never over live rows -- this session's are the newer truth, and a pass
        in flight is about to replace both -- and a record that cannot be
        trusted (another version, another design, no rows) goes to the log and
        leaves the section as it was: reopening a designer must never fail
        over what an old folder holds."""
        import pcbnew

        from ...sim import passfolder

        if self._results or self._running:
            return False
        board = pcbnew.GetBoard()
        if board is None:
            return False
        folder = passfolder.latest_pass(self._pass_dir(board))
        if folder is None:
            return False
        try:
            saved = self._store().load(folder, self.design.key)
        except Exception as exc:
            self.log(f"could not read the last {self._NOUN}'s results: {exc}")
            return False
        if saved is None:
            return False
        self._results, self._ctx, self._saved = saved.results, saved.spec, saved
        self._loaded(saved)
        return True
