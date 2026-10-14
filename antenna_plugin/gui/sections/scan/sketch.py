"""The candidate on the board: the shape the rows describe, drawn as copper on
the feed layer while it fits the area marker and on the marker's own layer
while it doesn't -- and the placeable row it hands the footprint chooser.
"""

import pcbnew

from ....design import fit, placement
from ....emkit.markers import preview
from ....markers import area_marker


class ScanPreview:
    """The board preview of ``ScanSection``."""

    # --- candidate preview ------------------------------------------------------
    def _feed_layer_name(self):
        """The main dialog's Feed layer pick — the copper the preview is
        drawn on and the scan splices candidates into."""
        return self.page.host.feed_layer_name() or "F_Cu"

    def _copper_layer_id(self, board, name):
        """The pcbnew layer id of copper layer ``name``, or None when the board
        has no such layer enabled (the core's -- every flow that draws a
        preview as metal asks this)."""
        from ....emkit.gui.board import copper_layer_id

        return copper_layer_id(board, name)

    def _feed_layer_id(self, board):
        """The pcbnew layer id of the Feed layer pick, validated against the
        board's enabled copper layers."""
        name = self._feed_layer_name()
        layer_id = self._copper_layer_id(board, name)
        if layer_id is None:
            raise RuntimeError(f"copper layer {name} is not enabled on this board")
        return layer_id

    def _ground_plane_polys(self, spec):
        """The plane sketch that belongs with the candidate: the very polygons
        a pass splices onto the ground layer (wizard_scan.ground_polys), so the
        preview shows the antenna's other half exactly as it is simulated.
        Empty for a design that radiates against no plane.

        The sketch is cleared before a pass plots gerbers — what reaches the
        solver is the spliced plane merged with whatever the user poured
        there, never this drawing."""
        from ....design import wizard_scan

        return wizard_scan.ground_polys(self.design, spec)

    def _target_freq(self):
        """The target frequency (GHz) every candidate is sized and scored for,
        or a raise saying where to set it. Shared by the scan spec and the
        direct placement (current_candidate), so the one input both need is
        refused in one wording — and never guessed at."""
        f0 = self.page.host.target_freq_ghz()
        if f0 is None or f0 <= 0:
            raise RuntimeError(
                "target frequency must be a positive number "
                "(GHz) — set it in the main window"
            )
        return f0

    def on_preview(self, event=None):
        """The active slider moved: redraw the candidate in the placed area
        marker — on copper when it fits, on the marker's layer when it doesn't
        (_draw_preview). The user asked for a preview, so one stays wanted even
        if this candidate can't be drawn at all (_preview_on)."""
        self._preview_on = True
        try:
            text, fits = self._draw_preview()
        except Exception as exc:
            self._preview_failed(exc)
        else:
            self._set_status(text, alert=not fits)
        # A preview that fits is copper on the feed layer, so the board the
        # advisory checks read just changed. (The overlap check itself doesn't
        # move with the sliders -- it judges the last started pass' copper,
        # spliced_copper.)
        self.page.refresh_area_checks()

    def plan_problems(self):
        """The advisory warnings about the sweep the rows currently describe --
        the candidates the area marker can't hold, which a pass skips
        (wizard_scan.plan_problems). The area banner shows them.

        Unlike ``spliced_copper`` this does not wait for a pass to be started:
        it is about the plan, not the splice, and the whole point of saying it
        is to say it *before* the scan is paid for. It needs no board either --
        the sweep either fits the marker's rectangle or it doesn't -- so a form
        too incomplete to build a spec from (no marker yet, a blank bound) is
        simply nothing to warn about: the Start scan button tells that story on
        the section's own status line."""
        from ....design import wizard_scan

        try:
            spec = self._spec()
        except Exception:
            return []
        return wizard_scan.plan_problems(spec)

    def spliced_copper(self):
        """The copper the last started pass splices into the feed layer, with
        the spec it was solved in: ``(frame, rects)`` -- what the advisory
        overlap check judges (the banner is the caller). None until Start scan
        or Generate grids has been pressed: that check is about the splice, so
        before a pass there is nothing to warn about, and warning anyway meant
        greeting the user with an overlap they had not asked for yet.

        It stays put afterwards (the frame with it, so a marker moved since is
        no bother): it describes the pass that ran, the way the results below
        do, until the next pass replaces it -- or a placement consumes it
        (``forget_splice``)."""
        return self._spliced

    def _candidate(self):
        """The candidate at the current rows — the swept parameter's slider
        picks a value between its min/max, the greyed rows' value boxes hold
        the others — put to design.fit in the placed marker's derotated frame:
        ``(fit.Fit, spec)``. Raises with guidance when the marker is missing
        or broken; a geometry that doesn't fit is not an error here, it is what
        the Fit reports (and what gets drawn on the marker layer)."""
        spec = self.page.area.spec()  # raises without exactly one marker
        return fit.check(
            self.design, spec["area"], spec["edge"], spec["frac"], self._values()
        ), spec

    def current_candidate(self):
        """The shape the rows describe *right now* — the previewed candidate —
        as ``(values, ctx, geo)``: every parameter's current value (the swept
        row's slider position, the fixed rows' typed numbers), the context a
        placement re-solves it in (the decoded area marker, the target
        frequency and desired spec, the feed and ground layers), and the
        geometry already solved from the two, whose derived metrics fill the
        chooser's row.

        This is what section 3 offers beside the scan's results: the same kind
        of row, in a table of its own, so a geometry somebody already knows
        they want — or one they are still eyeballing on the board — can be
        placed without paying for a sweep first. Nothing here was simulated,
        and the ctx carries the desired spec precisely so the chooser can show
        that it has nothing to judge (scoring's NONE verdicts) rather than
        inventing one.

        Raises with guidance when there is nothing placeable: no area marker,
        an unusable row, or a candidate the area doesn't hold. That last one is
        drawn on the marker's own layer rather than as copper (_draw_preview),
        and placing it would fabricate metal outside the rectangle the user
        drew — so it is refused here, in the words the status line already
        uses."""
        state, spec = self._candidate()
        if not state.ok:
            raise RuntimeError(state.detail or "the shape doesn't fit the area")
        # The plane a patch-like design radiates against is part of the
        # antenna, so it is part of what an unscanned row is placed with too
        # (design/footprints.py) -- as it is in the scan spec, which is built
        # from the same context (design/placement.py).
        return dict(state.values), self._context(spec), state.geo

    def _context(self, spec):
        """The decoded area marker plus everything a candidate of *this* page
        travels with: the design, its target frequency, the feed and ground
        layers and the desired spec its numbers are judged against.

        One recipe, in design/placement.py, because the command line places
        from the same dict and a scan saves it (design/scan_store.py). What
        this adds is only where the parts come from -- the dialog's picks and
        this page's rows."""
        return placement.context(
            spec,
            self.design,
            self._target_freq(),
            self._feed_layer_name(),
            self.page.ground_layer_name(),
            self.page.host.current_application(),
        )

    def _draw_preview(self):
        """Draw the candidate at the current sliders (_candidate) onto the
        board as the preview footprint (markers/preview.py), as the copper the
        design draws: on the picked copper layer while it fits the area, and on
        the marker's own User layer while it doesn't — the antenna spilling out
        of the rectangle, in the marker's colour, rather than nothing at all.
        Returns ``(status text, fits)``; raises with guidance when the marker
        is missing or the values yield no geometry to draw at any size."""
        board = pcbnew.GetBoard()
        if board is None:
            raise RuntimeError("no board is open")
        self._sync_swept_value()
        state, spec = self._candidate()
        geo = state.preview
        if geo is None:
            raise ValueError(state.detail)
        marker = self.page.area._markers()[0]
        trace_w = state.values[self.design.WIDTH_KEY]
        if state.ok:
            layer = self._feed_layer_name()
            layer_id = self._feed_layer_id(board)
        else:
            layer, layer_id = area_marker.marker_layer(marker)
        rot = spec.get("rot_deg") or 0.0
        pivot = spec.get("pivot") or (0, 0)
        groups = [(layer_id, geo.preview_polys(trace_w, rot, pivot))]
        # The other half of an antenna that radiates against a plane: it is
        # sketched whether or not the candidate fits, since a patch hanging out
        # of the area still needs the pour under the area it does cover.
        plane = self._ground_plane_polys(spec)
        plane_layer = self.page.ground_layer_name() if plane else ""
        plane_id = self._copper_layer_id(board, plane_layer) if plane else None
        if plane_id is not None:
            groups.append((plane_id, plane))
        # ...on the nets the Area box picked for the layers it went on, which
        # is the core's walk (emkit.markers.preview.draw_on_nets, shared with
        # the other product's designer -- both sketch onto a net the same way).
        preview.draw_on_nets(
            board, groups, self._preview_nets(layer if state.ok else "", plane_layer)
        )
        pcbnew.Refresh()
        self._preview_on = True
        shape = (
            f"{geo.total_mm:g} mm ({self.design.describe(geo)}), width {trace_w:g} mm"
        )
        plane_note = (
            f" The ground plane it needs is sketched on {plane_layer}."
            if plane_id is not None
            else ""
        )
        if state.ok:
            return f"Preview: {shape} — drawn on {layer}.{plane_note}", True
        # Not copper: it doesn't fit, so it is drawn on the marker instead,
        # hanging out of the rectangle by however much is missing.
        return (
            f"Doesn't fit the area — {shape} drawn on {layer} (the marker "
            f"layer), not on copper: {state.detail}.{plane_note}",
            False,
        )

    def _preview_nets(self, copper_layer, plane_layer):
        """Which net the sketch's copper joins on each layer it is drawn on:
        the Area box's picks, the same ones the placed footprint's copper joins
        (emkit/kicad/nets.py) -- applied to a drawing rather than to a
        placement.

        Only where there is a net to apply, which is the same rule everywhere:
        a pick exists only for an inner layer (``NetPick``), and a candidate
        that doesn't fit isn't on copper at all -- it is on the marker's User
        layer, so ``copper_layer`` comes in empty and its shapes are left, like
        every unpicked layer's, on no net."""
        area = self.page.area
        return {
            copper_layer: area.feed_net_name(),
            plane_layer: area.ground_net_name(),
        }

    def _preview_failed(self, exc):
        """A preview redraw could not be made at all (a bound is blank, the
        marker is missing or broken, the values yield no geometry at any size):
        clear the drawn antenna so a stale shape isn't left posing as the
        candidate, and say why — in full contrast, since this line is why the
        board just went empty. _preview_on keeps the preview wanted, so it
        comes back by itself once the inputs make a shape again. A candidate
        that merely doesn't fit does not come here: it is drawn on the marker
        layer (_draw_preview)."""
        self._clear_preview()
        self._set_status(f"✗ {exc}", alert=True)

    def _clear_preview(self):
        """Take the drawn candidate off the board, never raising: this runs
        from the paths that have just found there is nothing to draw, and a
        board that won't give the footprint up is not a reason to take the
        status line -- the reading the user is looking at -- down with it."""
        try:
            board = pcbnew.GetBoard()
            if board is not None and preview.clear(board):
                pcbnew.Refresh()
        except Exception:
            pass

    def refresh_preview(self):
        """Redraw the preview after its inputs changed (the area marker
        reshaped or moved, a range edited, the swept parameter switched).
        Redraws whenever one is wanted — either because the board already
        carries a preview footprint (this wizard was reopened on a board that
        was previewed on before) or because this session drew one and an
        undrawable candidate wiped it; a board that never had a preview is left
        alone. This is also what moves a preview between the copper and the
        marker layer as the candidate starts or stops fitting the area
        (_draw_preview picks the layer every time).

        Returns whether it redrew — which is also whether it re-ran the
        advisory checks, so a caller that changed the *sweep* rather than the
        drawn candidate knows whether the banner still needs telling.

        **A rectangle deleted is deleted.** The candidate is drawn inside the
        area marker and solved in its frame, so a board with no marker on it
        has nothing the drawing could be about: it goes, rather than standing
        there as an antenna nobody can now move, resize or scan. It comes back
        by itself when a marker does (``_preview_on`` outlives the rectangle —
        what stops wanting one is a placement, ``forget_preview``)."""
        if not self.page.area._markers():
            self._clear_preview()
            return False
        if not self._preview_on:
            # Nobody asked for one this session: only a preview footprint
            # already on the board says a redraw is wanted. (A preview that is
            # wanted is redrawn without asking the board at all -- there may be
            # nothing drawn to find, which is the whole point of _preview_on.)
            board = pcbnew.GetBoard()
            if board is None or not preview.exists(board):
                return False
        self.on_preview()
        return True

    def forget_preview(self):
        """The drawn preview was removed for good (the footprint section just
        placed the real copper): stop wanting one, so a later area tweak
        doesn't redraw the candidate on top of the placed footprint."""
        self._preview_on = False

    def forget_splice(self):
        """The last pass' copper became a footprint (the footprint section just
        placed one of its candidates): stop offering it to the advisory overlap
        check.

        That check asks whether the copper a pass *would* splice lands on metal
        already there, and a placement answers it -- the winner is now real
        copper inside the area, so the recorded sweep, which by construction
        covers it, warned about the antenna colliding with itself the moment it
        was placed. Nothing is silenced for good: pressing Start scan or
        Generate grids records the next pass' copper (``_prepare``), and then
        the placed footprint *is* metal a splice would merge with -- the
        warning comes back saying so, at the point where it is worth acting
        on."""
        self._spliced = None
