"""``design`` -- the wizard's area marker and its footprint, driven by argv.

The board tier: a real ``.kicad_pcb``, a real pcbnew, and copper really placed
on it (kicad_board.fixture -- this skips where KiCad is absent rather than
passing quietly). What is under test is the one thing this verb does that no
other does, which is *write the board*: what lands on it, in which frame, and
the two refusals guarding the write.

    python3 tests/test_agent_design.py   (or pytest)
"""

import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import clirun  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from kicad_board import fixture, pcbnew  # noqa: E402

formparams = load("emkit.formparams")
placement = load("design.placement")
registry = load("design.registry")
scan_store = load("design.scan_store")
settings = load("emkit.settings")
simulate = load("emkit.sim.simulate")
passfolder = load("emkit.sim.passfolder")

# The fixture with an antenna area on it. It carries the marker as the plugin
# drew it *before* the marker was draggable, which is why `design area` is the
# first thing every case below does: converting one is that topic's job.
BOARD = "lmonopole_area"
DESIGN = registry.by_key("lmonopole")

# Where a marker goes on the bare fixture (``_bare_board``): the middle of its
# outline, which is what `design area` itself reports when it is not told
# where to draw one.
AT = ("--at", "124.5,100")

# The knobs the form has to carry for this design, in mm -- what `show`
# refuses without, and prints to be pasted in.
GEOMETRY = {
    placement.settings_key(DESIGN, "length"): "30.6",
    placement.settings_key(DESIGN, "width"): "1",
    placement.settings_key(DESIGN, "stem"): "12.2",
}


def _board(geometry=True):
    """The fixture somewhere writable, with a form beside it: a fresh one
    (what ``settings init`` writes) plus a frequency, since there is no
    default frequency for an antenna and the design is sized off it."""
    path = fixture(BOARD, into=tempfile.mkdtemp(prefix="agent_design_")).GetFileName()
    form = dict(formparams.starter(("F_Cu", "B_Cu"), 1), freq="2.45")
    if geometry:
        form.update(GEOMETRY)
    settings.save(os.path.join(os.path.dirname(path), "simulation"), form)
    return path


_run = clirun.payload


def _design(topic, path, *flags):
    return _run("design", topic, "--board", path, "--design", DESIGN.key, *flags)


def _placed(path):
    """The generated antenna footprints on the saved board -- what a placement
    is finally judged by, read back off the file rather than off the object
    that wrote it."""
    board = pcbnew().LoadBoard(path)
    return [
        fp
        for fp in board.GetFootprints()
        if str(fp.GetFPID().GetLibItemName()).startswith(DESIGN.footprint_prefix)
    ]


def test_the_area_topic_converts_a_marker_an_older_plugin_drew():
    """The fixture's marker is a v1 footprint. The window converts one on its
    board sync; a caller with no window has nowhere else to have it done, so
    this topic does it -- and leaves the board with the one marker it had,
    rather than adding a second."""
    path = _board()
    code, payload = _design("area", path)
    assert code == 0, payload
    assert payload["converted"] == 1 and not payload["skipped"]
    # ...and it decodes now, which is the whole point of converting it.
    area = placement.area_spec(pcbnew().LoadBoard(path))
    assert area["edge"] and len(area["area"]) == 4


def test_the_area_goes_where_it_is_told_and_nowhere_else():
    """The window drops a marker *beside* the board on purpose -- it stands
    out on a dense board, and the user drags it where it belongs. A caller
    with no mouse cannot take that up, and a marker left where nobody put it
    is an antenna simulated somewhere nobody chose. So the position is an
    input here, refused rather than guessed, and the refusal carries the one
    board fact nothing else on this surface reports: where the board is.
    """
    path = _bare_board(freq="2.44")
    code, payload = _run("design", "area", "--board", path, "--design", "patch")
    assert code == 1
    outline = _outline(path)
    for value in outline:  # the extents to aim inside, in the message
        assert f"{value:g}" in payload["error"]
    assert "--at " in payload["error"]
    assert not _markers(path), "a refused placement must draw nothing"

    code, payload = _run("design", "area", "--board", path, "--design", "patch", *AT)
    assert code == 0, payload
    assert payload["at_mm"] == [124.5, 100.0]
    assert payload["inside_outline"] is True
    assert payload["board_outline_mm"] == outline
    # The rectangle it reports is the rectangle on the board: the marker is
    # read back through the same decode every later topic uses.
    decoded = placement.area_spec(pcbnew().LoadBoard(path))
    assert [round(v, 3) for v in decoded["area"]] == payload["rect_mm"]


