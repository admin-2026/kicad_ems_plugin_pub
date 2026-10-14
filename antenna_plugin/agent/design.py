"""``design`` -- lay an antenna out in the marked area, and put it on the board.

The window's wizard in three topics, with the sweep left out of it:

    ``show``    what would be placed, where its numbers come from, and what
                the copper would land on. Reads; writes nothing
    ``area``    drop an area marker for a design -- the rectangle the antenna
                may live in and the edge the feed enters from. A headless
                caller has no other way to get one onto a board, and every
                other topic starts from it
    ``place``   solve the geometry, write the ``.kicad_mod`` and put it on the
                board at its feed point

**Where the numbers come from.** The geometry knobs are the settings file's --
the same ``scan.<design>.<knob>`` lines the window saves, in mm -- so this
surface invents no vocabulary of its own and a form means one thing whoever
read it (``design/placement.py``). The design *target* is the form's too, and
with it the frequency every relative dimension is a multiple of.

**And a scan's numbers beat the form's.** A finished scan saves its ranked
rows beside the runs it measured (``design/scan_store.py``), so a board that
has been scanned -- here or in the window -- places its *measured* winner by
default, in the area that scan was run in. ``--from form`` places the form's
own geometry instead, which nothing has simulated: the payload says which, in
so many words, because the copper is identical either way and nothing on the
board says which of the two it is.

**Removing one is KiCad's job, and the id is the handle.** ``place`` answers
with the placed footprint's uuid (``footprint_id``, the ``Id:`` line), and that
is what finds it again: every generated antenna is named for its design and
carries the reference ``AE**``, so on a board that has held two of them the
name and the designator identify neither. Keep the id and the delete is
mechanical -- ``grep -n <id> <board.kicad_pcb>`` lands inside the
``(footprint ...)`` block that is the antenna, and dropping that block (or
selecting the footprint at the feed point ``place`` printed, in the board
editor) leaves a board ready to be placed on again. The area and port markers
are separate footprints and stay; the next ``place`` moves the port onto the
new feed. Placing over an antenna that is still there is refused as the overlap
it is -- and that refusal reports coordinates, not the thing in the way, which
is the other reason to keep the id.

For a sweep, copy the pristine board once per candidate instead of replacing in
place: a run writes beside its board file, so a copy per variant is what lets
them be compared -- and run at the same time (``guide``).

**``area`` and ``place`` write the .kicad_pcb**, as every verb ``guide``
lists as a board writer does (``WRITES``; ``kicad.save_board``). Two things
follow, and both are here rather than left to the
caller: a board KiCad has open is refused by name (KiCad would overwrite the
placement with what is in its editor the next time it saves), and the copper
is checked against what is already inside the area before it lands -- the
window asks the user about an overlap, and a command line has nobody to ask,
so it refuses and names the flag that overrides it.
"""

import os

from ..design import footprints, geometry, placement, registry, wizard_scan
from ..emkit.agent import areaverb, designverb, kicad
from ..emkit.agent.verbs import port as port_verb
from ..emkit.markers import markergeom

# The topics that save the board (``verbs.board_writers``).
WRITES = ("area", "place")

NAME = "design"
HELP = "Lay an antenna out in the area marker and place it on the board"

# The two halves of `design area`'s refusals that name this flow's drawing
# rather than a rectangle: why an antenna's area belongs where it belongs, and
# how the one already on the board is edited (areaverb.centre / areaverb.place).
_BELONGS = (
    "An antenna belongs where the board has copper-free room for it, usually "
    "at an\nedge beside the ground pour — which is a thing to decide from the "
    "board, not\nfrom the middle of it."
)
_EDITING = (
    "Drag the one that is there (its rectangle and its feed arrow are both board items)"
)


# --------------------------------------------------------------------------- #
# The parser
# --------------------------------------------------------------------------- #
def _common(parser):
    """What every topic takes: a board, a design, and the form to read them
    with. The form records no design here, so ``--design`` is required."""
    designverb.add_args(parser, registry.DESIGNS)


def _writes(parser):
    """The flag a topic that saves the board offers."""
    kicad.add_allow_open_arg(parser)


def _show_args(parser):
    _common(parser)
    _source_arg(parser)


