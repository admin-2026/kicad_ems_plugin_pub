"""The Results box: what a run left behind, re-opened without redoing it.

One shape, and a view per producer. ``ResultsSection`` is the reusable base:
a titled box of one button per view it can open, over a status line that says
why a view isn't there yet. A subclass declares its buttons (``_VIEWS``: label,
view key, window title, viewer slot) and which runs it can show (``_runs``);
everything else -- the button row, the choosing, the missing-view message, the
after-a-pass auto-open -- is shared.

**Every result this board kept, not just the newest.** A flow produces runs
over and over into the same folder, and the box is where they are read back: a
button gathers the runs that hold *its own* kind and opens the one there is.
Where there are several it asks which, in a modal list -- so a run that
finished a minute ago and one from last week are the same two clicks apart.

Per kind and not per run, because the two sets differ: a grid-only run leaves a
lattice and no report, an interrupted one can leave a report and the grid of a
mesh it never solved, and a designer's pass leaves a grid for every candidate
and reports only for the ones that were solved. A single list over "runs" would
have to offer entries that one of the buttons cannot open.

What a "run" *is* differs by producer and is the only thing a subclass has to
say:

    RunResultsSection   this board's archived runs (``results/<stamp>/``), the
                        newest marked -- the simulate view's box
    PassResultsSection  every pass a designer has run (``results/<stamp>/``
                        under its design), one entry each -- the candidates
                        inside one are the viewer's own run switcher to step
                        through (``sim.passfolder``) -- every designer's box,
                        in both products

The solver writes data, never pages: what a run leaves is a dump, and what
draws it is the viewer the core ships (sim.simulate.viewer_url, emkit/viewer/).
So a run resolves to the *data* -- a dump, or a manifest naming several --
and ``present`` is where it becomes a page.

A box never knows how the data was produced, and a producer never knows how it
is shown: a run or a sweep only says "here is a result" or "there are new
ones", and the window it lands in belongs to the page's ViewerHub (gui.viewers),
whose slots decide which pages share a window.
"""

from pathlib import Path
from typing import NamedTuple

import pcbnew
import wx

from .. import viewers
from ..theme import PAD
from .base import Section


class Run(NamedTuple):
    """One result this box can open: what it is called, and where its dumps
    are.

    ``path`` is the folder the run left them in -- a run's own for an archived
    run, the whole pass' for a designer's (its ``_dump`` reaches inside).
    ``best`` marks the one a button takes without asking: the newest run of a
    board, the newest pass of a design.
    """

    label: str
    path: str
    best: bool = False


def _kind_of(path, names):
    """The view kind a file belongs to, by its name -- ``names`` maps kind to
    filename (simulate.DUMPS for a dump, passfolder.MANIFEST_FILES for a
    manifest). The name is the one thing every path of a kind shares, whichever
    run folder it sits in."""
    name = Path(path).name
    return next(kind for kind, filename in names.items() if filename == name)


