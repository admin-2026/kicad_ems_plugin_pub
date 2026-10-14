"""The Results box opens any run this board kept, and asks which per *kind*.

A board accumulates results -- one archived folder per solve, one folder of
candidates per designer pass -- and until these buttons listed them only the
last of each could be opened from the window. What is pinned here is what a
button offers and what it does with it:

  * **one of a kind opens straight away**, several ask. A dialog over a list of
    one is a click spent on nothing; a button that silently took the newest of
    six would be hiding the other five.
  * **the list is per kind, not per run.** The two sets differ -- a grid-only
    run leaves a lattice and no report -- so the report button offers the runs
    with a report and the grid button the runs with a grid, and neither ever
    offers a run it cannot open.
  * **a designer's list is one entry per pass**, not per candidate: a pass is
    what somebody is looking for, and stepping between its candidates is the
    viewer's own run switcher. So picking one opens its whole set where the
    page can browse one, and its winner's dump where it cannot.
  * **the auto-open after a pass never asks**: it is the pass that just
    finished being put on screen, so each view takes the run it would have
    taken without asking (the newest run, the newest pass).

wx is a stand-in (wx_stub) and so is the board, and the modal itself is the one
thing replaced by hand (``_ask``): what is asserted is which runs a button
would offer and which file it opens.

    python3 tests/test_run_picker.py   (or pytest)
"""

import contextlib
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: E402  (installs the stand-in wx and pcbnew)
from bare_package import CORE, load, run_module_tests  # noqa: E402
from bare_package import modules as _modules  # noqa: E402

wx = wx_stub.wx
# The stand-in pcbnew wx_stub just put in sys.modules -- reached the way the
# section reaches it, so patching ``GetBoard`` here is what the section sees.
pcbnew = sys.modules["pcbnew"]

results_section = load("emkit.gui.sections.results")
passfolder = load("emkit.sim.passfolder")
simulate = load("emkit.sim.simulate")

GRID, REPORT = simulate.GRID, simulate.REPORT
# The one pass the fixtures below run, as its stamp reads on an entry.
WHEN = "2026-09-17 10:15:00"
OLDER = "2026-09-01 09:00:00"


class _Viewers:
    """The page's viewer hub, as far as a Results box uses it."""

    def __init__(self):
        self.shown = []

    def present(self, slot, url, title):
        self.shown.append((slot, url, title))
        return True


class _Page:
    """The handful of things this section asks its page for."""

    def __init__(self):
        self.scroll = wx.Panel(None)
        self.viewers = _Viewers()
        self.sim = None  # the simulation folder, set by ``bench``

    def pass_dir(self, board):
        """Where this page's passes are kept: the box asks the page and
        nothing else, so no design is needed to answer (``_pass`` writes
        here)."""
        return self.sim / "passes"

    def register_wrap(self, _label):
        pass

    def _relayout_scroll(self):
        pass


class _Board:
    """A board is only ever a key into the folders below: where this one's
    results are is what the patched ``simulate`` answers."""


class _PassBox(results_section.PassResultsSection):
    """A designer's box, as one product configures one: the names, and which
    pages can browse a whole set."""

    _MISSING = "No {key} yet — run a sweep first."
    _VIEWS = (
        ("Show report", REPORT, "Candidate", "results"),
        ("Show grid", GRID, "Grids", "scan_grid"),
    )
    _MANIFESTS = (GRID,)


class _BothBox(_PassBox):
    """The other product's designer: both of its pages carry a switcher."""

    _MANIFESTS = (REPORT, GRID)


@contextlib.contextmanager
def bench(cls, answer=None):
    """A section of ``cls`` over an empty board, and the simulation folder its
    results live in.

    The modal is replaced with ``answer`` -- the index it returns, or None for
    a reader who cancelled -- and every ask is recorded on ``section.asked`` as
    the labels it was offered. The viewer URL is stubbed too (installing a real
    one would copy the shipped pages for the sake of a string), and everything
    patched here is put back: the whole suite shares this process."""
    saved = (
        pcbnew.GetBoard,
        simulate.output_dir,
        simulate.viewer_url,
    )
    with tempfile.TemporaryDirectory() as sim:
        sim = pathlib.Path(sim)
        pcbnew.GetBoard = lambda: _Board()
        simulate.output_dir = lambda board: sim
        simulate.viewer_url = lambda s, kind, target, what=simulate.DUMP: (
            f"{kind}.html?{what}={target}"
        )
        try:
            page = _Page()
            page.sim = sim
            section = cls(page, wx.BoxSizer(wx.VERTICAL))
            section.asked = []

            def ask(key, found, section=section):
                section.asked.append([run.label for run, _path in found])
                return answer

            section._ask = ask
            yield section, section.page, sim
        finally:
            (
                pcbnew.GetBoard,
                simulate.output_dir,
                simulate.viewer_url,
            ) = saved


