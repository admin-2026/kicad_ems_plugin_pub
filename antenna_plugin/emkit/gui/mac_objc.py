"""The handful of Objective-C calls the macOS fixes make, in one place.

Two things wx cannot say are said to AppKit directly instead -- greying a
control without disabling the wx window (gui.mac_enable) and telling a
tick-marked slider to take tick values only (gui.mac_snap) -- and both reach
the runtime the same way: ``objc_msgSend`` through ctypes, looked up once, on
the first call that needs it.

One rule runs through it: **everything here degrades to "no"**. A platform that
isn't macOS, a control with no view behind it yet, a runtime that can't be
reached, a selector the view doesn't answer to -- each is a False the caller
falls back from, never an exception. These calls are made while a form syncs
itself, and a dialog that doesn't open is a far worse bug than a slider that
doesn't snap.

``objc_msgSend`` is one symbol with a different signature per selector, so each
call shape gets its own prototype rather than one function object whose
argtypes are rewritten per call -- which is how this goes wrong on arm64, where
arguments are not all passed the same way.
"""

import ctypes

_ID = ctypes.c_void_p  # an object, a class, or a selector

_ASK = ctypes.CFUNCTYPE(ctypes.c_bool, _ID, _ID, _ID)  # respondsTo/isKindOf
_GET = ctypes.CFUNCTYPE(_ID, _ID, _ID)  # documentView
_SET_BOOL = ctypes.CFUNCTYPE(None, _ID, _ID, ctypes.c_bool)  # setEnabled:
_SET_LONG = ctypes.CFUNCTYPE(None, _ID, _ID, ctypes.c_long)  # setNumberOfTickMarks:

_runtime = None  # a Runtime, or None where there is none to reach
_looked_up = False


class Runtime:
    """The Objective-C runtime, bound once. Selectors and class names are
    passed as bytes -- they are C strings, and the caller reads better for
    saying so (``b"setEnabled:"``)."""

    def __init__(self, objc):
        objc.sel_registerName.restype = _ID
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.objc_getClass.restype = _ID
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        self._objc = objc
        self._ask = _ASK(("objc_msgSend", objc))
        self._get = _GET(("objc_msgSend", objc))
        self._set_bool = _SET_BOOL(("objc_msgSend", objc))
        self._set_long = _SET_LONG(("objc_msgSend", objc))

    def sel(self, name):
        return self._objc.sel_registerName(name)

    def cls(self, name):
        return self._objc.objc_getClass(name)

    def responds(self, obj, name):
        return bool(self._ask(obj, self.sel(b"respondsToSelector:"), self.sel(name)))

    def is_kind_of(self, obj, class_name):
        klass = self.cls(class_name)
        return bool(klass) and bool(self._ask(obj, self.sel(b"isKindOfClass:"), klass))

    def get(self, obj, name):
        """Send a selector that answers an object (``documentView``)."""
        return self._get(obj, self.sel(name))

    def send_bool(self, obj, name, value):
        self._set_bool(obj, self.sel(name), bool(value))

    def send_long(self, obj, name, value):
        self._set_long(obj, self.sel(name), int(value))


def library():
    """The Objective-C runtime, or None if it can't be reached.

    Loaded on first use, not at import: this module is imported wherever the
    GUI is (Linux and the test harness included) and must cost nothing there.
    The library is asked for by path first -- dyld answers that from the shared
    cache, where the file itself hasn't been on disk since Big Sur -- and
    failing that from the process's own symbols, since a running Cocoa app has
    already linked it. Same two questions gui.gtk_wheel asks about GTK."""
    global _runtime, _looked_up
    if _looked_up:
        return _runtime
    _looked_up = True
    for name in ("/usr/lib/libobjc.A.dylib", None):
        try:
            _runtime = Runtime(ctypes.CDLL(name))
        except (OSError, AttributeError):
            continue
        return _runtime
    return None
