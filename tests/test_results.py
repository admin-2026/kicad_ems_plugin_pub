"""Tests for what a run leaves and what shows it (no KiCad, no wx).

The solver writes data, never pages: a run's whole deliverable is the two
"pcb_*.js" dumps (simulate.DUMPS), which the next run overwrites in place, so
archive_dump copies each run's into a per-run folder (results/<stamp>/) and
latest_result finds the newest.

What draws them is the viewer the plugin ships (antenna_plugin/viewer/):
install_viewer puts a copy in the board's simulation folder, and viewer_url
names a page in it with the dump -- or a whole scan's manifest -- in its query,
relative to the page so the project folder stays movable. The package is
assembled by hand around the real modules because antenna_plugin/__init__
imports pcbnew:

    python3 tests/test_results.py
"""

import os
import pathlib
import tempfile
import time
import urllib.parse

from bare_package import load

_ROOT = pathlib.Path(__file__).resolve().parents[1]

passfolder = load("emkit.sim.passfolder")
results = load("emkit.sim.results")
simulate = load("emkit.sim.simulate")

# The dumps this product's solver writes. Named through simulate rather than
# spelled out: the core's tests run in every assembled product, and a flow's
# dumps are its own (product.DUMPS -- pcb_data.js here, scattering_data.js
# next door). What is asserted below is the *shape* of an archive, not one
# runner's file names.
GRID_JS = simulate.DUMPS[simulate.GRID]
DATA_JS = simulate.DUMPS[simulate.REPORT]
REPORT_PAGE = simulate.PAGES[simulate.REPORT]

# The folders it keeps them in, read the same way and for the same reason:
# they are this flow's own, so that two products on one board do not archive
# into each other's runs or replace each other's pages (emkit/workfiles.py,
# test_isolation.py). What is asserted below is that an archive and a URL have
# the right *shape*, whichever product's copy of this suite is running.
workfiles = load("emkit.workfiles")
RESULTS, VIEWER, WIZARD = workfiles.RESULTS, workfiles.VIEWER, workfiles.WIZARD


def _write_dumps(run_dir, **bodies):
    """The dumps a solver pass leaves in its outdir, by kind."""
    for kind, body in bodies.items():
        (run_dir / simulate.DUMPS[kind]).write_text(body, encoding="utf-8")


# --------------------------------------------------------------------------- #
# archiving a run
# --------------------------------------------------------------------------- #
def test_archive_dump_copies_it_into_the_run_folder():
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, grid="window.FDTD={s:{}};")
        archived = pathlib.Path(
            simulate.archive_dump(str(run), simulate.GRID, "20260720-101112")
        )
        assert archived == run / RESULTS / "20260720-101112" / GRID_JS
        assert archived.read_text() == "window.FDTD={s:{}};"
        # The dump in the run dir is untouched (the binary overwrites it next
        # run); the archive is a copy, not a move.
        assert (run / GRID_JS).is_file()


def test_a_run_that_solved_in_its_own_folder_has_nothing_to_archive():
    """A command-line run's outdir *is* the folder it is kept in, so the dump
    is already where a copy would have put it (docs/parallel-runs.md) --
    and a dump that never landed is still the same failure as a copy of a file
    that is not there."""
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, report="window.FDTD={};")
        assert simulate.archive_dump(str(run), simulate.REPORT) == str(run / DATA_JS)
        assert not (run / RESULTS).exists()  # nothing copied, nothing nested
        try:
            simulate.archive_dump(str(run), simulate.GRID)
        except OSError:
            pass
        else:
            raise AssertionError("a dump that was never written is not archived")


def test_archiving_the_report_takes_the_runs_data_dump():
    """The report's data is the run's own data dump -- the file every reader of
    these results opens -- and nothing named after a page is invented."""
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, report='window.FDTD={s:{"run":{}}};')
        archived = pathlib.Path(
            simulate.archive_dump(str(run), simulate.REPORT, "20260720-101112")
        )
        assert archived.name == DATA_JS
        assert archived.read_text() == 'window.FDTD={s:{"run":{}}};'
        assert not list(archived.parent.glob("*.html"))


