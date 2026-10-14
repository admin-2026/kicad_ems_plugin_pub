"""Advisory validation of the wizard's area marker against the board copper.

The area marker (area_marker.py) marks *where the antenna may live* and *where
the feed enters*; the scan then splices candidate antenna copper into the feed
layer and simulates. Several preconditions of that splice are only assumed --
see docs/area-checks.md. This module surfaces them as **warnings** (never
blockers). Checks 4 and 5 look at the decoded area rectangle, not the
enumerated antenna trace, because the rectangle is a conservative superset of
where the antenna can go -- a clear rectangle guarantees a clear antenna, an
overlap is exactly the "worth a look" signal. The overlap check (2+3) instead
tests *the antenna's own copper*, clipped to the rectangle: the area
legitimately abuts the ground pour (its rectangle may even hang over it), so
only metal the antenna itself would land on is worth a warning there.

    Checks 2+3 -- antenna over existing copper (``antenna_problems``, not one
        of the CHECKS: its copper comes from the caller, not the board). The
        scan splices each candidate into the feed layer, assumed empty where
        the copper lands; existing metal there (a track, a pour, a pad --
        including an antenna footprint placed by an earlier run) merges with
        the candidate and silently corrupts every result. Warn when that
        copper overlaps feed-layer metal *inside* the area rectangle. It is
        asked about copper somebody committed to -- the sweep of a started
        scan / grid pass, or the candidate being placed -- never about one
        that only sits in the wizard's scan rows, which splices nothing and so
        overlaps nothing yet. Outside the rectangle, overlap is expected --
        the feed / ground stubs must reach the surrounding pour -- so nothing
        outside is judged, and neither is the
        connection band just inside the feed edge (FEED_EDGE_SLACK_MM): the
        pins sit *on* that edge and the area is routinely drawn hanging over
        the pour so they reach it, so the pour a hair inside the feed edge is
        the layout working, not an overlap. The other three edges need no such
        band -- the design's own border keep-off already holds the copper off
        them.

    Check 4 -- feed-port axis. The port drives against the ground pour reached
        through the feed edge, while the monopole radiates off the opposite
        edge, so the two sides have opposite requirements. Warn when the strip
        just outside the feed edge has *no* ground copper (nothing to reference)
        or the strip outside the opposite edge *is* backed by copper (the
        radiator is shielded). Both read the feed-layer copper in-plane. A
        design with a reference plane skips the first half: its feed line
        references the plane under the board, not a pour beside it.

    Check 5 -- stacked copper. The antenna sits on the feed layer; copper on the
        *other* copper layers directly over/under the area (a ground plane
        behind the monopole body) detunes or kills it. Warn, naming the layers
        -- on the same inset rectangle the overlap check judges
        (``_judged_area``), so a pour merely touching the area edge is not one.
        Not the layer a patch-like design radiates *against*, which is copper
        stacked over the area on purpose. Whether that layer really carries a
        plane is *not* checked: the scan splices one on itself
        (design.wizard_scan), so a board with no pour there is not a problem to
        report -- see docs/area-checks.md, check 6.

    Check 7 -- the port marker against the area's feed edge
        (``feed_aim_problems``). The area marker says where the feed enters and
        which way the antenna runs from it; the *port* marker is a separate
        footprint, placed by a separate hand, and nothing compared the two. A
        port sitting off the feed edge, or aimed across the area instead of
        into it, drives the wrong point in the wrong direction -- and a
        direction merely a few degrees out is worse than an obviously wrong
        one, because the run silently rotates the whole board to re-align it
        (``runjob.apply_ports``) and answers for a board nobody drew.

        Not one of the CHECKS, and the only one here that reads no copper at
        all: the CHECKS are the wizard's, and its scan drives the feed of the
        candidate it is solving rather than any placed marker (the port goes
        down *with* the footprint, after the scan), so a board with no port
        marker on it is exactly the board that page is for. This one belongs to
        the *run*, and reaches its pre-flight through ``runjob.port_warnings``.
        Two markers' decode and no board walk, which is what lets a pre-flight
        asked on every banner refresh carry it.

Frames: the decoded area rectangle is axis-aligned in the marker's *derotated*
frame (area_marker returns ``area`` there, with ``rot_deg``/``pivot`` mapping it
back onto the board). Rather than test against a rotated box, every board copper
point is mapped into that derotated frame (rotate by ``-rot_deg`` about
``pivot``), where all the overlap tests are plain axis-aligned-rectangle work.

Adding a check: write a ``def _..._problems(ctx)`` against
:class:`CheckContext` (the frame under test plus a cached board-copper reader)
and list it in ``CHECKS``; ``area_problems`` runs the list and the banner
renders whatever comes back, so nothing else changes.

Everything above the board-facing divider is pure planar geometry (KiCad mm,
Y-down) with no pcbnew/wx dependency, so it stays unit-testable off KiCad;
pcbnew is imported lazily below, like the rest of the markers package. The
Problem type and the enabled-copper-layer walk are reused from the pre-flight
layer (``sim.simulate``) so the wizard's banner renders these the same way as
the board-level blockers.
"""

