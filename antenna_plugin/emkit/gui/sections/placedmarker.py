"""A section about one of the plugin's own drawings on a User layer.

Every flow here has a box like this. The simulate view's feed / port markers,
each designer's area marker: all of them are a drawing *the plugin* puts on a
``User.1..User.9`` layer, and all of them follow one rule --

**a placed marker is never replaced.** The editor's selection and undo stack
may still point at it, and the user may have moved it somewhere deliberate, so
the plugin does not remove one; deleting is the user's own Del. Which leaves
the button with a second job, and it is the useful one: to *find* the marker
that is already there. So it carries two labels (``_BTN_PLACE`` /
``_BTN_SHOW``, swapped by ``_sync_button`` off the same board reading the
status line uses), and pressing it with a marker on the board takes the PCB
editor there -- the marker's layer made active, the canvas scrolled to it and
brightened, the editor window raised (``_show_already_placed`` over
``_reveal``, and gui.reveal). Words in the plugin window are easy to miss while
the user is looking at their board; a canvas that jumps to the marker is not.

What a subclass fills in:

    ``marker_module``   the board module that finds and reads this marker:
                        ``placed_markers(board)`` and ``marker_layer_id(marker)``
                        are the whole seam. The feed marker's are footprints,
                        an area marker's are groups of board shapes (so KiCad
                        lets the user drag them), and nothing here knows which
    ``marker_btn``      the button the two labels go on, built by its ``_build``
    ``_placed_text``    the marker on the board, described in one sentence --
                        the status line and the already-placed reply are both
                        written from it, so they cannot drift
    ``_BTN_*``/``_SHOW_TIP``/``_ALREADY_HINT``   the words, which are the only
                        part that is really about *which* marker this is

...and, for a marker the board cannot turn, ``_rotate_marker`` /
``_after_turn`` under an Angle control (``_on_angle``): KiCad turns a selection
by its rotation *step* and only a footprint carries an angle anyone can type,
so a group of graphics can never be dragged to 37.5 degrees. Every flow that
marks an area needs that one control, in the same degrees, and what differs is
only what the turn is told to afterwards.

The Marker-layer pick itself is one value for the whole window, so a section
that does not own the picker reads it off its page (``marker_layer_n``) -- and
a page whose board has that layer turned off still gets a marker, on the first
User layer it does have (``pick_layer`` over ``feed_marker.pick_layer``).
"""

from ...markers import feed_marker
from ..widgets import set_tip
from .base import Section

MARKER_LAYERS = [f"User.{n}" for n in range(1, 10)]
MARKER_LAYER_DEFAULT = 1  # 0-based index into MARKER_LAYERS -> User.2


