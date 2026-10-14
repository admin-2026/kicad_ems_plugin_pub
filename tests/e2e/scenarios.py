"""GUI scenarios every product shares, run inside KiCad by kicad_driver.py.

A scenario is a generator taking the driver's ``UI``: every wait is a
``yield``. What it learns for the test to judge, it writes beside the
driver's result (``ui.keep``), and the test reads it from there.
"""

import json
import os
import pathlib


def _keep(name, data):
    out = pathlib.Path(os.environ["EMKIT_E2E_RESULT"]).with_name(name)
    out.write_text(json.dumps(data, indent=1), encoding="utf-8")


def _config(sim_dir, since):
    """The runner config the window wrote after ``since``, or None: it writes
    it beside the board's settings (``*pcb.yaml`` in simulation/)."""
    found = [
        p for p in pathlib.Path(sim_dir).glob("*pcb.yaml") if p.stat().st_mtime > since
    ]
    return found[0] if found else None


def _running(sim_dir):
    """The claims of passes in flight on the board (sim/runlock.py)."""
    return list((pathlib.Path(sim_dir) / "running").glob("*.json"))


def grid_from_the_window(ui):
    """The window's form as it opened, then the window's own grid pass: the
    config it wrote is kept for the test to hold against `run start`'s."""
    import time

    import pcbnew

    yield None
    _keep("window-form.json", ui.snapshot())
    sim_dir = pathlib.Path(pcbnew.GetBoard().GetFileName()).parent / "simulation"
    since = time.time() - 1
    ui.click("Generate grid")
    yield ui.until(lambda: _config(sim_dir, since), timeout=60, what="the config")

    # Done: the grid view written after the click, and no pass in flight.
    def done():
        grids = [p for p in sim_dir.glob("*grid.js") if p.stat().st_mtime > since]
        return grids and not _running(sim_dir)

    yield ui.until(done, timeout=180, what="the grid pass to end")
    config = _config(sim_dir, since)
    _keep("window-config.json", {"config": config.read_text(encoding="utf-8")})


def cells_from_the_window(ui):
    """The Cell size slider's Scan button, then Generate grid: what the slider
    shows after each is kept for the test, with a screenshot of the window."""
    import subprocess
    import time

    import pcbnew

    yield None
    cells = ui.page().cell_size
    sim_dir = pathlib.Path(pcbnew.GetBoard().GetFileName()).parent / "simulation"
    seen = {"before": _cells_state(cells)}
    since = time.time() - 1
    ui.click("Scan cell sizes")

    def scanned():
        dumps = [p for p in sim_dir.glob("*_cellscan.js") if p.stat().st_mtime > since]
        return dumps and not _running(sim_dir) and cells._scan is not None

    yield ui.until(scanned, timeout=180, what="the cell scan to end")
    yield None  # the finish handler, posted with CallAfter
    seen["scanned"] = _cells_state(cells)
    cells.auto.SetValue(False)
    cells._on_auto()
    seen["pinned"] = _cells_state(cells)
    cells.auto.SetValue(True)
    cells._on_auto()
    since = time.time() - 1
    ui.click("Generate grid")

    def gridded():
        grids = [
            p for p in sim_dir.glob("*results/*/*grid.js") if p.stat().st_mtime > since
        ]
        return grids and not _running(sim_dir)

    yield ui.until(gridded, timeout=180, what="the grid pass to end")
    yield None
    seen["gridded"] = _cells_state(cells)
    _keep("cells.json", seen)
    shot = pathlib.Path(os.environ["EMKIT_E2E_RESULT"]).with_name("cells.png")
    subprocess.run(["import", "-window", "root", str(shot)], capture_output=True)


def _cells_state(cells):
    return {
        "auto": cells.auto.GetValue(),
        "box": cells.field.GetValue(),
        "hint": cells.field.GetHint(),
        "stops": [row.cell_mm for row in cells.slider.stops],
        "thumb": cells.slider.GetValue(),
        "caption": cells._caption.GetLabel(),
        "used": cells._used.cell_mm if cells._used else None,
    }


def window_life(ui):
    """A second press raises the one window; closing and reopening it puts
    every control back where it was left; the activate refresh and a page
    switch are quick. Timings are kept for the test to hold to a budget."""
    import time

    yield None
    first = ui.window
    windows = ui.toolbar()
    assert len(windows) == 1 and windows[0] is first, "a second window opened"
    timings = {}
    for page in ui.pages():
        started = time.perf_counter()
        page.on_activate(True)
        timings[f"activate {page.tab_label}"] = time.perf_counter() - started
    labels = [p.tab_label for p in ui.pages()]
    for label in labels[1:] + labels[:1]:
        started = time.perf_counter()
        ui.tab(label)
        timings[f"switch to {label}"] = time.perf_counter() - started
        yield None
    # Every key of the form the settings file names is a control by that name
    # (gui.names): the vocabulary scenarios drive the window in.
    unnamed = [
        key
        for key in (
            "freq",
            "impedance",
            "adv.cell_mm",
            "mur",
            "time",
            "materials.metal0.choice",
        )
        if key in ui.snapshot() and not _findable(ui, key)
    ]
    before = ui.snapshot()
    ui.window.Close()
    yield ui.until(
        lambda: not ui.open_windows(), timeout=10, what="the window to close"
    )
    ui.toolbar()
    yield None
    after = ui.snapshot()
    moved = {k: (v, after.get(k)) for k, v in before.items() if after.get(k) != v}
    _keep("window-life.json", {"timings": timings, "moved": moved, "unnamed": unnamed})


def _findable(ui, key):
    import wx

    return wx.FindWindowByName(key, ui.window) is not None


