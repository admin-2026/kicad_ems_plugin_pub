"""The area marker on a board: finding it, reading it, drawing it, and
moving, turning and re-layering it in place.

Part of :mod:`markers.area_marker`."""

from ...emkit.markers import area_rect, boardshapes, feed_marker, markergeom
from . import markgeom


# --------------------------------------------------------------------------- #
# Board-facing: place, sync, rotate, decode (pcbnew imported lazily downstream)
# --------------------------------------------------------------------------- #
def placed_markers(board):
    """Every area marker on the board, in board order — the groups whose name
    starts with MARKER_NAME (the rest of it is the caption KiCad draws with it,
    GROUP_NAME). A whole-marker footprint from the versions before the marker
    was draggable is not one of these and is not looked for: the wizard's board
    sync converts it first (legacy/area_marker_v1.py)."""
    return boardshapes.groups_labelled(board, markgeom.MARKER_NAME)


def _is_footprint(item):
    """Whether a group member is a footprint (the feed arrow) rather than a
    graphic (the rectangle). Duck-typed on a footprint's own accessor, so no
    pcbnew class has to be imported to ask."""
    return hasattr(item, "GraphicalItems")


def marker_shapes(marker):
    """Every graphic a placed marker is drawn with, in a stable order — the
    rectangle, and the arrow footprint's own shapes flattened in beside it (so
    a layer move or a layer reading covers the whole marker, not the half of it
    that isn't inside a footprint)."""
    shapes = []
    for item in boardshapes.group_items(marker):
        if _is_footprint(item):
            shapes.extend(_graphics_of(item))
        elif boardshapes.kind_of(item) is not None:
            shapes.append(item)
    return shapes


def _graphics_of(fp):
    """A footprint's drawn shapes (text and anything else dropped)."""
    return [item for item in fp.GraphicalItems() if getattr(item, "GetShape", None)]


def _parts(marker):
    """A marker group's two members: ``(outline shape, arrow footprint)`` — the
    rectangle (a polygon once it has been turned off a cardinal angle) and the
    feed arrow.

    The arrow is a footprint and not five loose segments precisely so that it
    *can't* be taken apart: inside a group every board shape is selectable on
    its own, so a five-segment arrow could be dragged one segment at a time
    into something that is no longer an arrow. A footprint's graphics can't be
    selected on the board at all, so the arrow moves and rotates as one thing
    or not at all — which is exactly what it means.

    Raises ValueError when the group no longer holds exactly those two: someone
    deleted one, or added something, and the wizard is not going to guess."""
    outline, arrows = [], []
    for item in boardshapes.group_items(marker):
        if _is_footprint(item):
            if str(item.GetFPID().GetLibItemName()) == markgeom.FEED_NAME:
                arrows.append(item)
        elif boardshapes.kind_of(item) in ("rect", "poly"):
            outline.append(item)
    if len(outline) != 1 or len(arrows) != 1:
        raise ValueError(
            "the area marker's group no longer holds one rectangle and one "
            "feed arrow; regenerate the marker"
        )
    return outline[0], arrows[0]


def segments_mm(marker):
    """A placed marker's drawing as ``((x0, y0), (x1, y1))`` mm pairs in board
    coordinates, ready for _decode_segments: the rectangle's four sides
    (whether it is drawn as a rectangle or, turned, as a polygon) plus the
    arrow's five segments."""
    ids = boardshapes.kind_ids()
    segments = []
    for shape in marker_shapes(marker):
        segments.extend(boardshapes.outline_segments_mm(shape, ids))
    return segments


def marker_layer_id(marker):
    """The pcbnew layer id a placed marker is drawn on, or None when it holds
    no shapes. The marker's layer is also where the wizard draws a candidate
    that doesn't fit (preview.draw)."""
    shapes = marker_shapes(marker)
    return shapes[0].GetLayer() if shapes else None


def marker_layer_name(marker):
    """The ``User.N`` name of the layer a placed marker sits on, or None when
    it has no shapes or they're off the User layers."""
    layer_id = marker_layer_id(marker)
    if layer_id is None:
        return None
    return next(
        (f"User.{n}" for n in range(1, 10) if feed_marker.user_layer_id(n) == layer_id),
        None,
    )


def marker_layer(marker):
    """The placed marker's own layer as ``(name, layer_id)`` -- where the
    wizard draws a candidate that does not fit the area, instead of on copper
    (preview.draw). Raises ValueError when the marker isn't on a User layer,
    which is the one case there is nowhere to put it."""
    name, layer_id = marker_layer_name(marker), marker_layer_id(marker)
    if name is None or layer_id is None:
        raise ValueError(
            "the area marker is not drawn on a User layer; regenerate the marker"
        )
    return name, layer_id