def test_replace_redraws_the_area_marker_arrow_and_all():
    """The shared --replace: the old marker -- its rectangle *and* its feed
    arrow footprint -- comes off, and exactly one decodable marker is left."""
    path = _bare_board(freq="2.44")
    flags = ("--design", "patch", *AT)
    assert _run("design", "area", "--board", path, *flags)[0] == 0
    code, payload = _run("design", "area", "--board", path, *flags)
    assert code == 1 and "--replace" in payload["error"]
    code, payload = _run("design", "area", "--board", path, *flags, "--replace")
    assert code == 0 and payload["replaced"] == 1, payload
    assert len(_markers(path)) == 1
    assert placement.area_spec(pcbnew().LoadBoard(path))["edge"]


def test_an_area_off_the_board_is_reported_and_still_drawn():
    """Judgement stays with the caller: reaching past the outline is legal
    (the window's own default drop does it) and simulable only after a drag,
    so it earns a line rather than a refusal."""
    path = _bare_board(freq="2.44")
    code, payload = _run(
        "design", "area", "--board", path, "--design", "patch", "--at", "180,80"
    )
    assert code == 0, payload
    assert payload["inside_outline"] is False
    assert len(_markers(path)) == 1  # drawn all the same
    verb = load("agent.design")
    assert "outside the board outline" in "\n".join(verb.lines(payload))


def test_the_feed_enters_from_the_edge_that_was_asked_for():
    """Which side the feed comes in from is which way the antenna runs, and
    the window's answer -- draw it on the bottom and drag the arrow round --
    is not one a caller without a mouse can take up.

    Read back through the decode rather than off the payload: the arrow is
    pinned by the same rule a dragged one is (``pin_feed``), so what this
    really asserts is that asking for an edge and dragging to it end in the
    same marker."""
    for edge in load("design.geometry").EDGES:
        path = _bare_board(freq="2.44")
        code, payload = _run(
            "design",
            "area",
            "--board",
            path,
            "--design",
            "patch",
            *AT,
            "--feed-edge",
            edge,
        )
        assert code == 0, payload
        assert payload["feed_edge"] == edge
        assert placement.area_spec(pcbnew().LoadBoard(path))["edge"] == edge


def test_a_side_fed_starter_is_turned_with_its_feed():
    """A design measures its starter as *along the feed edge* by *in front of
    it*, which is a width and a height only while the feed is horizontal. Left
    upright, a side-fed marker is the one shape the design cannot lie down in
    -- so the rectangle turns with the edge, and the proof is that the design
    fits in it.

    The L-monopole, because its starter is the least square of the four: a
    patch's is nearly square and would pass either way, which is exactly the
    kind of test that proves nothing.
    """
    upright, turned = _starter("bottom"), _starter("left")
    assert turned == [upright[1], upright[0]], (upright, turned)

    # ...and what that buys: the geometry the form describes fits the turned
    # rectangle. Handed the upright one instead (--width/--height are taken as
    # given), the same values do not.
    path = _bare_board(**GEOMETRY)
    assert _area(path, "--feed-edge", "left")[0] == 0
    assert _design("show", path)[0] == 0

    path = _bare_board(**GEOMETRY)
    assert (
        _area(
            path,
            "--feed-edge",
            "left",
            "--width",
            f"{upright[0]:g}",
            "--height",
            f"{upright[1]:g}",
        )[0]
        == 0
    )
    code, payload = _design("show", path)
    assert code == 1 and "does not fit" in payload["error"]