import math

from ..emkit.markers import coppermap, feed_marker, markergeom
from ..emkit.sim.simulate import Problem
from . import area_marker

# How far the port marker's own point may sit off the area's feed edge, and how
# far its arrow may swing off straight-in, before check 7 says the two markers
# disagree (mm / degrees). Both are slack for a hand-placed marker rather than
# accuracy limits: `design place` puts the port on the edge exactly, and a
# marker a whole millimetre off it -- or ten degrees across it -- was aimed by
# something that wasn't looking at the area.
AIM_POINT_TOL_MM = 1.0
AIM_ANGLE_TOL_DEG = 5.0

# How far outside an edge the feed-axis check probes for copper (mm). Deep
# enough to clear the small keep-off a ground pour usually leaves against the
# antenna area, shallow enough that the radiating-side test doesn't reach
# unrelated copper further out on the board.
PROBE_MM = 2.0

# The edge facing the feed edge across the rectangle (Y-down names, "bottom" =
# max Y -- matching area_marker._edge_at).
_OPPOSITE = {"bottom": "top", "top": "bottom", "left": "right", "right": "left"}

# This wizard's own drawings, which the copper walk passes over whole: the area
# marker (a group today, one footprint in the versions legacy/area_marker_v1.py
# converts) and its feed arrow. A sketch of the candidate being judged is not
# copper it collides with. The core adds its own two -- the feed marker and the
# antenna preview -- so only the names it cannot know are listed here
# (coppermap.copper_shapes).
OWN_DRAWINGS = (area_marker.MARKER_NAME, area_marker.FEED_NAME)


# --------------------------------------------------------------------------- #
# Pure geometry: axis-aligned rectangle overlap tests
# --------------------------------------------------------------------------- #
# The vocabulary itself is the core's (emkit.markers.coppermap): a rect test, a
# shape test and the frame map, shared with the other product's designer, which
# asks the same question of the copper it is about to lay down. Named here the
# way this module has always named them, so the checks below read unchanged.
_inflate = coppermap.inflate
_point_in_rect = coppermap.point_in_rect
_segments_cross = coppermap.segments_cross
_seg_hits_rect = coppermap.seg_hits_rect
_point_in_poly = coppermap.point_in_poly
_poly_hits_rect = coppermap.poly_hits_rect
_shape_hits_rect = coppermap.shape_hits_rect
_to_local = coppermap.to_local
_aabb_overlap = coppermap.aabb_overlap
_any_hit = coppermap.any_hit
_first_hit = coppermap.first_hit
_shape_bbox = coppermap.shape_bbox


def _outward_band(rect, edge, depth):
    """The strip of width ``depth`` just outside ``edge`` of ``rect`` (Y-down:
    "bottom" = max Y), spanning that edge's length -- where check 4 looks for
    ground / shielding copper."""
    x0, y0, x1, y1 = rect
    if edge == "bottom":
        return (x0, y1, x1, y1 + depth)
    if edge == "top":
        return (x0, y0 - depth, x1, y0)
    if edge == "left":
        return (x0 - depth, y0, x0, y1)
    return (x1, y0, x1 + depth, y1)  # right


def _point_rect_dist(p, rect):
    """How far ``p`` lies from the axis-aligned ``rect`` (mm, 0 inside it). A
    rectangle with no depth is a segment, which is how check 7 measures a point
    against one edge of the area (``_outward_band`` with a depth of zero)."""
    dx = max(rect[0] - p[0], 0.0, p[0] - rect[2])
    dy = max(rect[1] - p[1], 0.0, p[1] - rect[3])
    return math.hypot(dx, dy)