def _area_args(parser):
    _common(parser)
    _writes(parser)
    # The rectangle's own flags, and one per knob the topologies declare their
    # markers take -- which is where --feed-edge and --feed-frac come from, rather
    # than from a list here that only the antenna marker's shape justifies.
    areaverb.add_args(parser, registry.DESIGNS)


def _place_args(parser):
    _common(parser)
    _source_arg(parser)
    _writes(parser)
    parser.add_argument(
        "--allow-overlap",
        action="store_true",
        help="Place even though the antenna lands on copper already inside "
        "the area (the window asks; this answers yes)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Say what would be placed and write nothing",
    )


def _source_arg(parser):
    parser.add_argument(
        "--from",
        dest="source",
        choices=("auto", "scan", "form"),
        default="auto",
        help="Whose geometry: the saved scan's best candidate, the form's own "
        "knobs, or (the default) the scan when there is one",
    )


# The wizard's steps, in the order they are taken. Each topic's description is
# its own manual -- `design place --help` is about placing, and start's flags
# mean nothing to it.
_TOPICS = (
    (
        "show",
        "What would be placed, and where its numbers come from",
        """The placement, worked out and not made.

Everything `place` would do: the decoded area marker, the geometry the knobs
come to inside it, the footprint it would be written as, and what its copper
would land on. It writes nothing, so it is the cheap way to find out that the
form is incomplete, that the marker is too small for the design, or that the
board has a scan whose measured winner is already waiting to be placed.""",
        _show_args,
    ),
    (
        "area",
        "Drop an area marker on the board for a design",
        """The rectangle the antenna may live in, and the edge its feed enters from.

Centred on --at, sized from the design's own starting geometry at the form's
frequency unless --width/--height say otherwise, and saved. Everything after
this reads it back off the board, so this is where a headless flow starts.

--at is required and is in the board's own millimetres. The window drops a
marker beside the board and lets you drag it onto the copper-free room the
antenna may use; with no window there is nothing to drag, and a marker left
where nobody put it is an antenna simulated somewhere nobody chose. Run this
without --at once and it reports the board outline to aim inside.

A marker reaching past that outline is reported, not refused — the answer says
so and leaves the judgement where it belongs.

--feed-edge says which side the feed enters from, and so which way the antenna runs
out of it: bottom (the default, and the max-Y side as KiCad draws it), top,
left or right. Feed from a side and the starter rectangle is turned with it —
a design measures its own starter as *along the feed edge* by *in front of it*,
so leaving it upright would hand a left-fed antenna the one shape it cannot
lie down in. --width/--height are taken as given either way.

--feed-frac says where along that edge the feed enters, 0..1 from the edge's
smaller coordinate. It is slid clear of the corners, and the answer says where
it ended up.

A port marker goes down with it, on that feed point — the footprint a run is
actually driven through, which the rectangle and its arrow are not. So an area
marked here is enough to simulate whatever copper ends up inside it, with no
design placed at all. `design place` moves that marker onto the antenna's own
feed; `port` moves it anywhere.

It is a *starter*: the rectangle is a board graphic and the feed arrow a
footprint inside its group, both of which KiCad drags. Move them there — the
plugin reads back whatever was drawn. The port marker is a separate footprint
and does not follow that drag.

One marker to a board. A board that already has one is refused rather than
given a second, since every later topic would then have to guess which it
meant; --replace takes the old one off first, which is how a marker is resized
or moved from a shell.""",
        _area_args,
    ),
    (
        "place",
        "Write the footprint and put it on the board",
        """The antenna, as copper, at its feed point.

The geometry is solved in its own frame — the scan's own area for a measured
candidate, the marker as it stands for the form's — written into the project's
antenna.pretty library as a .kicad_mod and placed on the board. What lands is
the same copper the window's chooser places, from the same code.

Two things stop it: copper already inside the area under the antenna
(--allow-overlap places anyway, which is the answer the window asks for in a
dialog), and KiCad having the board open (--allow-open). --dry-run reports the
placement without writing anything.

An antenna a previous `place` left on the board is that copper, and the overlap
is the whole of what stops a second one. Delete the old footprint by the id
that placement answered with (`grep` it in the .kicad_pcb: `design --help`) and
run this again, or place the next candidate on its own copy of the board file.
--allow-overlap would leave both antennas in the area.

The port marker moves with it, onto the feed the geometry was solved to — the
same marker `design area` put on the area's own feed, moved rather than
doubled, and placed outright on a board whose area marker came from the
window. That is the whole of what a run needs: `preflight` then has nothing
left to say about ports.

The answer carries the placed footprint's id — the uuid KiCad saves beside it
in the .kicad_pcb — which is how it is found again: every generated antenna
reads AE**, so the reference tells two of them apart no better than the name.

The board file is saved. Reload it in KiCad before doing anything else there.""",
        _place_args,
    ),
)

