"""The Animation box of the simulate view: whether a run records the wave.

The solver can keep the field while it solves -- on one slice of the board, or
in the whole space around it, merged into voxels and drawn in 3D -- and the
viewer's ``wave.html`` plays it back: the pulse leaving the feed, running down
the copper or radiating out into the air, reflecting and ringing out. It costs
no solve, only memory (the frames are held for the whole run), so it is a tick,
off by default.

The tick is on the form; *what* is recorded is this section's own group in the
Advanced pane (``build_advanced``, reached through the pane's
``_animation_box``): which field (``choices.WAVE_FIELD``), where
(``choices.WAVE_REGION``), for a slice inside the board which dielectric gap
(the Animation layer, read off the open board's copper) and the memory the
frames may take. A fresh form
starts on the product's own pick (``product.WAVE_FIELD`` / ``WAVE_REGION``):
an antenna's radiation in 3D, a sweep's wave along its lines. Which ports'
solves are recorded is a flow's own question, so a flow with more than one
port subclasses this and adds its picks under the tick (``_build_extra`` /
``snapshot`` / ``restore`` / ``contribute``).

A run page's own box, not a shared-form one: a designer's scan solves many
candidates, and a movie of each is not what a scan is for.
"""

import wx

from ... import formparams, settingsdoc
from ...choices import WAVE
from ...kicad.modfp import layer_suffix
from ..theme import HAIR, PAD, group_box, key_label
from ..widgets import FIELD_W, bool_str, enable, parse_bool, set_tip
from .advanced import add_field, add_picker, field_grid
from .base import Section

NOTE = (
    "Records the field travelling through the board while the run solves — "
    "which field, and where (a slice, or the whole space in 3D), is in "
    "Advanced ▸ Animation. No extra solve, but the frames are held in memory "
    "for the whole run. The animation opens beside the report when the run "
    "lands; Results ▸ Show animation plays it again."
)

# The memory field in the Advanced group: (form and config key, label, hint).
BUDGET = ("wave_budget_mb", "Animation memory (MB)", "blank = 1024 (1 GB)")

# The Animation layer's first entry: no layer named, so each port records the
# dielectric next to its own copper (config.ConfigWriter.wave_extra).
FEED_SIDE = "next to the feed's copper"


def layer_entries(copper):
    """The Animation layer picker as ``[(value, label)]`` for a board whose
    copper foils are ``copper``, top first: the feed's own side, then every
    dielectric gap, named by the copper above it (the slice is written
    ``under <copper>``) and labelled by the two it lies between."""
    gaps = [(a, f"{a} – {b}") for a, b in zip(copper, copper[1:])]
    if not gaps and copper:
        gaps = [(copper[0], f"under {copper[0]}")]  # a one-foil board
    return [("", FEED_SIDE), *gaps]