def _aim_off(frame, point, direction):
    """How far a port marker at ``point`` aiming along ``direction`` misses
    ``frame``'s feed edge by, as ``(mm off that edge, degrees off straight
    in)`` -- what check 7 judges.

    Both arguments are in the board frame (KiCad mm, Y down), and both are
    mapped into the marker's derotated frame first, where the feed edge is one
    axis-aligned side of the area rectangle: the point turns about the marker's
    pivot, the direction about the origin, because a direction has no place to
    be moved from."""
    rot, pivot = frame["rot_deg"], frame["pivot"]
    p = markergeom.rotate_pt(point, -rot, pivot)
    dx, dy = markergeom.rotate_pt(direction, -rot)
    ux, uy = area_marker._INWARD[frame["edge"]]  # unit inward normal, Y-down
    return (
        _point_rect_dist(p, _outward_band(frame["area"], frame["edge"], 0.0)),
        abs(math.degrees(math.atan2(ux * dy - uy * dx, ux * dx + uy * dy))),
    )


# Copper must reach deeper than this into the area to count as *inside* it:
# the area is routinely drawn flush against the ground pour, and a pour edge
# exactly on the area edge (or a hair over it, from grid snapping) is that
# layout working as intended, not an overlap worth warning about.
EDGE_SLACK_MM = 0.02

# ... and deeper than this at the *feed* edge, where the antenna's own pins
# land: they sit exactly on that edge (geometry.edge_frame puts the feed point
# there, with no border keep-off, unlike the other three edges) and are meant
# to meet the ground pour, so the area is routinely placed hanging a little
# over it. Copper this close to the feed edge is therefore the connection, not
# an obstruction. Matched to the reach of the runner's own ground stub
# (design.geometry.GROUND_STUB_MM) -- a pour intruding further than the stub
# is worth a look after all.
FEED_EDGE_SLACK_MM = 1.0


def _judged_area(area, edge, slack=EDGE_SLACK_MM, feed_slack=FEED_EDGE_SLACK_MM):
    """The part of ``area`` the overlap check may judge: the rectangle inset by
    ``slack`` on every side and by ``feed_slack`` at the feed ``edge`` (see the
    two constants). Degenerate on an area shallower than the two insets, which
    ``_inside_area`` then clips everything away against."""
    x0, y0, x1, y1 = _inflate(area, -slack)
    deeper = max(feed_slack - slack, 0.0)
    if edge == "bottom":
        y1 -= deeper
    elif edge == "top":
        y0 += deeper
    elif edge == "left":
        x0 += deeper
    else:  # right
        x1 -= deeper
    return (x0, y0, x1, y1)


def _inside_area(rects, area, edge, slack=EDGE_SLACK_MM, feed_slack=FEED_EDGE_SLACK_MM):
    """The parts of the candidate's copper ``rects`` that lie inside ``area``
    (all axis-aligned marker-frame mm): each rect clipped to the judged part of
    the area (``_judged_area``), degenerate leftovers dropped. The stubs, any
    copper hanging out of the area -- where overlapping the ground pour is what
    they are *for* -- and the pins' connection band along the feed edge vanish
    here, so what remains is exactly what the overlap check may judge."""
    x0, y0, x1, y1 = _judged_area(area, edge, slack, feed_slack)
    clipped = []
    for a0, b0, a1, b1 in rects:
        c = (max(a0, x0), max(b0, y0), min(a1, x1), min(b1, y1))
        if c[2] > c[0] and c[3] > c[1]:
            clipped.append(c)
    return clipped


def _area_board_bbox(marker, pad):
    """The area rectangle's bounding box in the *board* frame (rot_deg applied),
    grown by ``pad`` -- a cheap clip so the board walk skips copper nowhere near
    the area (see the cost note in docs/area-checks.md)."""
    x0, y0, x1, y1 = marker["area"]
    rot, pivot = marker["rot_deg"], marker["pivot"]
    pts = [
        markergeom.rotate_pt(c, rot, pivot)
        for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    ]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


