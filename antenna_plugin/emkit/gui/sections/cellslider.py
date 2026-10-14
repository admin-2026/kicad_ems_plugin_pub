"""The Cell size section: the one place the lattice's base cell is set.

A section of its own, "Speed / cell size", under Speed / optimization
(``page.cell_size``); both sliders read fast-to-accurate left to right::

    [x] Auto   [ 0.5 ] mm [cell_mm]   [Scan cell sizes]
    ◀ Coarser (faster) ━━━━━━●━━━━━━ Finer (more accurate) ▶
    Auto: 0.5 mm (lambda/20 ...; driven copper 1 mm / 2) · 0.84 M cells · ...

**``cell_mm`` is the single source of truth**, and it is the field: the Advanced
pane registers it as its ``adv.cell_mm`` field, so it is saved, restored and
read into the run like any other. The tick and the slider are views of it.

* Auto ticked = the field blank: the solver's rule picks the cell. The slider
  and the field are greyed, and show the cell Auto resolved to -- the field as its
  placeholder -- taken from whichever is newest of the last grid or run
  (cellsize.used, the grid dump's ``rule``) and the last scan's Auto row.
* Unticking pins that cell (the field fills with it); ticking again blanks it.
* The stops are the last scan's rows, coarsest on the left (cellsize.scan
  .stops); a value that is not one puts the thumb on the nearest. Before any
  scan the slider has no stops and stays greyed.

The scan itself is the page's Run section's third mode (``run
.start_cell_scan``), so only a page with one shows the button; the Run section
gates it with its own buttons and hands back what a scan, a grid or a run
wrote (``on_scan`` / ``on_grid``). Nothing here launches anything.
"""

import os
import time

import wx

from ...cellsize import knobs, scan, used
from .. import theme
from ..widgets import StepSlider, enable, live_text, muted, set_tip
from .base import Section