TOPICS = tuple(name for name, _help, _description, _adder in _TOPICS)


def add_arguments(parser):
    topics = parser.add_subparsers(dest="topic", required=True, metavar="<topic>")
    for name, help_text, description, add_flags in _TOPICS:
        sub = topics.add_parser(name, help=help_text, description=description)
        add_flags(sub)


def run(args):
    return {"show": _show, "area": _area, "place": _place}[args.topic](args)


# --------------------------------------------------------------------------- #
# What every topic starts with
# --------------------------------------------------------------------------- #
def _open(args):
    """The board, the design and the saved form -- resolved in that order, so
    an unreadable board is reported as one rather than as a missing file."""
    return designverb.open_design(
        args,
        registry.by_key,
        "the target this antenna is designed for and the geometry it is designed with",
    )


def _context(board, design, form):
    """The frame and the target a candidate is solved in: the decoded area
    marker off the board, the form's design target, and the copper layers the
    antenna is made of."""
    target = _target(form)
    feed_layer = str(form.get("feed_layer", "")).strip()
    if not feed_layer:
        raise RuntimeError(
            "the form names no feed layer — the antenna's copper has to go "
            "somewhere. Set it in the settings file:\n  feed_layer: F_Cu"
        )
    return placement.context(
        placement.area_spec(board),
        design,
        target.f0_ghz,
        feed_layer,
        placement.form_ground_layer(design, form),
        target,
    )


def _target(form):
    """The design target the form is aiming at -- and, when it says nothing
    usable, that refusal with the file it is fixed in named.

    ``form_target`` is the one place a target comes from, and its message is
    the window's: it names the field as the picker's label ("Application",
    "Pattern frequency"), which is exactly what a caller who has only ever
    seen the settings file cannot act on. Every dimension of every design is a
    multiple of the quarter wave, so this is the first thing a caller gets
    wrong and the last message they should have to guess at."""
    from .. import runjob

    try:
        return runjob.form_target(form)
    except Exception as exc:
        raise RuntimeError(
            f"{exc}\n"
            "That is the design target, and the form is where it comes from: "
            "`freq:` is the frequency in GHz, `app:` the application that "
            "carries one of its own (`guide` lists them)."
        ) from None


# --------------------------------------------------------------------------- #
# Which geometry
# --------------------------------------------------------------------------- #
def _candidate(board, design, form, ctx, source):
    """The geometry to place: ``(values, ctx, origin)``.

    ``origin`` is a dict the payload carries whole -- where the numbers came
    from and what, if anything, measured them. A scanned candidate keeps the
    *scan's* context rather than this one: it was measured in the area marker
    as it stood then, and it is placed in that same frame, exactly as the
    window's chooser places it."""
    saved, unreadable = None, ""
    if source != "form":
        try:
            saved = placement.saved_scan(board, design)
        except ValueError as exc:
            unreadable = str(exc)
    best = wizard_scan.best_result(saved.results) if saved else None
    if best is not None:
        return (
            best["values"],
            dict(saved.spec),
            {
                "from": "scan",
                "simulated": True,
                "scanned": saved.when,
                "candidates": len(saved.results),
                "measured": {
                    key: best.get(key)
                    for key in (
                        "f_res_ghz",
                        "f_res_matched",
                        "s11_db",
                        "bw_mhz",
                        "r_ohm",
                        "x_ohm",
                    )
                },
                "note": (
                    f"the best candidate of the scan of {saved.when}, placed "
                    "in the area that scan was run in"
                ),
            },
        )
    if source == "scan":
        raise RuntimeError(
            unreadable
            or (
                f"this board has no saved scan of the {design.name} to place "
                "from. Run one in the window, or place the form's own "
                "geometry with --from form."
            )
        )
    return (
        placement.form_values(design, form, ctx["f0_ghz"]),
        ctx,
        {
            "from": "form",
            "simulated": False,
            "unreadable_scan": unreadable,
            "note": (
                "the geometry the form's own knobs describe — nothing simulated it"
            ),
        },
    )