def test_a_bare_json_dump_is_archived_with_the_run_that_wrote_it():
    """``output_json`` puts a readable copy of the same numbers beside the
    page's dump. It lands in the outdir like everything else, so the next run
    overwrites it -- archiving it with the run is what makes "read run X back"
    answerable at all."""
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, report='window.FDTD={s:{"run":{}}};')
        data = run / simulate.JSON_DUMPS[simulate.REPORT]
        data.write_text('{"run":{}}', encoding="utf-8")
        archived = pathlib.Path(
            simulate.archive_dump(str(run), simulate.REPORT, "20260720-101112")
        )
        kept = archived.parent / data.name
        assert kept.read_text() == '{"run":{}}'
        assert data.is_file()  # a copy, like the dump beside it


def test_a_run_that_wrote_no_json_archives_none():
    """The tick is off by default, and a run without it is not a broken run:
    the archive simply holds the one dump."""
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, report="window.FDTD={s:{}};")
        archived = pathlib.Path(
            simulate.archive_dump(str(run), simulate.REPORT, "20260720-101112")
        )
        assert not list(archived.parent.glob("*.json"))


def test_the_wave_animations_travel_with_the_report_and_are_read_back():
    """A run writes one animation per recorded solve, beside the report; the
    next run deletes them from the outdir, so the archive is where they live,
    and ``results.read`` hands each back with what it is a movie of."""
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, report="window.FDTD={s:{}};", grid="window.FDTD={s:{}};")
        for name in ("x_wave_p2.js", "x_wave_pair1_diff.js"):
            (run / name).write_text("window.FDTD={s:{}};", encoding="utf-8")
        simulate.archive_dump(str(run), simulate.GRID, "20260720-101112")
        archived = pathlib.Path(
            simulate.archive_dump(str(run), simulate.REPORT, "20260720-101112")
        )
        waves = results.read(td, str(archived))["waves"]
        assert [w["label"] for w in waves] == ["port 2", "pair 1, differential"]
        assert all(pathlib.Path(w["dump"]).parent == archived.parent for w in waves)
    assert simulate.wave_label("pcb_wave.js") == "the feed"
    assert simulate.wave_label("s_wave_pair2_comm.js") == "pair 2, common mode"


def test_latest_result_picks_newest_stamp_folder():
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, grid="window.FDTD={s:{}};")
        for stamp in ("20260720-090000", "20260720-100000", "20260719-235959"):
            simulate.archive_dump(str(run), simulate.GRID, stamp)
        latest = simulate.latest_result(str(run), simulate.GRID)
        assert pathlib.Path(latest).parent.name == "20260720-100000"
        # No report archived yet -> None, and a fresh run dir -> None.
        assert simulate.latest_result(str(run), simulate.REPORT) is None
        assert simulate.latest_result(str(run / "nope"), simulate.GRID) is None


def test_the_json_flavour_is_found_beside_the_dump_it_belongs_to():
    """Asked of the archive, not of the form: whether a run wrote one is a fact
    about that run, and the board's form may have been re-ticked since."""
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, report="window.FDTD={s:{}};")
        dump = simulate.archive_dump(str(run), simulate.REPORT, "20260720-101112")
        assert results.data_json(dump) is None
        (run / simulate.JSON_DUMPS[simulate.REPORT]).write_text("{}", encoding="utf-8")
        dump = simulate.archive_dump(str(run), simulate.REPORT, "20260720-101113")
        assert results.data_json(dump) == f"{dump[: -len('.js')]}.json"


def test_result_timestamp_from_folder_name():
    p = f"/x/simulation/results/20260720-101112/{DATA_JS}"
    assert simulate.result_timestamp(p) == "2026-07-20 10:11:12"
    assert simulate.result_timestamp(f"/x/results/not-a-stamp/{GRID_JS}") is None


def test_when_a_report_was_written_is_not_when_its_run_started():
    """The two clocks a result carries. `run sample` writes a report minutes
    into the run whose stamp names it, so reading the stamp as the writing
    time dates a fresh reading to before the solver produced it."""
    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        _write_dumps(run, report="window.FDTD={s:{}};")
        dump = simulate.archive_dump(str(run), simulate.REPORT, "20200101-000000")
        # An hour of solving between the stamp and the report it wrote.
        written = time.time() + 3600
        os.utime(dump, (written, written))
        assert simulate.result_timestamp(dump) == "2020-01-01 00:00:00"
        assert simulate.dump_written(dump) == time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(written)
        )
        payload = results.read(str(run), dump)
        assert payload["stamp"] == "2020-01-01 00:00:00"
        assert payload["written"] == simulate.dump_written(dump)


def test_a_dump_that_cannot_be_stat_ed_has_no_written_time():
    # Best effort, like the viewer url beside it: a missing clock is a missing
    # line, never a raised error over a result that is otherwise readable.
    assert simulate.dump_written("/nowhere/at/all/pcb_data.js") is None