class AnimationSection(Section):
    _TITLE = "Animation"
    _CHECK_LABEL = "Record wave animation"
    _NOTE = NOTE

    def __init__(self, page, body, step=None):
        super().__init__(page, step)
        # The Advanced group's controls, by form key -- empty until the pane
        # asks for them (build_advanced), which happens after this box is built.
        self.picks = {}
        self.layer = None
        self.layers = [("", FEED_SIDE)]
        self.budget = None
        self._build(body)

    def _build(self, body):
        box = self.box(self._TITLE)
        self.check = wx.CheckBox(self.scroll, label=self._CHECK_LABEL)
        self.check.Bind(wx.EVT_CHECKBOX, self.sync)
        set_tip(self.check, settingsdoc.tip("wave"))
        box.Add(self.check, 0)
        self._build_extra(box)
        box.Add(
            self.wrap_label(self.scroll, self._NOTE, mute=True),
            0,
            wx.EXPAND | wx.TOP,
            PAD,
        )
        self.add_to_body(body, box)

    def _build_extra(self, box):
        """A subclass's own picks, under the tick (nothing, for one port)."""

    def build_advanced(self, pane):
        """This section's group in the Advanced pane: the field, the region,
        the layer and the memory cap, drawn as every other Advanced row is.
        The three picks write the `wave:` line together, so all carry that
        key. The layers are the open board's, read as the pane is built."""
        from ..board import board_layer_names

        box = group_box(pane, self._TITLE)
        grid = field_grid()
        for pick in WAVE:
            self.picks[pick.key] = add_picker(pane, grid, pick, key="wave")
        # Only a slice inside the board has a layer, so the two follow each
        # other rather than one greying the other: a layer picked means that
        # slice, and the other regions mean no layer (_region_picked /
        # _layer_picked). What the pair shows is then what is recorded.
        self.picks["wave_region"].Bind(wx.EVT_CHOICE, self._region_picked)
        self.layers = layer_entries(board_layer_names()[0])
        grid.Add(
            key_label(pane, "Animation layer", "wave"), 0, wx.ALIGN_CENTER_VERTICAL
        )
        self.layer = wx.Choice(
            pane, size=(FIELD_W, -1), choices=[label for _v, label in self.layers]
        )
        self.layer.SetSelection(0)
        self.layer.Bind(wx.EVT_CHOICE, self._layer_picked)
        set_tip(self.layer, settingsdoc.tip("wave_layer"))
        grid.Add(self.layer, 0)
        self.budget = add_field(pane, grid, *BUDGET)
        # Named for the settings keys they are (gui.names).
        self.layer.SetName("wave_layer")
        self.budget.SetName(BUDGET[0])
        box.Add(grid, 0, wx.BOTTOM, HAIR)
        self.sync()
        return box

    def _advanced_controls(self):
        extra = [ctrl for ctrl in (self.layer, self.budget) if ctrl is not None]
        return [*self.picks.values(), *extra]

    def _region(self):
        pick = WAVE[1]
        return pick.value(self.picks[pick.key].GetSelection())

    def _region_picked(self, event=None):
        """The volume and the vertical cut go through no layer: the layer
        picker goes back to the feed's own side, so it never names a gap that
        is not being recorded."""
        if self._region() != "board":
            self.layer.SetSelection(0)

    def _layer_picked(self, event=None):
        """A gap picked is a slice through it: the region follows."""
        if self.layer.GetSelection() > 0:
            pick = WAVE[1]
            self.picks[pick.key].SetSelection(pick.index("board"))

    def sync(self, event=None):
        """Grey the Advanced group while nothing is recorded (a subclass greys
        its own picks too)."""
        on = self.check.GetValue()
        for ctrl in self._advanced_controls():
            enable(ctrl, on)

    # --- the form -------------------------------------------------------------
    def snapshot(self):
        data = {"wave": bool_str(self.check.GetValue())}
        for pick in WAVE:
            if pick.key in self.picks:
                data[pick.key] = pick.value(self.picks[pick.key].GetSelection())
        if self.layer is not None:
            data["wave_layer"] = self.layers[max(self.layer.GetSelection(), 0)][0]
        if self.budget is not None:
            data[BUDGET[0]] = self.budget.GetValue()
        return data

    def restore(self, data):
        if "wave" in data:
            self.check.SetValue(parse_bool(data["wave"]))
        for pick in WAVE:
            if pick.key in self.picks and data.get(pick.key):
                # index() answers the default for a value no longer offered.
                self.picks[pick.key].SetSelection(pick.index(data[pick.key]))
        if self.layer is not None and "wave_layer" in data:
            # A layer this board no longer has is the feed's own side again.
            values = [value for value, _label in self.layers]
            saved = layer_suffix(data["wave_layer"])
            self.layer.SetSelection(values.index(saved) if saved in values else 0)
            self._region_picked()  # a hand-edited file may name both
        if self.budget is not None and data.get(BUDGET[0]) is not None:
            self.budget.ChangeValue(data[BUDGET[0]])  # no EVT_TEXT
        self.sync()

    def contribute(self, params):
        """The tick, the picks and the memory cap as run parameters, through
        the one translation both frontends read (``formparams.wave``)."""
        formparams.wave(self.snapshot(), params)