def _describe(args, board, design, values, ctx, origin, form):
    """What both reading topics say about a placement: the design, the frame,
    the geometry, the footprint it would be written as, the nets its copper
    joins and the copper already under it."""
    geo = placement.solve(design, ctx, values)
    trace_w = values[design.WIDTH_KEY]
    _ground(design, ctx)  # refuse a missing plane here, not halfway through
    # The port, on the board rather than in the frame it was solved in: the
    # geometry is worked out with the area marker derotated and rotated back
    # onto the board with the copper (placement.place), and a feed point
    # reported in the other frame is a point that is not where the marker goes.
    rot, pivot = ctx.get("rot_deg") or 0.0, ctx.get("pivot") or (0, 0)
    feed = markergeom.rotate_pt(geo.feed, rot, pivot)
    toward = markergeom.rotate_pt(
        _toward(ctx["area"], ctx["edge"], geo.feed), rot, pivot
    )
    return {
        "design": design.key,
        "name": design.name,
        "board": os.path.abspath(args.board),
        "f0_ghz": ctx["f0_ghz"],
        "feed_layer": ctx["feed_layer"],
        "ground_layer": ctx.get("ground_layer") or "",
        # The layers are the candidate's, as it was scanned; the nets are the
        # form's, read at placement time (placement.form_nets).
        "nets": placement.form_nets(design, form, ctx),
        "area": {
            "rect_mm": [round(v, 3) for v in ctx["area"]],
            "feed_edge": ctx["edge"],
            "feed_frac": round(ctx["frac"], 3),
            "rot_deg": ctx.get("rot_deg") or 0.0,
        },
        "origin": origin,
        "values_mm": {key: round(v, 3) for key, v in values.items()},
        "geometry": dict(geo.metrics, total_mm=round(geo.total_mm, 3)),
        "footprint": footprints.item_name(design, ctx["f0_ghz"], geo.total_mm),
        "feed_point_mm": [round(v, 3) for v in feed],
        "feed_toward_mm": [round(v, 3) for v in toward],
        "overlaps": [p.message for p in placement.problems(board, ctx, geo, trace_w)],
        "wiring": design.wiring,
        "inner_layer": ctx["feed_layer"] not in footprints.OUTER_LAYERS,
    }, geo


def _ground(design, ctx):
    """The plane a design radiates against, refused here rather than by the
    write itself: ``show`` and ``--dry-run`` have to fail exactly where
    ``place`` would, or they promise a placement that cannot happen.

    The refusal is the shared one (``wizard_scan.ground_rect``), which names
    the window's own picker. This surface has no pickers, so the line that
    sets it here is spelled out under it."""
    try:
        return wizard_scan.ground_rect(design, ctx)
    except RuntimeError as exc:
        raise RuntimeError(
            f"{exc}.\nHere that pick is one line of the settings file, naming "
            "the copper layer the board's own pour covers the area on:\n  "
            f"{placement.settings_key(design, 'ground_layer')}: B_Cu"
        ) from None


# --------------------------------------------------------------------------- #
# show
# --------------------------------------------------------------------------- #
def _show(args):
    board, design, form = _open(args)
    ctx = _context(board, design, form)
    values, ctx, origin = _candidate(board, design, form, ctx, args.source)
    payload, _geo = _describe(args, board, design, values, ctx, origin, form)
    payload["topic"] = "show"
    return payload


