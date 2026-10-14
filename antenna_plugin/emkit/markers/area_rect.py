"""The rectangle an area marker is: drawn on the board, dragged there, read
back here.

Every designer that asks "where may this structure go?" asks it the same way --
a rectangle the user drops on a ``User.1..User.9`` layer and drags to the size
they have room for, inside a named ``PCB_GROUP`` so the drawing has an identity
KiCad itself labels it with. It is a board-level graphic and not a footprint's,
because KiCad's point editor only puts drag handles on board-level items: the
rectangle is sized on the board, not by sliders in a form, and the plugin reads
back whatever was drawn.

What is *in* the rectangle is the flow's own, and stays in the flows. The
antenna wizard's marker carries a feed arrow on one edge -- the one thing the
user gets to choose about where the feed enters -- which is that marker's half
of the story (``markers/area_marker.py``); the coupler designer's carries
nothing but the rectangle, its ports being decided by the topology rather than
by anybody's preference. What they share, and what is here, is the rectangle:

  * ``square_outline`` -- the repair that keeps a dragged outline a rectangle.
    KiCad will not let a *rectangle graphic* out of square (it is two opposite
    corners), but a marker turned off a cardinal angle cannot be a rectangle
    graphic at all and is drawn as a four-point polygon, which can be dragged
    corner by corner into a trapezium. This reads such a drag the way KiCad
    reads a rectangle's and puts the shape back;
  * reading an outline back off the board, whichever of the two it is drawn as,
    and writing one to it (``write_outline`` picks which of the two to be);
  * the **turn**: how far a marker has been turned (``angle_of``), the
    rectangle it is in its own frame (``derotate``), and turning points to
    match it (``turn_points``) -- in the degrees KiCad means everywhere, which
    is the one thing about an area marker the board cannot say for itself;
  * where a fresh one is dropped, and which User layer a placed one is on.

**What a marker module has to be.** A design names the module its area is
drawn with (``AbstractDesign.area_marker``), so `design area` and the window
place whichever marker a topology asks for without knowing which it got. Five
names carry that, and every marker module here answers to all five:

    MARKER_NAME                 the identity its groups' labels start with
                                (``label`` / ``tag_of``)
    placed_markers(board)       the markers on this board, in board order
    place_marker(board, user_n, w_mm, h_mm, *, at=None, **knobs)
                                draw one, answer at least ``{"at": (x, y)}``;
                                ``knobs`` are exactly the design's declared
                                ``area_params`` (emkit/agent/areaverb.py);
                                a flow that tags its markers also takes
                                ``tag=``
    read(marker)                decode a placed one; ``area`` is the derotated
                                rectangle ``(x0, y0, x1, y1)`` and is the one
                                key every marker promises. Raises ValueError
                                on a marker nobody can read
    marker_layer_name(marker)   the ``User.N`` it is drawn on, None off them

``read`` returns the rest of what *that* marker carries, and the turn is where
the two here honestly differ: a plain rectangle has one angle
(``angle_deg``/``centre``), while a marker with a feed arrow on it has two --
the off-grid residual the copper is solved against (``rot_deg``/``pivot``) and
the whole rotation the arrow reveals (``angle_deg``). Naming them alike would
mean either renaming a key a saved scan spec already holds or making one flow
disagree with its own ``Layout.angle_deg``, and neither buys a caller
anything: what a generic caller wants is ``area``.

Frames: KiCad mm, Y down, board coordinates. The pure helpers have no pcbnew
dependency; the board half reaches it lazily through ``boardshapes`` /
``feed_marker``.
"""

import math

from . import boardshapes, feed_marker, markergeom

MIN_SIDE_MM = 2.0  # smallest rectangle side worth marking
_TOL_MM = markergeom.TOL_MM  # endpoint-matching / axis-alignment tolerance
_PLACEMENT_MARGIN_MM = 5.0  # gap left between the board outline and a
# freshly placed marker (see drop_spot)
_SQUARE_TOL = 0.0002  # |cos| between two outline edges still called a right
# angle (square_outline) -- 0.01 degrees, which no drag lands inside by
# accident and every undragged corner is well within


# --------------------------------------------------------------------------- #
# Pure geometry
# --------------------------------------------------------------------------- #
def centred_rect(at, w_mm, h_mm):
    """The rectangle ``w_mm`` × ``h_mm`` about the centre ``at``, as
    ``[x0, y0, x1, y1]`` in KiCad mm.

    What a marker asked for by its middle and its size actually covers: the
    caller compares it against the board outline, and it is what a later read
    decodes back off the board. Here rather than in whatever is placing one,
    because ``agent/`` computes nothing (tests/test_agent_layout.py) and
    because the window sizes the same rectangle the same way.
    """
    x, y = at
    return [
        round(x - w_mm / 2, 3),
        round(y - h_mm / 2, 3),
        round(x + w_mm / 2, 3),
        round(y + h_mm / 2, 3),
    ]


