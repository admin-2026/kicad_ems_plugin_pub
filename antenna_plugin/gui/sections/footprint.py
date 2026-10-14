"""Section 3: turning a candidate geometry into a placed footprint.

One button, **Generate + place footprint**, and one chooser behind it — with
*two* tables in it:

    Scanned candidates      every result of the last scan, ranked best-first,
                            each property marked against the desired spec --
                            this session's scan, or the one the scan folder
                            saved (design.scan_store), which is the same rows
                            read back off disk
    The Scan rows as they   one row: the geometry the Scan section's rows
    stand                   describe *right now*, the shape previewed inside
                            the area (``ScanSection.current_candidate``)

The second table is the way to get copper without a simulation: pick its row
and the previewed antenna is placed exactly as a scanned candidate would be.
Nothing was measured for it, so its property cells are em dashes rather than
verdicts (scoring shows what it has and judges only what was measured) and the
status line says outright that nothing was simulated — a footprint must never
imply a measurement that was never made. It is a *row*, not a second button,
because it is the same question the chooser already asks: which of these
geometries goes on the board?

Whichever row is picked, the geometry is re-solved from its own context (the
scan's frame for a scanned candidate, the marker as it stands for the current
shape), written as a .kicad_mod into the project's own antenna.pretty library
(beside the simulation folder, not inside it) and placed on the board at the feed
point, ready to wire to the feed line. Before placing, the copper is checked
against existing metal inside the area (markers.area_checks) and an overlap
asks the user to confirm — the same advisory warning the wizard's banner shows,
at the moment it matters most. Afterwards the placement is what the wizard's
drawn preview and the scan's recorded splice were *for*, so both are dropped
(``ScanSection.forget_preview`` / ``forget_splice``): the copper is on the
board now, and neither is a thing still waiting to be drawn or spliced onto it.
Only ``lay_copper`` writes a footprint, and both tables' rows reach it as the
same :class:`Candidate`, so the two can never drift apart.

The button, the status line, the overlap question and the sketch cleanup are
the core's (``emkit.gui.sections.footprint``), shared with the coupler
designer: what is here is ``prepare`` (which candidate, solved in its own
context) and ``lay_copper`` (that candidate onto the board), the two steps that
box asks a product for.

Design-agnostic: the chooser's geometry columns are the page's design's own
(one per ``design.params``, plus its derived ``design.columns``), and the
footprint comes from the shared emitter (design.footprints) via the design's
``solve`` / ``footprint_pads``. Adding a topology adds nothing here.
"""

from typing import NamedTuple

import wx

from ...design import placement, scoring
from ...emkit.gui import candidates
from ...emkit.gui.candidates import Candidate
from ...emkit.gui.sections.footprint import FootprintSection as BaseFootprintSection


class _Job(NamedTuple):
    """One placement of this wizard, solved and not yet written: the row the
    user picked, its geometry laid out in that row's own context, and the trace
    width the overlap check judges it at."""

    candidate: Candidate
    geo: object
    trace_w_mm: float


# The row text colour when a candidate's overall (worst) status is warn/fail;
# PASS/NONE keep the default colour. The glyphs and property order come from
# scoring (scoring.GLYPH / scoring.PROPERTIES) -- shared with the HTML views.
_ROW_COLOUR = {
    scoring.WARN: wx.Colour(176, 120, 0),
    scoring.FAIL: wx.Colour(200, 60, 60),
}


def _cell(verdict):
    """A property cell: its pass/warn/fail glyph before the value text."""
    glyph = scoring.GLYPH[verdict.status]
    return f"{glyph} {verdict.display}" if glyph else verdict.display