def _starter(edge):
    """The rectangle ``design area`` would draw for this design on that edge,
    as ``[w, h]``: drawn on a throwaway board and reported back."""
    code, payload = _area(_bare_board(**GEOMETRY), "--feed-edge", edge)
    assert code == 0, payload
    return payload["size_mm"]


def _area(path, *flags):
    """``design area`` for this file's design, at the spot the bare fixture is
    aimed at."""
    return _run("design", "area", "--board", path, "--design", DESIGN.key, *AT, *flags)


def _bare_board(**form):
    """The other fixture: a board with no area marker at all, so `design area`
    really draws one instead of converting the one that is there. ``form``
    adds to the starter beside it -- which design is drawn there is the
    caller's business, not the board's."""
    path = fixture(
        "patch_antenna", into=tempfile.mkdtemp(prefix="agent_area_")
    ).GetFileName()
    saved = dict(formparams.starter(("F_Cu", "B_Cu"), 1), freq="2.45")
    saved.update(form)
    settings.save(os.path.join(os.path.dirname(path), "simulation"), saved)
    return path


def _outline(path):
    """The board outline's bounding box in mm, as the verb reports it."""
    board = pcbnew().LoadBoard(path)
    box = board.GetBoardEdgesBoundingBox()
    return [
        round(pcbnew().ToMM(box.GetX()), 3),
        round(pcbnew().ToMM(box.GetY()), 3),
        round(pcbnew().ToMM(box.GetX() + box.GetWidth()), 3),
        round(pcbnew().ToMM(box.GetY() + box.GetHeight()), 3),
    ]


def _markers(path):
    """The area markers on the saved board."""
    area_marker = load("markers.area_marker")
    return area_marker.placed_markers(pcbnew().LoadBoard(path))


def test_a_form_with_no_geometry_is_refused_with_the_lines_to_paste():
    """No silent defaults: a knob nobody set is not filled in with the
    design's seed, it is *printed* as one. The lines have to be paste-ready --
    the form's parser reads everything after the colon as the value, so a unit
    written beside the number would come back as part of it."""
    path = _board(geometry=False)
    assert _design("area", path)[0] == 0
    code, payload = _design("show", path)
    assert code == 1
    for key in GEOMETRY:
        assert f"{key}: " in payload["error"]
    assert "# Track width (mm)" in payload["error"]  # the unit, on its own line

    # Paste-ready means it really parses. Appended to the form exactly as
    # printed, and read back through the same reader a run uses: the values
    # have to come back as numbers, not as a number with a comment stuck to
    # it. (Nothing strips an inline `#` -- that is why the unit is a line of
    # its own, and this is the assertion that holds it there.)
    form_path = settings.path(os.path.join(os.path.dirname(path), "simulation"))
    with open(form_path, "a", encoding="utf-8") as handle:
        handle.write("\n" + _pasted(payload["error"]) + "\n")
    form = settings.read(form_path)
    for param in DESIGN.params:
        assert float(form[placement.settings_key(DESIGN, param.key)]) > 0
    # ...and with them in, the same command answers.
    assert _design("show", path)[0] == 0


def test_one_paste_is_enough_for_a_design_that_needs_a_ground_plane():
    """The patch needs a copper layer named as well as its millimetres, and
    that is not one of its params -- so it used to be a *second* refusal after
    the first paste, which is a second round trip for a fact already known.
    One refusal, every missing line, and the next command answers."""
    path = _bare_board(freq="2.44")
    sim_dir = os.path.join(os.path.dirname(path), "simulation")
    area = _run("design", "area", "--board", path, "--design", "patch", *AT)
    assert area[0] == 0, area[1]

    code, payload = _run("design", "show", "--board", path, "--design", "patch")
    assert code == 1
    assert "ground layer" in payload["error"]
    with open(settings.path(sim_dir), "a", encoding="utf-8") as handle:
        handle.write("\n" + _pasted(payload["error"]) + "\n")
    code, payload = _run("design", "show", "--board", path, "--design", "patch")
    assert code == 0, payload
    assert payload["ground_layer"] == "B_Cu"