def read(marker):
    """The placed marker decoded off the board (see _decode_segments), plus
    ``layer`` (its ``User.N`` name, None when off the User layers),
    and ``angle_deg`` (its whole rotation on the board, KiCad's own convention —
    feed_angle_deg). Raises ValueError on a broken marker.

    ``read`` is the name every area marker answers to (the contract is written
    down in ``emkit/markers/area_rect.py``): the coupler's returns the
    rectangle and its turn, this one returns the same with the feed arrow's
    edge and position beside it. A caller that only wants the rectangle asks
    both the same way, which is what lets `design area` place either."""
    d = markgeom._decode_segments(segments_mm(marker))
    d["layer"] = marker_layer_name(marker)
    d["angle_deg"] = markgeom.feed_angle_deg(d)
    return d


def place_marker(
    board, user_n, w_mm, h_mm, *, feed_frac, feed_edge="bottom", tri_w_mm=None, at=None
):
    """Draw a new area marker on ``board``: a rectangle ``w_mm`` × ``h_mm``
    with the feed arrow on one edge at ``feed_frac``, gathered into a group
    (build_marker, which is where what a marker is made of is written down).

    Everything past the rectangle is keyword-only, and named as the design
    that declares it names the knob: `design area` places whichever marker a
    topology asks for by handing its declared knobs straight through
    (``areaverb.knobs``), and a positional arrow is an arrow only this
    marker's own callers can pass.

    ``at`` is where its centre goes, in KiCad mm. Without one it lands just
    outside the board outline's right edge (see _drop_spot), which is the
    window's answer and assumes what the window can assume: that the marker is
    about to be dragged. A caller that cannot drag says where it goes.

    ``feed_edge`` is which side the feed enters from (the _INWARD names; "bottom"
    is the max-Y one). The window always draws "bottom" and lets the arrow be
    dragged to another side, which is the same journey through ``pin_feed``
    this takes -- a point on the asked-for edge is nearest that edge, so a
    marker drawn here and one dragged there are the same marker.

    ``tri_w_mm`` is the feed triangle's visual base width (None = auto; the stem
    is always half that).

    Returns the ``pin_feed`` result with the drop point folded in as ``at``:
    where the rectangle went, and where on which edge the feed ended up. The
    drawn feed is not simply the ``feed_frac`` that was asked for -- ``pin_feed``
    slides it clear of the corners -- and a caller with no window to look at
    has no other way to learn that, nor where the port it now has to drive
    actually is (agent/design.py hands both straight to feed_marker)."""
    import pcbnew

    if feed_edge not in markgeom._INWARD:
        raise ValueError(f"'{feed_edge}' is not an edge of the area marker")
    layer_id = feed_marker.check_layer(board, user_n)
    cx, cy = at if at is not None else markgeom._drop_spot(board, w_mm)
    x0, y0, x1, y1 = markgeom._local_rect(w_mm, h_mm)  # also the too-small check
    area = (cx + x0, cy + y0, cx + x1, cy + y1)
    pinned = markgeom.pin_feed(
        area, markgeom.edge_point(area, feed_edge, feed_frac), tri_w_mm
    )
    build_marker(
        board, layer_id, markgeom.rect_corners(area), pinned["segments"], pinned["dots"]
    )
    pcbnew.Refresh()
    return dict(pinned, at=(round(cx, 3), round(cy, 3)))


def build_marker(board, layer_id, corners, arrow, dots):
    """Draw a marker on ``board`` from finished board-frame geometry — the
    outline's four ``corners`` and the feed ``arrow`` segments and ``dots``
    (a pin_feed result, in the same frame) — and return the group holding them.

    The one place a marker is made, so there is one answer to what a marker *is*
    (a group of a draggable outline and a rigid arrow footprint, named so that
    KiCad's own label says what to do with it): Place builds a fresh one through
    here, and so does the conversion of a marker an older plugin drew as a
    single footprint (legacy/area_marker_v1.py)."""
    group = boardshapes.new_group(board, markgeom.GROUP_NAME)
    outline = boardshapes.add_shape(board, "rect")
    _write_outline(outline, corners, layer_id)  # a rect, or a poly if turned
    boardshapes.add_to_group(group, outline)
    boardshapes.add_to_group(group, _new_arrow(board, layer_id, arrow, dots))
    return group