def row_cells(design, candidate):
    """One chooser row, left to right, as ``(cells, overall status)``: the
    overall verdict glyph, then the design's geometry columns (a parameter per
    ``design.params``, the derived ones per ``design.columns``), then a cell
    per scored property.

    The same cells for both tables — which is the point of building them here
    rather than inside the ListCtrl loop. An unsimulated row has nothing
    measured, so every property comes back a NONE verdict ("—") and its overall
    glyph is blank: it is shown beside the scanned ones without being scored
    against them, and without a verdict being invented for it."""
    verdicts = scoring.evaluate(candidate.row, scoring.target_from_spec(candidate.ctx))
    geom = candidate.row.get("geom") or {}
    cells = [scoring.GLYPH[verdicts["overall"]]]
    cells += [
        candidates.cell(candidate.values.get(p.key), " mm") for p in design.params
    ]
    cells += [candidates.cell(geom.get(c.key), c.suffix) for c in design.columns]
    cells += [_cell(verdicts[key]) for key, _label, _fn in scoring.PROPERTIES]
    return cells, verdicts["overall"]


# The property columns (resonance, return loss, VSWR, bandwidth, input Z) are
# the scoring module's, so their order and labels track it (and the HTML
# views); these are only how wide each one has to be. The geometry columns
# before them are the design's own, at one shared width.
_PROP_W = {
    "resonance": 120,
    "return_loss": 118,
    "vswr": 108,
    "bandwidth": 120,
    "impedance": 132,
}
_GEOM_W = 70
# Table heights: the scan's table grows with the window, the current-shape
# table is one row and stays that tall (header + row + a little).
_SCAN_H = 240
_CURRENT_H = 76

INTRO = (
    "each property is ✓ pass / ⚠ warn / ✗ fail against the target (desired "
    "shown for a warn or fail). Select a row and double-click or OK to place "
    "it."
)
NO_SCAN = (
    "No scan results — Start scan to fill this in with simulated candidates. "
    "(A finished scan is kept in its folder, so this table also comes back on "
    "a board scanned in an earlier session.)"
)
CURRENT_PROSE = (
    "The Scan rows as they stand — the shape previewed inside the area marker. "
    "Nothing simulated it, so it has no numbers to show:"
)


def columns(design):
    """The chooser's columns: the overall verdict, this design's own geometry
    (a parameter per ``design.params``, the derived ones per
    ``design.columns``), then one per scored property."""
    return (
        [candidates.Column("", 30)]
        + [candidates.Column(p.label, _GEOM_W) for p in design.params]
        + [candidates.Column(c.label, _GEOM_W) for c in design.columns]
        + [
            candidates.Column(label, _PROP_W[key])
            for key, label, _fn in scoring.PROPERTIES
        ]
    )


def tables(design, scanned, current, reason=""):
    """The two groups the chooser offers, in the words this flow asks in.

    The **scanned candidates** table lists every placeable result best-first;
    each property is marked against the application's desired spec and the lead
    column carries the candidate's overall (worst) verdict. The **current
    rows** table below it holds a single row: the shape the Scan section
    describes right now, with dashes where the numbers would be, because
    nothing simulated it.

    Either can be empty — no scan has run, or the rows describe nothing
    placeable — and then a line of prose says so in its place (the core's
    chooser, ``emkit.gui.candidates``)."""
    return (
        candidates.Table(
            _scanned_prose(scanned),
            tuple(_row(design, c) for c in scanned),
            NO_SCAN,
            _SCAN_H,
            grow=True,
        ),
        candidates.Table(
            CURRENT_PROSE,
            (_row(design, current),) if current is not None else (),
            f"Not placeable right now: {reason}",
            _CURRENT_H,
        ),
    )


def _scanned_prose(scanned):
    """A restored scan says so above its table: the numbers are as real as any
    other, but they were measured in an area marker that may have been moved
    since -- and the candidate is placed in the area it was scanned in, not the
    one on screen."""
    if not scanned:
        return "Scanned candidates:"
    f0 = scanned[0].ctx["f0_ghz"]
    when = scanned[0].saved
    if not when:
        return f"Scanned candidates, best first for {f0:g} GHz:"
    return (
        f"Scanned candidates of the saved scan of {when} — best first for "
        f"{f0:g} GHz, each placed in the area it was scanned in:"
    )


def _row(design, candidate):
    """One candidate as a chooser row: its cells, itself as the payload, and
    the colour a warn/fail overall verdict is written in."""
    cells, overall = row_cells(design, candidate)
    return candidates.Row(cells, candidate, _ROW_COLOUR.get(overall))