class ResultsSection(Section):
    """A row of result-page buttons; see the module docstring for the subclass
    contract. Buttons never gate: a page that isn't there yet is explained on
    the status line, not hidden behind a disabled button."""

    _TITLE = "Results"
    _NOTE = ""  # the status line at rest: what these buttons open
    _TIP = ""  # button tooltip, formatted with the view key
    _MISSING = ""  # status line when there is no page of this kind, ditto
    # The modal that asks which one, where there is more than one to have.
    _PICK = "This board has {n} of them. Which would you like to open?"
    _PICK_CAPTION = "Show {key}"

    # The buttons, in the order they read (and stack: show_all leaves the
    # first one on top): (label, view key, window title, viewer slot).
    _VIEWS = ()

    def __init__(self, page, body, step=None):
        super().__init__(page, step)
        self._build(body)

    # --- construction ---------------------------------------------------------
    def _build(self, body):
        p = self.scroll
        box = self.box(self._TITLE)

        row = wx.BoxSizer(wx.HORIZONTAL)
        self.buttons = {}
        for label, key, title, slot in self._VIEWS:
            button = self.row_button(
                row, label, lambda event, k=key, t=title, s=slot: self.show(k, t, s)
            )
            if self._TIP:
                button.SetToolTip(self._TIP.format(key=key))
            self.buttons[key] = button
        box.Add(row, 0, wx.EXPAND)

        self._status_label = self.wrap_label(p, self._NOTE, mute=True)
        box.Add(self._status_label, 0, wx.EXPAND | wx.TOP, PAD)
        self.add_to_body(body, box)

    # --- what there is to open ------------------------------------------------
    def found(self, board, key):
        """The runs that hold a page of kind ``key``, as ``[(run, path)]``, in
        the order they should be offered.

        Asked afresh every time a button is pressed -- it is a directory
        listing, no board walk -- so a result written since the window opened
        (by the other window, or by a command-line run) is always in it."""
        pairs = []
        for run in self._runs(board):
            path = self._dump(run, key)
            if path is not None:
                pairs.append((run, path))
        return pairs

    def _preferred(self, found):
        """Which of ``found`` is taken without asking: the marked one (the
        newest run, the winning candidate), else the first."""
        return next((i for i, (run, _p) in enumerate(found) if run.best), 0)

    # --- opening a view -------------------------------------------------------
    def show(self, key, title, slot):
        """A button: open view ``key``.

        One of them opens: there is nothing to ask about, and a dialog over a
        list of one is a click spent on nothing. Several, and the box asks
        which -- a modal list, opened on the one it would have taken anyway, so
        the common answer is Enter. None, and the status line says so.
        """
        board = pcbnew.GetBoard()
        if board is None:
            self._set_status("No board is open.")
            return
        found = self.found(board, key)
        if not found:
            self._set_status(self._missing(key))
            return
        if len(found) == 1:
            index = 0
        else:
            index = self._ask(key, found)
            if index is None:
                return  # cancelled: the box says nothing it wasn't saying
        run, path = found[index]
        self.present(path, self._titled(title, run), slot)

    def _ask(self, key, found):
        """Which of several pages to open, as an index into ``found`` -- None
        when the reader cancelled.

        A plain wx.SingleChoiceDialog: the list is short, the labels say which
        run each entry is, and a modal keeps this a two-click detour rather
        than a control that has to be kept in step with the folder."""
        labels = [run.label for run, _path in found]
        dialog = wx.SingleChoiceDialog(
            self.page,
            self._PICK.format(n=len(labels), key=key),
            self._PICK_CAPTION.format(key=key),
            labels,
        )
        try:
            dialog.SetSelection(self._preferred(found))
            if dialog.ShowModal() != wx.ID_OK:
                return None
            return dialog.GetSelection()
        finally:
            dialog.Destroy()

    def show_all(self):
        """Open every view of what just finished, last-listed first so the
        first-listed (primary) one ends on top of the overlap. A view the
        producer couldn't write is skipped silently -- this is the auto-open
        after a pass, which must not overwrite the result the producer just put
        on the status line.

        Never asks, and never reaches past what just ran: only the marked run
        -- the newest run, the newest pass -- is opened. A view it didn't write
        is nobody's view: a grid-only pass leaves no report, and the report of
        the pass *before* it is about geometry this one re-meshed, so showing
        it would answer the button that wasn't pressed with the wrong sweep."""
        board = pcbnew.GetBoard()
        if board is None:
            return
        for _label, key, title, slot in reversed(self._VIEWS):
            newest = [pair for pair in self.found(board, key) if pair[0].best]
            if not newest:
                continue
            run, path = newest[0]
            self.present(path, self._titled(title, run), slot)

    def present(self, path, title, slot=viewers.RESULTS):
        """Show what a run resolved to, in ``slot``'s viewer window. Subclasses
        turn ``path`` into the URL of a viewer page pointed at it."""
        if not self.page:
            return
        if not self.page.viewers.present(slot, self._url(path), title):
            # Said here as well as in the log, which is a long page below: a
            # button that opened nothing must not look like one that did.
            self._set_status("✗ Could not open the page — its address is in the log.")

    # --- subclass hooks -------------------------------------------------------
    def _missing(self, key):
        """The status line when no run has a view of kind ``key``."""
        return self._MISSING.format(key=key)

    def _runs(self, board):
        """The runs this box can show, in the order they are offered."""
        raise NotImplementedError

    def _dump(self, run, key):
        """``run``'s data for view ``key``, or None when it left none. The
        default is the dump of that kind in the run's own folder, which is what
        an archived run and a swept candidate both are."""
        from ...sim import simulate

        path = Path(run.path) / simulate.DUMPS[key]
        return str(path) if path.is_file() else None

    def _titled(self, title, run):
        """The window title for a view of ``run`` -- which run is on screen
        belongs in it, since the pages themselves are drawn from data and say
        nothing about where it came from."""
        return f"{title} · {run.label}"

    def _url(self, path):
        """The URL of the viewer page that draws ``path``. The file's own name
        says which page that is, so a caller who has only the path -- the run
        section, handing over what the solver just wrote -- needs nothing
        else."""
        raise NotImplementedError

    # --- shared plumbing ------------------------------------------------------
    def _sim_dir(self):
        """The board's simulation folder: where the viewer is installed, and
        what every result of this board is a relative path away from."""
        from ...sim import simulate

        return simulate.output_dir(pcbnew.GetBoard())