class CellSizeSection(Section):
    _TITLE = "Speed / cell size"

    def __init__(self, page, body, step=None):
        super().__init__(page, step)
        self._scan = None  # cellsize.scan.Scan, the last one read
        self._scan_form = None  # the form it was planned from; None = unknown
        self._used = None  # cellsize.used.Used, the last lattice's
        self._used_at = 0.0  # ...and when its grid was written
        # Unticked with no cell known to pin: the field is empty but the tick
        # stays off until something is typed or Auto is ticked again.
        self._pinning = False
        self._build(body)

    # --- construction ---------------------------------------------------------
    def _build(self, body):
        parent = self.scroll
        box = self.box(self._TITLE)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.auto = wx.CheckBox(parent, label="Auto")
        self.auto.SetValue(True)
        self.auto.Bind(wx.EVT_CHECKBOX, self._on_auto)
        set_tip(
            self.auto,
            "Let the solver pick the cell from the band and the driven copper "
            "(Advanced › Mesh › Auto: cells across driven copper)",
        )
        row.Add(self.auto, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, theme.ROW)
        self.field = live_text(parent, self._on_field, 70)
        set_tip(self.field, theme.tip_with_key(knobs.CELL))
        row.Add(self.field, 0, wx.ALIGN_CENTER_VERTICAL)
        row.Add(
            wx.StaticText(parent, label="mm"),
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.LEFT,
            theme.HAIR,
        )
        # The key the field writes, greyed beside it as on every Advanced
        # knob: what the solver's messages and config.yaml call it.
        row.Add(
            muted(wx.StaticText(parent, label=theme.key_text(knobs.CELL))),
            0,
            wx.ALIGN_CENTER_VERTICAL | wx.LEFT,
            theme.ROW,
        )
        self.scan_btn = wx.Button(parent, label="Scan cell sizes")
        self.scan_btn.Bind(wx.EVT_BUTTON, self._on_scan_btn)
        row.Add(self.scan_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, theme.ROW)
        box.Add(row, 0)

        # A stop per scanned row (cellsize.scan.Row); none until a scan.
        self.slider = StepSlider(
            parent, ("◀ Coarser (faster)", "Finer (more accurate) ▶"), ()
        )
        self.slider.bind_pick(self._on_pick)
        box.Add(self.slider.sizer, 0, wx.TOP, theme.HAIR)
        self._caption = self.wrap_label(parent, mute=True)
        box.Add(self._caption, 0, wx.EXPAND | wx.TOP, theme.PAD)
        self.add_to_body(body, box)

    def attach(self):
        """Every section of the page exists now: show the scan button only
        where there is a Run section to scan with, and read what this board
        already has -- the newest scan and the newest grid -- so the slider
        opens where the last session left it. A scan read back is stale: the
        form it was planned from is not known."""
        run = getattr(self.page, "run", None)
        if not hasattr(run, "start_cell_scan"):
            self.scan_btn.Hide()
        else:
            self._load(run.sim_dir())
        self.refresh()

    def _load(self, sim_dir):
        if not sim_dir:
            return
        from ...sim import results, simulate

        found = next(iter(results.cell_scans(sim_dir)), None)
        if found:
            self._scan = scan.read(found)
        grid = simulate.latest_result(sim_dir, simulate.GRID)
        if grid is not None:
            self.on_grid(str(grid), refresh=False)

    # --- what the run section hands back ---------------------------------------
    def on_scan(self, path, form=None):
        """A scan finished and wrote ``path``; ``form`` is the form it was
        planned from (what staleness is judged against)."""
        self._scan = scan.read(path)
        self._scan_form = _without_cell(form)
        self.refresh()

    def on_grid(self, path, refresh=True):
        """A grid generation or a run archived the grid dump at ``path``."""
        found = used.read(path)
        if found is not None:
            self._used = found
            self._used_at = _mtime(path)
        if refresh:
            self.refresh()

    def set_scan_enabled(self, flag, tip):
        """The Run section's gate: one run at a time, and a pre-flight blocker
        stops a scan as it stops a run (both write the same config)."""
        enable(self.scan_btn, flag)
        set_tip(self.scan_btn, tip)

    def scan_summary(self):
        return scan.describe(self._scan) if self._scan else "no scan written"

    # --- the three views of cell_mm -------------------------------------------
    def _on_scan_btn(self, event=None):
        self.page.run.start_cell_scan()

    def _on_auto(self, event=None):
        if self.auto.GetValue():
            self.field.ChangeValue("")
            self._pinning = False
        else:
            cell = self.auto_cell()
            self.field.ChangeValue(f"{cell:g}" if cell else "")
            self._pinning = cell is None
        self.refresh()

    def _on_pick(self, row):
        if self._is_auto():
            return
        self.field.ChangeValue(f"{row.cell_mm:g}")
        self.refresh()

    def _on_field(self):
        if self.field.GetValue().strip():
            self._pinning = False
        self.refresh()

    def _is_auto(self):
        return knobs.value(self.field.GetValue()) is None and not self._pinning

    def auto_cell(self):
        """The cell Auto resolved to last, from the newest of the last lattice
        and the last scan, or None before either."""
        from_grid = self._used.auto_mm if self._used else None
        from_scan = self._scan.auto.cell_mm if self._scan and self._scan.auto else None
        if from_grid and (not from_scan or self._used_at >= self._scan.written):
            return from_grid
        return from_scan

    def _ceiling_text(self):
        adv = getattr(getattr(self.page, "advanced", None), "adv", {})
        ctrl = adv.get(knobs.CELL_MAX)
        return ctrl.GetValue() if ctrl is not None else ""

    def refresh(self, event=None):
        """Bring the tick, the slider, the field's greying and the caption in
        step with ``cell_mm`` as it reads now. Called on every edit here, after
        a restore (no events fire), when the ceiling is edited, and when a
        scan, a grid or a run lands. Takes an optional event so it can be
        bound directly."""
        if event is not None:
            event.Skip()
        auto = self._is_auto()
        self.auto.SetValue(auto)
        ceiling = knobs.value(self._ceiling_text())
        stops = scan.stops(self._scan, ceiling) if self._scan else []
        self.slider.set_stops(stops)
        enable(self.slider, bool(stops) and not auto)
        enable(self.field, not auto)
        cell = self.auto_cell()
        # The Auto tick beside it already says Auto; the hint is the figure.
        self.field.SetHint(f"{cell:g}" if cell else "")
        target = cell if auto else knobs.value(self.field.GetValue())
        idx = scan.nearest(stops, target)
        if idx is not None:
            self.slider.show(stops[idx])
        self._caption.SetLabel(self._text(auto, target))
        self._relayout()

    # --- the caption ------------------------------------------------------------
    def _text(self, auto, target):
        problem = knobs.problem(self.field.GetValue(), self._ceiling_text())
        if problem:
            return problem
        found = self._scan
        if auto:
            head = (
                f"Auto: {target:g} mm"
                if target
                else (
                    "Auto — the solver sizes the cell from the band and the driven "
                    "copper"
                )
            )
            if self._used and target and self._used.auto_mm == target:
                head += f" ({'; '.join(self._used.terms)})"
        else:
            head = f"{target:g} mm" if target else "Type a cell size"
        parts = [head]
        if found is None:
            parts.append("Scan to see what each cell size costs")
        elif target:
            row = scan.row_at(found, target)
            parts += scan.facts(row, found) if row else [self._between(target)]
        if self._used and self._used.refit_from:
            parts.append(
                f"last run re-meshed at {self._used.cell_mm:g} mm (memory budget)"
            )
        text = " · ".join(parts)
        if found is not None and self._stale():
            when = time.strftime("%H:%M", time.localtime(found.written))
            text += (
                f" (settings changed since the {when} scan — rescan for current "
                "figures)"
            )
        return text

    def _between(self, cell):
        cells = sorted(row.cell_mm for row in self.slider.stops)
        if not cells:
            return "rescan for its figures"
        if cell < cells[0]:
            return (
                f"finer than the finest stop ({cells[0]:g} mm); rescan for its figures"
            )
        if cell > cells[-1]:
            return (
                f"coarser than the coarsest stop ({cells[-1]:g} mm); "
                "rescan for its figures"
            )
        lo = max(c for c in cells if c < cell)
        hi = min(c for c in cells if c > cell)
        return f"between the {lo:g} and {hi:g} mm stops; rescan for its figures"

    def _stale(self):
        if self._scan_form is None:
            return True
        snapshot = getattr(self.page, "settings_snapshot", None)
        return snapshot is not None and _without_cell(snapshot()) != self._scan_form


def _without_cell(form):
    """A form less the cell itself: picking a cell does not make a scan of the
    same board and settings any less current."""
    if form is None:
        return None
    from ...options import adv_key

    return {k: v for k, v in form.items() if k != adv_key(knobs.CELL)}


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0
