"""The per-face half of the Advanced pane's "Air around the board" box.

Three rows, one per axis, low face left and high face right::

    Per face (mm)          low              high
    [margin_faces_mm]
    Left · right           [blank = ...]    [blank = ...]
    [x_lo · x_hi]
    ...

Each field's key is beside it (the row label carries the faces, the header the
block), so the placeholder is left to say what a blank face is; the tooltip
carries the whole dotted key, as every Advanced field's does.

The host section adds ``sizer`` and registers ``fields`` -- the six controls,
by Advanced field key -- with the rest of the pane, which then snapshots,
restores and reads them back like any other field.
"""

import wx

from ..gui import theme
from ..gui.widgets import FIELD_W, muted, set_tip
from . import BLOCK, FACE_FIELDS, FACES, face_key

# Two fields share one field column, as the Cell size pair does.
_HALF_W = (FIELD_W - theme.ROW) // 2

# One row per axis: what its two faces are as KiCad draws the board.
_AXES = ("Left · right", "Bottom · top", "Under · over the stack")


class AirFacesBox:
    """The six face fields, as a grid of axes by low/high."""

    def __init__(self, parent):
        self.fields = {}  # Advanced field key -> wx.TextCtrl
        self.sizer = self._build(parent)

    def _build(self, parent):
        hints = {key: hint for key, _label, hint in FACE_FIELDS}
        grid = wx.FlexGridSizer(3, theme.HAIR, theme.ROW)
        grid.Add(theme.key_label(parent, "Per face (mm)", BLOCK), 0)
        for end in ("low", "high"):
            grid.Add(muted(wx.StaticText(parent, label=end)), 0, wx.ALIGN_BOTTOM)
        for axis, label in enumerate(_AXES):
            pair = [face for face, _where in FACES[2 * axis : 2 * axis + 2]]
            grid.Add(
                theme.key_label(parent, label, " · ".join(pair)),
                0,
                wx.ALIGN_CENTER_VERTICAL,
            )
            for face in pair:
                key = face_key(face)
                ctrl = wx.TextCtrl(parent, size=(_HALF_W, -1))
                ctrl.SetHint(hints[key])
                set_tip(ctrl, theme.tip_with_key(key))
                self.fields[key] = ctrl
                grid.Add(ctrl, 0, wx.ALIGN_CENTER_VERTICAL)
        return grid