def _archive(sim, stamp, *kinds):
    """A run of this board, archived as the solver's dumps under its stamp."""
    folder = simulate.run_results_dir(sim, stamp)
    folder.mkdir(parents=True, exist_ok=True)
    for kind in kinds:
        (folder / simulate.DUMPS[kind]).write_text("window.FDTD={s:{}};", "utf-8")
    return folder


def _pass(sim, *candidates, stamp="20260917-101500"):
    """A finished pass of this design, kept under its stamp the way a run is: a
    dump per candidate and the grid manifest naming them, exactly as a sweep
    leaves it."""
    work = passfolder.new_pass(sim / "passes", stamp)
    runs = []
    for i, (label, best, kinds) in enumerate(candidates, start=1):
        name = f"cand-{i:02d}"
        (work / name).mkdir(parents=True, exist_ok=True)
        for kind in kinds:
            (work / name / simulate.DUMPS[kind]).write_text("window.FDTD={};", "utf-8")
        runs.append({"dir": name, "label": label, "best": best, "error": None})
    passfolder.write_manifest(work, GRID, runs, "Sweep", "grids")
    return work


def _targets(page):
    """The file each viewer window was pointed at, in order."""
    return [
        pathlib.Path(url.split("=", 1)[-1]) for _slot, url, _title in page.viewers.shown
    ]


def _opened(page):
    """The file *name* each viewer window was pointed at: which kind of page,
    and dump or manifest."""
    return [path.name for path in _targets(page)]


# --------------------------------------------------------------------------- #
# the archived runs of a board
# --------------------------------------------------------------------------- #
def test_one_result_of_a_kind_opens_without_asking():
    with bench(results_section.RunResultsSection) as (section, page, sim):
        _archive(sim, "20260917-101500", REPORT, GRID)
        section.show(REPORT, "Simulation report", "results")
        assert section.asked == []
        assert _opened(page) == [simulate.DUMPS[REPORT]]


def test_several_are_offered_newest_first_and_the_pick_is_opened():
    with bench(results_section.RunResultsSection, answer=2) as (section, page, sim):
        oldest = _archive(sim, "20260901-090000", REPORT, GRID)
        _archive(sim, "20260917-101500", REPORT, GRID)
        _archive(sim, "20260910-120000", REPORT, GRID)
        section.show(REPORT, "Simulation report", "results")
        offered = section.asked[0]
        assert len(offered) == 3
        assert offered[0].startswith("2026-09-17 10:15")
        assert offered[-1].startswith("2026-09-01 09:00")
        # The third offer is the oldest run, and that is what opened.
        assert page.viewers.shown[0][1].endswith(simulate.DUMPS[REPORT])
        assert (oldest / simulate.DUMPS[REPORT]).is_file()


def test_each_button_offers_only_the_runs_that_hold_its_own_kind():
    """The counts differ: two of these three runs were meshed and not solved,
    so the grid button asks and the report button has one and just opens it."""
    with bench(results_section.RunResultsSection, answer=0) as (section, page, sim):
        _archive(sim, "20260901-090000", GRID)
        solved = _archive(sim, "20260910-120000", REPORT, GRID)
        _archive(sim, "20260917-101500", GRID)

        section.show(REPORT, "Simulation report", "results")
        assert section.asked == []  # one report: nothing to ask
        assert _opened(page) == [simulate.DUMPS[REPORT]]
        assert (solved / simulate.DUMPS[REPORT]).is_file()

        section.show(GRID, "Grid preview", "results")
        assert len(section.asked[0]) == 3  # every run has a lattice
        assert _opened(page)[-1] == simulate.DUMPS[GRID]


def test_a_kind_no_run_left_is_said_on_the_status_line():
    with bench(results_section.RunResultsSection) as (section, page, sim):
        _archive(sim, "20260917-101500", GRID)
        section.show(REPORT, "Simulation report", "results")
        assert section.asked == []
        assert not page.viewers.shown
        assert "No report yet" in section._status_label.GetLabel()


