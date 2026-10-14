"""The button that puts one of the plugin's own drawings on the board.

Every flow here has one: the simulate view's Generate feed marker, each of si's
per-port buttons. They are the same control and they are built the same way, so
they are one class rather than two spellings that drift --

* it **wears the marker it places**. The drawing is on the button, not beside
  it: the flow that follows hands a footprint to KiCad's paste tool and asks
  for a click on the board, which is a poor moment to be finding out what the
  thing looks like -- and the picture is what the press *produces*, so it
  belongs on the press and not standing next to it as a thing in its own right;
* it is **two rows of text tall** (ROWS), with its label written on two lines.
  The drawing stands about that tall, so the words read as a block beside the
  picture rather than one line floating against it. The size is asked for
  outright (``_fit``) because wx sizes a button from the label it happens to
  carry: a marker button swaps its label for "show the one you have"
  (sections.placedmarker), and a button that resized on the press would move
  every row under it. On macOS the newline in an NSButton title isn't measured
  at all, so nothing but an explicit height gets the second line. The width
  gets air around the words for the same reason it gets the height -- a button
  fitted to its widest line ends up with the text against its border;
* it **fades with its row**. A button that is not in play (si's ports with no
  S-parameter ticked) is greyed by the caller, and the picture on it goes with
  it -- still the same drawing, just not in play;
* and the wheel over it scrolls the page (no_scroll), like everything else on
  a form that scrolls.

What the button *does* is not here. It is a picture, a size and a binding; the
board work -- placing, refusing to place a second, showing the one already
there -- belongs to the section that owns it (sections.placedmarker), and so do
the two labels and the tooltips, which are the only part that is really about
*which* marker this is.

A drawing that isn't bundled costs nothing: the loader answers None and the
button is words only (gui.icons.bitmap). An installation short of a PNG still
places markers.
"""

import wx

from . import icons
from .theme import PAD
from .widgets import no_scroll, set_tip

# How big the drawing on the button is, and how many rows of text the button
# stands. One size for every product: these buttons are the same control, so
# a port marker's picture is the feed marker's picture's size. 64 px is a small
# drawing rather than a glyph; the bundled PNGs are 128, so a HiDPI display has
# one to scale from.
ICON_SIZE = 64
ROWS = 2

# The room asked for around the label: one PAD over the two rows of text, and
# one at each end of them. wx fits a button to its widest line, which leaves a
# two-line label pressed against the border; the label is centred, so the width
# is air on both sides of it rather than only on the right.
SIDE_PAD = 2 * PAD

# How solidly the picture is drawn: full colour for a button in play, faded for
# one that is not (see MarkerButton.draw).
GHOST_ALPHA = 0.35


class MarkerButton(wx.Button):
    """See the module docstring. ``label`` is written on two lines, ``icon`` is
    a file name of the bundled ``assets/icons/`` set (tools/icons/markers.py),
    and ``on_press`` is called with no arguments."""

    def __init__(self, parent, label, icon, on_press, tip="", size=ICON_SIZE):
        super().__init__(parent, label=label)
        self.icon = icon
        self.icon_size = size
        self.draw()
        self._fit()
        set_tip(self, tip)
        no_scroll(self)
        self.Bind(wx.EVT_BUTTON, lambda event: on_press())

    def _fit(self):
        """Ask for the size the button is supposed to have: room for ROWS rows
        of its own text with a PAD around them, and never less than whatever
        the picture on it needs. A floor, so a drawing taller or wider than the
        words still fits; see the module docstring for why the size is asked
        for rather than left to the label."""
        best = self.GetBestSize()
        tall = self.GetCharHeight() * ROWS + PAD
        self.SetMinSize((best.width + SIDE_PAD, max(best.height, tall)))

    def draw(self, faded=False):
        """Put the marker's picture on the button, in full colour or faded to
        the "not in play" look the icon loader draws (gui.icons.bitmap). Says
        whether there was a picture to put on: a packaging without the drawing
        leaves the button as words, and never as an error."""
        bitmap = icons.illustration(
            self.icon, self.icon_size, GHOST_ALPHA if faded else 1.0
        )
        if bitmap is None:
            return False
        self.SetBitmap(bitmap)  # to the left of the label, wx's own default
        return True
