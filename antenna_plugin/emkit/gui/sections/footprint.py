"""The box that puts a designed structure on the board.

Every designer ends the same way, and ``place`` is that way written once: work
out what goes down, ask about the metal already there, lay the copper, say what
happened, and take the superseded sketch off the board. A step that refuses
says why on the status line and nothing is placed; a step that raises says so
in the same words on either page. What differs is only *which* geometry is
placed -- the antenna wizard asks (a scanned candidate or the shape its rows
describe right now), the coupler designer places what its rows say -- and that
is what a product fills in.

Subclass contract, two methods and a ``job`` of the product's own shape (a
namedtuple: whatever its second step needs from its first):

  * ``prepare(board)`` -- everything solved and nothing written: the job, or
    None when there is nothing to place (having said why, if the user doesn't
    already know -- a cancelled chooser needs no sentence);
  * ``lay_copper(board, job)`` -- write the footprint, place it, and return the
    sentence for the status line. Reached only once the spot has been asked
    about;
  * ``copper_conflict(board, job)`` -- the advisory check: one sentence naming
    the metal in the way, or "" when the spot is clear. Called through
    ``overlap_ok``, which asks the user and never lets a check that could not
    run stand between them and a placement;
  * ``_add_controls(box)`` -- optional: anything the product asks about the
    placement, laid out between the button and the status line;
  * the wording: ``_TITLE``, ``_BUTTON``, ``_TIP``, ``_NOTE``, ``_REFUSED``,
    ``_OVERLAP_TITLE`` and ``_THING`` (the noun in "Place the ... anyway?").

``copper_note`` is the shared half of what a placement owes the user: copper on
an inner layer is placed as zones and carries the net the form picked (or
none), copper on a face rides a pad whose net is the board's. Both products
place the same two things -- the structure, and the plane it is referenced to
-- so that is what it takes.
"""

import pcbnew
import wx

from ...kicad.modfp import drawn_as_pad
from ...markers import preview
from ..netpick import pad_note, zone_note
from ..theme import PAD
from ..widgets import set_tip
from .base import Section


class FootprintSection(Section):
    _TITLE = "Footprint"
    _BUTTON = "Generate + place footprint"
    _TIP = ""
    _NOTE = ""
    _OVERLAP_TITLE = "Placement overlaps existing copper"
    # What the status line says when the user answers "no" to that warning.
    # Where the metal is was in the warning they just read, so this is the same
    # sentence on both pages.
    _REFUSED = (
        "Not placed — the copper would land on metal already on the board "
        "(see the warning)."
    )
    # The noun the overlap question names. "The footprint" for both products so
    # far -- it is the thing the button says it places, whatever that copper is
    # a picture of -- and the one word a product that wants another changes.
    _THING = "the footprint"

    def __init__(self, page, body, step=None):
        super().__init__(page, step)
        # The design this box places. The page owns it -- one page class per
        # designer, constructed with its topology -- so no section is handed it
        # twice.
        self.design = page.design
        box = self.box(self._TITLE)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.place_btn = self.row_button(row, self._BUTTON, self.on_place)
        if self._TIP:
            set_tip(self.place_btn, self._TIP)
        box.Add(row, 0, wx.EXPAND)
        self._add_controls(box)
        # The status line under the button, full width: what it says about a
        # placement (or why one can't be made) wraps into the section instead
        # of being cut off by the button beside it.
        self._status_label = self.wrap_label(self.scroll, self._NOTE, mute=True)
        box.Add(self._status_label, 0, wx.EXPAND | wx.TOP, PAD)
        self.add_to_body(body, box)

    def _add_controls(self, box):
        """Anything the product asks about a placement, between the button and
        the status line. Nothing, by default."""

    def on_place(self, event=None):
        board = pcbnew.GetBoard()
        if board is None:
            self._set_status("No board is open.")
            return
        # The sketch is cleared *here* and nowhere else: a designer draws its
        # proposal on the board while its rows move, and the moment the real
        # copper is down that drawing is a second picture of the same part,
        # standing on top of it. Once, after the one thing that supersedes it,
        # rather than once per product -- a placement that did not happen
        # leaves the sketch where it is.
        if self.place(board) and self.clear_preview(board):
            pcbnew.Refresh()

    def place(self, board):
        """The sequence both designers place by; True when copper went down.

        One try/except around the pair of product steps, because the two ways a
        placement fails read the same on either page: it refused and said why
        (``prepare`` returning None, the user answering the overlap warning
        with no), or it raised, and then the exception *is* the message --
        there is nothing a designer can add to "the geometry won't solve" that
        the geometry did not already say."""
        try:
            job = self.prepare(board)
            if job is None:
                return False
            if not self.overlap_ok(board, job):
                self._set_status(self._REFUSED)
                return False
            self._set_status(self.lay_copper(board, job))
        except Exception as exc:
            self._set_status(f"✗ {exc}")
            self.log(f"ERROR: {exc}")
            return False
        return True

    def prepare(self, board):
        """Everything this placement needs, solved and nothing written yet, as
        the product's own job -- or None when there is nothing to place. The
        product's own."""
        raise NotImplementedError

    def lay_copper(self, board, job):
        """Write the footprint and place it; returns the status sentence. The
        product's own."""
        raise NotImplementedError

    def clear_preview(self, board):
        """Take the superseded sketch off the board for good; returns how many
        footprints went. The core's preview is one footprint
        (``markers.preview``); a product whose sketch is more than that -- port
        arrows beside the copper -- clears its own here."""
        return preview.clear(board)

    # --- the one question asked before any copper goes down -------------------
    def overlap_ok(self, board, job):
        """Is the spot clear? ``copper_conflict`` names the metal in the way
        and this asks the user about it; True places anyway.

        Advisory, like every check in these plugins: dropping a part on a busy
        board and dragging it clear is an ordinary way to work, and a stub is
        *meant* to reach the track it feeds. A check that could not run (an odd
        KiCad binding) never stands in the way of a placement -- it is logged
        and the copper goes down."""
        try:
            message = self.copper_conflict(board, job)
        except Exception as exc:
            self.log(f"copper check failed: {exc}")
            return True
        if not message:
            return True
        return (
            wx.MessageBox(
                f"{message}\n\nPlace {self._THING} anyway?",
                self._OVERLAP_TITLE,
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
                self.page,
            )
            == wx.YES
        )

    def copper_conflict(self, board, job):
        """One sentence about the metal this placement would land on, or ""
        when the spot is clear. The product's own; raising is treated as a
        check that could not run."""
        return ""

    # --- what a placement owes the user about nets ----------------------------
    def copper_note(self, structure, plane=None):
        """The sentence(s) about copper whose net is still open, for the two
        things a placement puts down: the structure itself and the plane it is
        referenced to, each ``(what, layer, net, whose)``.

        Zone copper (an inner layer) says which net it joined -- the form's
        pick, applied as it lands -- or that it has none yet. Copper on a face
        is a *pad*, whose net is the board's rather than the designer's: said
        for the plane, which the user does have to net, and not for the
        structure, whose pad takes the net of the line it is routed to. Empty
        for the ordinary front-copper part with no plane: nothing there is
        waiting on anybody."""
        notes = []
        what, layer, net, whose = structure
        if layer and not drawn_as_pad(layer):
            notes.append(zone_note(what, layer, net, whose))
        if plane:
            what, layer, net, whose = plane
            if layer:
                notes.append(
                    pad_note(what, layer, whose)
                    if drawn_as_pad(layer)
                    else zone_note(what, layer, net, whose)
                )
        return " ".join(notes)
