"""PortsSection: the Ports box -- a run with several numbered port markers.

The feed-marker section is underneath it, and that is the whole point -- the
marker a port is, the clipboard dance that places it, the jump to one already
on the board, the live reshape off the slider and the refusal to ever remove a
placed footprint are the one-marker box's, unchanged
(``gui.sections.marker``). What this adds is that there is more than one of
everything:

  * ``MARKER_LIMIT`` is the count slider rather than a constant, so the
    placement flow stops at the port count the user asked for;
  * the button is per port. Pressing port 3's places the third marker, or --
    once three are on the board -- takes the editor to it (``place_port``);
  * ``_apply_live`` reshapes every placed marker, not just the first. The feed
    width behind it stays one slider for the box: the ports of a run are the
    same drawing on the same board, so a slider each would be several ways of
    saying the same number;
  * a marker is drawn with its port number on it -- a bare ``2`` under the
    stem, written when the marker is placed (``_marker_port``) -- because
    identical arrows on one board do not say which is which. The row's own
    button wears that same picture;
  * each port's Drive says whether the run drives it or it only receives. It
    is the section's ``PortSet`` (``make_ports``), state that outlives every
    row being shown or hidden.

Which marker is which port is *not* decided here either: it is the number the
marker carries (``emkit.markers.ports.ordered_markers``, the sort a run reads
its feeds in), because a headless run has to reach the same answer with no
window open. ``_markers`` is that order rather than the board's, so every
per-port thing walks the list the run will. The window never renumbers a
marker that already says which port it is -- that is what lets a port be
marked out of order, and what keeps a marker's port with it when the user drags
it. A marker with no number (an older plugin's, or a hand-pasted one) is given
one from the old leftmost-then-lowest order, once, by ``_number_markers``.

A flow with more to say about its ports overrides the hooks, each of which
does nothing here: ``make_ports`` (its PortSet subclass), ``build_extras`` /
``build_notes`` (its own widgets above the rows and below them),
``count_moved`` / ``sync_extras`` (redrawing them), ``port_used`` (greying a
row), ``count_text`` / ``count_labels`` (its words for the count) and
``owner_text`` (whose a placed marker is).
"""

import wx

from .... import portset
from ....markers import feed_marker, ports
from ... import theme
from ...theme import HAIR, PAD, ROW
from ...widgets import SPIN_W, SpinCtrl, StepSlider, set_tip
from ..marker import MARKER_LAYERS, FeedMarkerSection
from .row import PortRow

COUNT_TIP = (
    "How many ports the run has. One solve per DRIVEN port (each port's "
    "Drive, below); the others receive."
)


def solves_text(count, solves):
    """The cost half of the caption: how many solves the driven ports take."""
    return (
        f"{count} ports — {solves} solve{'' if solves == 1 else 's'} (one per "
        "driven port; the others receive)."
    )


