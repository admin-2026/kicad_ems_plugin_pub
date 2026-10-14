"""The area marker's geometry, pure: where the feed sits on the rectangle,
the arrow drawn there, and reading both back off the segments a board
holds -- turned or not.

Part of :mod:`markers.area_marker` (split from one 890-line module; the
package re-exports every name)."""

import math

from ...emkit.markers import area_rect, markergeom

# The marker's identity on the board: the start of its group's name (see
# GROUP_NAME), and the LIB_ID item name of the single footprint the marker used
# to be, which is how legacy/area_marker_v1.py finds one left over to convert.
MARKER_NAME = "AntennaAreaMarker"


# The feed arrow inside that group: its own footprint, so that KiCad will not
# let anyone drag it apart a segment at a time (see _parts).
FEED_NAME = "AntennaAreaFeed"


# KiCad draws a group's name over the group, so the name is a caption as well
# as an identity -- and the identity alone says what the marker is but not that
# it is something to take hold of. Everything about this marker is done on the
# board, behind the double-click that enters the group, so the name says so.
# Nothing is drawn for it: the words are already on the canvas, in KiCad's own
# label, and a text item of the plugin's own would be one more thing on the
# user's board to select, move and delete.
HINT_TEXT = "double-click to drag the area rectangle or move the feed arrow"


GROUP_NAME = f"{MARKER_NAME}: {HINT_TEXT}"


LINE_STROKE_MM = 0.15  # stroke width of the marker's rectangle and arrow


_TOL_MM = markergeom.TOL_MM  # endpoint-matching / axis-alignment tolerance


_EDGE_TOL_MM = 0.02  # vertex-on-rectangle-edge tolerance


_TRI_MARGIN_MM = 0.1  # triangle kept off the corners (decode needs


# the rectangle and triangle unconnected)
_PIN_TOL_MM = 0.002  # how near the drawn arrow has to be to the pinned one to


# be left alone (pin_is_current) -- under the decode's own 3-dp rounding, and
# far under the tolerance segments are joined up by
# The rectangle itself -- squaring a dragged outline, reading one back off the
# board, where a fresh one is dropped -- is the core's, shared with every other
# designer that marks an area (emkit/markers/area_rect.py). Spelled out here
# under the names this module has always used them by, since what is antenna
# about an area marker is the feed arrow below and not the rectangle it sits
# on.
square_outline = area_rect.square_outline


outline_corners_mm = area_rect.outline_corners_mm


_unit = area_rect.unit_vector


_drop_spot = area_rect.drop_spot


MIN_SIDE_MM = area_rect.MIN_SIDE_MM


# Unit inward normal of each rectangle edge (KiCad Y-down: "bottom" = max Y),
# used to check the decoded feed arrow points into the area -- and to aim a
# dragged one, which is why the order matters: a feed point equidistant from
# two edges (a corner) takes the first of them (pin_feed).
_INWARD = {
    "bottom": (0.0, -1.0),
    "top": (0.0, 1.0),
    "left": (1.0, 0.0),
    "right": (-1.0, 0.0),
}


def _edge_at(px, py, x0, y0, x1, y1):
    """The rectangle edge the point ``(px, py)`` lies on (within
    ``_EDGE_TOL_MM`` and between that edge's corners), or None when it is on
    none or — at a corner — on two. Names follow the Y-down frame: "bottom" is
    the max-Y edge."""
    on = []
    if abs(py - y1) <= _EDGE_TOL_MM and x0 - _EDGE_TOL_MM <= px <= x1 + _EDGE_TOL_MM:
        on.append("bottom")
    if abs(py - y0) <= _EDGE_TOL_MM and x0 - _EDGE_TOL_MM <= px <= x1 + _EDGE_TOL_MM:
        on.append("top")
    if abs(px - x0) <= _EDGE_TOL_MM and y0 - _EDGE_TOL_MM <= py <= y1 + _EDGE_TOL_MM:
        on.append("left")
    if abs(px - x1) <= _EDGE_TOL_MM and y0 - _EDGE_TOL_MM <= py <= y1 + _EDGE_TOL_MM:
        on.append("right")
    return on[0] if len(on) == 1 else None