def _pasted(message):
    """The lines a refusal offered, as a caller would copy them: everything
    from the first key line on, unindented."""
    lines = str(message).splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("#"))
    return "\n".join(line.strip() for line in lines[first:])


def test_show_reads_and_place_writes_the_same_placement():
    """The two topics answer the same question; only one of them writes. So
    ``show`` is checked by what ``place`` then does -- a dry run that promised
    a footprint nobody could place would be worse than no dry run."""
    path = _board()
    assert _design("area", path)[0] == 0
    code, shown = _design("show", path)
    assert code == 0, shown
    assert shown["origin"]["from"] == "form"
    assert shown["origin"]["simulated"] is False  # nothing measured these
    assert shown["values_mm"]["length"] == 30.6
    assert not _placed(path)  # it read the board and left it alone

    code, placed = _design("place", path)
    assert code == 0, placed
    assert placed["footprint"] == shown["footprint"]
    assert os.path.isfile(placed["library"])  # the .kicad_mod, kept by the user
    # On the board, at the feed point the marker decodes to -- not at the
    # origin, which is where a footprint lands when nobody positions it.
    fps = _placed(path)
    assert len(fps) == 1
    # The id the answer gave names *this* footprint on the saved board, which
    # is the only thing that does: every generated antenna reads AE**, so a
    # caller that wants to find its placement again has this and nothing else.
    assert placed["footprint_id"] == str(fps[0].m_Uuid.AsString())
    at = fps[0].GetPosition()
    feed = shown["feed_point_mm"]
    assert (round(pcbnew().ToMM(at.x), 3), round(pcbnew().ToMM(at.y), 3)) == (
        feed[0],
        feed[1],
    )


def test_both_writing_topics_leave_one_port_marker_on_the_antennas_feed():
    """The end of the road for this surface: a board it has finished with is a
    board a run can start on.

    The area marker says where the antenna may go and the arrow says where the
    feed enters, and *neither is a port* -- that is a footprint of its own, and
    until the `port` verb existed the window was the only thing that placed
    one. So both writing topics place it, and the two of them together have to
    leave exactly **one**: a second marker is a run this flow refuses
    (feed_marker.single_marker), which would turn finishing the job into
    breaking it.

    `area` puts it on the area's own feed; `place` then moves it to the feed
    the geometry was actually solved to, which is the same point except near a
    corner, where the track's keepout slides it in.
    """
    path = _bare_board(**GEOMETRY)
    code, area = _design("area", path, *AT)
    assert code == 0, area
    assert _feed_markers(path) == [tuple(area["feed_point_mm"])]
    # It points into the area: --toward is on the far side of the rectangle.
    assert area["feed_toward_mm"][1] < area["feed_point_mm"][1]  # bottom edge
    # ...and the marker on the board points *there*, exactly. put_marker takes
    # two points and does the subtraction itself; handing it a direction made
    # it subtract the feed twice, which aimed the arrow 40 degrees off and had
    # the run silently simulate the whole board rotated to re-align it.
    assert _feed_aims(path) == [(0.0, -1.0)]

    code, placed = _design("place", path, "--allow-overlap")
    assert code == 0, placed
    marked = _feed_markers(path)
    assert marked == [tuple(placed["feed_point_mm"])]  # moved, not doubled
    # ...and it is the antenna's own feed, which is where its copper starts.
    at = _placed(path)[0].GetPosition()
    assert marked[0] == (
        round(pcbnew().ToMM(at.x), 3),
        round(pcbnew().ToMM(at.y), 3),
    )
    # Both markers on the board at once, each still readable as itself: the
    # area marker's own arrow is a different footprint from the port, so the
    # two co-exist rather than one being taken for the other.
    area_marker = load("markers.area_marker")
    assert len(area_marker.placed_markers(pcbnew().LoadBoard(path))) == 1

    assert _feed_aims(path) == [(0.0, -1.0)]  # still aimed into the area

    # The whole point of everything above: the run's port is no longer missing
    # -- and nothing else about it is worth a word either. A marker aimed by
    # this flow lines up with the area it placed, so the pre-flight's port
    # warning stays quiet as well.
    ids = [p.id for p in simulate.preflight(pcbnew().LoadBoard(path))]
    assert "ports" not in ids, ids
    assert "area-feed-aim" not in ids, ids


