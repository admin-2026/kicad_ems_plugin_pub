"""One port's row of the Ports box: the button that marks it on the board, its
copper layer, and whether it is driven.

The button leads the row with the picks stacked beside it -- Feed layer, then
whatever a flow adds (``build_extras``), then Drive -- because the button is
two rows of text tall and one row of pickers alongside it would leave the row
half empty and twice as wide. It carries a picture of this port's own marker
-- the arrow with that port's number under its stem -- so the row and the
board say the same thing about which port is which. It is the core's marker
button (``gui.markerbutton``), the same control the one-marker box's Generate
is.

Drive is state of the section's ``PortSet``, and the tick is a view onto it.

The drawn width is *not* here -- one width serves every port (PortsSection
builds the one slider), since the markers of a run are the same drawing on the
same board and a per-port width was a slider per port saying the same number.

The picker is the marker section's own (``build_feed_layer``), so there is one
definition of the copper-layer list and one of how it is refilled when a board
opens. That builder hangs what it makes off the *section* -- one marker, one
picker is all the one-marker box has ever needed -- so the row takes the
widget from there as it is built. That hand-off is the only unusual line here.

A row is built once, for every port the PortSet's ceiling allows, and shown or
hidden as the count slider moves (PortsSection._sync_count). Nothing is
destroyed, so a layer picked for port 4 is still there after a trip down to two
ports and back.
"""

import wx

from ... import theme
from ...markerbutton import MarkerButton
from ...netpick import LAYER_W
from ...theme import PAD, ROW
from ...widgets import enable, no_scroll, set_choice, set_tip
from .. import marker

# The picture on the row's button: this port's marker as it is actually drawn,
# number and all (tools/icons/markers.py draws one per port). One per row
# rather than one for the box, because the number under the stem is what tells
# port 3's marker from port 1's on the board, and this is where the user learns
# to read it.


def icon_file(n):
    return f"marker_port_{n}.png"


# Folded to one port, port 1's button is the one-marker box's Generate: the
# same picture and the same words, because it places the same unnumbered
# marker.
FOLD_ICON = marker.ICON_FILE
FOLD_TIP = marker.ICON_TIP


class PortRow:
    # The words a flow may put its own way. The marker's aim is the flow's
    # (into a measured structure, toward an antenna), so is what a driven port
    # costs, and so is why a row is greyed.
    ICON_TIP = (
        "Port {n}'s marker, as this button draws it: the {n} under the stem is "
        "the port it is. That number stays with the marker, so moving it in "
        "the editor moves port {n} with it."
    )
    DRIVE_TIP = (
        "Whether the run DRIVES this port. One solve per driven port: a port "
        "left unticked still receives — it is terminated in the port impedance "
        "and measured — so it costs no solve of its own."
    )
    UNUSED_TIP = "The run does not use this port."

    def __init__(self, section, pane, body, n):
        self.n = n
        self.section = section  # its builders, and its words (sync_tip)
        self.sizer = theme.group_box(pane, f"Port {n}")
        self.folded = False  # port 1 of a box folded to one port (fold)

        line = wx.BoxSizer(wx.HORIZONTAL)
        # The button first: what this row *does* leads the row.
        self.live = True  # in the run, and not marked yet: what sync_tip reads
        self.placed = False
        self.owner = ""  # whose port the placed marker is (sync_tip)
        self.button = MarkerButton(
            pane,
            section._BTN_PLACE,
            self.icon(),
            lambda: section.place_port(self),
            self.icon_tip(),
        )
        line.Add(self.button, 0, wx.ALIGN_CENTER_VERTICAL)

        picks = wx.FlexGridSizer(2, ROW, PAD)
        section.build_feed_layer(pane, picks, width=LAYER_W)
        self.layer = section.feed_layer  # the picker just built, now this row's
        self.build_extras(pane, picks)
        self.drive_label = wx.StaticText(pane, label="Drive")
        picks.Add(self.drive_label, 0, wx.ALIGN_CENTER_VERTICAL)
        # no_scroll inline: this is built after the page's own pass over the
        # widget tree (gui.pages.base.mount), so the wheel guard has to come
        # with it or the wheel flips the tick.
        self.drive = no_scroll(wx.CheckBox(pane, label=""))
        set_tip(self.drive, self.DRIVE_TIP)
        self.drive.Bind(wx.EVT_CHECKBOX, lambda event: section.drive_changed(self))
        picks.Add(self.drive, 0, wx.ALIGN_CENTER_VERTICAL)
        line.Add(picks, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, PAD)
        self.sizer.Add(line, 0)

        body.Add(self.sizer, 0, wx.EXPAND | wx.TOP, PAD)

    def build_extras(self, pane, picks):
        """A flow's own picks, between Feed layer and Drive, two cells each
        (a label and its control) in ``picks``. None here."""

    def extra_controls(self):
        """The controls ``build_extras`` made, greyed with the row."""
        return ()

    def icon_tip(self):
        if self.folded:
            return FOLD_TIP
        return self.ICON_TIP.format(n=self.n)

    def icon(self):
        return FOLD_ICON if self.folded else icon_file(self.n)

    def fold(self, on):
        """Be the one-marker box's controls (on), or this port's row: folded,
        the row loses its "Port 1" heading and its Drive -- one port is driven
        by definition -- and its button wears the unnumbered feed marker it
        then places (PortsSection._marker_port). Hidden, never disabled: a
        disabled control eats the wheel on macOS (gui.mac_enable)."""
        self.folded = on
        for ctrl in (self.sizer.heading, self.drive_label, self.drive):
            ctrl.Show(not on)
        self.button.icon = self.icon()
        self.button.draw(faded=not self.live)
        self.sync_tip()

    def enable(self, on):
        """Live, or greyed out with the reason on it. Drive stays live: ticking
        it is a way back in.

        Through widgets.enable, never ctrl.Enable: a wx-disabled control eats
        the mouse wheel on macOS and freezes the page under it (gui.mac_enable).
        """
        for ctrl in (self.layer, self.button, *self.extra_controls()):
            enable(ctrl, on)
        self.live = on
        self.sync_tip()
        self.button.draw(faded=not on)  # the picture greys with the row

    def sync_tip(self):
        """What the button says for itself, from the two facts that decide it:
        a port the run doesn't use says so, a port already marked offers to
        show its marker, and one still to mark describes the drawing it wears.

        One writer for the tooltip, because both facts move on their own --
        the section relabels the buttons and then greys the dropped rows, so a
        tip written in either pass alone is one the other pass overwrites."""
        if not self.live:
            tip = self.UNUSED_TIP
        elif self.placed:
            tip = self.section.show_tip()
            if self.owner:
                tip = f"Port {self.n} — {self.owner}.\n\n{tip}"
        else:
            tip = self.icon_tip()
        set_tip(self.button, tip)

    # --- values ---------------------------------------------------------------
    def layer_name(self):
        """The copper layer this port's feed sits on ('' with no board)."""
        return self.layer.GetStringSelection()

    def set_drive(self, on):
        """Show whether the port is driven -- a view onto the PortSet."""
        self.drive.SetValue(on)

    # --- the saved form -------------------------------------------------------
    # One port's key is its own (``port2_layer``), so a form file can be read
    # without knowing how many ports were on screen when it was written.
    def key(self, name):
        return f"port{self.n}_{name}"

    def snapshot(self):
        return {self.key("layer"): self.layer_name()}

    def restore(self, data):
        set_choice(self.layer, data.get(self.key("layer")))