# --------------------------------------------------------------------------- #
# area
# --------------------------------------------------------------------------- #
def _area(args):
    from ..legacy import area_marker_v1

    board, design, form = _open(args)
    # A marker an older version of the plugin drew is converted rather than
    # refused, and that is this topic's job rather than every topic's: the
    # window does it on its own board sync, and a caller who has no window has
    # nowhere else to have it done. It is also the only answer that leaves the
    # board with the one marker it already had.
    converted, skipped = area_marker_v1.upgrade(board)
    if converted:
        return {
            "topic": "area",
            "design": design.key,
            "name": design.name,
            "board": _save(args, board),
            "converted": len(converted),
            "skipped": [reason for _fp, reason in skipped],
        }
    payload, pinned, knobs = areaverb.place(
        board,
        design,
        args,
        form,
        sized_for=lambda: _target(form).f0_ghz,
        belongs=_BELONGS,
        editing=_EDITING,
    )
    f0 = _target(form).f0_ghz
    # The arrow's half of it, which is what makes this flow's marker a
    # different drawing from the coupler's -- and the port that has to exist
    # before a run: `design area` leaves the board ready to be swept, not
    # merely measured out. Saved after it, which is why the shared half does
    # not save.
    feed = _feed_marker(
        board,
        payload["layer"],
        pinned["feed"],
        _toward(payload["rect_mm"], knobs["feed_edge"], pinned["feed"]),
    )
    payload.update(
        {
            "feed_edge": knobs["feed_edge"],
            # As placed, not as asked: pin_feed slides the arrow clear of the
            # corners, so a frac of 0 comes back as whatever the triangle left
            # room for. The requested one rides along when the two differ,
            # because that difference is the marker telling the caller
            # something.
            "feed_frac": round(pinned["frac"], 3),
            "asked_feed_frac": round(float(knobs["feed_frac"]), 3),
            "sized_for_ghz": f0,
            "board": _save(args, board),
            **feed,
        }
    )
    return payload


def _toward(rect, edge, feed):
    """A point the antenna is on, given the area ``rect`` it lives in, the
    ``edge`` its feed enters from and the ``feed`` point on that edge: straight
    in, as far as the rectangle is deep, so it lands on the opposite side.

    A point rather than a direction because ``port --toward`` takes one, and
    because the answer carrying it is read by someone holding the rectangle it
    is measured against -- a number they can check, rather than a unit vector
    in a frame they have to be told about."""
    x0, y0, x1, y1 = rect
    dx, dy = geometry._INWARD[edge]
    depth = (y1 - y0) if edge in ("bottom", "top") else (x1 - x0)
    return (feed[0] + dx * depth, feed[1] + dy * depth)


def _feed_marker(board, layer, feed, toward, port=1):
    """Put the port marker at ``feed`` pointing at ``toward``, and say where it
    went (``feed_point_mm`` / ``feed_toward_mm``).

    Both topics that write the board place one, because a board carrying an
    area marker and an antenna is *still* a board no run can start from: the
    port is a footprint of its own, and until the ``port`` verb existed the
    window was the only thing that ever placed one. Placed through the same
    ``put_marker`` that verb uses, so the marker is the same marker whichever
    of the three put it down -- and so a board that gets an area marker and
    then an antenna ends up with one port, moved, rather than two.

    The width is the port verb's default rather than the design's track width:
    the arrow is drawn only (the solver measures the copper under the point),
    and a track is something only ``place`` has solved.
    """
    from ..emkit.agent.verbs import port as port_verb
    from ..emkit.markers import feed_marker

    # ``toward`` goes through as the *point* it is: put_marker takes two points
    # and owns the subtraction (which is the whole reason it takes two), so
    # handing it a vector made it subtract the feed twice and aim the arrow at
    # toward - 2*feed -- an off-grid direction the run then rotated the board by.
    at = feed_marker.put_marker(
        board,
        _user_n(layer),
        port_verb.WIDTH_DEFAULT_MM,
        feed,
        toward,
        port,
    )
    return {
        "feed_point_mm": list(at),
        "feed_toward_mm": [round(v, 3) for v in toward],
    }


# Which User.N a layer name is, refused by name when it is not one. The
# `port` verb's, because both surfaces draw markers on the same nine layers and
# a second copy of that sentence is a second way of saying the same no.
_user_n = port_verb.user_layer_n