# --------------------------------------------------------------------------- #
# Pure geometry: the drawn shape, pinning the feed, decoding what is placed
# --------------------------------------------------------------------------- #
def _tri_size(edge_mm, depth_mm, tri_w_mm=None):
    """Feed-triangle base width and height. With no explicit width the base
    is scaled to the edge it sits on (the auto size); ``tri_w_mm`` sets it
    directly — the wizard's feed-width slider, a purely visual knob. Either way
    it is clamped so the triangle stays visible, fits between the edge's
    corners and sits inside a shallow area."""
    if tri_w_mm is None:
        tw = min(3.0, max(0.6, 0.18 * edge_mm))
    else:
        tw = min(max(float(tri_w_mm), 0.2), max(edge_mm - 2 * _TRI_MARGIN_MM, 0.2))
    return tw, min(0.75 * tw, 0.6 * depth_mm)


def _local_rect(w_mm, h_mm):
    """A rectangle ``w_mm`` × ``h_mm`` centered on the origin (KiCad Y-down):
    ``(x0, y0, x1, y1)``. What a freshly placed marker is drawn from, around
    its drop point. Raises ValueError on an area too small to mark."""
    w, h = float(w_mm), float(h_mm)
    if w < MIN_SIDE_MM or h < MIN_SIDE_MM:
        raise ValueError(
            f"the antenna area must be at least {MIN_SIDE_MM:g} x "
            f"{MIN_SIDE_MM:g} mm (got {w:g} x {h:g})"
        )
    return -w / 2, -h / 2, w / 2, h / 2


def _rect_segments(area):
    """The rectangle ``area`` (x0, y0, x1, y1) as its four sides, bottom edge
    first and drawn -x -> +x. The board draws the rectangle as one rectangle
    *shape* (that is what carries the drag handles); these segments are the
    same outline in the form everything decodes from, and what a marker's
    local geometry is built as."""
    x0, y0, x1, y1 = area
    return [
        ((x0, y1), (x1, y1)),  # bottom, -x -> +x
        ((x1, y1), (x1, y0)),
        ((x1, y0), (x0, y0)),
        ((x0, y0), (x0, y1)),
    ]


def rect_corners(area):
    """The rectangle ``area`` (x0, y0, x1, y1) as its four corners, clockwise
    from the min-x/min-y one — the order ``boardshapes.rect_corners_mm`` reads a
    placed rectangle back in, so corners written from here and corners read off
    the board are the same list in the same order (which is what lets
    ``_square_placed_outline`` compare them and write nothing)."""
    x0, y0, x1, y1 = area
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def edge_point(area, edge, frac):
    """The point on ``area``'s ``edge`` at ``frac`` (0..1 from the edge's
    smaller coordinate) — where a freshly placed marker's feed goes, and the
    inverse of the ``frac`` a decode reports. Not clamped off the corners:
    pin_feed does that, so the clamp has one home."""
    x0, y0, x1, y1 = area
    frac = min(max(float(frac), 0.0), 1.0)
    if edge in ("bottom", "top"):
        return (x0 + frac * (x1 - x0), y1 if edge == "bottom" else y0)
    return (x0 if edge == "left" else x1, y0 + frac * (y1 - y0))


def _nearest_edge(area, point):
    """The edge of ``area`` a dropped feed ``point`` belongs to: the one whose
    line it is nearest, measured perpendicular. A point equidistant from two
    (a corner, or the middle of a square) takes the first in _INWARD order —
    arbitrary, but the same arbitrary answer every time, so a marker doesn't
    change its feed edge on a redraw that changed nothing."""
    x0, y0, x1, y1 = area
    px, py = point
    distance = {
        "bottom": abs(py - y1),
        "top": abs(py - y0),
        "left": abs(px - x0),
        "right": abs(px - x1),
    }
    return min(_INWARD, key=lambda edge: distance[edge])