class RunResultsSection(ResultsSection):
    """The simulate view's Results box: this board's archived runs
    (``results/<stamp>/``), newest first. Unlike the Run section's buttons
    these stay live during a run, so an earlier run's pages remain readable
    while the next one works."""

    _NOTE = (
        "Every run this board kept — the newest opens straight away, and where "
        "there are several you are asked which. They stay available while the "
        "next run works."
    )
    _TIP = "Open a run's {key} without re-running the simulation"
    _MISSING = "No {key} yet — run a simulation first (a grid-only run writes none)."
    _PICK = "This board has {n} runs with a {key}. Which would you like to open?"

    # The keys are simulate kinds (its DUMPS names the archived file of each;
    # the wave animation is several files a run, simulate.wave_dumps).
    _VIEWS = (
        ("Show report", "report", "Simulation report", viewers.RESULTS),
        ("Show grid", "grid", "Grid preview", viewers.RESULTS),
        ("Show animation", "wave", "Wave animation", viewers.WAVE),
    )

    def _missing(self, key):
        if key == "wave":
            return (
                "No animation yet — tick Record wave animation (Animation) "
                "and run a simulation."
            )
        return super()._missing(key)

    def found(self, board, key):
        """A run records one animation per recorded solve, so for those each
        file is an entry of its own, labelled with what it is a movie of (the
        window title says it again, ``present``)."""
        from ...sim import simulate

        if key != simulate.WAVE:
            return super().found(board, key)
        return [
            (
                run._replace(label=f"{run.label} · {simulate.wave_label(wave)}"),
                str(wave),
            )
            for run in self._runs(board)
            for wave in simulate.wave_dumps(run.path)
        ]

    def _runs(self, board):
        """One entry per archived run, newest first and the newest marked, so
        a button with nothing to ask about -- and the auto-open after a run --
        lands on the one that just finished.

        Every run that left *anything* is here (``results.stamps`` over all the
        kinds); which of them each button really offers is that button's own
        question (``found``), since a grid-only run has a lattice and no
        report."""
        from ...sim import results, simulate

        sim_dir = simulate.output_dir(board)
        return [
            Run(
                self._run_label(simulate.run_results_dir(sim_dir, stamp)),
                str(simulate.run_results_dir(sim_dir, stamp)),
                best=(i == 0),
            )
            for i, stamp in enumerate(results.stamps(sim_dir, simulate.DUMPS))
        ]

    def _run_label(self, folder):
        """A run in the list: when it started, and what its record covers --
        the same two facts the window title carries (``present``), because they
        are what tells two runs of one board apart. An interrupted or sampled
        run is shorter record than a finished one and must never look like
        one."""
        from ...sim import runinfo, simulate

        dump = folder / simulate.DUMPS[simulate.REPORT]
        label = simulate.result_timestamp(dump) or folder.name
        info = runinfo.read(dump)
        return f"{label} · {info.label()}" if info and info.label() else label

    def _titled(self, title, run):
        """``present`` stamps the title from the path already, for the Run
        section's own calls -- so a view opened from a button says which run it
        is once, not twice."""
        return title

    def present(self, path, title, slot=viewers.RESULTS):
        """Show an archived dump, titled with what the run behind it was and
        covers. Also the run section's way in, once it has archived a dump the
        solver just wrote (main thread only -- it posts this with
        wx.CallAfter), which is why the title is composed from the path rather
        than from the run: that call arrives with a path and nothing else.
        """
        if not self.page:
            return
        from ...sim import runinfo, simulate

        # Stamp the window title with the run's generation time (parsed from
        # the archived folder name) so the page says when it was made, plus
        # what its record covers -- a snapshot or an interrupted run is shorter
        # record than a finished one, and must never look like one.
        if Path(path).match(simulate.WAVE_GLOB):
            title = f"{title} · {simulate.wave_label(path)}"
        ts = simulate.result_timestamp(path)
        if ts:
            title = f"{title} · {ts}"
        info = runinfo.read(path)
        if info and info.label():
            title = f"{title} · {info.label()}"
        super().present(path, title, slot)

    def _url(self, path):
        """The viewer page for an archived dump, pointed at it in place: the
        archive stays a faithful copy of the run, and the page reaching it is a
        relative path away (sim.simulate.viewer_url)."""
        from ...sim import simulate

        if Path(path).match(simulate.WAVE_GLOB):
            kind = simulate.WAVE
        else:
            kind = _kind_of(path, simulate.DUMPS)
        return simulate.viewer_url(self._sim_dir(), kind, path)


