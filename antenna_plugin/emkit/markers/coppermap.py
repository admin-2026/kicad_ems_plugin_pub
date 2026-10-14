"""What copper is on a layer, and whether it lands on the rectangles a flow is
about to fill.

Two halves, and both are the same question asked of two products: **the walk**
(``copper_shapes`` -- every track, via, zone fill, pad and copper graphic on one
layer, as plain geometry in KiCad mm) and **the test** (``first_hit`` -- the
first of a set of axis-aligned rectangles any of those shapes overlaps).

A shape is one of three tuples, which is the whole vocabulary here:

    ("point", (p, r))       a via or a round pad: centre + radius
    ("seg",   (a, b, hw))   a track or a drawn line: centreline + half-width
    ("poly",  pts)          a zone fill, a pad outline, a poured polygon

The rectangles are read in the frame the *part* is laid out in -- a coupler's
arms and an antenna's trace are axis-aligned there however the marker on the
board is turned -- so the board's copper is mapped into that frame first
(``to_local`` with the marker's angle and pivot) rather than every rectangle
being turned onto the board. One transform per shape, none per rectangle.

**It answers "worth a look", never "no".** Holes in a zone are treated as
filled, an arc is its chord, a pad whose outline the KiCad build won't give up
is its bounding box: everything here over-reports rather than miss metal, and
every caller is advisory -- a warning row, or a dialog with a "place anyway" in
it. A binding that differs across KiCad versions skips that feature instead of
raising, for the same reason.

The cost note is why ``first_hit`` takes the rectangles as a *set*: a ground
pour is thousands of vertices and the flows here ask on every keystroke, so the
copper is reduced once to what can reach the rectangles' common span
(``near_span``) and each rectangle then meets only the few edges that come
near. Asked one rectangle at a time it walked the whole pour per rectangle.
"""

from . import feed_marker, markergeom, preview


def inflate(rect, r):
    """``rect`` (x0, y0, x1, y1) grown by ``r`` on every side -- used to fold a
    track's half-width or a via's radius into a point/segment test."""
    x0, y0, x1, y1 = rect
    return (x0 - r, y0 - r, x1 + r, y1 + r)


def point_in_rect(p, rect):
    x0, y0, x1, y1 = rect
    return x0 <= p[0] <= x1 and y0 <= p[1] <= y1


def orient(a, b, c):
    """Signed area of triangle a-b-c (>0 CCW, <0 CW, 0 collinear)."""
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def on_span(a, b, c):
    """``c``, known collinear with a-b, lies within the a-b bounding span."""
    return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[
        1
    ] <= max(a[1], b[1])


def segments_cross(p1, p2, p3, p4):
    """True when segment p1-p2 meets segment p3-p4 (proper crossing or a
    collinear/endpoint touch)."""
    d1, d2 = orient(p3, p4, p1), orient(p3, p4, p2)
    d3, d4 = orient(p1, p2, p3), orient(p1, p2, p4)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return True
    return (
        (d1 == 0 and on_span(p3, p4, p1))
        or (d2 == 0 and on_span(p3, p4, p2))
        or (d3 == 0 and on_span(p1, p2, p3))
        or (d4 == 0 and on_span(p1, p2, p4))
    )


def rect_edges(rect):
    x0, y0, x1, y1 = rect
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [(corners[i], corners[(i + 1) % 4]) for i in range(4)]


def seg_hits_rect(a, b, rect):
    """Segment a-b intersects (or lies inside) the axis-aligned ``rect``."""
    if point_in_rect(a, rect) or point_in_rect(b, rect):
        return True
    return any(segments_cross(a, b, e0, e1) for e0, e1 in rect_edges(rect))


def point_in_poly(p, poly):
    """Ray-cast point-in-polygon for a closed ``poly`` (list of vertices)."""
    inside = False
    n = len(poly)
    for i in range(n):
        (xi, yi), (xj, yj) = poly[i], poly[(i + 1) % n]
        if (yi > p[1]) != (yj > p[1]):
            x_cross = xi + (p[1] - yi) * (xj - xi) / (yj - yi)
            if p[0] < x_cross:
                inside = not inside
    return inside