def pin_feed(area, point, tri_w_mm=None):
    """Put the feed arrow on the rectangle: the arrow for a feed dropped at
    ``point``, landed on the edge of ``area`` it is nearest and squared to it.
    Returns ``{"edge", "frac", "feed", "tri_w_mm", "segments", "dots"}`` in
    the frame ``area`` is given in — the segments and dot ready to be written
    onto the board, the rest describing what they mean.

    This is the whole feed UI: the user drags the arrow roughly where the feed
    belongs and this puts it exactly on the edge, apex pointing into the area,
    base centred on the feed point, clear of the corners. It is also how a
    fresh marker's arrow is built (through ``edge_point``) and how the arrow
    follows an edge the user has just dragged — one rule for placing a feed on
    a rectangle, wherever the ask came from.

    ``tri_w_mm`` is the triangle's (visual-only) base width; None scales it to
    the edge."""
    x0, y0, x1, y1 = area
    edge = _nearest_edge(area, point)
    horizontal = edge in ("bottom", "top")
    span_lo, span_hi = (x0, x1) if horizontal else (y0, y1)
    depth = (y1 - y0) if horizontal else (x1 - x0)
    tw, th = _tri_size(span_hi - span_lo, depth, tri_w_mm)

    # The base centre slides along the edge, clear of both corners: the decode
    # needs the triangle and the rectangle unconnected. An edge with no room
    # for that at all takes the middle and lets the decode complain.
    lo = span_lo + tw / 2 + _TRI_MARGIN_MM
    hi = span_hi - tw / 2 - _TRI_MARGIN_MM
    along = point[0] if horizontal else point[1]
    along = min(max(along, lo), hi) if lo <= hi else (span_lo + span_hi) / 2
    frac = (along - span_lo) / (span_hi - span_lo) if span_hi > span_lo else 0.0
    bx, by = edge_point(area, edge, frac)
    return {
        "edge": edge,
        "frac": frac,
        "feed": (bx, by),
        "tri_w_mm": tw,
        "segments": markergeom.arrow_segments(bx, by, tw / 2, th, _INWARD[edge]),
        "dots": [markergeom.arrow_dot(bx, by, tw / 2)],
    }


def marker_geometry(area, point, tri_w_mm=None):
    """A whole marker as ``(segments, dots)`` in the frame ``area`` is given
    in: the rectangle's four sides plus the feed arrow pinned to the edge
    nearest ``point`` (pin_feed). The one place the marker's drawing is
    defined — a fresh one is built from it and a repin rewrites the arrow half
    of it."""
    pinned = pin_feed(area, point, tri_w_mm)
    return _rect_segments(area) + pinned["segments"], pinned["dots"]


def _local_segments(w_mm, h_mm, frac, tri_w_mm=None):
    """A marker's segments in local mm (KiCad Y-down), rectangle centered on
    the origin with the feed on its bottom edge at ``frac``: the four sides,
    bottom first, then the five-segment feed arrow. What a fresh marker is
    drawn from (place_marker translates it onto the board) and the shape the
    decode below is written against."""
    area = _local_rect(w_mm, h_mm)
    return marker_geometry(area, edge_point(area, "bottom", frac), tri_w_mm)[0]


def _local_dots(w_mm, h_mm, frac, tri_w_mm=None):
    """A marker's filled dots in local mm as ``((x, y), radius)`` pairs: the
    one dot on the feed point, the joint between the arrow's stem and triangle
    on the rectangle's edge (markergeom.arrow_dot). Drawn only — the decode
    reads the segments (_decode_segments)."""
    area = _local_rect(w_mm, h_mm)
    return marker_geometry(area, edge_point(area, "bottom", frac), tri_w_mm)[1]


def feed_angle_deg(decoded):
    """A decoded marker's rotation on the board, in the degrees KiCad means by
    an orientation: counter-clockwise on screen, 0 for a marker as it is placed
    (feed edge along the bottom, arrow pointing up the screen).

    Measured off the *feed direction* rather than off a side of the rectangle,
    because that is the one thing about the marker that is not four-fold
    symmetric: a rectangle turned by 90° is the same rectangle, but a feed on
    the left edge is not a feed on the bottom. So this is the whole rotation,
    0..360, and not the (-45, 45] residual the runner needs (``rot_deg``)."""
    inx, iny = _INWARD[decoded["edge"]]
    dx, dy = markergeom.rotate_pt((inx, iny), decoded["rot_deg"])
    return round(math.degrees(math.atan2(-dy, dx)) - 90.0, 4) % 360.0


