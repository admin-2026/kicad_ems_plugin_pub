"""The antenna's own GUI scenarios, run inside KiCad by kicad_driver.py (see
emkit's scenarios.py for the shape: a generator over the driver's ``UI``)."""

import json
import os
import pathlib
import subprocess


def _artifact(name):
    return pathlib.Path(os.environ["EMKIT_E2E_RESULT"]).with_name(name)


def _shot(name):
    subprocess.run(
        ["import", "-window", "root", str(_artifact(name))], capture_output=True
    )


def _state(page):
    feed, beam = page.feed, page.beam
    return {
        "folded": feed.folded(),
        "title": feed._box.heading.GetLabel(),
        "slider": feed._box.IsShown(feed._count_row),
        "add": feed._box.IsShown(feed._add_row),
        "rows": [row.n for row in feed.rows if feed._list.IsShown(row.sizer)],
        "beam_shown": beam._body.IsShown(beam._box),
        "beam_live": beam.live(),
        "settings": page.settings_snapshot(),
    }


def _count(page, n):
    page.feed._count_changed(n)


def fold_and_unfold(ui):
    """The Simulate page as a new user meets it, then Add a port, four ports
    with a steered scan, and the count back to one: the state and a
    screenshot after each, for the test to judge."""
    yield None
    page = ui.page()
    seen = {"new": _state(page)}
    _shot("array-1-new.png")
    page.feed.add_port()
    yield None
    seen["added"] = _state(page)
    _count(page, 4)
    page.beam.set_mode("steer")
    page.beam.theta.ChangeValue("-30")
    page.beam.phi.ChangeValue("90")
    theta, phi = page.beam.scans["beam_theta_deg"], page.beam.scans["beam_phi_deg"]
    theta.tick.SetValue(True)
    theta.step.ChangeValue("15")
    theta.to.ChangeValue("30")
    phi.tick.SetValue(True)  # and φ, for the screenshot: every θ, φ pair
    phi.step.ChangeValue("90")
    phi.to.ChangeValue("180")
    page.beam._sync_state()
    yield None
    seen["four"] = _state(page)
    _shot("array-2-four.png")
    at = page.scroll.CalcUnscrolledPosition(page.beam.modes["none"].GetPosition())
    unit = max(page.scroll.GetScrollPixelsPerUnit()[1], 1)
    page.scroll.Scroll(0, max(at.y - 80, 0) // unit)
    yield None
    _shot("array-2b-steer.png")
    # The other two modes, each drawn and said; the ticked scan stays behind.
    for mode in ("none", "weights"):
        page.beam.set_mode(mode)
        yield None
        seen[f"scan_on_screen_{mode}"] = any(
            part.IsShownOnScreen()
            for scan in page.beam.scans.values()
            for part in scan.parts
        )
        _shot(f"array-2c-{mode}.png")
    page.beam.set_mode("steer")
    phi.tick.SetValue(False)
    page.beam._sync_state()
    page.scroll.Scroll(0, 0)
    _count(page, 1)
    yield None
    seen["refolded"] = _state(page)
    _shot("array-3-refolded.png")
    _artifact("array.json").write_text(json.dumps(seen, indent=1), encoding="utf-8")


def simulate_a_pair(ui):
    """A one-port page on a board with two port markers: Add a port, Steer to
    θ 30° with φ scanned 0 to 90 -- by hand, the mouse and the keys -- Run
    simulation, and wait for the run to land. What the window wrote (its
    config) and what the solver made of the beams are kept for the test."""
    import time

    import pcbnew

    yield None
    page = ui.page()
    ui.click("+ Add a port")
    yield None
    beam = page.beam
    phi = beam.scans["beam_phi_deg"]
    yield from _press(page, beam.modes["steer"])
    yield from _key_in(page, beam.theta, "30")
    yield from _key_in(page, beam.phi, "0")
    yield from _press(page, phi.tick)
    yield from _key_in(page, phi.to, "90")
    yield from _key_in(page, phi.step, "90")
    seen = {"form": _state(page)}
    _shot("array-run-1-form.png")
    results = pathlib.Path(pcbnew.GetBoard().GetFileName()).parent / "simulation"
    since = time.time() - 1

    def landed():
        dumps = [
            p
            for p in results.glob("results/*/pcb_data.js")
            if p.stat().st_mtime > since
        ]
        idle = not list((results / "running").glob("*.json"))
        return dumps[0] if dumps and idle else None

    ui.click("Run simulation")
    yield ui.until(landed, timeout=900, what="the run to land")
    _shot("array-run-2-done.png")
    dump = landed()
    # The .js dump every run writes (the .json is output_json's): JS, not
    # JSON, so the beams are decoded from their own key on.
    text = dump.read_text(encoding="utf-8")
    beams, _ = json.JSONDecoder().raw_decode(text, text.index('"beams":') + 8)
    # The window writes its config beside the settings, not in the run.
    seen["config"] = (results / "pcb.yaml").read_text(encoding="utf-8")
    seen["beams"] = [
        {"steer": b.get("steer"), "sweep": sorted(b.get("sweep") or {})}
        for b in beams.get("list", [])
    ]
    _artifact("array-run.json").write_text(json.dumps(seen, indent=1), encoding="utf-8")


# --- by hand: the mouse and the keyboard, through X --------------------------
# What a user does, not what a test can shortcut: a real click lands on the
# GTK widget and wx makes its own event; typing goes key by key. The count
# box's wheel guard undoes any change no key or button accounts for, so a
# synthetic event could not drive it at all.


def _into_view(page, ctrl):
    """Scroll the form so ``ctrl`` sits a third of the way down."""
    at = page.scroll.CalcUnscrolledPosition(ctrl.GetPosition())
    unit = max(page.scroll.GetScrollPixelsPerUnit()[1], 1)
    view = page.scroll.GetClientSize().height
    page.scroll.Scroll(0, max(at.y - view // 3, 0) // unit)


def _press(page, ctrl):
    """A left click on ``ctrl``: on a radio or a tick, on its box."""
    import wx

    _into_view(page, ctrl)
    yield None
    rect = ctrl.GetScreenRect()
    x = rect.x + min(9, rect.width // 2)
    sim = wx.UIActionSimulator()
    sim.MouseMove(x, rect.y + rect.height // 2)
    yield None
    sim.MouseClick()
    yield None


def _key_in(page, ctrl, text, enter=False):
    """Click into ``ctrl``, clear it as a user does (End, then Backspace --
    GTK's spin button takes neither Ctrl+A nor a set selection) and type
    ``text`` -- then Enter, for a field that waits for it (the port count)."""
    import wx

    yield from _press(page, ctrl)
    sim = wx.UIActionSimulator()
    sim.Char(wx.WXK_END)
    for _ in range(8):
        sim.Char(wx.WXK_BACK)
    for char in text:
        sim.Char(ord(char))
    if enter:
        sim.Char(wx.WXK_RETURN)
    yield None


def _same(a, b):
    return a.ConvertToImage().GetData() == b.ConvertToImage().GetData()


def _beam(page):
    """What the Beam box shows a user, read off the screen's own widgets."""
    beam, feed = page.beam, page.feed
    mode = beam.mode()
    return {
        "count": feed.portset.count,
        "count_box": feed.count_box.GetValue(),
        "slider": feed.count_slider.stop,
        "mode": mode,
        "mode_text": beam._mode_text.GetLabel(),
        "picture": _same(beam._picture.GetBitmap(), beam._pictures[mode]),
        "steer": beam.theta.IsShownOnScreen(),
        "scans": {
            key: {"on": scan.to.IsShownOnScreen(), "from": scan._from.GetLabel()}
            for key, scan in beam.scans.items()
        },
        "beams": beam._count.GetLabel() if beam._count.IsShownOnScreen() else None,
        "reason": beam._reason.IsShownOnScreen(),
        "theta_live": beam.theta.IsEnabled(),
        "phases": [n for n, c in enumerate(beam.phases, 1) if c.IsShownOnScreen()],
        "settings": {
            k: v
            for k, v in page.settings_snapshot().items()
            if k.startswith("beam") or k in ("port_count", "driven_ports")
        },
    }


def beam_by_hand(ui):
    """The Beam box driven with the mouse and the keyboard: four ports typed
    into the count box (and Enter), Steer, θ and φ typed, both scans ticked
    and filled, a range typed backwards, one port's Drive unticked, then all
    but one, and back, Fixed weights
    with its phases typed -- then the window closed and opened again. What
    the box shows after each, and a screenshot, are kept for the test."""
    yield None
    page = ui.page()
    feed, beam = page.feed, page.beam
    theta, phi = beam.scans["beam_theta_deg"], beam.scans["beam_phi_deg"]
    seen = {}
    ui.click("+ Add a port")
    yield None
    yield from _key_in(page, feed.count_box, "4", enter=True)
    seen["four"] = _beam(page)
    seen["four"]["dialogs"] = [d.GetTitle() for d in ui.dialogs()]
    yield from _press(page, beam.modes["steer"])
    seen["steer"] = _beam(page)
    yield from _key_in(page, beam.theta, "-30")
    yield from _key_in(page, beam.phi, "0")
    yield from _press(page, theta.tick)
    yield from _key_in(page, theta.to, "30")
    yield from _key_in(page, theta.step, "15")
    seen["theta_scan"] = _beam(page)
    yield from _press(page, phi.tick)
    yield from _key_in(page, phi.to, "90")
    yield from _key_in(page, phi.step, "90")
    seen["both_scans"] = _beam(page)
    _shot("beam-1-scans.png")
    yield from _key_in(page, phi.to, "-90")
    seen["backwards"] = _beam(page)
    yield from _key_in(page, phi.to, "90")
    yield from _press(page, feed.rows[1].drive)
    seen["one_off"] = _beam(page)
    seen["one_off"]["amp2_live"] = beam.amplitudes[1].IsEnabled()
    for row in feed.rows[2:4]:
        yield from _press(page, row.drive)
    seen["one_driven"] = _beam(page)
    _shot("beam-2-one-driven.png")
    for row in feed.rows[1:4]:
        yield from _press(page, row.drive)
    yield from _press(page, beam.modes["weights"])
    for cell, text in zip(beam.phases, ("0", "-90", "-180", "-270")):
        yield from _key_in(page, cell, text)
    seen["weights"] = _beam(page)
    _shot("beam-3-weights.png")
    ui.window.Close()
    yield ui.until(lambda: not ui.open_windows(), timeout=10, what="the close")
    ui.toolbar()
    yield None
    page = next(p for p in ui.pages() if hasattr(p, "beam"))
    ui.tab(page.tab_label)
    yield None
    seen["reopened"] = _beam(page)
    _artifact("beam.json").write_text(json.dumps(seen, indent=1), encoding="utf-8")
