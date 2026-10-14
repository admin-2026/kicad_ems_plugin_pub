"""What a person did in the window, written down -- when asked to.

With ``EMKIT_TRACE=<file>`` set, the shell records every command event its
controls send (a button, a tick, a pick, a keystroke in a field), each as one
JSON line: when, the page, the control's name -- its settings key where it
has one (gui.names) -- or its label, and the value it holds after. One event
filter for the whole window, not one binding per section: a handler that
does not Skip stops its event before any parent sees it.

A dogfood session (tests/e2e/dogfood.py) sets it, so the report draft is
written from what happened rather than from memory. Off -- nothing bound --
unless the variable is set.
"""

import json
import os
import time

import wx

_EVENTS = (
    ("EVT_BUTTON", "click"),
    ("EVT_TOGGLEBUTTON", "toggle"),
    ("EVT_CHECKBOX", "tick"),
    ("EVT_CHOICE", "pick"),
    ("EVT_RADIOBUTTON", "pick"),
    ("EVT_TEXT", "type"),
    ("EVT_SLIDER", "slide"),
)


# The names wx gives a control nobody named.
_WX_DEFAULT_NAMES = {
    "button",
    "text",
    "check",
    "choice",
    "radioButton",
    "slider",
    "panel",
    "wxSpinCtrl",
    "toggle",
    "comboBox",
    "listBox",
    "bitmapButton",
    "",
}


def attach(shell):
    """Record ``shell``'s command events to ``$EMKIT_TRACE``, if it is set."""
    path = os.environ.get("EMKIT_TRACE")
    if not path:
        return
    last_text = {}

    def record(kind, event):
        ctrl = event.GetEventObject()
        name = ctrl.GetName() if ctrl is not None else ""
        if name in _WX_DEFAULT_NAMES:
            name = ""  # wx's own default, not a settings key
        label = ctrl.GetLabel() if hasattr(ctrl, "GetLabel") else ""
        if not label and hasattr(ctrl, "GetToolTipText"):
            label = ctrl.GetToolTipText().split("\n")[0][:80]
        value = _value(ctrl)
        if kind == "type" and not _editable(ctrl):
            return  # text the program wrote (the log), not a person
        if kind == "type":  # one line per pause, not per keystroke
            if last_text.get(name) == value:
                return
            last_text[name] = value
        page = shell.book.GetCurrentPage()
        line = {
            "t": round(time.time(), 3),
            "page": getattr(page, "tab_label", ""),
            "kind": kind,
            "name": name,
            "label": label,
            "value": value,
        }
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")

    kinds = {}
    for event_name, kind in _EVENTS:
        binder = getattr(wx, event_name, None)
        if binder is not None:
            kinds[binder.typeId] = kind

    class _Filter(wx.EventFilter):
        """Every event, before any handler: a button whose handler does not
        Skip stops its event there, so a binding on the shell would never see
        the click. Only this window's controls are recorded."""

        def FilterEvent(self, event):
            kind = kinds.get(event.GetEventType())
            ctrl = event.GetEventObject() if kind else None
            if ctrl is not None and _inside(ctrl, shell):
                try:
                    record(kind, event)
                except Exception:  # noqa: BLE001 -- a record must never cost a click
                    pass
            return self.Event_Skip

    watcher = _Filter()
    wx.EvtHandler.AddFilter(watcher)
    shell.Bind(wx.EVT_WINDOW_DESTROY, lambda event: _stop(event, shell, watcher))


def _stop(event, shell, watcher):
    event.Skip()
    if event.GetEventObject() is shell:
        wx.EvtHandler.RemoveFilter(watcher)


def _inside(ctrl, shell):
    while ctrl is not None:
        if ctrl is shell:
            return True
        ctrl = ctrl.GetParent() if hasattr(ctrl, "GetParent") else None
    return False


def _editable(ctrl):
    editable = getattr(ctrl, "IsEditable", None)
    return bool(editable()) if callable(editable) else True


def _value(ctrl):
    for getter in ("GetValue", "GetStringSelection"):
        read = getattr(ctrl, getter, None)
        if callable(read):
            try:
                value = read()
            except Exception:  # noqa: BLE001 -- a control with no value
                continue
            return value if isinstance(value, (str, int, float, bool)) else str(value)
    return None