# --------------------------------------------------------------------------- #
# place
# --------------------------------------------------------------------------- #
def _place(args):
    board, design, form = _open(args)
    ctx = _context(board, design, form)
    values, ctx, origin = _candidate(board, design, form, ctx, args.source)
    payload, geo = _describe(args, board, design, values, ctx, origin, form)
    payload["topic"] = "place"
    if payload["overlaps"] and not args.allow_overlap:
        raise RuntimeError(
            "the antenna lands on copper already inside the area:\n  "
            + "\n  ".join(payload["overlaps"])
            + "\nThis is advisory — place it anyway with --allow-overlap, or "
            "clear the area first."
        )
    if args.dry_run:
        payload.update({"placed": False, "dry_run": True})
        return payload
    name, library, uuid = placement.place(
        board, design, geo, values, ctx, payload["nets"]
    )
    # ...and the port that copper is driven through, at the feed the geometry
    # was actually solved to. `design area` put one on the area's own feed;
    # this moves it the fraction of a millimetre the track's corner keepout
    # shifts it by, and places one outright on a board whose area marker came
    # from the window (_describe already worked out where, on the board).
    payload.update(
        {
            "placed": True,
            "dry_run": False,
            "footprint": name,
            # The one thing that names *this* placement rather than the design:
            # the generated footprints all read AE**, so two antennas on a board
            # are told apart by the id KiCad saves beside them and nothing else.
            "footprint_id": uuid,
            "library": library,
            **_feed_marker(
                board,
                areaverb.marker_layer(board, design, form),
                payload["feed_point_mm"],
                payload["feed_toward_mm"],
            ),
            "board": _save(args, board),
        }
    )
    return payload


# --------------------------------------------------------------------------- #
# Writing the board
# --------------------------------------------------------------------------- #
def _save(args, board):
    """Save the board this topic changed, unless KiCad has it open.

    The core's (``kicad.save_board``), because the ``port`` verb writes boards
    too and the refusal it owes is this one: pcbnew gives no handle on a board
    somebody is editing, so one saved from here while the editor holds its own
    copy is a placement the next save in KiCad silently throws away."""
    return kicad.save_board(board, args.board, args.allow_open)


# --------------------------------------------------------------------------- #
# The answer, as lines
# --------------------------------------------------------------------------- #
def lines(payload):
    return {"show": _show_lines, "area": _area_lines, "place": _place_lines}[
        payload["topic"]
    ](payload)


def _area_lines(payload):
    if payload.get("converted"):
        return [
            f"{payload['converted']} area marker(s) drawn by an older version "
            "of the plugin converted to the draggable one — same place, same "
            "size. Nothing new was placed.",
            f"Saved: {payload['board']}",
        ] + [f"⚠ left alone: {reason}" for reason in payload["skipped"]]
    w, h = payload["size_mm"]
    x, y = payload["at_mm"]
    x0, y0, x1, y1 = payload["rect_mm"]
    fx, fy = payload["feed_point_mm"]
    tx, ty = payload["feed_toward_mm"]
    out = [
        f"Area marker for the {payload['name']} placed on {payload['layer']}: "
        f"{w:g} × {h:g} mm centred on ({x:g}, {y:g}) mm, so ({x0:g}, {y0:g}) … "
        f"({x1:g}, {y1:g}), feed on the {payload['feed_edge']} edge at "
        f"{payload['feed_frac']:g} along it.",
        f"Sized for {payload['sized_for_ghz']:g} GHz.",
        f"Port marker at ({fx:g}, {fy:g}) mm, pointing into the area toward "
        f"({tx:g}, {ty:g}) — that is the point a run is driven through.",
    ]
    if payload["feed_frac"] != payload["asked_feed_frac"]:
        # The clamp, said rather than left to be noticed: a --feed-frac of 0 is
        # a corner, and the arrow does not fit in one.
        out.append(
            f"(--feed-frac {payload['asked_feed_frac']:g} slid to "
            f"{payload['feed_frac']:g}: the feed arrow is kept clear of the "
            "corners.)"
        )
    if payload["inside_outline"] is False:
        # Said, not refused: the caller asked for this spot, and a marker
        # reaching past the outline is legal (the window's own default drop
        # is). What it is not is simulable, so it is worth one line.
        b = payload["board_outline_mm"]
        out.append(
            f"⚠ It reaches outside the board outline ({b[0]:g}, {b[1]:g}) … "
            f"({b[2]:g}, {b[3]:g}) mm — the antenna has to fit on the board. "
            "Run this again with a different --at, or drag it in KiCad."
        )
    out += [
        "",
        "Everything about it is draggable in KiCad: double-click the marker to "
        "enter its group, drag a corner to resize, drag the feed arrow to the "
        "edge the feed enters from. KiCad's M and R move and turn the whole "
        "thing, and `design show` reads back whatever was drawn.",
        "The port marker is a footprint of its own and does not follow that "
        "drag: `design place` moves it to the antenna's own feed, and `port "
        f"--at {fx:g},{fy:g} --toward {tx:g},{ty:g}` is how it moves by hand.",
        f"Saved: {payload['board']}",
    ]
    return out


