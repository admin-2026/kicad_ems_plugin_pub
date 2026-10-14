"""The table a designer sets a structure's geometry in: one row per knob.

Every designer this core carries -- an antenna wizard's scan, a coupler
designer's sweep -- asks the same question of the same shape, and asks it about
a topology this module knows nothing of: *which one knob does the pass move,
between which bounds, and what is every other knob fixed at?* So the row is one
widget here rather than one per flow, and the seven columns read the same way
down both tables:

    radio     which knob the pass moves -- one of them, the others held
    picture   what that knob **is**: the design's own drawing of it, with the
              ends of this knob's range ghosted around it. It is the row's
              label rather than a bullet beside one -- the words name a knob,
              only the drawing says which copper it moves -- and clicking it
              picks the row, the way the radio does. A knob whose design ships
              no artwork keeps its words, or the row would be nameless
    min/max   the ends of the pass, on the picked row only
    slider    between them, walking the value across that span
    value     the number the row is at
    unit      what that number is in -- millimetres, unless the knob says
              otherwise (an electrical length is in degrees), so one table can
              hold both

A knob the pass **may not move** (a feed stub, where the port marker goes) is
the drawing and the value box, and nothing else: no radio, no slider and no
min/max, since a range means nothing without a pass to run over it. Not greyed
ones -- none. And such a row is never faded either: fading says "some other row
is the swept one", which is a comparison this row is not in.

What is *not* here is what those numbers mean. Where the span comes from when
the boxes are blank, whether the value box or the slider is the row's truth,
what a move redraws -- those differ between one flow and the next, and they
stay in the sections (``on_pick`` / ``on_bound`` / ``on_value`` / ``on_slide``,
and the ``lo, hi`` a caller hands ``point_at`` / ``value_in``). This module
owns the controls, their sizes, the greying and the arithmetic of the thumb,
which is exactly the part that had drifted between the two designers before it
was written down once.
"""

import wx

from . import icons
from .theme import PAD, ROW
from .widgets import Slider, enable, live_text, muted, set_tip

# The row illustration (the design's ``Param.icon``). Shown at the size the
# artwork was drawn to read at: a whole structure with a ghosted range and a
# dimension mark on it is a drawing, not a glyph, and since the row shows it
# *as* a label rather than beside one, it shows it big -- at icon size the
# difference between two of them was a squint. The bundled PNGs are 192, so a
# HiDPI display has one to scale from. The rows are as tall as this, so a table
# grows with it -- the forms scroll (gui/pages/base.py).
#
# A held row's picture is faded rather than greyed: same drawing, quieter,
# beside the greyed-out controls it belongs to.
ICON_SIZE = 96
ICON_FADED_ALPHA = 0.35

# The controls beside it. One set for every designer: two tables that ask the
# same question should not look like two different questions.
SLIDER_W = 170
BOUND_W = 64
VALUE_W = 80
STEPS = 100  # the slider's own range; a position is a percent of the span

COLUMNS = 7
HEADINGS = ("", "", "min", "", "max", "value", "")

# What a row's number is in when its knob does not say.
DEFAULT_UNIT = "mm"


def span(lo, hi):
    """One row's min/max pair as the span it describes, ``(lo, hi)`` -- or
    None when it is not one.

    Both ends have to be positive numbers: there is no pass between
    a blank and a number, and none below zero. They come back in order, so a
    pair typed the wrong way round is the span it obviously means rather than a
    refusal -- and so no caller has to sort them again.

    A pair of *equal* ends **is** a span here. It is one value, which a single
    candidate may legitimately be pinned to; a flow that needs the two ends
    apart -- a slider with something to walk, more than one candidate to place
    between them -- says so itself, because only it knows how many candidates
    it is about to run.

    The rule and not the reading: the ends reach it from two text boxes, from a
    settings file or from a caller's arguments, and both designers' answer to
    "is this a range yet?" had better be the same answer. It was not -- one
    read a half-typed pair as a reason to refuse and the other read it as no
    pair at all, silently swapping in a span of its own.
    """
    if lo is None or hi is None or lo <= 0 or hi <= 0:
        return None
    return (min(lo, hi), max(lo, hi))


def table(parent):
    """An empty parameter table: the grid and its column headings.

    Seven columns, ``(vgap, hgap) = (ROW, PAD)`` -- the rows are as tall as an
    illustration, so they need air between the pictures and clear of the boxes
    beside them. The radio and the picture go unheaded: the picture is the
    row's name, and a heading over it would be naming the names. The unit goes
    unheaded too: it is said on every row, since two rows may differ.
    """
    grid = wx.FlexGridSizer(COLUMNS, ROW, PAD)
    for text in HEADINGS:
        heading = muted(wx.StaticText(parent, label=text))
        grid.Add(heading, 0, wx.ALIGN_CENTER_HORIZONTAL)
    return grid