def _new_arrow(board, layer_id, arrow, dots):
    """The feed arrow of a marker being built: a board_only footprint of its
    own, added to the board with its origin on the feed point and its shapes
    drawn around that (``_arrow_local``). Its orientation is left at zero and
    stays there — the arrow is aimed by the geometry written into it, not by a
    footprint angle whose sign convention differs between KiCad versions."""
    import pcbnew

    from ...emkit.kicad.compat import vec2

    segments, local_dots = _arrow_local(arrow, dots)
    fp = feed_marker._build_footprint(
        board,
        markgeom.FEED_NAME,
        "AREAFEED",
        layer_id,
        segments,
        markgeom.LINE_STROKE_MM,
        local_dots,
    )
    board.Add(fp)
    # The footprint's origin is the feed point, which is where the dot sits
    # (_arrow_local drew everything as offsets from it).
    (fx, fy) = dots[0][0]
    fp.SetPosition(vec2(pcbnew.FromMM(fx), pcbnew.FromMM(fy)))
    return fp


def _arrow_local(segments, dots):
    """An arrow's board-frame ``segments`` and ``dots`` moved into the frame of
    the footprint that carries them: origin on the feed point, which is where
    the dot sits (markergeom.arrow_dot) and where the footprint is placed."""
    (fx, fy) = dots[0][0]
    local = [((a[0] - fx, a[1] - fy), (b[0] - fx, b[1] - fy)) for (a, b) in segments]
    return local, [((x - fx, y - fy), r) for ((x, y), r) in dots]


def set_layer(marker, layer_id):
    """Move every shape of a placed marker to ``layer_id`` — the Advanced
    pane's Marker-layer pick, applied to the marker already on the board.
    Nothing is removed or re-added: a shape KiCad loaded with the board is
    KiCad's, and unlinking one from a plugin is a use-after-free
    (feed_marker._detach_item spells the rule out). An item already on the
    layer is left alone: this runs on every look at the board, and the common
    case is a pick nothing has changed."""
    if layer_id is None:
        return marker
    for shape in marker_shapes(marker):
        if shape.GetLayer() != layer_id:
            shape.SetLayer(layer_id)
    return marker


def sync_marker(marker, tri_w_mm=None, layer_id=None):
    """Bring a placed marker back into line with itself, in place, and answer
    it decoded (read). Three things, in this order:

    1. the layer, when ``layer_id`` says so (set_layer);
    2. the **outline**, squared back into a rectangle if a drag left it out of
       square (square_outline). Only a *turned* marker can be — an upright one
       is a KiCad rectangle, which KiCad keeps square itself;
    3. the **feed arrow**, landed back on whichever edge it now sits nearest,
       squared to it (repin_geometry).

    That is the whole board→plugin direction: whatever the user dragged is
    taken as what they meant, and the marker is left saying it cleanly. The
    rectangle's *size* is never argued with — only its squareness.

    ``tri_w_mm`` sets the triangle's visual width (None keeps the drawn one).

    Nothing is written that doesn't have to be (pin_is_current, and the outline
    only when it moved): this runs on every look at the board, and the ordinary
    case is a marker nobody touched."""
    import pcbnew

    set_layer(marker, layer_id)
    outline, arrow_fp = _parts(marker)
    wrote = _square_placed_outline(outline, layer_id)
    segments = segments_mm(marker)
    arrow, dots, pinned = markgeom.repin_geometry(segments, tri_w_mm)
    if not markgeom.pin_is_current(segments, pinned):
        _write_arrow(arrow_fp, arrow, dots, layer_id)
        wrote = True
    if wrote:
        pcbnew.Refresh()
    return read(marker)


def _square_placed_outline(outline, layer_id=None):
    """Square a placed outline shape back into a rectangle if a drag pulled it
    out of one (square_outline), and say whether anything was written.

    A rectangle that comes back axis-aligned is written as a KiCad *rectangle*
    and a turned one as a polygon (boardshapes.become switches the shape in
    place, so it stays the same item): on the grid the marker gets KiCad's own
    rectangle handles, which cannot be dragged out of square in the first
    place."""
    corners = markgeom.outline_corners_mm(outline)
    if len(corners) < 3:
        raise ValueError(
            "the area marker's rectangle has no corners to read; regenerate the marker"
        )
    squared = markgeom.square_outline(corners)
    if all(
        markergeom.near(a, b, markgeom._PIN_TOL_MM) for a, b in zip(corners, squared)
    ):
        return False
    _write_outline(outline, squared, layer_id)
    return True


