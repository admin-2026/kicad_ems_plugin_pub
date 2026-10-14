"""A tick-marked slider that stops *on* its ticks -- the macOS half.

A slider with a stop per value (wx.SL_AUTOTICKS over a short integer range:
Speed / optimization, the sweep's port count) is a list to pick from, and everywhere
but macOS it behaves like one -- the thumb lands on a tick and stays there.

On macOS it doesn't. wx builds the control as a plain NSSlider and asks for
tick marks to be *drawn* (``setNumberOfTickMarks:``), but an NSSlider tracks
the pointer continuously unless it is told otherwise, and wx never tells it:
``allowsTickMarkValuesOnly`` is left at NO. The value wx reports is still the
right integer -- ``GetValue`` rounds -- so nothing downstream is wrong. What is
wrong is what the user sees: the thumb sits between two ticks, so a control
whose whole point is that it has four stops looks like it has a continuum.

There is no wx API for this, and the wx-level workaround (put the thumb back on
``SetValue`` after every change event) fights the drag it is trying to fix --
AppKit keeps tracking the pointer, so the thumb jitters between where the mouse
is and where the tick is. So the ask goes to AppKit, which snaps during the
drag because it is the one doing the dragging.

Two selectors, in this order:

    setNumberOfTickMarks:        one mark per stop, so the marks land on the
                                 integers rather than on wx's decimation of
                                 them (it thins the marks on a long range)
    setAllowsTickMarkValuesOnly: and now they are the only values there are

Everything degrades to "no" (gui.mac_objc): off macOS, before the control is
realised, or on a view that doesn't answer to the selector, nothing is asked
and the slider stays as wx built it -- reporting the same values it always
did, just not looking like it.
"""

import wx

from . import mac_objc

# wx.Platform for the Cocoa port -- both spellings, as in gui.mac_scroll.
_MAC = ("__WXMAC__", "__WXOSX__")


def snap_to_ticks(ctrl, stops):
    """Make ``ctrl`` (a wx.Slider) stop only on its ``stops`` tick marks.
    Returns whether that took; False everywhere but macOS, where nothing is
    asked of anything."""
    if wx.Platform not in _MAC or stops < 2:
        return False
    try:
        handle = ctrl.GetHandle()
        if not handle:
            return False  # not realised yet: no view to ask
        return _send_snap(int(handle), int(stops))
    except Exception:
        # A slider that doesn't snap is a blemish; a dialog that doesn't open
        # is not.
        return False


def _send_snap(view, stops):
    """Ask the NSSlider at ``view`` for ``stops`` tick marks and for tick
    values only, and say whether there was anything there to ask."""
    runtime = mac_objc.library()
    if runtime is None:
        return False
    if not runtime.responds(view, b"setAllowsTickMarkValuesOnly:"):
        return False  # not an NSSlider: nothing to snap
    runtime.send_long(view, b"setNumberOfTickMarks:", stops)
    runtime.send_bool(view, b"setAllowsTickMarkValuesOnly:", True)
    return True
