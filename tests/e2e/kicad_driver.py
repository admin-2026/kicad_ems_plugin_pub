"""Runs a GUI scenario inside KiCad: copied into a sandbox's plugin folder as
``emkit_e2e_driver.py`` by gui.py, and inert without its environment.

KiCad imports every module in its plugin folder at start. This one, when
``EMKIT_E2E_SCENARIO`` names ``<file>:<function>``, waits for the editor to
have its board, presses the product's toolbar action (the real path: the
plugin's own ``ActionPlugin.Run``), then steps the scenario -- a generator
taking a :class:`UI` -- from ``wx.CallLater`` ticks, never blocking the event
loop the plugin's workers post to. When the scenario ends, the outcome (pass,
or the exception and its traceback, and the step trace) goes to
``EMKIT_E2E_RESULT`` as JSON, and the test process takes it from there.

Rules (docs/e2e-tests.md, "Rules the driver has to follow"): every wait is a
``yield``; clicks are posted, not processed, so a modal dialog they open leaves
the next tick free to find it; controls are found the way a user finds them,
by label.
"""

import importlib.util
import json
import os
import subprocess
import time
import traceback

SCENARIO = os.environ.get("EMKIT_E2E_SCENARIO", "")
RESULT = os.environ.get("EMKIT_E2E_RESULT", "")
PACKAGE = os.environ.get("EMKIT_E2E_PACKAGE", "")
TICK_MS = 200


class Wait:
    """What a scenario yields to wait: until ``ready()`` is true, at most
    ``timeout`` seconds."""

    def __init__(self, ready, timeout, what):
        self.ready, self.deadline, self.what = ready, time.time() + timeout, what


class UI:
    """The scenario's toolbox. Everything it reads or presses is the real
    window's: the shell the toolbar action opened, its pages, its buttons."""

    def __init__(self, window, trace):
        self.window, self.trace = window, trace

    # -- finding --------------------------------------------------------------
    def pages(self):
        return self.window.pages()

    def page(self):
        return self.window.book.GetCurrentPage()

    def tab(self, label):
        """Switch to the page whose sidebar tab reads ``label``."""
        labels = [p.tab_label for p in self.pages()]
        if label not in labels:
            raise AssertionError(f"no tab {label!r}: {labels}")
        self.trace.append(f"tab {label}")
        self.window._select(labels.index(label))

    def controls(self, root=None):
        import wx

        root = root or self.window
        found = []
        for child in root.GetChildren():
            found.append(child)
            if isinstance(child, wx.Window):
                found += self.controls(child)
        return found

    def find(self, label, kind=None):
        """The one shown, enabled control whose label is ``label``."""
        import wx

        kind = kind or wx.AnyButton
        hits = [
            c
            for c in self.controls()
            if isinstance(c, kind)
            and c.GetLabel().replace("&", "") == label
            and c.IsShownOnScreen()
        ]
        if not hits:
            shown = sorted(
                {c.GetLabel() for c in self.controls() if isinstance(c, kind)}
            )
            raise AssertionError(f"no {kind.__name__} {label!r}; there are {shown}")
        return hits[0]

    def field(self, key):
        """The control the settings file's ``key:`` line sets (gui.names)."""
        import wx

        found = wx.FindWindowByName(key, self.page())
        if found is None:
            raise AssertionError(f"no control named {key!r} on this page")
        return found

    # -- doing ----------------------------------------------------------------
    def type(self, key, text):
        """Type ``text`` into the field for ``key`` the way a user does: the
        value set, then EVT_TEXT through the field's own handlers -- the path
        a live-editing bug lives on, which ``form`` (a restore) skips."""

        ctrl = self.field(key)
        self.trace.append(f"type {key}={text}")
        ctrl.SetValue(text)  # SetValue sends EVT_TEXT, as typing does

    def toolbar(self):
        """Press the product's toolbar action, as a user would; the shell's
        list of open windows after it (one, or the press opened another)."""
        windows = _press()
        self.trace.append("toolbar")
        if windows:
            self.window = windows[-1]
        return windows

    def open_windows(self):
        return importlib.import_module(f"{PACKAGE}.emkit.gui.shell")._windows

    def click(self, label):
        """Post a click on the button ``label``: queued, not run, so a modal
        dialog it opens leaves the next tick free to answer it."""
        import wx

        button = self.find(label)
        self.trace.append(f"click {label}")
        event = wx.CommandEvent(wx.wxEVT_BUTTON, button.GetId())
        event.SetEventObject(button)
        wx.PostEvent(button, event)

    def form(self, data):
        """Set form keys the way a saved settings file does: every page's
        ``settings_restore``, then the shared model from the primary page."""
        self.trace.append(f"form {sorted(data)}")
        for page in self.pages():
            page.settings_restore(dict(data))
        self.window.model.read(self.window.primary)

    def snapshot(self):
        """The form as the window would save it now."""
        self.window.model.read(self.page())
        self.window.model.write(self.window.primary)
        data = {}
        for page in self.pages():
            data.update(page.settings_snapshot())
        return data

    def dialogs(self):
        import wx

        return [
            w
            for w in wx.GetTopLevelWindows()
            if isinstance(w, wx.Dialog) and w.IsShown()
        ]

    def answer(self, button_id):
        """End the open modal dialog with ``button_id`` (wx.ID_YES ...)."""
        dialog = self.dialogs()[-1]
        self.trace.append(f"answer {dialog.GetTitle()!r} with {button_id}")
        dialog.EndModal(button_id)

    def until(self, ready, timeout=30, what="a condition"):
        return Wait(ready, timeout, what)

    def cli(self, *argv):
        """The installed shortcut, as a subprocess: the oracle both frontends
        are judged by."""
        shim = os.environ["EMKIT_E2E_SHIM"]
        done = subprocess.run(
            [shim, "--json", *argv], capture_output=True, text=True, timeout=600
        )
        self.trace.append(f"cli {' '.join(argv)} -> {done.returncode}")
        return done.returncode, json.loads(done.stdout)