# --------------------------------------------------------------------------- #
# Board-facing: the check registry (pcbnew imported lazily)
# --------------------------------------------------------------------------- #
class CheckContext:
    """What one refresh hands every check.

    ``frame`` is where the checks look: a dict carrying the axis-aligned
    ``area`` rectangle in the marker's derotated frame, the
    ``rot_deg``/``pivot`` mapping that frame onto the board, and ``edge`` for
    the checks that care where the feed enters -- the decoded marker itself
    for the CHECKS, the scan spec the copper was solved in for the overlap
    check (``antenna_problems``). ``antenna_rects`` is that copper, in the
    same frame (geometry.Geometry.copper_rects, stubs off), or None -- the
    overlap check then stays quiet. ``local_shapes`` reads one layer's board
    copper mapped into the frame, walked once per layer and cached, so however
    many checks probe a layer the board is walked once.

    ``ground`` is the ``(suffix, layer_id)`` of the layer the design radiates
    *against* (design.base.AntennaDesign.needs_ground_plane, picked in the
    Area box), or None for the designs that reference the pour they reach
    through the feed edge. It is what checks 4 and 5 read to tell which
    antenna they are looking at: the same copper under the same area is a
    plane detuning a monopole and the reference a patch cannot work without.
    """

    def __init__(
        self, board, frame, feed_layer, feed_id, antenna_rects=None, ground=None
    ):
        self.board = board
        self.frame = frame
        self.feed_layer = feed_layer  # copper suffix, e.g. "F_Cu"
        self.feed_id = feed_id  # its pcbnew layer id
        self.antenna_rects = antenna_rects
        self.ground = ground  # (suffix, layer_id) of the reference plane
        self._shapes = {}  # layer_id -> shapes, derotated frame

    @property
    def area(self):
        return self.frame["area"]

    def copper_layers(self):
        """The board's enabled copper layers as (suffix, layer_id) pairs."""
        from ..emkit.sim import simulate

        return simulate.copper_layers(self.board)

    def local_shapes(self, layer_id):
        """The board's copper on ``layer_id`` near the area, as geometry
        shapes in the derotated frame (see _shape_hits_rect). One clip serves
        every check -- the area bbox grown past the deepest outward probe; it
        only bounds the walk, the checks' own rect tests decide.

        The walk visits every track, zone, drawing and footprint on the board
        through SWIG and reads a zone's fill vertex by vertex (~17 ms on a
        2-layer board), so it is worth the cache -- which is per *context*,
        though: one refresh that builds two contexts walks the same layer
        twice."""
        if layer_id not in self._shapes:
            clip = _area_board_bbox(self.frame, PROBE_MM + 1.0)
            rot, pivot = self.frame["rot_deg"], self.frame["pivot"]
            self._shapes[layer_id] = [
                _to_local(s, rot, pivot)
                for s in coppermap.copper_shapes(
                    self.board, layer_id, clip, OWN_DRAWINGS
                )
            ]
        return self._shapes[layer_id]


def area_problems(board, feed_layer_name, ground_layer_name=""):
    """Every advisory area-marker warning that reads the board alone, for
    ``board`` with the antenna on ``feed_layer_name`` (a copper-layer suffix,
    e.g. ``F_Cu``): the CHECKS run against the single decoded area marker.
    The antenna-overlap check is not among them -- it needs copper somebody
    committed to (``antenna_problems``). Returns a list of
    ``sim.simulate.Problem`` (all ``severity="warn"``), empty when there isn't
    exactly one decodable area marker (that case is reported elsewhere) or the
    feed layer isn't a copper layer on this board. Read-only.

    ``ground_layer_name`` is the layer a patch-like design radiates against
    (blank for the designs that don't have one, which is what the wizard's
    Ground-layer picker answers for them). A layer that isn't enabled copper
    on this board is treated as no plane at all rather than as a plane on a
    layer nobody can see: the pick came off a stackup the board no longer
    has."""
    marker = _one_marker(board)
    if marker is None:
        return []
    resolved = _resolve_layer(board, feed_layer_name)
    if resolved is None:
        return []
    ground = _resolve_layer(board, ground_layer_name) if ground_layer_name else None
    ctx = CheckContext(board, marker, *resolved, ground=ground)
    return [p for check in CHECKS for p in check(ctx)]