def test_each_wave_animation_is_an_entry_of_its_own_on_the_wave_page():
    """A run records one movie per recorded solve, so the animation button
    offers the files, each named for what it is a movie of."""
    with bench(results_section.RunResultsSection, answer=1) as (section, page, sim):
        _archive(sim, "20260901-090000", REPORT)
        run = _archive(sim, "20260917-101500", REPORT)
        for name in ("x_wave_p1.js", "x_wave_p3.js"):
            (run / name).write_text("window.FDTD={s:{}};", "utf-8")
        section.show(simulate.WAVE, "Wave animation", "results")
        offered = section.asked[0]
        assert [label.rsplit(" · ", 1)[-1] for label in offered] == ["port 1", "port 3"]
        _slot, url, _title = page.viewers.shown[0]
        assert url.startswith("wave.html?") and url.endswith("x_wave_p3.js")


def test_a_run_that_recorded_an_animation_opens_it_in_its_own_window():
    """Like the report, the animation is put on screen when the run lands --
    in a window of its own, so it does not replace the report."""
    run_section = load("emkit.gui.sections.run")
    viewers = load("emkit.gui.viewers")

    class Fake:
        def __init__(self, page):
            self.page = page

        log = score_report = _log_run_info = lambda self, *a: None

    with bench(results_section.RunResultsSection) as (section, page, sim):
        page.results = section
        for name in ("x_wave_p1.js", "x_wave_p2.js"):
            (sim / name).write_text("window.FDTD={s:{}};", "utf-8")
        (sim / simulate.DUMPS[REPORT]).write_text("window.FDTD={s:{}};", "utf-8")
        stamp = "20260917-101500"
        run_section.RunSection._on_outputs(Fake(page), str(sim), stamp, False)
        slots = [slot for slot, _url, _title in page.viewers.shown]
        assert slots == [viewers.RESULTS, viewers.WAVE]
        _slot, url, title = page.viewers.shown[1]
        assert url.startswith("wave.html?") and url.endswith("x_wave_p1.js")
        assert "port 1" in title


def test_a_run_that_recorded_no_animation_says_how_to_get_one():
    with bench(results_section.RunResultsSection) as (section, page, sim):
        _archive(sim, "20260917-101500", REPORT)
        section.show(simulate.WAVE, "Wave animation", "results")
        assert not page.viewers.shown
        assert "Record wave animation" in section._status_label.GetLabel()


def test_a_board_that_has_never_run_says_so():
    with bench(results_section.RunResultsSection) as (section, page, _sim):
        section.show(REPORT, "Simulation report", "results")
        assert not page.viewers.shown
        assert "run a simulation first" in section._status_label.GetLabel()


def test_cancelling_the_dialog_opens_nothing():
    with bench(results_section.RunResultsSection, answer=None) as (section, page, sim):
        _archive(sim, "20260901-090000", REPORT)
        _archive(sim, "20260917-101500", REPORT)
        section.show(REPORT, "Simulation report", "results")
        assert section.asked and not page.viewers.shown


def test_the_auto_open_takes_the_newest_run_without_asking():
    with bench(results_section.RunResultsSection) as (section, page, sim):
        _archive(sim, "20260901-090000", REPORT, GRID)
        newest = _archive(sim, "20260917-101500", REPORT, GRID)
        section.show_all()
        assert section.asked == []
        assert _opened(page) == [simulate.DUMPS[GRID], simulate.DUMPS[REPORT]]
        assert (newest / simulate.DUMPS[REPORT]).is_file()


# --------------------------------------------------------------------------- #
# a designer's pass
# --------------------------------------------------------------------------- #
def test_one_pass_opens_without_asking_as_the_whole_set():
    """The unit is the pass, not the candidate: one pass is one entry, so there
    is nothing to ask, and it opens on the page that steps through its
    candidates."""
    with bench(_PassBox) as (section, page, sim):
        _pass(sim, ("6 mm", False, (REPORT, GRID)), ("8 mm", True, (REPORT, GRID)))
        section.show(GRID, "Grids", "scan_grid")
        assert section.asked == []
        assert _opened(page) == [passfolder.MANIFEST_FILES[GRID]]


def test_a_page_with_no_run_switcher_opens_the_winning_candidate():
    """``scattering.html`` cannot browse a set, so the pass resolves to one
    run: the one it was won by, not the first it happened to try."""
    with bench(_PassBox) as (section, page, sim):
        _pass(sim, ("6 mm", False, (REPORT, GRID)), ("8 mm", True, (REPORT, GRID)))
        section.show(REPORT, "Candidate", "results")
        assert _opened(page) == [simulate.DUMPS[REPORT]]
        assert _targets(page)[0].parent.name == "cand-02"


def test_a_pass_whose_winner_was_never_solved_falls_back_to_one_that_was():
    with bench(_PassBox) as (section, page, sim):
        _pass(sim, ("6 mm", False, (REPORT, GRID)), ("8 mm", True, (GRID,)))
        section.show(REPORT, "Candidate", "results")
        assert _targets(page)[0].parent.name == "cand-01"