def _write(outcome):
    with open(RESULT, "w", encoding="utf-8") as handle:
        json.dump(outcome, handle, indent=1)


def _scenario():
    path, _, name = SCENARIO.partition(":")
    spec = importlib.util.spec_from_file_location("e2e_scenario", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, name)


def _start(attempt=0):
    """Wait for the editor's board, then open the plugin and run."""
    import pcbnew
    import wx

    board = pcbnew.GetBoard()
    if board is None or not board.GetFileName():
        if attempt > 300:
            _write({"ok": False, "error": "the editor never loaded a board"})
            return
        wx.CallLater(TICK_MS, _start, attempt + 1)
        return
    trace = []
    try:
        ui = UI(_press()[-1], trace)
        steps = _scenario()(ui)
    except Exception:
        _write({"ok": False, "error": traceback.format_exc(), "trace": trace})
        return
    _step(steps, None, trace)


def _press():
    """The product's toolbar action, run (its ``ActionPlugin.Run``); the
    shell's open windows after it."""
    plugin = importlib.import_module(f"{PACKAGE}.action_plugin")
    action = next(
        getattr(plugin, n)
        for n in dir(plugin)
        if n.endswith("Plugin") and n != "PluginBase"
    )
    action().Run()
    return importlib.import_module(f"{PACKAGE}.emkit.gui.shell")._windows


def _step(steps, waiting, trace):
    import wx

    try:
        if waiting is not None:
            if not waiting.ready():
                if time.time() > waiting.deadline:
                    raise AssertionError(f"timed out waiting for {waiting.what}")
                wx.CallLater(TICK_MS, _step, steps, waiting, trace)
                return
        waiting = next(steps)
    except StopIteration:
        _write({"ok": True, "trace": trace})
        return
    except Exception:
        _write({"ok": False, "error": traceback.format_exc(), "trace": trace})
        return
    wx.CallLater(TICK_MS, _step, steps, waiting, trace)


if SCENARIO and RESULT and PACKAGE:
    import wx

    wx.CallLater(1000, _start)