class PlacedMarkerSection(Section):
    """See the module docstring for what a subclass fills in."""

    # The board module this section's marker is found and read through.
    marker_module = feed_marker

    # The button's two labels, its tooltip once there is a marker to show, and
    # what to do with that marker once the reply has said where it is. Every
    # one of them is about a particular marker, which is why they are here as
    # class attributes and not in the code below.
    _BTN_PLACE = "Place marker"
    _BTN_SHOW = "Show placed marker"
    _SHOW_TIP = ""
    # What the button says for itself before there is a marker to show. Empty
    # for a button that is only words; a button wearing the drawing it places
    # (sections.marker) is where the words for that drawing are.
    _PLACE_TIP = ""
    _ALREADY_HINT = "delete it (Del) and place a new one."

    # --- the board ------------------------------------------------------------
    def _markers(self):
        """The placed markers of this section's ``marker_module`` (empty with
        no board). ``placed_markers`` is the seam between the kinds: the feed
        marker's are footprints, an area marker's are groups of board shapes
        (so KiCad will let the user drag them)."""
        import pcbnew

        board = pcbnew.GetBoard()
        return self.marker_module.placed_markers(board) if board is not None else []

    def marker(self):
        """The one marker this section is about, or None -- what a caller that
        wants to put something *inside* it needs (a designer draws its port
        arrows into the area marker's group), rather than the geometry the
        section reads."""
        markers = self._markers()
        return markers[0] if markers else None

    def marker_layer_n(self):
        """The Marker-layer pick as 1-based User.N. One value for the whole
        window: a section that builds the picker itself overrides this with the
        widget read (``FeedMarkerSection``), and one that shares another page's
        pick -- a designer borrowing the simulate view's -- reads it off its
        page, which is what this default does."""
        return self.page.marker_layer_n()

    def pick_layer(self, board):
        """The User layer a new marker goes on, as ``(user_n, layer_id)``: this
        section's pick, or the first layer the board has enabled where that one
        is turned off (``feed_marker.pick_layer``). Placing reports which, so a
        fallback is said rather than silent."""
        return feed_marker.pick_layer(board, self.marker_layer_n())

    def _activate_layer(self, board, layer_id):
        """Put the PCB editor on ``layer_id`` -- the layer the marker this
        section is about to place is drawn on, so the user lands in the editor
        with the marker's layer selected (and, with high-contrast display on,
        the marker in full colour). Best effort, and never in the way of the
        placement: a KiCad that won't take the switch leaves the active layer
        alone (gui.activelayer)."""
        from ..activelayer import set_active_layer

        if board is None:
            return False
        return set_active_layer(self.page, board, layer_id)

    # --- the button, and the marker already on the board ----------------------
    def _sync_button(self, markers):
        """Point the section's button at what it can actually do: with no
        marker on the board it places one, with one on the board it shows that
        one (_BTN_PLACE / _BTN_SHOW, and the explanation in its tooltip).

        The label is a signpost, never a gate: both handlers re-read the board
        when pressed, so a label left stale by a marker deleted in the editor
        still does the right thing on the press that follows -- and puts itself
        right. Every path that re-derives the status line comes through here,
        which is also where a page's focus refresh lands."""
        placed = bool(markers)
        self.marker_btn.SetLabel(self._BTN_SHOW if placed else self._BTN_PLACE)
        set_tip(self.marker_btn, self._SHOW_TIP if placed else self._PLACE_TIP)

    def _placed_now(self, text):
        """Report a marker this section has just put on the board: ``text`` on
        the status line, and the button pointed at the marker that now exists
        (_sync_button). The paths that drop a marker through the API land here
        -- the feed marker's two fallbacks and an area marker's ordinary Place
        -- since each carries its own instructions and so doesn't go through
        the section's own status refresh. The clipboard path has no marker yet
        when it returns; its watcher refreshes once the paste lands."""
        self._sync_button(self._markers())
        self._set_status(text)

    def _reveal(self, marker):
        """Take the PCB editor to a placed marker: its own layer made active
        (_activate_layer, so it draws in full colour), the canvas scrolled to
        it and brightened, and the editor window raised (gui.reveal). True when
        the editor went there.

        This is the answer to "where is it?" that a line of text can't give: a
        marker can sit well outside the visible area, and the user is looking
        at the canvas rather than at the plugin. Best effort throughout, this
        method included: the reply it decorates says the same thing in words,
        so nothing here is ever allowed to turn a refusal into an error."""
        import pcbnew

        from ..reveal import reveal_item

        try:
            layer_id = self.marker_module.marker_layer_id(marker)
            if layer_id is not None:
                self._activate_layer(pcbnew.GetBoard(), layer_id)
            return reveal_item(self.page, marker)
        except Exception:
            return False

    def _show_already_placed(self, markers=None):
        """Answer a Place press that can't place anything by taking the user to
        the marker that is already there (_reveal) and saying on the status
        line *where* that is, then what to do with it instead of a second one.

        Every marker section refuses to place a second one -- the plugin never
        removes a placed drawing itself -- and the one on the board may well be
        off screen, or somewhere the user has forgotten, so a refusal that only
        said no left them hunting for it. Only the advice differs between the
        markers (_ALREADY_HINT); the location leads either way, and the lead-in
        says whether the editor was moved or the words are all there is. A
        marker whose drawing no longer decodes (an area marker's
        ``_placed_text`` reads its geometry back) reports that instead -- it is
        the same "why can't I place one" question."""
        markers = self._markers() if markers is None else markers
        self._sync_button(markers)  # a label the board had moved on from
        shown = self._reveal(markers[0])
        try:
            placed = self._placed_text(markers)
        except ValueError as exc:
            placed = f"✗ {exc}"
        lead = "Shown in the PCB editor" if shown else "Already on the board"
        self._set_status(f"{placed} {lead}: {self._ALREADY_HINT}")

    def _placed_text(self, markers):
        """The marker on the board as a sentence -- where it is, on what layer,
        and whatever else that marker is. Every subclass has one: it is what
        the status line says and what the reply above leads with."""
        raise NotImplementedError

    # --- the one thing the board cannot say -----------------------------------
    def _on_angle(self):
        """The Angle slider moved, or a figure was typed into its box: turn the
        placed marker to it, then tell whatever follows the marker round.

        With none on the board there is nothing to turn -- the control sits
        where it was put and the status line already says to place one. A box
        holding something that isn't a number yet ("-", "3e") never reaches
        here: the control commits only what parses, and only when it moves the
        slider (``widgets.UnitSlider``). A turn that failed keeps its own
        message on the status line and nothing downstream runs, because nothing
        downstream moved."""
        markers = self._markers()
        if not markers:
            return
        try:
            self._rotate_marker(markers[0])
        except Exception as exc:
            self._set_status(f"✗ {exc}")
            return
        self._after_turn()

    def _rotate_marker(self, marker):
        """Turn ``marker`` to the Angle control's figure. The marker's own
        module does it; what is here is only that it is one call, so that the
        handler above can say what happens when it raises."""
        raise NotImplementedError

    def _after_turn(self):
        """What follows the marker round: the rows fitted to it again, the
        drawing redrawn against it, the status line re-read.

        The Angle control itself is *not* re-read from the marker, whichever
        flow this is: the marker's reading comes back rounded, and writing that
        back into a slider under the thumb -- or a box under the caret -- is how
        a control starts fighting its own input."""
        raise NotImplementedError
