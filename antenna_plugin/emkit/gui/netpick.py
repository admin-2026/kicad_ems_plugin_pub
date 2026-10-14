"""The board net that copper a flow places on one layer joins.

The second half of a layer row -- a ``net`` label and a dropdown of the board's
own nets -- and one class for every such row in every flow, because they all
pose the same question and answer it by the same rule. What differs is only the
words on the tooltip, which is the caller's.

**The rule is the pad/zone one.** A generated part puts a **pad** on a face and
**filled zones** between them, where KiCad would draw no pad at all
(``kicad.modfp``). A pad's net is the board's to say -- the track routed to it,
the netlist behind it -- and a zone's is nobody's until somebody picks one. So
the dropdown belongs to the zones, and a row whose layer is a face has no net
to ask about: it is hidden rather than ignored, a dropdown whose answer is
thrown away being worse than no dropdown.

A fresh picker sits on ``NO_NET`` and nothing infers a net from its name:
unpicked copper lands netless and the placement says so.

What the picks are *applied* to is ``kicad.nets`` -- the same two lines for a
placed footprint's copper and for a drawn sketch's.
"""

import wx

from ..kicad.modfp import drawn_as_pad
from .widgets import set_choice, set_tip

# The pickers' first entry, and what they sit on until the user says otherwise:
# copper the plugin places joins a net only when somebody names it. Guessing
# "GND" from a name would be a default for a missing input, which these plugins
# don't do -- the placement says instead that the copper has no net.
NO_NET = "(no net)"

# A layer row holds two dropdowns, so neither gets the form's full field width:
# a layer pick is "In1_Cu" and a net pick a net name, and both together have to
# read as one line.
LAYER_W = 180
NET_W = 240


def zone_note(what, layer, net, whose):
    """The sentence a placement owes the user about copper it had to put down
    as **zones**: which layer made it zones, and whether it landed on the net
    picked beside that layer or on none at all.

    ``what`` names the copper ("The antenna", "The coupler") and ``whose`` the
    net the user would give it ("feed", "ground") -- the only two words either
    product changes."""
    tail = (
        f"on the {net} net."
        if net
        else f"and it lands with no net: give it your {whose} net."
    )
    return (
        f"{what} is on {layer}, an inner layer, so its copper is placed as "
        f"filled zones — KiCad draws no pad there — {tail}"
    )


def pad_note(what, layer, whose):
    """The other half of the pad/zone rule, said out loud: copper on a *face*
    rides a pad, and a pad's net is the board's, so there is nothing for the
    plugin to have picked and the user gives it one where it lands."""
    return (
        f"{what} on {layer} is a pad of the footprint — give that pad your {whose} net."
    )


class NetPick:
    """The net that copper placed on one layer joins, as half a layer row.

    ``layer`` is the callable that says which layer this row is on, and
    everything else follows from it -- see the module docstring."""

    def __init__(self, pane, grid, layer, tip):
        self.layer = layer
        self.label = wx.StaticText(pane, label="net")
        self.choice = wx.Choice(pane, size=(NET_W, -1))
        set_tip(self.choice, tip)
        grid.Add(self.label, 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(self.choice, 0, wx.ALIGN_CENTER_VERTICAL)
        self.refresh()

    def applies(self):
        """Is this row's copper placed as zones -- i.e. is there a net to pick?
        (``modfp.drawn_as_pad``: the two faces KiCad draws a pad on.)"""
        layer = self.layer()
        return bool(layer) and not drawn_as_pad(layer)

    def refresh(self):
        """Re-read the board's nets, keeping a pick the board still has, and
        put the row's net half in step with the layer it belongs to.

        Nets are made in the schematic and the editor while the window is open,
        so the list is not built once: it is read again whenever the page comes
        back to the board."""
        from .board import board_net_names

        current = self.choice.GetStringSelection()
        names = [NO_NET] + board_net_names()
        self.choice.Clear()
        for name in names:
            self.choice.Append(name)
        self.choice.SetStringSelection(current if current in names else NO_NET)
        self.show()

    def show(self):
        """Show the label and the dropdown while the question applies, and hide
        both when it doesn't."""
        visible = self.applies()
        self.label.Show(visible)
        self.choice.Show(visible)

    def name(self):
        """The net picked, or "" -- for the NO_NET entry, and for a layer whose
        copper is a pad, whatever the dropdown was last left on."""
        picked = self.choice.GetStringSelection()
        return "" if picked == NO_NET or not self.applies() else picked

    def set(self, name):
        """Put the pick back on a saved net (the settings file's). A net the
        board no longer has leaves the pick alone, as every other restored
        dropdown does (``set_choice``): the wiring is the board's, and the file
        only remembers which of its nets was chosen."""
        set_choice(self.choice, name)
