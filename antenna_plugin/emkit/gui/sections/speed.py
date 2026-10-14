"""The Speed / optimization section of the simulate view.

One slider drives the five optimization toggles (which live in the Advanced
section) along a fast->accurate preset sweep; editing a toggle by hand snaps
this slider to "Custom", the same way Application<->frequency snap each other.

The toggles the slider drives live in another section, so the slider talks to
an *optimizations provider* -- an object (AdvancedSection) that owns those
toggles and exposes two calls: ``apply_preset(preset)`` to set the toggles from
a preset, and ``preset_index()`` to report which preset the current toggles
match (or None for a hand-made "Custom" combination). The provider is wired
after both sections exist (set_optimizations), since the two reference each
other.

Mesh resolution is not one of the stops: it is the Cell size section under
this one (cellslider.CellSizeSection).
"""

import wx

from ...options import SPEED_DEFAULT, SPEED_PRESETS
from ..theme import PAD
from ..widgets import StepSlider
from .base import Section


class SpeedSection(Section):
    _TITLE = "Speed / optimization"

    def __init__(self, page, body, step=None):
        super().__init__(page, step)
        self._opt = None  # optimizations provider (set_optimizations)
        self._build(body)

    def set_optimizations(self, opt):
        """Wire the provider that owns the optimization toggles (AdvancedSection):
        it applies a preset's toggle state and reports the preset the current
        toggles match. Set after both sections exist, since they reference each
        other."""
        self._opt = opt

    # --- construction ---------------------------------------------------------
    def _build(self, body):
        scroll = self.scroll
        box = self.box(self._TITLE)
        self.slider = StepSlider(
            scroll,
            ("◀ Fastest (less accurate)", "Most accurate (more computation) ▶"),
            SPEED_PRESETS,
            SPEED_PRESETS[SPEED_DEFAULT],
        )
        self.slider.bind_pick(self._on_pick)
        self._label = self.wrap_label(scroll)
        box.Add(self.slider.sizer, 0)
        box.Add(self._label, 0, wx.EXPAND | wx.TOP, PAD)
        self.add_to_body(body, box)

    # --- slider <-> optimization toggles --------------------------------------
    def apply_default(self):
        """Sync the toggles to the default preset and caption the slider (the
        counterpart to the manual-edit handlers, run once at construction)."""
        self._on_pick(SPEED_PRESETS[SPEED_DEFAULT])
        self.slider.show(SPEED_PRESETS[SPEED_DEFAULT])

    def _on_pick(self, preset):
        self._opt.apply_preset(preset)
        self._set_text(preset.desc)

    def on_override(self, event=None):
        """A hand-toggled optimization snaps the slider to the matching preset,
        or to 'Custom' when the combination isn't one of the stops."""
        idx = self._opt.preset_index()
        if idx is not None:
            self.slider.show(SPEED_PRESETS[idx])
            self._set_text(SPEED_PRESETS[idx].desc)
        else:
            self._set_text("Custom — optimizations set by hand (Advanced).")

    def _set_text(self, text):
        """Caption the slider. The label wraps itself to the section width
        (WrapLabel), but its line count can change, so refresh the scroll."""
        self._label.SetLabel(text)
        self._relayout()