def test_a_pass_that_wrote_no_manifest_is_still_readable():
    """An older session's pass, or one cancelled before it could write its
    manifest: the folders are there, so the pass is still offered and still
    opens -- on a candidate, there being no set to point a page at."""
    with bench(_PassBox) as (section, page, sim):
        work = _pass(sim, ("6 mm", False, (REPORT, GRID)), ("8 mm", True, (GRID,)))
        (work / passfolder.MANIFEST_FILES[GRID]).unlink()
        simulate.gerber_dir(work).mkdir()  # the pass' own plot: not a run
        section.show(GRID, "Grids", "scan_grid")
        assert section.asked == []
        assert _opened(page) == [simulate.DUMPS[GRID]]


def test_a_pass_of_one_candidate_is_named_after_it():
    """Nothing to step through, so the entry says what the one run was rather
    than counting it."""
    with bench(_PassBox, answer=0) as (section, page, sim):
        _pass(sim, ("6 mm", True, (REPORT, GRID)))
        _pass(sim, ("7 mm", True, (REPORT, GRID)), stamp="20260901-090000")
        section.show(GRID, "Grids", "scan_grid")
        assert section.asked[0] == [f"{WHEN} · 6 mm", f"{OLDER} · 7 mm"]
        assert _opened(page) == [simulate.DUMPS[GRID]]


def test_the_auto_open_takes_the_whole_set_where_a_page_can_browse_one():
    """A pass is for reading its candidates against each other, so a view whose
    page has a run switcher opens over all of them. The report page here has
    none, so that one opens the winner's own dump."""
    with bench(_PassBox) as (section, page, sim):
        _pass(sim, ("6 mm", False, (REPORT, GRID)), ("8 mm", True, (REPORT, GRID)))
        section.show_all()
        assert section.asked == []
        assert _opened(page) == [
            passfolder.MANIFEST_FILES[GRID],
            simulate.DUMPS[REPORT],
        ]
        assert _targets(page)[-1].parent.name == "cand-02"


def test_a_flow_whose_pages_all_browse_opens_the_whole_set_in_both():
    with bench(_BothBox) as (section, page, sim):
        work = _pass(
            sim, ("6 mm", False, (REPORT, GRID)), ("8 mm", True, (REPORT, GRID))
        )
        passfolder.write_manifest(
            work,
            REPORT,
            [{"dir": "cand-01", "label": "6 mm", "best": False, "error": None}],
            "Scan",
            "report",
        )
        section.show_all()
        assert _opened(page) == [
            passfolder.MANIFEST_FILES[GRID],
            passfolder.MANIFEST_FILES[REPORT],
        ]


def test_a_grid_only_pass_has_no_reports_to_offer():
    with bench(_PassBox) as (section, page, sim):
        _pass(sim, ("6 mm", False, (GRID,)), ("8 mm", False, (GRID,)))
        section.show(REPORT, "Candidate", "results")
        assert not page.viewers.shown
        assert "run a sweep first" in section._status_label.GetLabel()
        # The grids are all there: the pass opens as the set of them.
        section.show(GRID, "Grids", "scan_grid")
        assert _opened(page) == [passfolder.MANIFEST_FILES[GRID]]


def test_a_grid_pass_over_a_solved_ones_folders_leaves_no_stale_reports():
    """The candidate dirs are re-used, so the reports of the sweep before are
    what a report button would find. A pass clears each folder as it re-runs
    into it (``passfolder.prepare_run_dir``), which is what makes "this folder
    holds what this pass produced" true -- and the auto-open then opens the
    grids alone, rather than the previous solve's report beside them."""
    with bench(_PassBox) as (section, page, sim):
        work = _pass(
            sim, ("6 mm", False, (REPORT, GRID)), ("8 mm", True, (REPORT, GRID))
        )
        # The grid pass, as the flow runs one: every candidate's folder prepared
        # again, and only a lattice written into it.
        for name in ("cand-01", "cand-02"):
            passfolder.prepare_run_dir(work / name)
            (work / name / simulate.DUMPS[GRID]).write_text("window.FDTD={};", "utf-8")

        section.show(REPORT, "Candidate", "results")
        assert not page.viewers.shown
        assert "run a sweep first" in section._status_label.GetLabel()
        section.show_all()
        assert _opened(page) == [passfolder.MANIFEST_FILES[GRID]]