def _show_lines(payload):
    return _common_lines(payload) + [
        "",
        "Nothing was written. `design place` writes this footprint and puts it "
        "on the board.",
    ]


def _place_lines(payload):
    if payload["dry_run"]:
        return _common_lines(payload) + [
            "",
            "--dry-run: nothing was written.",
        ]
    fx, fy = payload["feed_point_mm"]
    return _common_lines(payload) + [
        "",
        f"Placed {payload['footprint']} at the feed point.",
        # The id, because nothing else identifies it: every generated antenna
        # carries the reference AE**, so a board with two of them has two
        # footprints with the same name and the same designator on it.
        f"Id:      {payload['footprint_id']} (the footprint's uuid in the .kicad_pcb)",
        f"Library: {payload['library']}",
        f"Port:    ({fx:g}, {fy:g}) mm — the marker a run is driven through, "
        "on the antenna's feed",
        f"Saved:   {payload['board']}",
        f"Wiring:  {payload['wiring']}",
        "Reload the board in KiCad if you have it open there.",
        "`preflight` says whether anything else would stop a run.",
    ]


def _common_lines(payload):
    """The placement itself, in the same words for all three readers."""
    origin = payload["origin"]
    area = payload["area"]
    x0, y0, x1, y1 = area["rect_mm"]
    out = [
        f"{payload['name']} at {payload['f0_ghz']:g} GHz on "
        f"{payload['feed_layer']}"
        + (f" over {payload['ground_layer']}" if payload["ground_layer"] else ""),
        f"Area ({x0:g}, {y0:g}) … ({x1:g}, {y1:g}) mm, feed on the "
        f"{area['feed_edge']} edge at {area['feed_frac']:g} of it"
        + (f", turned {area['rot_deg']:g}°" if area["rot_deg"] else ""),
        f"Geometry: {origin['note']}",
    ]
    out += [f"  {key}: {value:g} mm" for key, value in payload["values_mm"].items()]
    if origin["from"] == "scan":
        out.append(f"  measured: {_measured(origin['measured'])}")
    out.append(f"Footprint: {payload['footprint']}")
    if payload["inner_layer"]:
        net = payload["nets"].get(payload["feed_layer"])
        out.append(
            f"  {payload['feed_layer']} is an inner layer, so the copper is "
            "placed as filled zones (KiCad draws no pad there) "
            + (
                f"on the net {net}."
                if net
                else "with no net — give them yours in the board editor, or "
                "name one in the settings file:\n    "
                f"{placement.settings_key(payload['design'], 'feed_net')}: GND"
            )
        )
    ground_net = payload["nets"].get(payload["ground_layer"])
    if ground_net:
        out.append(f"  The plane on {payload['ground_layer']} joins {ground_net}.")
    if origin.get("unreadable_scan"):
        out.append(f"  saved scan ignored: {origin['unreadable_scan']}")
    for message in payload["overlaps"]:
        out.append(f"⚠ {message}")
    return out


def _measured(measured):
    """A scanned candidate's numbers on one line, with the ones the scan could
    not measure left out rather than printed as blanks.

    The resonance carries the one word that says whether it is one: a dip that
    never reached the match depth is the nearest feature of the sweep, and
    printing its frequency bare would offer it as the antenna's resonance.
    """
    said = []
    for key, label, suffix in (
        ("f_res_ghz", "resonance", " GHz"),
        ("s11_db", "S11", " dB"),
        ("bw_mhz", "bandwidth", " MHz"),
        ("r_ohm", "R", " Ω"),
        ("x_ohm", "X", " Ω"),
    ):
        value = measured.get(key)
        if value is None:
            continue
        unmatched = key == "f_res_ghz" and not measured.get("f_res_matched")
        said.append(
            f"{label} {value:g}{suffix}" + (" (unmatched)" if unmatched else "")
        )
    return ", ".join(said) if said else "nothing the scan could measure"