# Injected before a page's own scripts: every error it raises, and every
# console.error it logs, collected where RunScript can read them back.
_ERRORS_JS = """
window.__e2e_errors = [];
window.addEventListener('error', function (e) {
  window.__e2e_errors.push(String(e.message) + ' @ ' + e.filename + ':' + e.lineno);
});
(function () {
  var real = console.error;
  console.error = function () {
    window.__e2e_errors.push(Array.prototype.join.call(arguments, ' '));
    return real.apply(console, arguments);
  };
})();
"""

_READ_JS = (
    "JSON.stringify({errors: window.__e2e_errors || [],"
    " text: document.body ? document.body.innerText.length : 0,"
    " canvases: document.querySelectorAll('canvas').length,"
    " tables: document.querySelectorAll('table tr').length})"
)


def report_pages(ui):
    """The pages a finished run is read on, in the plugin's own browser
    (wx.html2): the report, and the grid. Each must load without a script
    error and draw something; what each said is kept for the test."""
    import time
    from pathlib import Path

    import pcbnew
    import wx
    import wx.html2

    yield None
    code, shown = ui.cli(
        "results", "show", "--draw", "--board", pcbnew.GetBoard().GetFileName()
    )
    assert code == 0 and shown.get("viewer_url"), shown
    report = shown["viewer_url"]
    page_dir = Path(report[len("file://") :].split("?")[0]).parent
    run_dir = Path(shown["dump"]).parent
    grid_js = next(run_dir.glob("*grid.js"))
    data = f"../{run_dir.parent.name}/{run_dir.name}/{grid_js.name}"
    grid = f"file://{page_dir / 'grid.html'}?d={data}"
    frame = wx.Frame(None, size=(1200, 900), title="e2e pages")
    view = wx.html2.WebView.New(frame)
    view.AddUserScript(_ERRORS_JS, wx.html2.WEBVIEW_INJECT_AT_DOCUMENT_START)
    loaded = []
    view.Bind(wx.html2.EVT_WEBVIEW_LOADED, lambda _e: loaded.append(True))
    frame.Show()
    read = {}
    for name, url in (("report", report), ("grid", grid)):
        loaded.clear()
        view.LoadURL(url)
        yield ui.until(lambda: loaded, timeout=30, what=f"the {name} page to load")
        settled = time.time() + 4  # the page's own scripts, drawing
        yield ui.until(lambda at=settled: time.time() > at, timeout=10, what="a settle")
        ok, text = view.RunScript(_READ_JS)
        read[name] = json.loads(text) if ok else {"errors": ["RunScript failed"]}
        read[name]["url"] = url
    frame.Destroy()
    _keep("pages.json", read)


def serve(ui):
    """The window answering a command file, for a person or an agent at a
    dogfood session (``dogfood.py ui``): one command a line appended to
    ``ui-commands`` beside the driver's result, one JSON answer a line to
    ``ui-answers``. Runs until KiCad is closed.

        tab <label>          switch page
        set <key> <text>     type into the field for a settings key
        click <label>        press a button
        read <key>           a field's value
        read log             the run log's text
        form                 the whole form, as the window would save it
        buttons              every button shown
        dialogs              the dialogs open, with their buttons
        answer <label>       press a button of the open dialog
        shot <name>          a screenshot of the screen, its path
    """
    out = pathlib.Path(os.environ["EMKIT_E2E_RESULT"])
    commands, answers = out.with_name("ui-commands"), out.with_name("ui-answers")
    commands.touch()
    done = 0
    while True:
        lines = commands.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines[done:], start=done + 1):
            try:
                answer = {"ok": True, "answer": _command(ui, line, out.parent)}
            except Exception as exc:  # noqa: BLE001 -- an answer, not a crash
                answer = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            answer.update(n=number, command=line)
            with open(answers, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(answer, ensure_ascii=False) + "\n")
        done = len(lines)
        yield ui.until(
            lambda seen=done: (
                len(commands.read_text(encoding="utf-8").splitlines()) > seen
            ),
            timeout=7 * 24 * 3600,
            what="the next command",
        )


def _command(ui, line, artifacts):
    import subprocess

    import wx

    verb, _, rest = line.strip().partition(" ")
    if verb == "tab":
        ui.tab(rest)
        return rest
    if verb == "set":
        key, _, text = rest.partition(" ")
        ui.type(key, text)
        return ui.field(key).GetValue()
    if verb == "click":
        ui.click(rest)
        return rest
    if verb == "read" and rest == "log":
        logs = [
            c.GetValue()
            for c in ui.controls()
            if isinstance(c, wx.TextCtrl) and c.IsShownOnScreen() and c.IsMultiLine()
        ]
        return logs[-1] if logs else ""
    if verb == "read":
        return ui.field(rest).GetValue()
    if verb == "form":
        return ui.snapshot()
    if verb == "buttons":
        return sorted(
            {
                c.GetLabel()
                for c in ui.controls()
                if isinstance(c, wx.AnyButton) and c.IsShownOnScreen()
            }
        )
    if verb == "dialogs":
        return [
            {
                "title": d.GetTitle(),
                "buttons": [
                    c.GetLabel() for c in ui.controls(d) if isinstance(c, wx.Button)
                ],
            }
            for d in ui.dialogs()
        ]
    if verb == "answer":
        dialog = ui.dialogs()[-1]
        (button,) = [
            c
            for c in ui.controls(dialog)
            if isinstance(c, wx.Button) and c.GetLabel() == rest
        ]
        dialog.EndModal(button.GetId())
        return rest
    if verb == "shot":
        path = artifacts / f"shot-{rest or 'screen'}.png"
        subprocess.run(["import", "-window", "root", str(path)], capture_output=True)
        return str(path)
    raise ValueError(
        f"no command {verb!r} (tab, set, click, read, form, buttons, dialogs, "
        "answer, shot)"
    )