def _split_shapes(segments):
    """A marker's segments split into ``(rectangle indices, arrow indices)``
    by connectivity: the four sides form one closed outline, the arrow's
    triangle-plus-stem another five-segment one. Raises ValueError when the
    segments are not those two shapes — an edited marker."""
    comps = markergeom.components(segments)
    rects = [c for c in comps if len(c) == 4]
    feeds = [c for c in comps if len(c) != 4]
    if len(rects) != 1 or len(feeds) != 1 or len(feeds[0]) != 5:
        raise ValueError(
            "area marker segments do not form a rectangle + a feed arrow; "
            "drag the arrow clear of the rectangle's corners, or regenerate "
            "the marker"
        )
    return rects[0], feeds[0]


def _decode_segments(segments):
    """Recover the marked area from a placed marker's segments (mm pairs in
    board coordinates, any position and rotation): ``{"area": (x0, y0, x1,
    y1), "edge", "frac", "w_mm", "h_mm", "feed", "rot_deg", "pivot"}``.
    ``rot_deg`` is the marker's off-grid rotation residual (beyond the
    nearest 90-degree multiple, mathematically CCW in the Y-down board
    frame, in (-45, 45]) about ``pivot`` (the rectangle centre); the area,
    feed point and edge name are reported in the DEROTATED frame — rotate
    them by ``rot_deg`` about ``pivot`` to land back on the board. The edge
    is named in that frame (Y down: "bottom" = max Y), ``frac`` is the feed
    position from the edge's smaller coordinate, ``w_mm`` the feed edge's
    length and ``h_mm`` the depth. Raises ValueError when the segments don't
    form the rectangle + inward feed arrow (an edited marker, or one whose
    arrow has been dragged off its edge and not yet repinned).

    The feed arrow (see pin_feed) is a triangle plus an outward stem — five
    connected segments — sharing the base centre; decoding takes the apex as
    the lone vertex inside the area, the two base corners as the triangle base
    and ignores the outward tail."""
    rect, feed = _split_shapes(segments)
    segments, rot_deg, pivot = _derotate(segments, rect)
    d = _decode_area(segments, rect, feed)
    d["rot_deg"] = rot_deg
    d["pivot"] = pivot
    return d


def _derotate(segments, rect):
    """The placed marker's off-grid rotation, undone: measures the residual
    angle of the ``rect`` component's first segment to its nearest axis and
    rotates every segment back by it about the rectangle's centre. Returns
    ``(derotated_segments, rot_deg, pivot)`` with ``rot_deg`` the rotation
    that maps the derotated frame back onto the board (0.0 for a marker on
    the grid — the segments pass through untouched, keeping exact
    coordinates)."""
    (a, b) = segments[rect[0]]
    rot_deg = -markergeom.align_rotation_deg(b[0] - a[0], b[1] - a[1])
    corners = markergeom.unique_vertices([segments[i] for i in rect])
    pivot = (
        round(sum(p[0] for p in corners) / len(corners), 4),
        round(sum(p[1] for p in corners) / len(corners), 4),
    )
    if not rot_deg:
        return segments, 0.0, pivot
    return (markergeom.rotate_segments(segments, -rot_deg, pivot), rot_deg, pivot)


def _rect_bbox(segments, rect):
    """The bounding box ``(x0, y0, x1, y1)`` of the derotated rectangle
    component, raising ValueError when its sides are no longer axis-aligned
    (so it is no longer a rectangle) or it has collapsed."""
    for i in rect:
        (a, b) = segments[i]
        if abs(a[0] - b[0]) > _TOL_MM and abs(a[1] - b[1]) > _TOL_MM:
            raise ValueError(
                "the area marker's rectangle was edited out of shape; "
                "regenerate the marker"
            )
    xs = [p[0] for i in rect for p in segments[i]]
    ys = [p[1] for i in rect for p in segments[i]]
    area = (min(xs), min(ys), max(xs), max(ys))
    if area[2] - area[0] < 1.0 or area[3] - area[1] < 1.0:
        raise ValueError("area marker rectangle is degenerate; regenerate the marker")
    return area


