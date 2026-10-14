"""Area marker: the antenna area + feed position, drawn on the board and
dragged there.

The marker is a **group** the wizard drops on a User.1..User.9 layer, named
``AntennaAreaMarker`` (boardshapes.new_group), holding two things:

* the **rectangle** where the antenna may live — a board-level graphic, because
  that is the only kind of item KiCad's point editor gives drag handles to. The
  area is sized on the board (double-click the marker to enter the group, drag
  a corner), not by sliders in the plugin — there are none — and the wizard
  reads back whatever the user drew. It is a KiCad *rectangle* while the marker
  sits on the grid, which KiCad itself keeps square, and a four-point *polygon*
  once it is turned off one (a rectangle graphic is two opposite corners, so it
  is always upright); a polygon can be dragged out of square, and
  ``square_outline`` puts it back, reading the drag the way KiCad reads a
  rectangle's — anchored at the corner opposite the one that moved;
* the **feed arrow** on one of its edges — a triangle pointing into the
  rectangle with a short stem running back out through the edge and a dot on
  the joint between the two, the feed port entering the area there. It is a
  *footprint*, because that is the only kind of item KiCad will **not** let
  anyone take apart: inside a group every loose graphic is selectable on its
  own, so an arrow built from five segments could be dragged one segment at a
  time into something that is no longer an arrow. Drag it (as one thing) to the
  edge the feed should enter from and ``sync_marker`` lands its base back on the
  nearest edge at the point it was dropped, squared to that edge, the next time
  the wizard looks at the board.

KiCad draws the group's name over the group, so the marker says how it is used
in KiCad's own label rather than in a drawing of the plugin's: the name is
GROUP_NAME, the identity MARKER_NAME with HINT_TEXT after it, and markers are
found by that identity as a prefix (placed_markers).

The user positions the whole marker with KiCad's own tools — move it anywhere,
rotate it with R in KiCad's own rotation steps. An arbitrary angle is the one
thing the board cannot express here, since only a footprint carries an angle
anyone can type: ``rotate_marker`` is the wizard's answer to that, in the same
degrees KiCad means everywhere else (counter-clockwise on screen, 0 as placed).

At scan time the group's shapes are read back off the board and decoded
geometrically into the area rectangle, the feed edge and the feed position —
the inputs a design's solve() works from — so what the user sees on the board is
exactly what the scan simulates. Decoding accepts any position and any rotation:
the off-grid residual (beyond the nearest 90-degree multiple) is measured off
the rectangle, the segments are derotated, and the decoded area is reported in
that derotated frame together with ``rot_deg``/``pivot`` so the scan can solve
on-grid, rotate the candidate copper back onto the board, and hand the runner
the matching ``rotation_deg``. KiCad turns a rectangle rotated off a cardinal
angle into a polygon; both read back as the same four sides
(boardshapes.outline_segments_mm), so a rotated marker decodes like any other.
Edited shapes still raise with a regenerate hint.

A marker is a group and nothing else here: the version of the plugin that drew
the whole marker as one footprint is history, and a board still carrying one is
converted to this shape before anything below looks at it
(legacy/area_marker_v1.py, called from the wizard's board sync). That keeps the
one interface — drag it — as the only one this module has to describe.

Frames: KiCad mm, Y down — the "bottom" edge of the decoded rectangle is the
one at max Y; ``rot_deg`` is mathematically CCW in that Y-down frame. The pure
helpers (everything above the board-facing divider) have no pcbnew/wx
dependency; the board half reuses boardshapes and feed_marker, which import
pcbnew lazily.
"""

from .markgeom import (  # noqa: F401
    _EDGE_TOL_MM,
    _INWARD,
    _PIN_TOL_MM,
    _TOL_MM,
    _TRI_MARGIN_MM,
    FEED_NAME,
    GROUP_NAME,
    HINT_TEXT,
    LINE_STROKE_MM,
    MARKER_NAME,
    MIN_SIDE_MM,
    _decode_area,
    _decode_segments,
    _derotate,
    _drop_spot,
    _edge_at,
    _local_dots,
    _local_rect,
    _local_segments,
    _nearest_edge,
    _rect_bbox,
    _rect_segments,
    _split_shapes,
    _tri_size,
    _unit,
    edge_point,
    feed_angle_deg,
    feed_point_mm,
    marker_geometry,
    outline_corners_mm,
    pin_feed,
    pin_is_current,
    rect_corners,
    repin_geometry,
    square_outline,
)
from .onboard import (  # noqa: F401
    _arrow_dots_mm,
    _arrow_local,
    _graphics_of,
    _is_footprint,
    _new_arrow,
    _parts,
    _square_placed_outline,
    _turn_arrow,
    _write_arrow,
    _write_outline,
    build_marker,
    marker_layer,
    marker_layer_id,
    marker_layer_name,
    marker_shapes,
    place_marker,
    placed_markers,
    read,
    rotate_marker,
    segments_mm,
    set_layer,
    sync_marker,
)