def _write_outline(outline, corners, layer_id=None):
    """Write four ``corners`` into this marker's outline shape (the core's
    ``write_outline``): a rectangle while they are axis-aligned, a polygon once
    they are not.

    No ``force_poly`` here: this marker carries a feed arrow, so which edge is
    which is drawn on it and a quarter turn is read off the arrow rather than
    off the rectangle's corner order. An upright marker gets KiCad's own
    rectangle handles back, which cannot be dragged out of square at all."""
    return area_rect.write_outline(outline, layer_id, corners, markgeom.LINE_STROKE_MM)


def _write_arrow(arrow_fp, segments, dots, layer_id=None):
    """Move the feed-arrow footprint onto ``segments``/``dots`` (board-frame
    mm): its origin goes on the feed point and its shapes are rewritten around
    it, squared to zero orientation.

    The footprint is moved and its graphics rewritten in place — never removed
    and re-added, and never rotated by a footprint angle (see _new_arrow).
    Squaring the orientation first is what lets the fresh geometry go in as
    plain offsets from the feed point: a user who rotated the arrow themselves
    (R) has it taken back to the edge it belongs on, which is where the arrow
    means anything at all."""
    import pcbnew

    from ...emkit.kicad.compat import vec2

    local_segments, local_dots = _arrow_local(segments, dots)
    (fx, fy) = dots[0][0]
    arrow_fp.SetOrientationDegrees(0)
    arrow_fp.SetPosition(vec2(pcbnew.FromMM(fx), pcbnew.FromMM(fy)))
    feed_marker._rewrite_marker(arrow_fp, local_segments, local_dots, layer_id)
    return arrow_fp


def rotate_marker(marker, angle_deg, tri_w_mm=None):
    """Turn a placed marker to ``angle_deg`` about its own centre — the one
    thing about the marker that cannot be done on the board.

    KiCad rotates a selection by its rotation *step* (Preferences → PCB Editor
    → Editing Options), and only a footprint carries an angle anyone can type;
    a group of graphics has none. So the wizard keeps this one control, in the
    same degrees KiCad means everywhere else: counter-clockwise on screen, 0
    for a marker as it is placed (feed edge along the bottom, arrow pointing up
    the screen). The rectangle's size and the feed's place along its edge are
    untouched — this is a turn, not a reshape.

    The outline becomes a polygon off the cardinal angles and a rectangle back
    on them (_write_outline), and the arrow rides round with it and is repinned
    (sync_marker). Answers the marker decoded."""
    import pcbnew

    outline, arrow_fp = _parts(marker)
    corners = markgeom.outline_corners_mm(outline)
    pivot = (
        sum(p[0] for p in corners) / len(corners),
        sum(p[1] for p in corners) / len(corners),
    )
    # Screen-counter-clockwise (KiCad's convention, and the field's) is
    # mathematically clockwise in the Y-down board frame markergeom works in,
    # so the turn goes in negated.
    turn = -(float(angle_deg) - read(marker)["angle_deg"])
    _write_outline(
        outline, [markergeom.rotate_pt(p, turn, pivot) for p in corners], None
    )
    _turn_arrow(arrow_fp, turn, pivot)
    pcbnew.Refresh()
    return sync_marker(marker, tri_w_mm)


def _turn_arrow(arrow_fp, turn_deg, pivot):
    """Carry the feed-arrow footprint round with a rotating outline: its whole
    drawing rotated about ``pivot`` in the board frame (rotate_marker's own
    sense of the angle). Written as geometry rather than as a footprint
    orientation for the reason _new_arrow gives; sync_marker's repin squares it
    onto the turned edge straight after, so this only has to put it on the
    right side of the rectangle."""
    segments = markergeom.rotate_segments(
        feed_marker._segment_points_mm(arrow_fp), turn_deg, pivot
    )
    dots = [
        (markergeom.rotate_pt(center, turn_deg, pivot), radius)
        for center, radius in _arrow_dots_mm(arrow_fp)
    ]
    if dots:
        _write_arrow(arrow_fp, segments, dots)
    return arrow_fp


def _arrow_dots_mm(arrow_fp):
    """The feed-arrow footprint's dots as ``((x, y), radius)`` in board mm --
    what it is drawn with now, so a turn can carry them round."""
    import pcbnew

    dots = []
    for circle in feed_marker._circle_items(arrow_fp):
        center, edge = circle.GetStart(), circle.GetEnd()
        cx, cy = pcbnew.ToMM(int(center.x)), pcbnew.ToMM(int(center.y))
        dots.append(((cx, cy), abs(pcbnew.ToMM(int(edge.x)) - cx)))
    return dots