class ParamRow:
    """One knob's row, added to ``grid`` as it is built.

    ``param`` is the design's own parameter object; all this reads off it is
    ``key``, ``label``, ``icon`` and -- where it has one -- ``unit``.
    ``sweepable`` says the pass may move this knob at all -- a knob it may not
    keeps its drawing and its value box and loses the other four cells (see
    the module docstring), rather than carrying controls it would be wrong to
    touch. The tooltips are the caller's words, because what a row *says*
    about a knob is the flow's business and not this module's.

    The callbacks all take the row's key: ``on_pick`` when the row is chosen
    (its radio, or its picture), ``on_bound`` / ``on_value`` on every keystroke
    in a box, ``on_slide`` when the thumb moves.
    """

    def __init__(
        self,
        parent,
        grid,
        param,
        first=False,
        sweepable=True,
        on_pick=None,
        on_bound=None,
        on_value=None,
        on_slide=None,
        sweep_tip="",
        name_tip="",
        box_tip="",
    ):
        self.key = param.key
        self.sweepable = sweepable
        self.radio = self.slider = self.lo = self.hi = None
        # The label cell is one or the other: the drawing, or the words for a
        # knob nobody has drawn yet.
        self.picture = self.lit = self.faded = None
        self.name = None

        if sweepable:
            self.radio = wx.RadioButton(
                parent, label="", style=wx.RB_GROUP if first else 0
            )
            set_tip(self.radio, sweep_tip)
            self.radio.Bind(wx.EVT_RADIOBUTTON, lambda event: on_pick(self.key))
            grid.Add(self.radio, 0, wx.ALIGN_CENTER_VERTICAL)
        else:
            grid.Add((0, 0))

        grid.Add(
            self._label(parent, param, name_tip, on_pick if sweepable else None),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )

        if sweepable:
            self.lo = self._box(parent, BOUND_W, on_bound, box_tip)
            grid.Add(self.lo, 0, wx.ALIGN_CENTER_VERTICAL)
            self.slider = Slider(
                parent,
                value=STEPS // 2,
                minValue=0,
                maxValue=STEPS,
                size=(SLIDER_W, -1),
            )
            self.slider.bind_change(lambda event: on_slide(self.key))
            grid.Add(self.slider, 0, wx.ALIGN_CENTER_VERTICAL)
            self.hi = self._box(parent, BOUND_W, on_bound, box_tip)
            grid.Add(self.hi, 0, wx.ALIGN_CENTER_VERTICAL)
        else:
            for _ in range(3):
                grid.Add((0, 0))
        self.value = self._box(parent, VALUE_W, on_value, box_tip)
        grid.Add(self.value, 0, wx.ALIGN_CENTER_VERTICAL)
        self.unit = muted(
            wx.StaticText(parent, label=getattr(param, "unit", DEFAULT_UNIT))
        )
        grid.Add(self.unit, 0, wx.ALIGN_CENTER_VERTICAL)

    # --- construction ---------------------------------------------------------
    def _box(self, parent, width, on_edit, tip):
        """One number field, live: its edits take effect as they are typed
        (widgets.live_text), because a form beside the PCB editor is rarely
        clicked away from."""
        ctrl = live_text(parent, lambda: on_edit(self.key), width)
        set_tip(ctrl, tip)
        return ctrl

    def _label(self, parent, param, tip, on_pick):
        """What names the row: the design's drawing of the knob where there is
        one, and the words otherwise.

        Both states of the picture are loaded once -- lit for the picked row,
        faded for a held one -- so switching rows is a SetBitmap and not a
        decode. Clicking it picks the row, so the pictures are a way to *choose*
        the swept knob and not only to read it."""
        self.lit = icons.illustration(param.icon, ICON_SIZE)
        if self.lit is None:
            self.name = wx.StaticText(parent, label=param.label)
            set_tip(self.name, tip)
            return self.name
        self.faded = icons.illustration(param.icon, ICON_SIZE, alpha=ICON_FADED_ALPHA)
        self.picture = wx.StaticBitmap(parent, bitmap=self.lit)
        set_tip(self.picture, tip)
        if on_pick is not None:
            self.picture.Bind(wx.EVT_LEFT_DOWN, lambda event: on_pick(self.key))
        return self.picture

    # --- what the section drives it with --------------------------------------
    def enable(self, picked):
        """Grey what a row nobody is sweeping has no use for -- its bounds and
        its slider, a range meaning nothing without a pass to run over it --
        and fade its picture with them.

        A row the pass may not move is left alone: it has neither of those
        controls, and it is not competing to be the swept one, so fading it
        would say it lost something it was never in.

        The value box is not touched here: whether it is typed into or is the
        slider's readout is the one thing about these rows the two flows
        genuinely disagree on, so each says it itself."""
        if not self.sweepable:
            return
        for ctrl in (self.lo, self.slider, self.hi):
            if ctrl is not None:
                enable(ctrl, picked)
        if self.picture is not None:
            self.picture.SetBitmap(self.lit if picked else self.faded)

    def point_at(self, value, lo, hi):
        """Put the thumb where ``value`` sits in the span ``(lo, hi)``, clamped
        to its ends -- a value outside the span is a row the pass would not
        reach, which the thumb says by sitting on the end nearest it."""
        if self.slider is None:
            return
        t = 0.5 if hi <= lo else (value - lo) / (hi - lo)
        self.slider.SetValue(int(round(STEPS * min(max(t, 0.0), 1.0))))

    def value_in(self, lo, hi):
        """The value the thumb is at, in the span ``(lo, hi)``."""
        return lo + (hi - lo) * self.slider.GetValue() / STEPS