# --------------------------------------------------------------------------- #
# the viewer that draws it
# --------------------------------------------------------------------------- #
def test_install_viewer_copies_the_shipped_pages():
    with tempfile.TemporaryDirectory() as td:
        viewer = simulate.install_viewer(pathlib.Path(td))
        assert viewer == pathlib.Path(td) / VIEWER
        for page in simulate.PAGES.values():
            assert (viewer / page).is_file()
        # The pages are useless without what they load.
        assert (viewer / "vendor" / "three.js").is_file()
        assert (viewer / "css" / "theme.css").is_file()
        assert (viewer / "js" / "dump.js").is_file()


def test_the_installed_viewer_is_only_what_a_page_loads():
    """The viewer folder is copied wholesale into a user's project, so anything
    put beside the pages lands there too. Documentation about the viewer lives
    in pub_docs/viewer.md for exactly that reason -- a stray README in a board's
    simulation folder is litter."""
    with tempfile.TemporaryDirectory() as td:
        viewer = simulate.install_viewer(pathlib.Path(td))
        stray = [
            p.relative_to(viewer).as_posix()
            for p in viewer.rglob("*")
            if p.is_file() and p.suffix not in (".html", ".css", ".js")
        ]
        # The install stamp is the one file that is not a page or its parts.
        assert stray == [simulate._VIEWER_STAMP]


def test_install_viewer_is_idempotent_but_repairs_a_damaged_copy():
    with tempfile.TemporaryDirectory() as td:
        viewer = simulate.install_viewer(pathlib.Path(td))
        # A second install of an unchanged viewer leaves the folder alone --
        # opening a result twice must not recopy three quarters of a megabyte.
        marker = viewer / "js" / "dump.js"
        marker.write_text("edited", encoding="utf-8")
        simulate.install_viewer(pathlib.Path(td))
        assert marker.read_text() == "edited"
        # Losing the stamp is how a partial or interrupted copy shows up, and
        # that does get replaced.
        (viewer / ".installed").unlink()
        simulate.install_viewer(pathlib.Path(td))
        assert marker.read_text() != "edited"


def _query(url):
    """The one query parameter of a viewer URL, as (key, value)."""
    base, _, query = url.partition("?")
    key, _, value = query.partition("=")
    return key, urllib.parse.unquote(value), base


def test_viewer_url_points_a_page_at_a_dump_relative_to_itself():
    with tempfile.TemporaryDirectory() as td:
        sim = pathlib.Path(td)
        dump = sim / RESULTS / "20260720-101112" / DATA_JS
        dump.parent.mkdir(parents=True)
        dump.write_text("window.FDTD={s:{}};", encoding="utf-8")
        url = simulate.viewer_url(sim, simulate.REPORT, dump)
        key, value, base = _query(url)
        assert base.startswith("file://")
        assert base.endswith(f"/{VIEWER}/{REPORT_PAGE}")
        # Relative to the page, and with forward slashes whatever the OS uses,
        # so a copied project folder still opens.
        assert (key, value) == ("d", f"../{RESULTS}/20260720-101112/{DATA_JS}")
        # And the viewer came along with the URL.
        assert (sim / VIEWER / REPORT_PAGE).is_file()


def test_reading_a_result_never_installs_the_viewer():
    """A board that has only ever been run from the command line has no pages
    in it, and reading a run back must not put three quarters of a megabyte of
    them there for a reader that is not coming: the numbers are the answer on
    that side (the bare JSON every ``run start`` writes). So the link is
    offered where the window already installed a viewer, and is simply absent
    where it did not."""
    with tempfile.TemporaryDirectory() as td:
        sim = pathlib.Path(td)
        dump = sim / RESULTS / "20260720-101112" / DATA_JS
        dump.parent.mkdir(parents=True)
        dump.write_text("window.FDTD={s:{}};", encoding="utf-8")
        assert results.read(str(sim), str(dump))["viewer_url"] is None
        assert not (sim / VIEWER).exists()
        # ...and once a window has opened a result on this board, it is there.
        simulate.install_viewer(sim)
        assert results.read(str(sim), str(dump))["viewer_url"]


