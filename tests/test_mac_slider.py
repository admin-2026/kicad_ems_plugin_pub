"""A slider fits its knob and stops on its ticks, on macOS (no KiCad, real wx
stubbed).

wxOSX sizes a slider from its Aqua-era constants -- 18 points across for a
plain one, 24 for one with tick marks -- and AppKit's knob no longer fits the
plain figure, so every slider on the form but the tick-marked Speed one had its
knob cut off along the top. widgets.Slider therefore carries a floor on its
height, the way widgets.SpinCtrl carries one on its width. What is pinned here
is that the floor is a floor (a slider already tall enough keeps the height wx
gave it, ticks and all), that it costs the caller's fixed width nothing, and
that no other platform is resized -- forcing 24 points on a GtkScale would clip
it exactly as wx clips the NSSlider.

The second half is the stops. A slider with a tick per value is a list to pick
from, and wx leaves the NSSlider tracking the pointer between the marks it
drew, so the thumb comes to rest off the stop the user just picked (gui.mac_snap
says what is asked of AppKit instead). What is pinned here is that the ask is
made for a tick-marked slider and for nobody else -- a plain slider is a
continuum and must keep moving like one -- and that it is one mark per value.

See wx_stub.py for what "stubbed" means here.

    python3 tests/test_mac_slider.py
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402

wx = wx_stub.wx
mac_snap = load("emkit.gui.mac_snap")
widgets = load("emkit.gui.widgets")

_W = 220  # a form slider's fixed width, as the sections ask for it
_VIEW = 0x1234  # the NSView pointer a realised control hands out


class _Slider(widgets.Slider):
    """A form slider with a native view behind it (the snap is asked for while
    the control is being built, so the handle has to be there by then).

    On macOS only: everything else in the constructor that takes a handle hands
    it to a *real* library -- gtk_wheel.block_wheel would connect a GTK signal
    to this number, and 0x1234 is not a GtkWidget."""

    def GetHandle(self):
        return _VIEW if wx.Platform in ("__WXMAC__", "__WXOSX__") else 0


def _slider(size=(_W, -1), **kwargs):
    """A slider as the form builds one: a fixed width, and the height left to
    wx (which is where macOS answers too small)."""
    return _Slider(None, value=5, minValue=0, maxValue=10, size=size, **kwargs)


class _Snapping:
    """The native ask, recorded instead of made: what it was asked for, and
    what it answers (True = the view was an NSSlider)."""

    def __init__(self, took=True):
        self.took = took
        self.asked = []

    def __call__(self, view, stops):
        self.asked.append((view, stops))
        return self.took


def _mac(call, snapping=None):
    """Run ``call`` as it would run on macOS, with ``snapping`` standing in for
    the Objective-C runtime, then put the harness' own platform back."""
    wx.Platform = "__WXMAC__"
    native = mac_snap._send_snap
    if snapping is not None:
        mac_snap._send_snap = snapping
    try:
        return call()
    finally:
        wx.Platform = "__WXGTK__"
        mac_snap._send_snap = native


def test_off_macos_the_height_is_left_to_the_platform():
    """A GtkScale is taller than this figure, not shorter: nothing is asked of
    it, and asking would crop it."""
    slider = _slider()
    assert (slider.GetSize().x, slider.GetSize().y) == (_W, -1)


def test_on_macos_a_plain_slider_is_grown_to_fit_its_knob():
    slider = _mac(_slider)
    assert slider.GetSize().y == widgets.MAC_SLIDER_H


def test_the_fixed_width_survives_it():
    """SetInitialSize reads -1 as "ask the theme", so the width has to be
    handed back to it: a slider that sized itself would leave the form's rows
    ragged."""
    slider = _mac(_slider)
    assert slider.GetSize().x == _W


def test_a_tick_marked_slider_is_asked_to_stop_on_its_ticks():
    """One mark per value of the range (0..10 is eleven stops), so the marks
    land on the integers rather than on wx's thinning of them."""
    snapping = _Snapping()
    _mac(lambda: _slider(style=wx.SL_HORIZONTAL | wx.SL_AUTOTICKS), snapping)
    assert snapping.asked == [(_VIEW, 11)]


def test_a_plain_slider_keeps_its_continuum():
    """Most of the form's sliders are a length in hundredths of a millimetre:
    snapping those to their 490 ticks is not a fix, it is a different control."""
    snapping = _Snapping()
    _mac(_slider, snapping)
    assert snapping.asked == []


def test_off_macos_nothing_is_asked():
    """GTK and MSW land the thumb on the stop by themselves."""
    snapping = _Snapping()
    was, mac_snap._send_snap = mac_snap._send_snap, snapping
    try:
        _slider(style=wx.SL_AUTOTICKS)
    finally:
        mac_snap._send_snap = was
    assert snapping.asked == []


def test_a_view_that_is_not_a_slider_is_left_alone():
    """The ask degrades to no, like every other native one: a control that
    doesn't snap is a blemish, a dialog that doesn't open is not."""
    snapping = _Snapping(took=False)
    slider = _mac(lambda: _slider(style=wx.SL_AUTOTICKS), snapping)
    assert snapping.asked == [(_VIEW, 11)]
    assert slider.GetValue() == 5  # built, and nothing else disturbed


def test_a_slider_that_cannot_be_asked_does_not_raise():
    class _Unrealised(_Slider):
        def GetHandle(self):
            raise RuntimeError("no peer")

    _mac(
        lambda: _Unrealised(
            None, value=1, minValue=1, maxValue=4, style=wx.SL_AUTOTICKS
        )
    )


def test_a_slider_already_tall_enough_is_left_alone():
    """The Speed slider's tick marks earn it the taller of wx's two figures,
    and it is the one that looked right all along."""
    tall = widgets.MAC_SLIDER_H + 6
    slider = _mac(lambda: _slider(size=(_W, tall)))
    assert slider.GetSize().y == tall


if __name__ == "__main__":
    run_module_tests(globals())