class PassResultsSection(ResultsSection):
    """A designer's Results box: one entry per pass this design has run.

    One pass is many runs -- a scan of antenna lengths, a sweep of coupler arms
    -- kept in a folder of its own under ``simulation/wizard/<design>/results/``,
    stamped like an archived run and never overwritten by the next pass. What a
    button offers is **the passes**, newest first and labelled with when each
    ran (``sim.passfolder.passes_in``): this morning's sweep and last week's are
    the same two clicks apart, and the newest is what a button takes when it is
    not asking.

    Not the candidates. A pass is the unit somebody is looking for -- "the
    sweep I ran on Tuesday" -- and stepping between its candidates is the
    viewer's own job: a manifest opened in it grows a run switcher and redraws
    every candidate under the same axes, which is the view a sweep is really
    for. So a chosen pass opens as its whole set wherever the page carries that
    switcher (``_MANIFESTS``), and as a single candidate's dump where it does
    not -- the winner's, since that is the one a pass is answered by.

    The *folders* are what is read, not the manifest's entries: a pass that
    never wrote a manifest -- one cancelled before it could -- still left runs
    somebody can open, and a box that could only see named candidates would
    call that folder empty.

    A subclass says what its buttons are called and which kinds can be browsed;
    both products' designers are that and nothing else."""

    # The view kinds whose page carries a run switcher, so the whole set can be
    # opened at once. Per product: it is a fact about the shipped pages.
    _MANIFESTS = ()
    _UNIT = "candidates"
    _PICK = "This design has {n} of them. Which would you like to open?"

    def _design_dir(self, board):
        """Where this page's passes are kept -- the page's own answer
        (``page.pass_dir``), so one designer's results never shadow another's
        and the box needs no idea what a page's passes are keyed by."""
        return self.page.pass_dir(board)

    def _runs(self, board):
        """One entry per pass, newest first and the newest marked, so a button
        with nothing to ask about -- and the auto-open after a pass -- lands on
        the one that just finished.

        Every pass that left anything is here; which of them a button really
        offers is that button's own question (``found``), since a pass that was
        meshed and never solved has no report to show."""
        from ...sim import passfolder

        return [
            Run(self._pass_label(work), str(work), best=(index == 0))
            for index, (_stamp, work) in enumerate(
                passfolder.passes_in(self._design_dir(board))
            )
        ]

    def _pass_label(self, work):
        """A pass in the list: when it ran, and how much it covers. The date is
        what tells two passes apart; the count is what says whether picking it
        opens a set to step through or a single result."""
        from ...sim import passfolder

        metas = passfolder.runs_in(work)
        when = passfolder.when(work)
        if len(metas) == 1:
            return f"{when} · {metas[0].get('label') or metas[0]['dir']}"
        return f"{when} · {len(metas)} {self._UNIT}"

    def _dump(self, run, key):
        """What opening this pass shows for view ``key``: the manifest over its
        whole set where the page can browse one, else the best candidate's own
        dump (the first that has one, when the pass named no winner)."""
        from ...sim import passfolder, simulate

        work = Path(run.path)
        metas = passfolder.runs_in(work)
        if len(metas) > 1 and key in self._MANIFESTS:
            manifest = work / passfolder.MANIFEST_FILES[key]
            if manifest.is_file():
                return str(manifest)
        for meta in sorted(metas, key=lambda meta: not meta.get("best")):
            dump = work / meta["dir"] / simulate.DUMPS[key]
            if dump.is_file():
                return str(dump)
        return None

    def _url(self, path):
        """The viewer page for what was picked, pointed at it where it lies, so
        the pass folder stays a faithful record: a manifest opens the page over
        several runs (``?scan=``), a dump over the one beside it."""
        from ...sim import passfolder, simulate

        if Path(path).name in passfolder.MANIFEST_FILES.values():
            kind = _kind_of(path, passfolder.MANIFEST_FILES)
            return simulate.viewer_url(self._sim_dir(), kind, path, simulate.SCAN)
        return simulate.viewer_url(
            self._sim_dir(), _kind_of(path, simulate.DUMPS), path
        )