def test_viewer_url_points_a_page_at_a_whole_scans_manifest():
    with tempfile.TemporaryDirectory() as td:
        sim = pathlib.Path(td)
        manifest = sim / WIZARD / "lmonopole" / "scan_grid.js"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("window.FDTD_SCAN={};", encoding="utf-8")
        url = simulate.viewer_url(sim, simulate.GRID, manifest, simulate.SCAN)
        key, value, base = _query(url)
        assert base.endswith(f"/{VIEWER}/grid.html")
        assert (key, value) == ("scan", f"../{WIZARD}/lmonopole/scan_grid.js")


# --------------------------------------------------------------------------- #
# a candidate folder of a designer's pass
# --------------------------------------------------------------------------- #
def test_a_candidate_folder_is_emptied_of_the_last_passs_dumps():
    """A pass re-runs into the same folders, and one that writes fewer files
    than the last must not leave the difference standing as its own: a grid
    pass would otherwise offer the previous solve's report beside a lattice
    meshed from geometry that report knows nothing about."""
    with tempfile.TemporaryDirectory() as td:
        cand = pathlib.Path(td) / "cand-01"
        cand.mkdir()
        _write_dumps(cand, report="window.FDTD={s:{}};", grid="window.FDTD={s:{}};")
        (cand / simulate.JSON_DUMPS[simulate.REPORT]).write_text("{}", encoding="utf-8")
        # ...and what the pass itself put there, which is not a result.
        (cand / "pcb.yaml").write_text("copper: []", encoding="utf-8")

        assert passfolder.prepare_run_dir(cand) == cand
        assert not list(cand.glob("*.js"))
        assert not list(cand.glob("*.json"))
        assert (cand / "pcb.yaml").is_file()


def test_candidate_folders_are_named_the_same_way_by_every_flow():
    """One naming, so a pass folder reads the same whichever product wrote it
    -- and so the next pass runs into the same folders instead of leaving the
    last one's beside its own."""
    assert passfolder.candidate_dir("/w", 7).name == "cand-07"
    assert passfolder.candidate_dir("/w", 0, "refine").name == "cand-refine"


def test_each_pass_is_kept_under_its_own_stamp():
    """A pass is archived the way a run is: the next one cannot overwrite it,
    and both are there to read afterwards, newest first."""
    with tempfile.TemporaryDirectory() as td:
        design = pathlib.Path(td) / "wizard" / "branchline"
        for stamp in ("20260901-090000", "20260917-101500"):
            work = passfolder.new_pass(design, stamp)
            cand = passfolder.prepare_run_dir(passfolder.candidate_dir(work, 1))
            _write_dumps(cand, grid="window.FDTD={s:{}};")
        assert [s for s, _p in passfolder.passes_in(design)] == [
            "20260917-101500",
            "20260901-090000",
        ]
        assert passfolder.latest_pass(design).name == "20260917-101500"
        assert passfolder.when(passfolder.latest_pass(design)) == "2026-09-17 10:15:00"


def test_a_folder_with_nothing_in_it_is_not_a_pass():
    """An interrupted pass that never wrote a run or a record has nothing to
    show, and offering it would be offering an empty page."""
    with tempfile.TemporaryDirectory() as td:
        design = pathlib.Path(td) / "wizard" / "patch"
        passfolder.new_pass(design, "20260917-101500")
        assert passfolder.passes_in(design) == []
        assert passfolder.latest_pass(design) is None


def test_preparing_a_candidate_folder_makes_it():
    with tempfile.TemporaryDirectory() as td:
        cand = pathlib.Path(td) / "wizard" / "patch" / "cand-07"
        assert passfolder.prepare_run_dir(cand).is_dir()


def test_this_runs_touchstone_files_travel_with_the_report():
    """``output_snp`` writes .sNp beside the dump; the solver never deletes an
    earlier run's, so only those at least as new as the dump are archived."""
    import os

    with tempfile.TemporaryDirectory() as td:
        run = pathlib.Path(td)
        stale = run / "scattering.s4p"
        stale.write_text("! old", encoding="utf-8")
        os.utime(stale, (1, 1))
        _write_dumps(run, report="window.FDTD={s:{}};")
        (run / "scattering.s2p").write_text("! new", encoding="utf-8")
        (run / "notes.sip").write_text("", encoding="utf-8")  # not Touchstone
        assert [p.name for p in simulate.touchstone_files(run)] == ["scattering.s2p"]
        archived = pathlib.Path(
            simulate.archive_dump(str(run), simulate.REPORT, "20260720-101112")
        )
        kept = sorted(p.name for p in archived.parent.iterdir())
        assert "scattering.s2p" in kept and "scattering.s4p" not in kept


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok {name}")