class PortsSection(FeedMarkerSection):
    _TITLE = "Ports"
    ROW = PortRow

    # Two lines each, the shape every marker button's label has
    # (gui.markerbutton): the button is two rows of text tall, and two labels
    # of the same shape swap without the row moving.
    _BTN_PLACE = "Generate\nport marker"
    _BTN_SHOW = "Show this\nport's marker"
    _SHOW_TIP = (
        "This port is already marked — the button takes the PCB editor to its "
        "marker. The slider above resizes it; delete it (Del) to re-place it."
    )
    _ALREADY_HINT = (
        "the port's own slider resizes it, or delete it (Del) to re-place it "
        "from the cursor (the plugin never removes a placed footprint itself)."
    )
    # How the status line asks for the arrows to be aimed: the flow's words.
    _AIM_HINT = "Point every marker's triangle along its feed line."

    # Fold to the one-marker box at one port: no count, no port number, no
    # Drive -- the box reads "Feed marker" and offers Add a port instead. For a
    # flow whose ports are an advanced case (an antenna's array); a flow that
    # always wants the count in view leaves it off.
    FOLD_SINGLE = False
    _ADD = "Add a port"
    _ADD_NOTE = ""  # beside the button: what a second port is for
    _ADD_TIP = (
        "A second port marker, and the controls for several: the port count, "
        "a row per port, and which ports are driven."
    )

    def __init__(self, page, body, step=None):
        # Built before the widgets: _build draws the rows from it.
        self.portset = self.make_ports()
        self.rows = []
        self._placing = 1  # the port whose button was pressed (_marker_port)
        # Called with no argument whenever the count or a Drive moves -- what
        # another box that offers the ports follows them by.
        self.listeners = []
        super().__init__(page, body, step)

    def make_ports(self):
        """The state the box is a view onto: a ``PortSet`` at this flow's
        bounds."""
        return portset.PortSet()

    # The marker section reads this everywhere it decides whether one more
    # marker may be placed; here it is a slider, so it is a property rather
    # than a constant.
    @property
    def MARKER_LIMIT(self):
        return self.portset.count

    @property
    def _NEEDS(self):
        return f"the run needs {self.portset.count}"

    # --- construction ---------------------------------------------------------
    def _build(self, body):
        pane = self.scroll
        box = self.box(self._TITLE)
        self._box = box
        bounds = type(self.portset)

        self.count_slider = StepSlider(
            pane,
            self.count_labels(),
            range(bounds.MIN_PORTS, bounds.MAX_PORTS + 1),
            self.portset.count,
        )
        self.count_slider.bind_pick(self._count_changed)
        set_tip(self.count_slider, COUNT_TIP)
        # The same count, typed: one slider stop per port is too fine to hit
        # at a large ceiling. Each follows the other through _sync_count.
        self.count_box = SpinCtrl(
            pane,
            min=bounds.MIN_PORTS,
            max=bounds.MAX_PORTS,
            initial=self.portset.count,
            size=(SPIN_W, -1),
            live_typing=False,  # typing 16 would fold the box at its "1"
        )
        self.count_box.bind_change(
            lambda event: self._count_changed(self.count_box.GetValue())
        )
        set_tip(self.count_box, COUNT_TIP)
        self._count_row = wx.BoxSizer(wx.HORIZONTAL)
        self._count_row.Add(self.count_slider.sizer, 0)
        self._count_row.Add(self.count_box, 0, wx.LEFT, PAD)
        box.Add(self._count_row, 0)
        self._count_label = self.wrap_label(pane)
        box.Add(self._count_label, 0, wx.EXPAND | wx.TOP, HAIR)

        self.build_extras(pane, box)

        # One feed width for the box: every port's marker is drawn at it, and
        # moving it reshapes all of them (_apply_live). The marker section's
        # builder, so the range, the format and the saved key are one.
        width_grid = wx.FlexGridSizer(3, ROW, PAD)
        self.build_feed_width(pane, width_grid, lambda: self.slider_changed(live=True))
        box.Add(width_grid, 0, wx.TOP, PAD)

        # Every port the ceiling allows is built now and shown as the count
        # asks for it, so a row keeps its layer across a change of mind about
        # how many ports there are.
        self._list = wx.BoxSizer(wx.VERTICAL)
        self.rows = [
            self.ROW(self, pane, self._list, n) for n in range(1, bounds.MAX_PORTS + 1)
        ]
        box.Add(self._list, 0, wx.EXPAND)

        self.build_notes(pane, box)

        # The marker status line: one for the box -- the markers it describes
        # are numbered, so a copy per port would say the same sentence again.
        self._status_label = self.wrap_label(pane, mute=True)
        box.Add(self._status_label, 0, wx.EXPAND | wx.TOP, PAD)

        if self.FOLD_SINGLE:
            # The way out of the fold, under everything the folded box shows.
            self._add_row = wx.BoxSizer(wx.HORIZONTAL)
            self._add_btn = self.row_button(
                self._add_row, f"+ {self._ADD}", lambda event: self.add_port()
            )
            set_tip(self._add_btn, self._ADD_TIP)
            if self._ADD_NOTE:
                note = wx.StaticText(pane, label=self._ADD_NOTE)
                self._add_row.Add(note, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, PAD)
            box.Add(self._add_row, 0, wx.TOP, PAD)

        # What the marker section reaches for when it is doing the one-picker
        # thing (its own snapshot, the feed-layer refill when a board opens):
        # port 1's, deliberately, since port 1 is also what the run's single
        # `feed_layer` parameter is taken from. The last row built left
        # `feed_layer` on the section pointing at the last port, so put it back.
        self.feed_layer = self.rows[0].layer

        self.add_to_body(body, box)
        self._sync_count()

    # --- a flow's own parts (nothing here) -----------------------------------
    def build_extras(self, pane, box):
        """A flow's own widgets between the count and the feed width."""

    def build_notes(self, pane, box):
        """A flow's own widgets under the port rows."""

    def count_moved(self):
        """Redraw what a flow built for the count, which just moved."""

    def sync_extras(self):
        """Redraw what a flow built for the drive, which may just have moved."""

    def port_used(self, n):
        """Whether port ``n`` takes any part in the run; its row greys if not."""
        return n <= self.portset.count

    def count_labels(self):
        """The count slider's two end labels."""
        bounds = type(self.portset)
        return (f"◀ {bounds.MIN_PORTS} port", f"{bounds.MAX_PORTS} ports ▶")

    def count_text(self, ports):
        """The caption under the count slider: what the stop the user is on
        costs, the way each stop of the Speed slider carries its own
        sentence."""
        return solves_text(ports.count, len(ports.driven()))

    def owner_text(self, fp):
        """Whose a placed marker is, for its button's tip ('' to say nothing)."""
        return ""

    # --- the port count -------------------------------------------------------
    def _count_changed(self, count):
        if self.portset.set_count(count):
            self._sync_count()
            self.refresh_status()

    def add_port(self):
        """Add a port: the folded box's one button, which is the count slider
        moved to two."""
        self._count_changed(2)

    def folded(self):
        """Whether the box is showing itself as the one-marker box."""
        return self.FOLD_SINGLE and self.portset.count == 1

    def _sync_fold(self):
        """Fold the box to one marker at one port, or unfold it: the title, the
        count slider and its caption, port 1's number and Drive, and the Add a
        port button. Called from ``_sync_count`` and nowhere else, so the fold
        cannot drift from the count."""
        if not self.FOLD_SINGLE:
            return
        folded = self.folded()
        title = FeedMarkerSection._TITLE if folded else self._TITLE
        self._box.heading.SetLabel(theme.numbered(title, self.step))
        self._box.Show(self._count_row, not folded)
        self._count_label.Show(not folded)
        self._box.Show(self._add_row, folded)
        self.rows[0].fold(folded)

    def _sync_count(self):
        """Draw the count: the caption under the slider, what a flow built for
        it, and one row shown per port. Markers already on the board are left
        alone -- lowering the count does not delete anything, it just stops the
        run from using it, and the status line says so."""
        self.count_slider.show(self.portset.count)
        if self.count_box.GetValue() != self.portset.count:
            self.count_box.SetValue(self.portset.count)
        self.count_moved()
        for row in self.rows:
            self._list.Show(row.sizer, row.n <= self.portset.count)
        self._sync_fold()
        self._sync_rows()
        self._relayout()

    def drive_changed(self, row):
        """One port's Drive ticked or unticked."""
        self.portset.set_drive(row.n, row.drive.GetValue())
        self._sync_rows()

    def _sync_rows(self):
        """Grey the rows of the ports the run has nothing to say about, show
        each port's Drive, read the solve count back and tell the listeners."""
        for row in self.visible_rows():
            row.enable(self.port_used(row.n))
            row.set_drive(self.portset.drives(row.n))
        self.sync_extras()
        self._count_label.SetLabel(self.count_text(self.portset))
        for listener in self.listeners:
            listener()

    def visible_rows(self):
        """The port rows the count asks for -- the ones on screen."""
        return self.rows[: self.portset.count]

    # --- values ---------------------------------------------------------------
    # width_mm is the marker section's: one slider for the box, so every
    # port's marker is placed and reshaped at it.
    def feed_layer_name(self):
        """The copper foil the run is told the ports sit on, unless a port
        says otherwise: port 1's."""
        return self.rows[0].layer_name()

    def port_layers(self):
        """Every port's copper layer, in port order."""
        return [row.layer_name() for row in self.visible_rows()]

    def contribute(self, params):
        """The port count and the driven ports as run parameters -- the keys
        the settings file carries, under the same names, because the config
        writer reads them from the parameters whichever frontend filled them
        in."""
        params.update(self.portset.snapshot())
        return params

    # --- the board ------------------------------------------------------------
    def _markers(self):
        """The placed markers in *port* order, where the marker section hands
        back the order KiCad keeps its footprints in.

        A marker that no longer decodes leaves the board order in place rather
        than emptying the box: the run refuses that marker with the decode's
        own message, and until then the user still has a window."""
        import pcbnew

        board = pcbnew.GetBoard()
        if board is None:
            return []
        try:
            return [fp for fp, _ in ports.ordered_markers(board)]
        except RuntimeError:
            return feed_marker.marker_footprints(board)

    def _marker_port(self, existing):
        """The port the marker about to be placed is written with: the one
        whose button was pressed (place_port), so pressing port 3's marks port
        3 whatever else the board has. Folded, none: the one-marker box's
        unnumbered marker, which a run reads as port 1."""
        return 0 if self.folded() else self._placing

    def _numbered(self):
        """Every placed marker with the port it is, as ``(port, footprint)``.

        Normally that is just the number written on it. A marker carrying none
        -- placed before the numbers existed, or pasted by hand, which also
        copies a number that is already taken -- gets the lowest port still
        free: the markers arrive in the run's own order, so that is the port it
        would have been read as anyway."""
        taken, out = set(), []
        for fp in self._markers():
            n = feed_marker.marker_port(fp)
            if not n or n in taken:
                n = 1
                while n in taken:  # the lowest port nothing else claims
                    n += 1
            taken.add(n)
            out.append((n, fp))
        return out

    def port_markers(self):
        """``{port: its marker}`` for the ports the board has marked."""
        return {n: fp for n, fp in self._numbered()}

    def _number_markers(self):
        """Write a number onto any marker that carries none, so that from then
        on it says which port it is. It gets the port _numbered gives it, which
        for an unnumbered board is the old leftmost-then-lowest order.

        A marker that already says which port it is is never rewritten: that
        number is the port's identity now, and the whole point is that moving
        the marker does not change it. The width is the one it is drawn at, so
        a refresh stays a refresh (resizing is the slider's job, _apply_live).
        """
        import pcbnew

        written = False
        for n, fp in self._numbered():
            if feed_marker.marker_port(fp):
                continue
            width = feed_marker.describe_marker(fp)["width_mm"] or self.width_mm()
            feed_marker.update_marker(fp, None, width, port=n)
            written = True
        if written:
            pcbnew.Refresh()

    def place_port(self, row):
        """This port's button: place *its* marker, or show the one it has."""
        marked = self.port_markers()
        if row.n in marked:
            self._show_already_placed([marked[row.n]])
            return
        self._placing = row.n
        self.on_place_marker()

    def _apply_live(self):
        """Reshape every placed marker to the feed width and the current marker
        layer, in place -- a marker past the port count is left alone (it is
        not in the run)."""
        import pcbnew

        board = pcbnew.GetBoard()
        if board is None:
            return True
        try:
            layer_id = feed_marker.check_layer(board, self.marker_layer_n())
            placed = self._markers()
            if not placed:
                return True
            for n, fp in self._numbered():
                if n <= self.portset.count:
                    feed_marker.update_marker(fp, layer_id, self.width_mm(), port=n)
            pcbnew.Refresh()
        except Exception as exc:
            self._set_status(f"✗ {exc}")
            return False
        self._set_status(self._placed_text(placed))
        return True

    def show_tip(self):
        """What a placed marker's button says it does."""
        return FeedMarkerSection._SHOW_TIP if self.folded() else self._SHOW_TIP

    def marker_text(self, fp):
        """One marker, described as the marker section does it, called by its
        port (folded, as the one feed marker it is)."""
        text = super().marker_text(fp)
        if self.folded():
            return text
        n = feed_marker.marker_port(fp)
        name = f"Port {n} marker" if n else "Unnumbered marker"
        return text.replace("Feed marker", name, 1)

    def refresh_status(self):
        """Reflect the board: which of the ports are marked, where their
        markers are, and -- while one is still unmarked -- which button marks
        it."""
        if not self.folded():
            self._number_markers()  # an old marker is given its number
        placed = self._markers()
        self._sync_button(placed)
        if self.folded():
            self._set_status(self._placed_text(placed))
            return
        count = self.portset.count
        missing = [n for n in range(1, count + 1) if n not in self.port_markers()]
        if not missing:
            self._set_status(self._placed_text(placed))
            return
        already = self._placed_text(placed)[:-1] + "; " if placed else ""
        names = ", ".join(str(n) for n in missing)
        which = f"port{'s' if len(missing) > 1 else ''} {names}"
        self._set_status(
            f"{already}{count - len(missing)} of {count} ports marked — "
            f"{which} still to mark, each from its own button. {self._AIM_HINT}"
        )

    def _placed_text(self, fps):
        """The marker section's sentence, but folded about port 1 alone: the
        feed marker, or the prompt to place one -- and the markers past it
        named rather than called extras, since Add a port is what they are
        for."""
        if not self.folded():
            return super()._placed_text(fps)
        marked = self.port_markers()
        if 1 in marked:
            text = self.marker_text(marked[1]) + "."
        else:
            layer = MARKER_LAYERS[self.marker_layer_n() - 1]
            text = (
                f"No feed marker on the board — Generate puts one on the "
                f"cursor ({layer})."
            )
        more = sorted(n for n in marked if n > 1)
        if more:
            names = ", ".join(str(n) for n in more)
            s, are, them = ("s", "are", "them") if len(more) > 1 else ("", "is", "it")
            text += (
                f" Port marker{s} {names} {are} on the board too, and not in the "
                f"run — {self._ADD} to use {them}."
            )
        return text

    def _sync_button(self, placed):
        """Point each port's button at what it can actually do: place its
        marker, or show the one it has. Like the marker section's, the label
        is a signpost and never a gate -- ``place_port`` re-reads the board."""
        marked = self.port_markers()
        for row in self.rows:
            row.placed = row.n in marked
            row.owner = self.owner_text(marked[row.n]) if row.placed else ""
            place, show = self._button_labels()
            row.button.SetLabel(show if row.placed else place)
            row.sync_tip()
        self._sync_rows()  # the tip a dropped port wears is this one's too

    def _button_labels(self):
        """A port button's two labels -- the feed marker's, folded."""
        if self.folded():
            return FeedMarkerSection._BTN_PLACE, FeedMarkerSection._BTN_SHOW
        return self._BTN_PLACE, self._BTN_SHOW

    # --- the saved form -------------------------------------------------------
    def snapshot(self):
        """Every pick in the box: the PortSet's keys, each port's layer, and
        the shared feed width and Marker layer. ``feed_layer`` is written as
        well, unindexed -- it is what the run parameters and a settings file
        from before this box existed spell port 1 with (emkit.formparams)."""
        data = super().snapshot()  # marker_width / feed_layer / marker_layer
        data.update(self.portset.snapshot())
        for row in self.rows:
            data.update(row.snapshot())
        return data

    def restore(self, data):
        """Set them back. ``port1_layer`` wins over the unindexed ``feed_layer``,
        so a form this box wrote restores exactly and an older one still fills
        port 1."""
        if data.get("feed_layer") is not None:
            data = {"port1_layer": data["feed_layer"], **data}
        super().restore(data)  # the feed width and the shared Marker layer
        self.portset.restore(data)
        for row in self.rows:
            row.restore(data)
        self._sync_count()  # the slider, the box, the caption and the list

    # feed_sync_labels is the marker section's: the box has the one slider.
