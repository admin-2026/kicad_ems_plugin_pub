"""The Simulate page's Beam box (gui/sections/beam.py), on the wx stand-in.

Three states off the Ports box -- hidden at one port, greyed below two driven
ports, live from two -- and keys written only while live, so a new user's page
writes what it always did (test_simulate_golden.py) and a control nobody can
change never decides a run.

    python3 tests/test_beam_section.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402
from test_shared_form import _window  # noqa: E402  (the real window, stubbed)

beams = load("beams")
MODE_TEXT = load("gui.sections.beam").MODE_TEXT


def _page():
    return _window().simulate


def _shown(page):
    return page.beam._body.IsShown(page.beam._box)


def _own(page):
    params = {}
    page.contribute(params)
    return params


def _drive(page, n, on):
    row = page.feed.rows[n - 1]
    row.drive.SetValue(on)
    row.drive.fire("EVT_CHECKBOX")


def _type(ctrl, text):
    ctrl.ChangeValue(text)


def test_one_port_hides_it_and_it_writes_nothing():
    page = _page()
    assert not _shown(page)
    assert not set(beams.KEYS) & set(_own(page))
    assert not set(beams.KEYS) & set(page.settings_snapshot())


def test_add_a_port_shows_it_live():
    page = _page()
    page.feed.add_port()
    assert _shown(page) and page.beam.live()
    assert not getattr(page.beam._reason, "shown", True)
    assert _own(page)[beams.MODE_KEY] == beams.NONE


def test_one_driven_port_greys_it_with_the_reason_and_drops_its_keys():
    page = _page()
    page.feed.add_port()
    _drive(page, 2, False)
    assert _shown(page) and not page.beam.live()
    assert page.beam._reason.shown
    assert page.beam.modes[beams.STEER].enabled is False
    assert not set(beams.KEYS) & set(_own(page))
    _drive(page, 2, True)
    assert page.beam.live() and page.beam.modes[beams.STEER].enabled


def test_the_mode_shows_its_rows_and_scan_writes_a_range():
    page = _page()
    page.feed.add_port()
    beam = page.beam
    beam.set_mode(beams.STEER)
    assert page.beam._box.IsShown(beam._steer)
    assert not beam.phases[0].shown
    _type(beam.theta, "-30")
    _type(beam.phi, "90")
    theta = beam.scans[beams.THETA_KEY]
    theta.tick.SetValue(True)
    theta.tick.fire("EVT_CHECKBOX")
    _type(theta.step, "15")
    _type(theta.to, "30")
    assert _own(page)[beams.THETA_KEY] == "-30:15:30"
    beam.set_mode(beams.WEIGHTS)
    assert beam.phases[0].shown and beam.phases[1].shown
    assert not beam.phases[2].shown  # past the count
    assert not page.beam._box.IsShown(beam._steer)


def _tick(scan):
    scan.tick.SetValue(True)
    scan.tick.fire("EVT_CHECKBOX")


def test_a_ticked_scan_leaves_with_steer():
    # Its boxes were windows shown inside a hidden row: under Off they stood
    # alone, "[ ] ° step [ ]", saying nothing of what they were.
    page = _page()
    page.feed.add_port()
    beam = page.beam
    beam.set_mode(beams.STEER)
    for scan in beam.scans.values():
        _tick(scan)
        assert all(part.shown for part in scan.parts)
    for mode in (beams.NONE, beams.WEIGHTS):
        beam.set_mode(mode)
        for scan in beam.scans.values():
            assert not any(part.shown for part in scan.parts)
        assert not beam._count.shown


def test_each_scan_says_it_starts_at_the_angle_typed():
    page = _page()
    page.feed.add_port()
    beam = page.beam
    beam.set_mode(beams.STEER)
    theta, phi = beam.scans[beams.THETA_KEY], beam.scans[beams.PHI_KEY]
    assert theta._from.GetLabel() == "from θ (above) to"
    beam.theta.type("-30")
    beam.phi.type("0")
    assert theta._from.GetLabel() == "from -30° to"
    assert phi._from.GetLabel() == "from 0° to"


def test_phi_scans_too_and_both_make_every_pair():
    page = _page()
    page.feed.add_port()
    beam = page.beam
    beam.set_mode(beams.STEER)
    theta, phi = beam.scans[beams.THETA_KEY], beam.scans[beams.PHI_KEY]
    beam.theta.type("30")
    beam.phi.type("0")
    _tick(phi)
    phi.step.type("45")
    phi.to.type("315")
    assert _own(page)[beams.PHI_KEY] == "0:45:315"
    assert beam._count.shown and beam._count.GetLabel() == "8 beams"
    _tick(theta)
    theta.step.type("10")
    theta.to.type("50")
    assert beam._count.GetLabel() == "24 beams, one per θ, φ pair"
    phi.to.type("-1")  # runs down: the run names it, the count says nothing
    assert beam._count.GetLabel() == ""
    snap = page.settings_snapshot()
    back = _page()
    back.settings_restore(snap)
    assert back.settings_snapshot() == snap
    assert back.beam.scans[beams.PHI_KEY].tick.GetValue()


def test_the_picture_and_the_words_follow_the_mode():
    page = _page()
    page.feed.add_port()
    beam = page.beam
    for mode in beams.MODES:
        beam.set_mode(mode)
        assert beam._pictures[mode] is not None  # the drawing is bundled
        assert beam._picture.GetBitmap() is beam._pictures[mode]
        assert beam._mode_text.GetLabel() == MODE_TEXT[mode]
        assert beam._cells_text.shown == (mode != beams.NONE)


def test_a_fold_keeps_the_beam():
    page = _page()
    page.feed.add_port()
    page.beam.set_mode(beams.WEIGHTS)
    _type(page.beam.amplitudes[1], "0.5")
    page.feed.count_slider.adjust(0)  # back to one port
    assert not _shown(page) and not set(beams.KEYS) & set(_own(page))
    page.feed.add_port()
    own = _own(page)
    assert own[beams.MODE_KEY] == beams.WEIGHTS
    assert own[beams.AMPLITUDE_KEY] == "1 0.5"


def test_a_receiving_port_is_greyed_and_written_0():
    page = _page()
    page.feed.add_port()
    page.feed.count_slider.adjust(2)  # three ports
    _drive(page, 2, False)
    beam = page.beam
    beam.set_mode(beams.WEIGHTS)
    for cell, text in zip(beam.phases, ("0", "45", "-90")):
        _type(cell, text)
    assert beam.amplitudes[1].enabled is False and beam.amplitudes[0].enabled
    own = _own(page)
    assert (own[beams.AMPLITUDE_KEY], own[beams.PHASE_KEY]) == ("1 0 1", "0 0 -90")


def test_the_snapshot_round_trips():
    page = _page()
    page.feed.add_port()
    page.beam.set_mode(beams.STEER)
    _type(page.beam.theta, "20")
    _type(page.beam.phi, "0")
    _type(page.beam.amplitudes[0], "0.7")
    snap = page.settings_snapshot()
    back = _page()
    back.settings_restore(snap)
    assert back.settings_snapshot() == snap
    assert back.beam.mode() == beams.STEER


def test_a_blank_phase_is_written_blank_so_the_run_names_it():
    page = _page()
    page.feed.add_port()
    page.beam.set_mode(beams.WEIGHTS)
    _type(page.beam.phases[0], "0")
    assert _own(page)[beams.PHASE_KEY] == ""


def test_ten_ports_wrap_to_a_second_line_and_write_ten_cells():
    page = _page()
    page.feed.add_port()
    page.feed.count_slider.adjust(9)  # ten ports
    beam = page.beam
    beam.set_mode(beams.WEIGHTS)
    shown = [first for first, *labels in beam.lines if labels[1].shown]
    assert shown == [1, 9]
    assert beam.phases[9].shown and not beam.phases[10].shown
    for n, cell in enumerate(beam.phases[:10]):
        _type(cell, str(10 * n))
    own = _own(page)
    assert own[beams.PHASE_KEY] == " ".join(str(10 * n) for n in range(10))
    assert own["driven_ports"] == ""  # every port: blank, not ten numbers


def test_the_ceiling_is_64_ports():
    page = _page()
    page.feed.add_port()
    page.feed.count_slider.adjust(63)
    assert page.feed.portset.count == 64
    assert len(page.beam.amplitudes) == 64 and len(page.beam.lines) == 8


if __name__ == "__main__":
    run_module_tests(globals())
