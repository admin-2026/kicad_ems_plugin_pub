"""The two solver dumps the Cell size slider is fed by, read back.

``cellscan_monopole.js`` is the monopole's real ``--cell-scan`` (solver
1.68.0) with its notes cut to their ids, plus one refused row past the fine end
and one warning only the coarsest row raised -- the two things the real board
did not happen to produce.

    python3 tests/test_cellsize_dumps.py
"""

import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from bare_package import load, run_module_tests  # noqa: E402

scan = load("emkit.cellsize.scan")
used = load("emkit.cellsize.used")

FIXTURE = HERE / "cellscan_monopole.js"


def _scan():
    found = scan.read(FIXTURE)
    assert found is not None
    return found


def test_the_scan_reads_every_row_and_finds_auto():
    s = _scan()
    assert [r.cell_mm for r in s.rows][:3] == [0.02, 0.035, 0.057]
    assert s.auto.cell_mm == 0.5
    assert s.rows[0].refused and not s.rows[1].refused
    assert scan.describe(s) == "10 sizes, 0.02 .. 1 mm, 1 refused"


def test_stops_run_coarse_to_fine_without_refused_or_over_ceiling_rows():
    s = _scan()
    cells = [r.cell_mm for r in scan.stops(s)]
    assert cells[0] == 1 and cells[-1] == 0.035, "coarsest first, refused gone"
    assert 0.02 not in cells
    assert [r.cell_mm for r in scan.stops(s, ceiling=0.4)][:2] == [0.5, 0.4], (
        "rows over the ceiling go, but never the Auto row"
    )


def test_a_refused_auto_row_is_still_a_stop():
    s = _scan()
    rows = tuple(r._replace(refused=r.auto) for r in s.rows)
    assert 0.5 in [r.cell_mm for r in scan.stops(s._replace(rows=rows))]


def test_nearest_is_by_ratio():
    rows = scan.stops(_scan())
    assert rows[scan.nearest(rows, 0.5)].cell_mm == 0.5
    assert rows[scan.nearest(rows, 0.3)].cell_mm == 0.24  # 0.3/0.24 < 0.4/0.3
    assert scan.nearest([], 0.3) is None


def test_the_caption_says_lattice_memory_copper_and_work():
    s = _scan()
    text = scan.caption(s.auto, s)
    assert text == (
        "0.5 mm · 145 × 138 × 42 = 0.84 M cells · 0.16 GB · 2.01 cells across "
        "the driven copper · width error 0.5 % · 6.92 Gcell-steps"
    ), text
    # A warning Auto raises too is the board's, not this cell's.
    assert "MESH-030" in scan.caption(s.rows[-1], s)
    assert "refused" in scan.caption(s.rows[0], s)
    assert "17,462 Gcell-steps" in scan.caption(s.rows[1], s), "no exponent"


def test_planned_leaves_the_cell_to_the_rule_and_keeps_the_ceiling():
    params = {"cell_mm": 0.3, "cell_max_mm": 0.4}
    assert scan.planned(params) == {"cell_mm": 0, "cell_max_mm": 0.4}
    assert params["cell_mm"] == 0.3, "the run's own parameters are not touched"


def test_another_version_or_no_file_is_not_a_scan():
    text = FIXTURE.read_text().replace('"version":1', '"version":2')
    assert scan.parse(text) is None
    assert scan.read(HERE / "no_such_scan.js") is None


def _grid(mesh):
    tmp = pathlib.Path(tempfile.mkdtemp()) / "pcb_grid.js"
    tmp.write_text('window.FDTD={s:{"grid":{"x":[0,1]}' + mesh + "}};")
    return tmp


_RULE = (
    '"rule":{"cell_mm":0.5,"bound":"copper","terms":['
    '{"id":"wavelength","mm":1.82,"text":"lambda/20 = 1.82 mm"},'
    '{"id":"copper","mm":0.5,"text":"driven copper 1 mm / 2"}]}'
)


def test_the_used_cell_auto_pinned_and_refit():
    auto = used.read(
        _grid(',"mesh":{"version":1,"cell_mm":0.5,"pinned":false,' + _RULE + "}")
    )
    assert auto == used.Used(
        0.5,
        False,
        None,
        0.5,
        "copper",
        ("lambda/20 = 1.82 mm", "driven copper 1 mm / 2"),
    )
    pinned = used.read(
        _grid(',"mesh":{"version":1,"cell_mm":0.3,"pinned":true,' + _RULE + "}")
    )
    assert pinned.pinned and pinned.cell_mm == 0.3 and pinned.auto_mm == 0.5
    refit = used.read(
        _grid(
            ',"mesh":{"version":1,"cell_mm":0.65,"pinned":true,'
            '"refit":{"asked_cell_mm":0.3},' + _RULE + "}"
        )
    )
    assert refit.refit_from == 0.3 and refit.cell_mm == 0.65


def test_a_grid_from_before_the_series_or_of_another_version_reads_none():
    assert used.read(_grid("")) is None
    assert used.read(_grid(',"mesh":{"version":2,"cell_mm":0.5}')) is None
    assert used.read(None) is None


if __name__ == "__main__":
    run_module_tests(globals())