def antenna_problems(board, feed_layer_name, frame, antenna_rects):
    """The antenna-overlap warnings alone, for copper the user has committed
    to: the sweep a started scan / grid pass splices (the wizard's banner,
    through ScanSection.spliced_copper) and the chosen candidate the footprint
    section is about to place. ``frame`` is the scan spec that copper was
    solved in (its ``area`` / ``rot_deg`` / ``pivot`` / ``edge``), not the
    marker on the board: both land in that frame even when the marker has been
    moved (or deleted) since the scan."""
    resolved = _resolve_layer(board, feed_layer_name)
    if resolved is None:
        return []
    ctx = CheckContext(board, frame, *resolved, antenna_rects=antenna_rects)
    return _antenna_overlap_problems(ctx)


def feed_aim_problems(board):
    """Check 7 alone (``_aim_problems``), for a caller holding nothing but the
    board: the run's pre-flight, through ``runjob.port_warnings``.

    Not ``area_problems`` with the rest, because the others read the board's
    copper -- a walk of every track, zone and pad on a layer -- and this one
    reads two markers. The pre-flight is asked on every banner refresh and
    before every run, and the two questions it can afford are the two markers'
    own.

    Empty for a board with no area marker at all: a run driven through copper
    somebody drew by hand is the ``port`` verb's whole case, and there is then
    nothing for the marker to line up with."""
    marker = _one_marker(board)
    return _aim_problems(board, marker) if marker else []


def _one_marker(board):
    """The single placed area marker decoded (area_marker.read), or
    None when there is not exactly one, or it no longer decodes -- both are
    surfaced by the area section itself, so the checks stay quiet."""
    markers = area_marker.placed_markers(board)
    if len(markers) != 1:
        return None
    try:
        return area_marker.read(markers[0])
    except ValueError:
        return None


def _resolve_layer(board, name):
    """The copper layer for suffix ``name`` (defaulting to the top copper
    when blank) as a ``(suffix, layer_id)`` pair, or None when it isn't an
    enabled copper layer on this board."""
    from ..emkit.sim import simulate

    want = name or "F_Cu"
    for suffix, layer_id in simulate.copper_layers(board):
        if suffix == want:
            return (suffix, layer_id)
    return None


# --------------------------------------------------------------------------- #
# The checks (one function each; listed in CHECKS below)
# --------------------------------------------------------------------------- #
def _antenna_overlap_problems(ctx):
    """Checks 2+3: the candidate's copper against existing feed-layer metal
    inside the area (see the module docstring; outside the area -- and in the
    connection band just inside the feed edge -- overlapping the ground pour
    is what the pins and stubs are *for*, so nothing there is judged)."""
    if ctx.antenna_rects is None:
        return []
    rects = _inside_area(ctx.antenna_rects, ctx.area, ctx.frame["edge"])
    hit = _first_hit(ctx.local_shapes(ctx.feed_id), rects)
    if hit is None:
        return []
    return [
        Problem(
            "area-antenna-overlap",
            "warn",
            f"the antenna's copper lands on existing {ctx.feed_layer} metal "
            f"inside the area, {_where(ctx.frame, hit)} -- the scan splices "
            "candidates into that layer, so the shapes would merge and quietly "
            "corrupt every result; clear the copper under the antenna or move "
            "the area",
            title="Antenna overlaps copper in the area",
        )
    ]