def test_an_older_pass_is_offered_after_the_newest_one():
    """A pass is kept, not overwritten: last week's sweep is in the list under
    last week's date, below this morning's, each saying how much it holds."""
    with bench(_PassBox, answer=1) as (section, page, sim):
        old = _pass(
            sim,
            ("6 mm", True, (REPORT, GRID)),
            ("7 mm", False, (REPORT, GRID)),
            stamp="20260901-090000",
        )
        _pass(sim, ("8 mm", False, (REPORT, GRID)), ("9 mm", True, (REPORT, GRID)))
        section.show(REPORT, "Candidate", "results")
        assert section.asked[0] == [
            f"{WHEN} · 2 candidates",
            f"{OLDER} · 2 candidates",
        ]
        # The newest is what the button would have taken without asking...
        assert [run.best for run, _p in section.found(None, REPORT)] == [True, False]
        # ...and picking the older one opened that pass' own winner.
        assert _targets(page) == [old / "cand-01" / simulate.DUMPS[REPORT]]


def test_the_auto_open_after_a_pass_ignores_the_ones_before_it():
    with bench(_PassBox) as (section, page, sim):
        _pass(sim, ("6 mm", True, (REPORT, GRID)), stamp="20260901-090000")
        work = _pass(
            sim, ("7 mm", False, (REPORT, GRID)), ("9 mm", True, (REPORT, GRID))
        )
        section.show_all()
        assert section.asked == []
        # The newest pass' whole set, and its winner's report.
        assert _targets(page) == [
            work / passfolder.MANIFEST_FILES[GRID],
            work / "cand-02" / simulate.DUMPS[REPORT],
        ]


def test_the_auto_open_after_a_grid_pass_opens_no_older_pass_report():
    """The pass that just ran is kept under its own stamp, so the solve before
    it is still there with its reports -- and those describe candidates this
    pass re-meshed. The auto-open shows the grids alone."""
    with bench(_PassBox) as (section, page, sim):
        _pass(sim, ("6 mm", True, (REPORT, GRID)), stamp="20260901-090000")
        work = _pass(sim, ("7 mm", False, (GRID,)), ("9 mm", False, (GRID,)))
        section.show_all()
        assert _targets(page) == [work / passfolder.MANIFEST_FILES[GRID]]


def test_the_auto_open_after_a_grid_only_run_opens_no_older_report():
    with bench(results_section.RunResultsSection) as (section, page, sim):
        _archive(sim, "20260901-090000", REPORT, GRID)
        newest = _archive(sim, "20260917-101500", GRID)
        section.show_all()
        assert _targets(page) == [newest / simulate.DUMPS[GRID]]


def test_a_design_that_has_never_been_swept_says_so():
    with bench(_PassBox) as (section, page, _sim):
        section.show(GRID, "Grids", "scan_grid")
        assert not page.viewers.shown
        assert "run a sweep first" in section._status_label.GetLabel()


# --------------------------------------------------------------------------- #
# what this product's own boxes claim
# --------------------------------------------------------------------------- #
def _boxes():
    """Every Results box this product ships, found by walking its modules --
    so a product cannot add one that nobody checks."""
    found = []
    for dotted in sorted(_modules()):
        try:
            module = load(dotted)
        except Exception:  # noqa: BLE001 -- test_imports is where that is news
            continue
        for obj in vars(module).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, results_section.ResultsSection)
                and obj.__module__ == module.__name__
                and obj._VIEWS
            ):
                found.append(obj)
    assert found, "no Results box found: this test would be checking nothing"
    return found


def test_every_box_opens_pages_this_product_actually_writes():
    """A button's key is a kind of dump (``simulate.DUMPS``), which is what
    says both which file it opens and which page draws it -- or the wave
    animation, several files a run (``simulate.WAVE_GLOB``) on a page of its
    own."""
    for box in _boxes():
        for _label, key, _title, _slot in box._VIEWS:
            assert key in simulate.DUMPS or key == simulate.WAVE, (box.__name__, key)
            assert key in simulate.PAGES, (box.__name__, key)


def test_a_box_only_claims_whole_set_views_the_shipped_pages_can_browse():
    """The one thing a designer's box states about the viewer: which of its
    pages carries a run switcher, and so can be pointed at a manifest instead
    of a dump. Read off the shipped pages themselves -- a product claiming one
    that has none would draw a single run of the several it named, and the
    viewer is resynced from the simulator's tree, where a page could lose its
    switcher without this repository noticing."""
    for box in _boxes():
        for kind in getattr(box, "_MANIFESTS", ()):
            page = CORE / "viewer" / simulate.PAGES[kind]
            assert 'id="runswitch"' in page.read_text(encoding="utf-8"), (
                f"{box.__name__} offers the whole set on {page.name}, "
                "which has no run switcher"
            )


if __name__ == "__main__":
    run_module_tests(globals())