def middle(rect):
    """The centre of ``[x0, y0, x1, y1]`` as ``(x, y)`` mm, rounded to the
    thousandth a caller can type back in."""
    x0, y0, x1, y1 = rect
    return (round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3))


def contains(outer, inner):
    """Whether ``inner`` lies wholly within ``outer`` -- two
    ``[x0, y0, x1, y1]`` in the same frame. Touching counts as inside.

    Asked of a placed marker against the board outline, and *reported* rather
    than enforced: a marker hanging off the edge is a thing to say plainly and
    the user's to judge, the window's own default drop being outside it.
    """
    return (
        inner[0] >= outer[0]
        and inner[1] >= outer[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )


def unit_vector(point, origin):
    """The unit vector from ``origin`` to ``point``, or None when they
    coincide."""
    dx, dy = point[0] - origin[0], point[1] - origin[1]
    length = math.hypot(dx, dy)
    return None if length <= _TOL_MM else (dx / length, dy / length)


def square_outline(corners):
    """The rectangle a dragged outline means, from its four ``corners`` (mm, in
    board order) — the repair that keeps a *rotated* marker as unbreakable as
    an upright one.

    An upright marker's rectangle is a KiCad rectangle graphic, and KiCad will
    not let anyone drag it out of square: a rectangle is two opposite corners,
    so moving one handle moves the two beside it. A turned marker cannot be one
    (a rectangle graphic is always axis-aligned), so it is drawn as a four-point
    polygon — and a polygon *can* be dragged out of square, one vertex at a
    time. This puts it back, reading the drag the way KiCad reads a rectangle's:
    the corner opposite the one that moved is the anchor, and the two edges that
    did not move are the frame.

    Which corner moved is recoverable because the other three did not: exactly
    one corner has both of its non-adjacent edges still perpendicular to each
    other. (An edge dragged sideways — two corners moving together — leaves the
    same signature, and is squared the same way.) A drawing where no corner
    qualifies (two independent drags, or a corner KiCad's polygon editor
    *added*) has no such reading, and falls back to the bounding box in the
    frame of its longest edge: the area is then whatever was drawn, squared up,
    rather than an error the user can't act on.

    Returns four corners in the same order they came in, so the outline keeps
    its winding — and returns them unchanged, to the float, for a rectangle
    that was never dragged out of square."""
    if len(corners) == 4:
        if is_rectangle(corners):
            return list(corners)  # untouched, to the float
        for i in range(4):
            squared = _square_about(corners, i)
            if squared is not None:
                return squared
    return _square_by_bbox(corners)


def is_rectangle(corners):
    """Whether four corners already are one — every angle a right angle. The
    common case by far: it is what a designer finds every time it looks at a
    marker nobody dragged, and answering it here is what lets those be handed
    straight back rather than rebuilt through float arithmetic that would move
    them a nanometre and call it a change."""
    for i in range(4):
        u = unit_vector(corners[i - 1], corners[i])
        v = unit_vector(corners[(i + 1) % 4], corners[i])
        if u is None or v is None or abs(u[0] * v[0] + u[1] * v[1]) > _SQUARE_TOL:
            return False
    return True


def _square_about(corners, i):
    """``corners`` rebuilt as a rectangle on the assumption that corner ``i``
    is the one that moved: the anchor is the corner opposite it and the frame
    is the two edges that don't touch it. None when those two edges are not
    perpendicular — which is what says corner ``i`` is not the one that
    moved."""
    p, anchor = corners[i], corners[(i + 2) % 4]
    u = unit_vector(corners[(i + 1) % 4], anchor)  # anchor -> the neighbour of p
    v = unit_vector(corners[(i + 3) % 4], anchor)  # anchor -> its other neighbour
    if u is None or v is None or abs(u[0] * v[0] + u[1] * v[1]) > _SQUARE_TOL:
        return None
    a = (p[0] - anchor[0]) * u[0] + (p[1] - anchor[1]) * u[1]
    b = (p[0] - anchor[0]) * v[0] + (p[1] - anchor[1]) * v[1]
    along = (anchor[0] + a * u[0], anchor[1] + a * u[1])
    across = (anchor[0] + b * v[0], anchor[1] + b * v[1])
    squared = [None] * 4
    squared[i] = (along[0] + b * v[0], along[1] + b * v[1])
    squared[(i + 1) % 4] = along
    squared[(i + 2) % 4] = anchor
    squared[(i + 3) % 4] = across
    return squared


def _square_by_bbox(corners):
    """The fallback repair: the bounding box of ``corners`` in the frame of
    their longest edge, as four corners in that frame's order. For an outline
    no single drag explains — the user moved two corners, or KiCad's polygon
    editor added one."""
    edges = [(corners[i], corners[(i + 1) % len(corners)]) for i in range(len(corners))]
    (a, b) = max(edges, key=lambda e: math.dist(e[0], e[1]))
    u = unit_vector(b, a) or (1.0, 0.0)
    v = (-u[1], u[0])
    us = [(p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] for p in corners]
    vs = [(p[0] - a[0]) * v[0] + (p[1] - a[1]) * v[1] for p in corners]
    lo_u, hi_u, lo_v, hi_v = min(us), max(us), min(vs), max(vs)

    def at(su, sv):
        return (a[0] + su * u[0] + sv * v[0], a[1] + su * u[1] + sv * v[1])

    return [at(lo_u, lo_v), at(hi_u, lo_v), at(hi_u, hi_v), at(lo_u, hi_v)]


def centre_of(corners):
    """The middle of an outline -- the point a marker is turned about, and the
    one point of it a turn leaves where it was."""
    return (
        sum(p[0] for p in corners) / len(corners),
        sum(p[1] for p in corners) / len(corners),
    )


def turn_points(points, angle_deg, pivot):
    """``points`` turned ``angle_deg`` **counter-clockwise on screen** about
    ``pivot`` -- the degrees KiCad means by an orientation, everywhere a user
    types or reads one.

    The board frame has Y downward, so screen-counter-clockwise is
    mathematically clockwise in it and the angle goes into ``rotate_pt``
    negated. One place where that sign is reasoned about, since both markers
    and everything drawn to match them turn through here."""
    if not angle_deg:
        return [tuple(p) for p in points]  # exact coordinates for an unturned one
    return [markergeom.rotate_pt(p, -float(angle_deg), pivot) for p in points]


def angle_of(corners):
    """How far an outline has been turned, in degrees counter-clockwise on
    screen, 0 for one drawn square to the board.

    Measured off the **first edge** of the outline, which is what carries the
    answer past 90 degrees: a rectangle looks the same every quarter turn, but
    the corners come back in the order they were written, so the edge that was
    drawn along +X says where +X went. A rectangle KiCad still holds as a
    *rectangle graphic* is upright by construction and reads 0 -- a turned
    marker is a polygon (``write_outline``), and that is where the full turn
    survives."""
    u = unit_vector(corners[1], corners[0])
    if u is None:
        return 0.0
    return round(math.degrees(math.atan2(-u[1], u[0])), 4) % 360.0


def derotate(corners):
    """A dragged, turned outline read as ``(angle_deg, (x0, y0, x1, y1),
    centre)``: how far it is turned, the rectangle it is in its **own** frame,
    and the point it turns about.

    The rectangle comes back derotated because that is the frame a design is
    solved in: a structure fitted to the area is laid out square and turned
    onto the board afterwards (``turn_points``), exactly as the marker was."""
    centre = centre_of(corners)
    angle = angle_of(corners)
    square = turn_points(corners, -angle, centre)
    return angle, bounds_mm(square), centre


def bounds_mm(corners):
    """``(x0, y0, x1, y1)`` round the corners, normalized."""
    xs = [x for x, _ in corners]
    ys = [y for _, y in corners]
    return (min(xs), min(ys), max(xs), max(ys))


def size_mm(corners):
    """``(width, height)`` of the outline's bounding box."""
    x0, y0, x1, y1 = bounds_mm(corners)
    return (x1 - x0, y1 - y0)


# --------------------------------------------------------------------------- #
# Board-facing (pcbnew imported lazily downstream)
# --------------------------------------------------------------------------- #
def label(name, tag, caption):
    """The group label a marker is drawn under: ``"Name[tag]: caption"``, or
    ``"Name: caption"`` with no tag.

    The tag is for a flow that keeps more than one marker on a board and has
    to tell them apart (the coupler designer's parts); KiCad draws the label
    over the group, so the tag is on the board where the user sees it, and the
    board stays the one record of which rectangle is which. A flow with one
    marker to a board leaves it out, and its label is what it always was."""
    return f"{name}[{tag}]: {caption}" if tag else f"{name}: {caption}"


def tag_of(group, name):
    """The tag in a marker group's label (``label``), or None for an untagged
    one. Whatever stands between the name and the caption that is *not* one
    bracketed tag comes back as its raw text -- a label the user edited into
    something else is the flow's to refuse, by what it says, not this
    function's to guess at."""
    text = str(group.GetName())
    if not text.startswith(name):
        return None
    head = text[len(name) :].split(":", 1)[0].strip()
    if not head:
        return None
    if head.startswith("[") and head.endswith("]") and len(head) > 2:
        return head[1:-1]
    return head


def placed_markers(board, name):
    """Every area marker of that identity on the board, in board order — the
    groups whose name *starts with* ``name`` (the rest of it is the caption
    KiCad draws with the group)."""
    return boardshapes.groups_labelled(board, name)


def outline_corners_mm(shape):
    """A marker outline's four corners in board mm, whichever way it is drawn:
    a rectangle graphic while the marker sits on the grid, a four-point polygon
    once it has been turned off one."""
    kind = boardshapes.kind_of(shape)
    if kind == "rect":
        return boardshapes.rect_corners_mm(shape)
    return boardshapes.poly_points_mm(shape)


def outlines_of(marker):
    """The outline graphics in a marker group: the rectangles and polygons,
    skipping whatever else the flow keeps in there (the antenna's feed arrow is
    a footprint, and a footprint is not an outline)."""
    return [
        item
        for item in boardshapes.group_items(marker)
        if boardshapes.kind_of(item) in ("rect", "poly")
    ]


def draw_rect(board, layer_id, name, corners, stroke_mm):
    """A new area marker: one rectangle graphic on ``layer_id``, in a group
    named ``name``. Returns the group.

    The rectangle is drawn as a KiCad *rectangle* because a fresh marker is
    upright; it becomes a polygon if and when the user turns it, which is
    KiCad's own doing and what ``outline_corners_mm`` reads back either way."""
    group = boardshapes.new_group(board, name)
    shape = boardshapes.add_shape(board, "rect")
    boardshapes.set_rect(shape, layer_id, bounds_mm(corners), stroke_mm)
    boardshapes.add_to_group(group, shape)
    return group


def write_outline(shape, layer_id, corners, stroke_mm, force_poly=False):
    """Write four ``corners`` into a placed outline ``shape``: as a KiCad
    *rectangle* when they are axis-aligned and as a four-point *polygon* when
    they are not -- a rectangle graphic is two opposite corners and can only
    ever be upright. ``boardshapes.become`` switches the kind in place, so the
    marker stays the same item (and the same thing on KiCad's undo stack)
    through a turn.

    ``force_poly`` keeps a turned marker a polygon even where the turn lands it
    back on the axes -- a quarter turn, which is upright and is *not* the same
    marker: a rectangle graphic would read back as a turn of zero with its
    sides swapped, and the part drawn in it would come out lying the other way.
    A flow whose marker means nothing past 90 degrees (a feed arrow says which
    edge is which) leaves it off and gets KiCad's own rectangle handles back.

    ``layer_id`` of None keeps the shape on the layer it is drawn on."""
    xs = sorted(p[0] for p in corners)
    ys = sorted(p[1] for p in corners)
    upright = (
        abs(xs[0] - xs[1]) <= _TOL_MM
        and abs(xs[2] - xs[3]) <= _TOL_MM
        and abs(ys[0] - ys[1]) <= _TOL_MM
        and abs(ys[2] - ys[3]) <= _TOL_MM
    )
    if upright and not force_poly:
        boardshapes.become(shape, "rect")
        boardshapes.set_rect(shape, layer_id, (xs[0], ys[0], xs[3], ys[3]), stroke_mm)
    else:
        boardshapes.become(shape, "poly")
        boardshapes.set_outline_poly(shape, layer_id, corners, stroke_mm)
    return shape


def layer_id_of(marker):
    """The pcbnew layer id a placed marker is drawn on, or None when it holds
    no outline."""
    outlines = outlines_of(marker)
    return outlines[0].GetLayer() if outlines else None


def layer_name_of(marker):
    """The ``User.N`` name of the layer a placed marker sits on, or None when
    it has no shapes or they're off the User layers."""
    layer_id = layer_id_of(marker)
    if layer_id is None:
        return None
    return next(
        (f"User.{n}" for n in range(1, 10) if feed_marker.user_layer_id(n) == layer_id),
        None,
    )


def drop_spot(board, w_mm):
    """Where a fresh marker goes: just clear of the board outline's right
    edge, vertically centered on it, so it stands out on a dense board instead
    of landing buried among existing copper — the user drags it where it
    belongs anyway. Falls back to the middle of everything on the board when
    there is no Edge.Cuts outline yet to sit beside
    (GetBoardEdgesBoundingBox answers an empty box). Returns (x, y) in KiCad
    mm."""
    import pcbnew

    edges = board.GetBoardEdgesBoundingBox()
    if edges.GetWidth() <= 0 or edges.GetHeight() <= 0:
        box = board.GetBoundingBox()
        return (
            pcbnew.ToMM(int(box.GetX() + box.GetWidth() // 2)),
            pcbnew.ToMM(int(box.GetY() + box.GetHeight() // 2)),
        )
    x = edges.GetX() + edges.GetWidth() + pcbnew.FromMM(_PLACEMENT_MARGIN_MM)
    return (
        pcbnew.ToMM(int(x)) + float(w_mm) / 2,
        pcbnew.ToMM(int(edges.GetY() + edges.GetHeight() // 2)),
    )