def test_a_mis_aimed_port_is_said_out_loud_instead_of_rotating_the_board():
    """The pre-flight's other half of the same story.

    A port marker is placed by its own hand and can disagree with the area
    under it, and the way that goes wrong is quiet: the solver drives the point
    and infers the trace, and a feed running off a grid axis has the *whole
    board* simulated rotated onto it. The run then finishes, reports, and is
    answering for a board nobody drew -- which is exactly how a marker aimed 40
    degrees out got as far as a set of numbers. The warning is that the marker
    no longer matches the area it sits on; the rotation itself is the run's own
    to report.
    """
    path = _bare_board(**GEOMETRY)
    assert _design("area", path, *AT)[0] == 0
    feed = _feed_markers(path)[0]

    # The same marker, re-aimed across the area instead of into it (the `port`
    # verb takes two points, so this is what a caller naming the wrong second
    # point gets).
    code, payload = _run(
        "port",
        "--board",
        path,
        "--at",
        f"{feed[0]},{feed[1]}",
        "--toward",
        f"{feed[0] + 10},{feed[1] - 12}",
    )
    assert code == 0, payload
    problems = {
        p.id: p for p in simulate.preflight(pcbnew().LoadBoard(path)) if p.id != "ports"
    }
    assert "area-feed-aim" in problems, sorted(problems)
    # A warning, not a blocker: an angled antenna is a board somebody meant.
    # What the run may not do is say nothing.
    assert {p.severity for p in problems.values()} == {"warn"}

    # ...and aiming it straight in clears it, which is the fix the report
    # arrived with.
    assert (
        _run(
            "port",
            "--board",
            path,
            "--at",
            f"{feed[0]},{feed[1]}",
            "--toward",
            f"{feed[0]},{feed[1] - 20}",
        )[0]
        == 0
    )
    ids = [p.id for p in simulate.preflight(pcbnew().LoadBoard(path))]
    assert "area-feed-aim" not in ids, ids


def test_feed_frac_puts_the_feed_where_it_is_asked_and_says_where_it_went():
    """``--feed-frac`` is the other half of ``--at``: the rectangle's place on
    the board, and the feed's place on the rectangle.

    Reported as *placed* rather than as asked, because the arrow is slid clear
    of the corners -- a caller who asked for 0 and was told 0 would be holding
    a coordinate the board does not agree with."""
    path = _bare_board(**GEOMETRY)
    code, middle = _design("area", path, *AT, "--feed-frac", "0.5")
    assert code == 0, middle
    assert middle["feed_frac"] == middle["asked_feed_frac"] == 0.5
    x0, _y0, x1, _y1 = middle["rect_mm"]
    assert middle["feed_point_mm"][0] == round((x0 + x1) / 2, 3)

    # ...and at the corner, where the clamp is the answer.
    path = _bare_board(**GEOMETRY)
    code, corner = _design("area", path, *AT, "--feed-frac", "0")
    assert code == 0, corner
    assert corner["asked_feed_frac"] == 0.0
    assert corner["feed_frac"] > 0.0
    assert corner["feed_point_mm"][0] > corner["rect_mm"][0]


def _feed_aims(path):
    """Every port marker's direction on the saved board as a ``(dx, dy)`` unit
    vector in KiCad's own frame (the decode negates Y, so it comes back)."""
    feed_marker = load("emkit.markers.feed_marker")
    return [
        (round(m["dir_x"], 3) + 0.0, round(-m["dir_y"], 3) + 0.0)
        for m in feed_marker.find_markers(pcbnew().LoadBoard(path))
    ]