def _decode_area(segments, rect, feed):
    """Decode the area ``rect`` (four segment indices) and its ``feed`` arrow
    (five segment indices) into the area dict, or raise ValueError when they
    don't form an area marker. Off-grid rotation was already derotated away
    (_derotate)."""
    x0, y0, x1, y1 = _rect_bbox(segments, rect)

    # The feed arrow decodes (shared with the feed marker) to its base centre
    # (the feed point), width and inward direction. The base centre sits on the
    # feed edge; the direction must point into the area.
    fx, fy, tri_w, dvx, dvy = markergeom.decode_arrow([segments[i] for i in feed])
    edge = _edge_at(fx, fy, x0, y0, x1, y1)
    if edge is None:
        raise ValueError(
            "the feed arrow is not attached to the rectangle's edge; "
            "drag it back onto an edge (the wizard repins it), or "
            "regenerate the marker"
        )
    inx, iny = _INWARD[edge]  # unit inward normal (Y-down)
    if dvx * inx + dvy * iny <= 0:
        raise ValueError(
            "the feed arrow does not point into the area; regenerate the marker"
        )

    if edge in ("bottom", "top"):
        frac, w, h = (fx - x0) / (x1 - x0), x1 - x0, y1 - y0
    else:
        frac, w, h = (fy - y0) / (y1 - y0), y1 - y0, x1 - x0
    return {
        "area": (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)),
        "edge": edge,
        "frac": round(frac, 4),
        "w_mm": round(w, 3),
        "h_mm": round(h, 3),
        "tri_w_mm": round(tri_w, 3),
        "feed": (round(fx, 3), round(fy, 3)),
    }


def repin_geometry(segments, tri_w_mm=None):
    """What a repin has to write: ``(arrow segments, dots, pinned)`` for the
    placed ``segments`` (board-frame mm pairs), with the arrow landed back on
    the rectangle edge it is nearest (pin_feed) and the fresh geometry given in
    that same board frame.

    This is the drag half of the marker, in pure form: the rectangle is taken
    as the user left it — dragged to any size, moved, rotated — and only the
    arrow is rewritten, so a repin never resists an edit. The pinning happens in
    the derotated frame (the rectangle's own), and the result is rotated back
    onto the board.

    ``tri_w_mm`` sets the triangle's visual width; None keeps the width the
    arrow is drawn with, so a repin the user didn't ask for doesn't resize
    their feed. Raises ValueError when the segments aren't a rectangle plus an
    arrow, or the rectangle is no longer one."""
    rect, feed = _split_shapes(segments)
    flat, rot_deg, pivot = _derotate(segments, rect)
    area = _rect_bbox(flat, rect)
    # The arrow, wherever the drag left it, in the rectangle's own frame.
    fx, fy, drawn_w, _dx, _dy = markergeom.decode_arrow([flat[i] for i in feed])
    pinned = pin_feed(area, (fx, fy), drawn_w if tri_w_mm is None else tri_w_mm)
    arrow, dots = pinned["segments"], pinned["dots"]
    if rot_deg:
        arrow = markergeom.rotate_segments(arrow, rot_deg, pivot)
        dots = [(markergeom.rotate_pt(pt, rot_deg, pivot), r) for pt, r in dots]
    return arrow, dots, pinned


def pin_is_current(segments, pinned, tol_mm=_PIN_TOL_MM):
    """Whether the arrow drawn in ``segments`` is already the one ``pinned``
    (a pin_feed result for those same segments) describes.

    This is what lets a repin write *nothing* in the ordinary case: the wizard
    repins every time its window regains the focus, and all but one of those
    finds a marker nobody touched. Rewriting six shapes to the values they
    already hold would be churn on the user's board for no drawing anyone can
    see. False for a marker that doesn't decode at all — that is exactly the
    marker a repin is for."""
    try:
        d = _decode_segments(segments)
    except ValueError:
        return False
    if d["edge"] != pinned["edge"]:
        return False
    if abs(d["tri_w_mm"] - pinned["tri_w_mm"]) > tol_mm:
        return False
    return all(abs(a - b) <= tol_mm for a, b in zip(d["feed"], pinned["feed"]))


def feed_point_mm(segments):
    """The feed point -- the arrow's base centre -- in the frame ``segments``
    (mm pairs) are given in: hand it a placed marker's board-frame segments and
    it answers where on the board the feed sits. That is _decode_segments'
    ``feed`` without its derotation and its 3-dp rounding. Raises ValueError
    when the segments don't carry exactly one feed arrow."""
    arrows = [c for c in markergeom.components(segments) if len(c) == 5]
    if len(arrows) != 1:
        raise ValueError(
            "area marker segments do not carry a single feed arrow; "
            "regenerate the marker"
        )
    fx, fy, _w, _dx, _dy = markergeom.decode_arrow([segments[i] for i in arrows[0]])
    return fx, fy