def poly_hits_rect(poly, rect):
    """Closed ``poly`` overlaps the axis-aligned ``rect``: an edge crosses the
    rectangle (covers a poly vertex inside it too), or the rectangle sits
    wholly inside the polygon (a rect corner inside it)."""
    if len(poly) < 3:
        return False
    if any(
        seg_hits_rect(poly[i], poly[(i + 1) % len(poly)], rect)
        for i in range(len(poly))
    ):
        return True
    x0, y0, x1, y1 = rect
    return any(point_in_poly(c, poly) for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


def shape_hits_rect(shape, rect):
    """Whether a copper ``shape`` overlaps ``rect``. A shape is one of
    ``("point", (p, r))`` (via / pad centre + radius), ``("seg", (a, b, hw))``
    (track centreline + half-width) or ``("poly", pts)`` (zone fill / pad
    outline)."""
    kind, data = shape
    if kind == "point":
        p, r = data
        return point_in_rect(p, inflate(rect, r))
    if kind == "seg":
        a, b, hw = data
        return seg_hits_rect(a, b, inflate(rect, hw))
    return poly_hits_rect(data, rect)


def to_local(shape, rot_deg, pivot):
    """``shape`` (board-frame mm) with its points mapped into the marker's
    derotated frame (rotate by ``-rot_deg`` about ``pivot``); the radius /
    half-width is rotation-invariant and passes through. A 0-degree marker maps
    identically."""

    def xf(p):
        return markergeom.rotate_pt(p, -rot_deg, pivot)

    kind, data = shape
    if kind == "point":
        p, r = data
        return ("point", (xf(p), r))
    if kind == "seg":
        a, b, hw = data
        return ("seg", (xf(a), xf(b), hw))
    return ("poly", [xf(p) for p in data])


def aabb_overlap(a, b):
    """Two axis-aligned mm bboxes (x0, y0, x1, y1) overlap (touching counts)."""
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def any_hit(shapes, rects):
    """Any copper shape overlapping any of the axis-aligned ``rects``."""
    return first_hit(shapes, rects) is not None


def first_hit(shapes, rects):
    """The first of ``rects`` any copper shape overlaps, or None -- the rect
    lets the overlap check say *where* it found metal.

    The rectangles are prepared for as a *set*, not tested one at a time: they
    all sit inside the area, so the copper is first reduced to what can reach
    their common span (``near_span``). Asked rect by rect instead, every one of
    the antenna's rectangles walked every vertex of every pour on the layer, and
    the wizard paid that product on every keystroke -- a ground pour is
    thousands of vertices, and the *clear* board is the slow case, since there
    is no early hit to stop at. Reduced, the pour costs one pass to find the
    handful of its edges that come near (or one answer to "does it cover them
    all"), and each rect then meets only those."""
    if not rects or not shapes:
        return None
    probes = near_span(shapes, union_bbox(rects))
    for r in rects:
        if any(probe_hits_rect(p, r) for p in probes):
            return r
    return None


def union_bbox(rects):
    """The one bbox covering every rect (they are all in the area together)."""
    return (
        min(r[0] for r in rects),
        min(r[1] for r in rects),
        max(r[2] for r in rects),
        max(r[3] for r in rects),
    )


def seg_bbox(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def shape_bbox(shape):
    """A copper shape's bbox with its radius / half-width folded in -- the
    cheap stand-in tested before the shape itself is."""
    kind, data = shape
    if kind == "point":
        (x, y), r = data
        return (x - r, y - r, x + r, y + r)
    if kind == "seg":
        a, b, hw = data
        return inflate(seg_bbox(a, b), hw)
    return (
        min(p[0] for p in data),
        min(p[1] for p in data),
        max(p[0] for p in data),
        max(p[1] for p in data),
    )


def near_span(shapes, span):
    """``shapes`` reduced to what can overlap a rectangle inside ``span``, as
    probes for ``probe_hits_rect``: shapes nowhere near it are dropped, and a
    polygon keeps only the edges that reach it.

    A polygon with no edge near ``span`` can't cross any rect in there, so it
    either contains every one of them or none -- one point test settles it for
    the whole set, and a polygon that settles it with "none" is dropped too.
    That is the whole-board ground pour: thousands of edges, none of them
    within reach of the antenna, either wrapped around the area or nowhere near
    it."""
    probes = []
    for shape in shapes:
        kind, data = shape
        if kind != "poly":
            if aabb_overlap(shape_bbox(shape), span):
                probes.append(shape)
            continue
        if len(data) < 3:  # not a polygon: overlaps nothing (poly_hits_rect)
            continue
        if not aabb_overlap(shape_bbox(shape), span):
            continue
        # The near edges keep their own bbox: an area drawn across the pour's
        # edge has hundreds of them in the span, and each rect only meets the
        # few that reach it.
        near = [
            (bb, a, b)
            for a, b, bb in (
                (a, b, seg_bbox(a, b)) for a, b in zip(data, data[1:] + data[:1])
            )
            if aabb_overlap(bb, span)
        ]
        # No edge near: the span (and so every rect in it) is wholly inside the
        # polygon or wholly outside it, and one probe point says which.
        covers = None if near else point_in_poly((span[0], span[1]), data)
        if covers is False:
            continue
        probes.append(("poly", (near, data, covers)))
    return probes


def probe_hits_rect(probe, rect):
    """Whether a ``near_span`` probe overlaps ``rect`` -- the same question
    ``shape_hits_rect`` answers, on a shape already reduced to the rect's
    neighbourhood. Points and segments are unreduced and go straight there."""
    kind, data = probe
    if kind != "poly":
        return shape_hits_rect(probe, rect)
    near, poly, covers = data
    if covers is not None:
        return covers
    if any(aabb_overlap(bb, rect) and seg_hits_rect(a, b, rect) for bb, a, b in near):
        return True
    # No edge of the polygon crosses this rect (the ones not kept can't reach
    # it -- the rect is inside the span they were rejected against), so the
    # rect is wholly inside the polygon or wholly outside: one corner decides
    # what poly_hits_rect asks of all four.
    return point_in_poly((rect[0], rect[1]), poly)


def copper_shapes(board, layer_id, clip, skip_names=()):
    """Every copper feature on ``layer_id`` whose board bbox overlaps ``clip``
    (mm bbox), as geometry shapes in board-frame KiCad mm (see
    shape_hits_rect for the shape kinds). Covers tracks/vias, zone fills, pads,
    board graphic shapes drawn on the copper layer (PCB_SHAPE -- copper poured
    as a filled polygon/rectangle or a drawn line, which carries no net and so
    isn't a zone or track) and the same graphics inside footprints. A part this
    plugin generated arrives through the pad walk: a design's copper is carried
    as the feed pad's custom shape (so that it has a net and can be routed to),
    which is why pads are read as their real outline where the build offers one
    and only fall back to a bounding box otherwise -- the box around a meandered
    arm is mostly empty space, and this walk decides whether copper is in the
    way. A zone/pad/graphic whose polygon binding differs across KiCad builds is
    skipped rather than raising (the callers are advisory).

    ``skip_names`` are LIB_ID item names whose footprints are passed over whole
    -- the asking flow's *own* drawings (its markers, and the sketch of the very
    candidate being judged), which are not copper anything collides with. Which
    names those are is the product's to say; the core knows its own two."""
    import pcbnew

    tom = pcbnew.ToMM
    # The core's own two are always skipped: a flow that draws with
    # ``preview.draw`` under the default name, or places a feed marker, is not
    # colliding with itself either.
    skipped = set(skip_names) | {feed_marker.MARKER_NAME, preview.PREVIEW_NAME}

    def mm(pt):
        return (tom(int(pt.x)), tom(int(pt.y)))

    def in_clip(item):
        return aabb_overlap(item_bbox_mm(item, tom), clip)

    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            if t.IsOnLayer(layer_id) and in_clip(t):
                yield ("point", (mm(t.GetPosition()), tom(int(t.GetWidth())) / 2.0))
        elif t.GetLayer() == layer_id and in_clip(t):
            yield (
                "seg",
                (mm(t.GetStart()), mm(t.GetEnd()), tom(int(t.GetWidth())) / 2.0),
            )

    for z in board.Zones():
        if z.IsOnLayer(layer_id) and in_clip(z):
            for poly in zone_polys(z, layer_id, mm):
                yield ("poly", poly)

    # Copper drawn as board graphics (a filled polygon/rectangle pour or a
    # line) has no net, so it's a PCB_SHAPE in GetDrawings(), not a zone/track.
    kinds = shape_kind_ids()
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_SHAPE) and d.GetLayer() == layer_id and in_clip(d):
            for shape in pcb_shape_geoms(d, kinds, mm, tom):
                yield shape

    for fp in board.GetFootprints():
        # The asking flow's own drawings are skipped whole: a preview footprint
        # is filled polys on the copper layer, and a sketch of the candidate
        # being judged is not copper it collides with. (The footprint a
        # placement writes is not one of these -- that one is real copper, and
        # is meant to be seen by the next candidate's check.)
        if str(fp.GetFPID().GetLibItemName()) in skipped:
            continue
        for pad in fp.Pads():
            if pad.IsOnLayer(layer_id) and in_clip(pad):
                for poly in pad_polys(pad, layer_id, mm, tom):
                    yield ("poly", poly)
        for item in fp.GraphicalItems():
            if is_graphic(item) and item.GetLayer() == layer_id and in_clip(item):
                for shape in pcb_shape_geoms(item, kinds, mm, tom):
                    yield shape


def is_graphic(item):
    """Whether a footprint item is a drawn shape rather than text or a zone --
    duck-typed on ``GetShape``, the way feed_marker picks a marker's segments
    out, because the class is ``FP_SHAPE`` on KiCad 6/7 and ``PCB_SHAPE`` from
    8 on and a missed shape here is a missed warning."""
    return getattr(item, "GetShape", None) is not None


def item_bbox_mm(item, tom):
    """A board item's bounding box as an (x0, y0, x1, y1) mm bbox."""
    bb = item.GetBoundingBox()
    x, y = tom(int(bb.GetX())), tom(int(bb.GetY()))
    return (x, y, x + tom(int(bb.GetWidth())), y + tom(int(bb.GetHeight())))


def bbox_poly(bb, tom):
    """A board item's bounding box as a 4-corner polygon in mm (a conservative
    stand-in for a pad's real outline -- enough for an advisory overlap)."""
    x, y = tom(int(bb.GetX())), tom(int(bb.GetY()))
    w, h = tom(int(bb.GetWidth())), tom(int(bb.GetHeight()))
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def pad_polys(pad, layer_id, mm, tom):
    """A pad's copper as vertex polygons (mm): its effective outline where the
    build exposes one, its bounding box where it does not.

    The outline matters for one pad in particular -- the generated antenna's,
    which is a custom pad shaped like the whole radiator, and whose bounding box
    would claim every millimetre of board the meander merely reaches around.
    ``GetEffectivePolygon`` takes nothing before KiCad 9 and a layer from 9 on
    (padstacks), so both are tried in that order; a build that offers neither
    falls back to the box, which leaves the walk coarse rather than blind."""
    getter = getattr(pad, "GetEffectivePolygon", None)
    for args in ((), (layer_id,)) if getter else ():
        try:
            polys = polyset_polys(getter(*args), mm)
        except Exception:
            continue
        if polys:
            return polys
    return [bbox_poly(pad.GetBoundingBox(), tom)]


def zone_polys(zone, layer_id, mm):
    """A zone's filled copper on ``layer_id`` as a list of vertex polygons
    (mm). Empty when the zone has no fill on that layer or the SHAPE_POLY_SET
    binding differs (older KiCad wants no layer arg); either way the check just
    misses that zone rather than failing the whole banner."""
    try:
        try:
            sps = zone.GetFilledPolysList(layer_id)
        except TypeError:
            sps = zone.GetFilledPolysList()
        return polyset_polys(sps, mm)
    except Exception:
        return []


def polyset_polys(sps, mm):
    """The outer outlines of a SHAPE_POLY_SET as vertex polygons (mm). Holes
    are ignored -- treating a cut-out as filled only over-reports, which is safe
    for an advisory overlap."""
    polys = []
    for i in range(sps.OutlineCount()):
        chain = sps.Outline(i)
        pts = [mm(chain.CPoint(j)) for j in range(chain.PointCount())]
        if len(pts) >= 3:
            polys.append(pts)
    return polys


def shape_kind_ids():
    """The PCB_SHAPE shape-type enum values on this KiCad build (SHAPE_T_* on
    6+, the older S_* names as a fallback), keyed by a stable short name."""
    import pcbnew

    def one(new, old):
        v = getattr(pcbnew, new, None)
        return v if v is not None else getattr(pcbnew, old, None)

    return {
        "seg": one("SHAPE_T_SEGMENT", "S_SEGMENT"),
        "rect": one("SHAPE_T_RECT", "S_RECT"),
        "circle": one("SHAPE_T_CIRCLE", "S_CIRCLE"),
        "arc": one("SHAPE_T_ARC", "S_ARC"),
        "poly": one("SHAPE_T_POLYGON", "S_POLYGON"),
    }


def pcb_shape_geoms(shape, kinds, mm, tom):
    """Copper shapes for one PCB_SHAPE graphic (a segment/arc line, a circle, a
    rectangle or a filled polygon). Its line width folds into the half-width /
    radius; an unrecognised shape falls back to its bounding box so it is never
    silently dropped."""
    st = shape.GetShape()
    hw = tom(int(shape.GetWidth())) / 2.0
    if st in (kinds["seg"], kinds["arc"]):  # arc approximated by its chord
        yield ("seg", (mm(shape.GetStart()), mm(shape.GetEnd()), hw))
    elif st == kinds["circle"]:
        yield ("point", (mm(shape.GetCenter()), tom(int(shape.GetRadius())) + hw))
    elif st == kinds["rect"]:
        a, b = mm(shape.GetStart()), mm(shape.GetEnd())
        x0, x1 = sorted((a[0], b[0]))
        y0, y1 = sorted((a[1], b[1]))
        yield ("poly", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    elif st == kinds["poly"]:
        try:
            for poly in polyset_polys(shape.GetPolyShape(), mm):
                yield ("poly", poly)
        except Exception:
            yield ("poly", bbox_poly(shape.GetBoundingBox(), tom))
    else:
        yield ("poly", bbox_poly(shape.GetBoundingBox(), tom))