def _feed_markers(path):
    """Every port marker on the saved board as ``(x, y)`` KiCad mm -- read
    back off the file, in the frame every answer here prints (the decode is in
    the runner's gerber frame, which negates Y)."""
    feed_marker = load("emkit.markers.feed_marker")
    return [
        (m["x_mm"], -m["y_mm"])
        for m in feed_marker.find_markers(pcbnew().LoadBoard(path))
    ]


def test_a_board_kicad_has_open_is_refused_by_name():
    """The write this verb does is the one thing no other verb here does, and
    a board open in KiCad is the way to lose it: the editor holds its own copy
    and overwrites the file on its next save. KiCad says so by leaving a lock
    beside the board."""
    path = _board()
    assert _design("area", path)[0] == 0
    folder, name = os.path.split(path)
    lock = os.path.join(folder, "~" + os.path.splitext(name)[0] + ".lck")
    with open(lock, "w", encoding="utf-8") as handle:
        handle.write("held")

    code, payload = _design("place", path)
    assert code == 1 and "open" in payload["error"]
    assert not _placed(path)  # refused before anything was written

    code, payload = _design("place", path, "--allow-open")
    assert code == 0, payload
    assert len(_placed(path)) == 1


def test_a_scan_this_board_saved_is_what_gets_placed():
    """A finished scan beats the form: its rows were measured, the form's
    numbers were typed. And a scanned candidate is placed in the area *that
    scan* was run in -- the marker may have been dragged since, and the
    geometry that was measured belongs to the frame it was measured in."""
    path = _board()
    assert _design("area", path)[0] == 0
    board = pcbnew().LoadBoard(path)
    spec = placement.context(
        placement.area_spec(board), DESIGN, 2.45, "F_Cu", "", _target()
    )
    # A scan's own frame, deliberately not the marker's: a candidate placed
    # from it lands where that scan ran, which is what the payload has to say.
    scanned = dict(spec, design=DESIGN.key, area=(101.0, 60.0, 147.0, 80.0))
    row = {
        "values": {"length": 28.0, "width": 1.0, "stem": 11.0},
        "geom": {},
        "error": None,
        "f_res_ghz": 2.44,
        "s11_db": -18.0,
        "bw_mhz": 90.0,
    }
    scan_store.save(_new_pass(board), [row], scanned)

    code, payload = _design("place", path)
    assert code == 0, payload
    assert payload["origin"]["from"] == "scan" and payload["origin"]["simulated"]
    assert payload["origin"]["measured"]["s11_db"] == -18.0
    assert payload["values_mm"]["length"] == 28.0  # the scan's, not the form's
    assert payload["area"]["rect_mm"] == [101.0, 60.0, 147.0, 80.0]

    # ...and --from form still places what the form describes.
    path = _board()
    assert _design("area", path)[0] == 0
    scan_store.save(_new_pass(pcbnew().LoadBoard(path)), [row], scanned)
    code, payload = _design("place", path, "--from", "form")
    assert code == 0, payload
    assert payload["values_mm"]["length"] == 30.6


def _new_pass(board):
    """A folder for a scan of this board, kept under its stamp the way the
    window's scan keeps one (``passfolder.new_pass``)."""
    return passfolder.new_pass(simulate.scan_dir(board, DESIGN.key))


def _target():
    """The design target the fixture's form carries, through the one place a
    target ever comes from."""
    runjob = load("runjob")
    return runjob.form_target({"app": "Custom…", "freq": "2.45"})


def test_every_answer_renders():
    """``--json`` skips the renderer entirely, so a payload it cannot render
    is a failure nobody meets until the day somebody leaves the flag off."""
    path = _board()
    verb = load("agent.design")
    for topic, flags in (("area", ()), ("show", ()), ("place", ("--dry-run",))):
        code, payload = _design(topic, path, *flags)
        assert code == 0, payload
        assert "\n".join(verb.lines(payload))


if __name__ == "__main__":
    run_module_tests(globals())