def _where(frame, rect):
    """Where a marker-frame ``rect`` is, as ``around (x, y) mm``: its centre
    mapped back onto the board, so the warning names a spot the user can go and
    look at in the editor (KiCad's coordinate readout is in the same board
    mm)."""
    p = ((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)
    x, y = markergeom.rotate_pt(p, frame["rot_deg"], frame["pivot"])
    return f"around ({x:.2f}, {y:.2f}) mm"


def _feed_axis_problems(ctx):
    """Check 4: the feed edge should back onto ground, the opposite (radiating)
    edge should be open. Both read the feed-layer copper just outside the two
    edges, in the marker's derotated frame.

    The first half is skipped for a design with a reference plane: a patch is
    fed by a microstrip line whose return is the plane *under* the board, and
    a pour crowding the line in-plane is the layout going wrong rather than
    right. The second half stands whatever the antenna is -- copper across the
    radiating edge shields a patch as surely as it shields a monopole."""
    edge = ctx.frame["edge"]
    source = _outward_band(ctx.area, edge, PROBE_MM)
    radiating = _outward_band(ctx.area, _OPPOSITE[edge], PROBE_MM)
    shapes = ctx.local_shapes(ctx.feed_id)

    problems = []
    if ctx.ground is None and not _any_hit(shapes, [source]):
        problems.append(
            Problem(
                "area-feed-open",
                "warn",
                "no ground copper just outside the area's feed edge -- the feed "
                "port has no pour to reference; move the area against the ground "
                "plane or rotate it so the feed enters from the grounded side",
                title="Feed edge has no ground",
            )
        )
    if _any_hit(shapes, [radiating]):
        problems.append(
            Problem(
                "area-radiating-shielded",
                "warn",
                "copper backs the radiating edge (opposite the feed) -- the "
                "monopole may be shielded and won't radiate; keep that side open "
                "to free space or the board edge",
                title="Radiating edge is shielded",
            )
        )
    return problems


def _aim_problems(board, frame):
    """Check 7: the placed port marker against ``frame``'s feed edge (see the
    module docstring). Quiet about a board with no port marker, or one that no
    longer decodes -- each is a *blocker* in the run's own pre-flight
    (``sim.simulate.port_problems``), said there in the words every caller
    reports it in -- and about one with several: an array's elements are not
    the one antenna the area marks."""
    try:
        markers = feed_marker.find_markers(board)
    except RuntimeError:
        return []
    if len(markers) != 1:
        return []
    (feed,) = markers
    # find_markers answers in gerber mm -- KiCad's, with Y negated, the
    # direction too -- and the area marker's frame is the board's own.
    point = (feed["x_mm"], -feed["y_mm"])
    off_mm, off_deg = _aim_off(frame, point, (feed["dir_x"], -feed["dir_y"]))
    where = f"the port marker at ({point[0]:.2f}, {point[1]:.2f}) mm"
    title = "Port marker does not match the area"
    if off_mm > AIM_POINT_TOL_MM:
        return [
            Problem(
                "area-feed-aim",
                "warn",
                f"{where} sits {off_mm:.2f} mm off the area's {frame['edge']} "
                "feed edge -- the port drives the copper under that point, so "
                "it belongs on the feed line where the area says the feed "
                "enters; move it there, or move the area to meet it",
                title=title,
            )
        ]
    if off_deg > AIM_ANGLE_TOL_DEG:
        return [
            Problem(
                "area-feed-aim",
                "warn",
                f"{where} points {off_deg:.1f}° away from straight into the "
                "area -- the arrow says which way the antenna runs from the "
                "feed, and a run re-aims the whole board onto that direction; "
                "aim it across the feed edge, into the area",
                title=title,
            )
        ]
    return []


def _stacked_copper_problems(ctx):
    """Check 5: copper on the other copper layers over/under the area (a ground
    plane behind the monopole body) detunes it. One warning naming the layers.

    Every layer but the antenna's own -- and but the reference plane, for a
    design that has one: the plane a patch radiates against is copper stacked
    over the area on purpose.

    Judged on the inset area (``_judged_area``), not the bare rectangle, for
    the same reason the overlap check is: the area is routinely drawn flush
    against the ground pour and hanging a little over it at the feed edge, so
    a pour edge touching the marker -- or a hair inside it -- is that layout
    working, not a plane behind the monopole body. What this check is about
    reaches far deeper than the insets."""
    skip = {ctx.feed_id} | ({ctx.ground[1]} if ctx.ground else set())
    judged = [_judged_area(ctx.area, ctx.frame["edge"])]
    hit = [
        suffix
        for suffix, layer_id in ctx.copper_layers()
        if layer_id not in skip and _any_hit(ctx.local_shapes(layer_id), judged)
    ]
    if not hit:
        return []
    layers = ", ".join(hit)
    return [
        Problem(
            "area-stacked-copper",
            "warn",
            f"copper on {layers} lies over/under the antenna area -- a plane "
            f"behind the monopole body detunes or kills it; keep the area clear "
            f"on the other copper layers",
            title="Copper stacked over the area",
        )
    ]


# The advisory checks that read the board alone, in banner order. The overlap
# check is deliberately not one of them: it judges copper the user committed to
# by starting a pass (or by placing a footprint), which only its own caller
# has, so it runs through antenna_problems -- the banner puts it first, where
# CHECKS would have. Adding a board-only check is writing a
# ``def _..._problems(ctx)`` above and listing it here.
CHECKS = (_feed_axis_problems, _stacked_copper_problems)