class FootprintSection(BaseFootprintSection):
    """The core's placement box (emkit.gui.sections.footprint) with the
    wizard's own answer to *which* geometry goes down: the chooser above."""

    _TIP = (
        "Choose a geometry and place it: a scanned candidate (the best is "
        "suggested), or the shape the Scan rows describe right now"
    )
    _NOTE = (
        "Place a scanned result — or, unsimulated, the shape the Scan "
        "rows describe right now."
    )

    def prepare(self, board):
        """Which geometry goes down, solved in its own context: the chooser
        offers the scan's candidates (the best suggested) *and* the shape the
        Scan rows describe right now.

        Both tables are gathered here so the dialog is handed candidates and
        nothing else — including the reason there is no current shape, which it
        shows in that table's place. None when there is nothing to place, or
        when the user closed the chooser without picking, which needs no
        sentence: they know."""
        if self.page.scan.running:
            self._set_status("Wait for the scan to finish.")
            return None
        scanned, suggested = self._scanned()
        current, reason = self._current()
        if not scanned and current is None:
            self._set_status(
                f"✗ nothing to place — no scan result, and the Scan rows "
                f"describe no placeable shape ({reason})."
            )
            return None
        # The one shortcut: a lone scanned candidate places straight away, as
        # it always has. An unsimulated shape is never placed without being
        # picked -- that choice is the whole point of showing it as a row.
        if current is None and len(scanned) == 1:
            return self._job(scanned[0])
        chosen = candidates.choose(
            self.page,
            "Choose what to place",
            f"{self.design.name} — {INTRO}",
            columns(self.design),
            tables(self.design, scanned, current, reason),
            selected=next((c for c in scanned if c.row is suggested), None),
        )
        return None if chosen is None else self._job(chosen)

    def _job(self, candidate):
        """The chosen row, solved in its own context (the scan's frame for a
        scanned candidate, the marker as it stands for the current shape) and
        ready to place."""
        return _Job(
            candidate,
            placement.solve(self.design, candidate.ctx, candidate.values),
            candidate.values[self.design.WIDTH_KEY],
        )

    def note_saved_scan(self, saved):
        """The scan section restored a scan an earlier session ran (its
        ``scan_store.Saved``): say on this section's status line that those
        candidates are here to be placed. Said as the wizard opens on a board
        that has been scanned before — which is exactly when nothing else on
        screen would suggest that the expensive part is already done."""
        placeable = sum(1 for r in saved.results if r.get("error") is None)
        self._set_status(
            f"{placeable} candidate(s) from the saved scan of {saved.when} — "
            "Generate + place footprint offers them, no re-run needed."
        )

    def _scanned(self):
        """The last scan's placeable candidates (best-first) and the result
        the chooser suggests among them: ``(candidates, suggested)``, empty
        before a scan has finished. Only candidates that actually solved and
        scored can be placed; best_result names the winner (the same one
        scan_report stars).

        "The last scan" may be one an earlier session ran, read back off disk
        by the scan section (design.scan_store): the rows are the same, so they
        are offered and placed the same way, and all that travels with them is
        when that scan finished — for the chooser and the status line to say
        so."""
        from ...design import wizard_scan

        results, ctx = self.page.scan.results()
        if ctx is None:
            return [], None
        saved = self.page.scan.saved()
        when = saved.when if saved else ""
        # Every parameter can differ per candidate (whichever one was swept),
        # so each row carries its own values -- and the scan's context, which
        # is the area as it was scanned rather than as it stands now.
        candidates = [
            Candidate(r, ctx, True, when) for r in results if r.get("error") is None
        ]
        return candidates, wizard_scan.best_result(results)

    def _current(self):
        """The Scan rows as they stand, as a chooser row — and, when there
        isn't one, why not: ``(candidate or None, reason)``. The reason is the
        scan section's own wording (no area marker, a blank row, a shape the
        area can't hold), shown in the table's place rather than swallowed, so
        the answer to "why isn't my shape offered?" is where the row would be.

        The row is result-shaped with nothing measured in it, which is what
        makes it show dashes instead of verdicts (see :class:`Candidate`)."""
        try:
            values, ctx, geo = self.page.scan.current_candidate()
        except Exception as exc:
            return None, str(exc)
        row = {"values": values, "geom": dict(geo.metrics)}
        return Candidate(row, ctx, False), ""

    def lay_copper(self, board, job):
        """Write the chosen candidate's footprint and place it — the one path
        onto the board, whether the row came from the scan or from the Scan
        section's sliders. What differs afterwards is only what the status line
        may claim (``Candidate.simulated``): the copper is identical either
        way, so an unsimulated placement has to say so itself."""
        design = self.design
        candidate = job.candidate
        ctx = candidate.ctx
        # The .kicad_mod and the placement are design.placement's, shared with
        # the command line's `design place`: the copper a chooser row puts on
        # the board and the copper a verb does are the same copper, by
        # construction rather than by two sequences that have to agree.
        name, path, _uuid = placement.place(
            board, design, job.geo, candidate.values, ctx, nets=self._copper_nets(ctx)
        )
        # The drawn preview is the core's to clear (it does, once this returns)
        # — but the scan section has to stop *wanting* one, or its next redraw
        # would put the candidate back on top of the footprint just placed.
        self.page.scan.forget_preview()
        # The pass whose copper the overlap check judges has just produced a
        # footprint, so that copper is on the board rather than waiting to be
        # spliced onto it: drop it, or the refresh below would greet the
        # placement with the antenna overlapping itself.
        self.page.scan.forget_splice()
        placed = f"{name} placed at the feed point (library: {path}). "
        if candidate.saved:
            # Placed from a scan this session didn't run: the geometry is the
            # one that was measured then, in the area marker as it stood then,
            # which is worth saying on a board that may have moved since.
            placed += (
                f"It comes from the saved scan of {candidate.saved}, "
                "in the area that scan was run in. "
            )
        if not candidate.simulated:
            # The copper is the same shape a scanned candidate's would be, so
            # nothing on the board says which of the two it is. This line is
            # the only thing that does -- and the run that would settle it is
            # already the next sentence.
            placed += (
                "Nothing was simulated — this is the shape the Scan rows describe. "
            )
        self.log(f"Footprint written: {path}")
        # The board just changed (footprint added, preview about to go): re-run
        # the advisory area checks so the banner reflects it.
        self.page.refresh_area_checks()
        return (
            f"{placed}{design.wiring} {self._copper_note(ctx)}Then put a feed "
            "marker on the feed line and Run simulation to verify."
        )

    def copper_conflict(self, board, job):
        """The pre-place advisory check: the chosen candidate's copper landing
        on existing metal inside the area it was scanned in
        (markers.area_checks.antenna_problems — the same warning the wizard's
        banner shows), as the sentence the core's ``overlap_ok`` asks about."""
        problems = placement.problems(board, job.candidate.ctx, job.geo, job.trace_w_mm)
        return "\n\n".join(f"⚠ {p.message}" for p in problems)

    def _copper_nets(self, ctx):
        """Which net the zones on each layer join: ``{layer_suffix: net_name}``
        (``placement.nets``, the same dict the command line builds out of the
        settings file those pickers are saved to).

        Read from the pickers now rather than out of ``ctx``: a net is board
        wiring the simulation never saw, so it is whatever the box says at the
        moment the copper goes down."""
        area = self.page.area
        return placement.nets(ctx, area.feed_net_name(), area.ground_net_name())

    def _copper_note(self, ctx):
        """What this placement owes the user about copper whose net is still
        open (the core's ``copper_note``): the antenna itself when it is fed on
        an inner layer, and the ground plane a design radiates against,
        wherever it went. The Area box's picks, applied as the copper lands."""
        nets = self._copper_nets(ctx)
        feed, ground = ctx.get("feed_layer") or "", ctx.get("ground_layer") or ""
        note = self.copper_note(
            ("The antenna", feed, nets.get(feed), "feed"),
            ("The ground plane", ground, nets.get(ground), "ground"),
        )
        return f"{note} " if note else ""
