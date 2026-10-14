"""Advanced ▸ Excitation of a run page: what drives the port's solve.

Two kinds (``choices.EXCITATION``). The broadband **pulse** measures the whole
band, and "Auto" simulation time runs until the ports ring down. A **continuous
wave** (``cw``) measures the analysis frequency alone -- one point on every
plot, no bandwidth -- and "Auto" runs until the ports are steady, then records
ten periods. So the pick relabels the Run section's Auto tick
(``choices.time_auto_label``) as well as writing the port's ``excitation:``.

Not a Section: it has nothing on the form itself, only its group in the
Advanced pane, built through the pane's ``_excitation_box`` seam. A run page's
own, like the Animation box -- a designer's scan scores a band, which only the
pulse measures, so its pane has no such group. One pick here, for the one feed;
a flow with several ports subclasses it with one per port (``_build_pickers`` /
``kinds`` / ``snapshot`` / ``restore`` / ``contribute``).
"""

import wx

from ... import formparams
from ...choices import EXCITATION, time_auto_label
from ..theme import HAIR, group_box
from .advanced import add_picker, field_grid


class ExcitationGroup:
    TITLE = "Excitation"

    def __init__(self, page):
        self.page = page
        self.picker = None  # until the Advanced pane builds it

    def build_advanced(self, pane):
        box = group_box(pane, self.TITLE)
        grid = field_grid()
        self._build_pickers(pane, grid)
        box.Add(grid, 0, wx.BOTTOM, HAIR)
        self.changed()
        return box

    def _build_pickers(self, pane, grid):
        self.picker = add_picker(pane, grid, EXCITATION)
        self.picker.Bind(wx.EVT_CHOICE, self.changed)

    def kinds(self):
        """The excitations the run drives with."""
        return [self.snapshot()[EXCITATION.key]]

    def changed(self, event=None):
        """Say what "Auto" simulation time now waits for."""
        self.page.pass_knobs.time.set_auto_label(time_auto_label(self.kinds()))

    # --- the form -------------------------------------------------------------
    def snapshot(self):
        if self.picker is None:
            return {EXCITATION.key: EXCITATION.default}
        return {EXCITATION.key: EXCITATION.value(self.picker.GetSelection())}

    def restore(self, data):
        if self.picker is not None and data.get(EXCITATION.key):
            # index() answers the default for a kind no longer offered.
            self.picker.SetSelection(EXCITATION.index(data[EXCITATION.key]))
            self.changed()

    def contribute(self, params):
        formparams.excitation(self.snapshot(), params)
