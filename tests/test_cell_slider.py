"""The Cell size section: three views of ``cell_mm`` and what they say.

The wx side runs on the stand-in (wx_stub); the scan is the monopole's
checked-in one (cellscan_monopole.js, see test_cellsize_dumps.py).

    python3 tests/test_cell_slider.py
"""

import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wx_stub  # noqa: F401,E402  (installs wx / pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

cellslider = load("emkit.gui.sections.cellslider")
wx = wx_stub.wx

SCAN = HERE / "cellscan_monopole.js"


class _Run:
    def __init__(self):
        self.scans = 0

    def start_cell_scan(self):
        self.scans += 1

    def sim_dir(self):
        return None  # nothing on disk: the tests hand the dumps over


class _Advanced:
    def __init__(self):
        self.adv = {"cell_max_mm": wx.TextCtrl()}


class _Page:
    def __init__(self, run=True):
        if run:
            self.run = _Run()
        self.advanced = _Advanced()
        self.form = {"freq": "2.4"}
        self.scroll = object()

    def settings_snapshot(self):
        return dict(self.form, **{"adv.cell_mm": "anything"})

    def register_wrap(self, label):
        pass

    def _relayout_scroll(self):
        pass


def _slider(run=True, scanned=True):
    page = _Page(run)
    cells = cellslider.CellSizeSection(page, wx.BoxSizer())
    cells.attach()
    if scanned:
        cells.on_scan(str(SCAN), page.settings_snapshot())
    return cells


def _caption(cells):
    return cells._caption.GetLabel()


def _grid(mesh):
    path = pathlib.Path(tempfile.mkdtemp()) / "pcb_grid.js"
    path.write_text('window.FDTD={s:{"grid":{},"mesh":' + mesh + "}};")
    return str(path)


def test_auto_is_a_blank_cell_and_shows_the_cell_auto_picked():
    cells = _slider()
    assert cells.auto.GetValue() is True and cells.field.GetValue() == ""
    assert cells.field.GetHint() == "0.5"
    assert not cells.field.enabled and not cells.slider.enabled
    assert _caption(cells).startswith("Auto: 0.5 mm · 145 × 138 × 42")
    assert cells.slider.stop.cell_mm == 0.5


def test_unticking_pins_the_auto_cell_and_ticking_again_clears_it():
    cells = _slider()
    cells.auto.click(False)
    assert cells.field.GetValue() == "0.5" and cells.slider.enabled
    cells.auto.click(True)
    assert cells.field.GetValue() == ""


def test_the_slider_writes_the_box_and_the_box_moves_the_thumb():
    cells = _slider()
    cells.auto.click(False)
    cells.slider.adjust(0)  # the coarsest stop is on the left
    assert cells.field.GetValue() == "1"
    cells.field.type("0.3")
    assert cells.slider.stop.cell_mm == 0.24
    assert "between the 0.24 and 0.4 mm stops" in _caption(cells)


def test_before_any_scan_the_slider_is_greyed_and_says_scan():
    cells = _slider(scanned=False)
    assert not cells.slider.enabled
    assert "Scan to see what each cell size costs" in _caption(cells)
    cells.auto.click(False)  # nothing known to pin: the box waits for a value
    assert cells.auto.GetValue() is False and cells.field.enabled


def test_a_grid_says_the_cell_auto_picked_and_a_refit():
    cells = _slider(scanned=False)
    cells.on_grid(
        _grid(
            '{"version":1,"cell_mm":0.65,"pinned":false,'
            '"refit":{"asked_cell_mm":0.45},"rule":{"cell_mm":0.45,'
            '"bound":"copper","terms":[{"id":"copper","mm":0.45,"text":"copper / 2"}]}}'
        )
    )
    assert cells.field.GetHint() == "0.45"
    assert _caption(cells).startswith("Auto: 0.45 mm (copper / 2)")
    assert "last run re-meshed at 0.65 mm" in _caption(cells)


def test_a_ceiling_drops_coarser_stops_and_an_empty_range_says_so():
    cells = _slider()
    cells.page.advanced.adv["cell_max_mm"].ChangeValue("0.4")
    cells.refresh()
    assert max(r.cell_mm for r in cells.slider.stops if not r.auto) == 0.4
    cells.auto.click(False)
    cells.field.type("0.65")
    assert "empty range" in _caption(cells)


def test_an_edited_form_marks_the_scan_stale_but_not_a_new_cell():
    cells = _slider()
    cells.auto.click(False)
    cells.field.type("0.24")
    assert "rescan" not in _caption(cells)
    cells.page.form["freq"] = "5.8"
    cells.refresh()
    assert "settings changed since the" in _caption(cells)


def test_a_page_without_a_run_section_has_no_scan_button():
    cells = _slider(run=False, scanned=False)
    assert cells.scan_btn.shown is False
    cells = _slider()
    cells.scan_btn.fire("EVT_BUTTON")
    assert cells.page.run.scans == 1


if __name__ == "__main__":
    run_module_tests(globals())
