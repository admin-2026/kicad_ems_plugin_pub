"""Feed-marker footprint: generate, find on the board, and hand to the runner.

The marker is a small footprint the GUI drops on a User.1..User.9 layer: an
arrow — a triangle head ``width_mm`` wide whose apex points along the feed
direction (toward the antenna), with a short stem running back from the base
centre, half the width long. The base centre is the feed point and its width
is the feed width, so what the user sees on the board is exactly the port the
solver builds; a filled dot sits on that base centre so the port point itself
is unmistakable. A flow that places more than one marker writes each one's port
number under its stem (``port``, placed by markergeom.port_label and kept in
the footprint's own reference field): four identical arrows on one board are
not an answer to which of them is port 2, and the number a marker carries is
what makes that port *its*, whatever else moves.

The runner takes the feed as a point + direction (the ``feed_ports`` entry: it
infers the axis/width off the copper and severs a one-cell gap on the
simulation grid), so the footprint is never plotted and the drawn width is
visual. At run time the plugin reads the placed footprint's segments back off
the board and recovers the feed point (the base centre) and the arrow's
direction, which config.py writes into the ``feed_ports`` entry; a marker
rotated off-grid additionally yields the ``rotation_deg`` that re-aligns it
(markergeom.align_rotation_deg). Coordinates follow KiCad's gerber plots (mm,
Y negated), so the point lands on the plotted copper exactly.

The arrow's shape and decode live in markergeom (arrow_segments / arrow_dot /
decode_arrow), shared with the area marker and pure so they stay
unit-testable off-KiCad; pcbnew is imported lazily like simulate.py does.
"""

from ... import product
from ..kicad import modtext
from . import boardshapes, markergeom

# Footprint id (LIB_ID item name) the plugin generates and looks for. This
# flow's own (``product.MARKER_PREFIX``), because a board may carry both
# flows' markers and this is the name a run reads its ports off: one shared
# name is each flow finding the other's ports and refusing the board over them.
MARKER_NAME = f"{product.MARKER_PREFIX}FeedMarker"

# The reference an unnumbered marker wears -- hidden, and the same on every
# one of them (they are board_only, so nothing ever reads it as a designator).
# A numbered marker's reference is its port number instead, visible: that field
# *is* the number written on the board (markergeom.port_label, _write_label).
MARKER_REF = "FEED"

LINE_STROKE_MM = 0.1  # stroke width of the marker's segments


# --------------------------------------------------------------------------- #
# Pure geometry: local shape + decoding placed segments
# --------------------------------------------------------------------------- #
# Which way an arrow points when nobody says: −Y, up the page in KiCad's
# Y-down frame. The window's marker rides the cursor and is aimed by rotating
# it in KiCad, so it is drawn this way and turned by the user; a caller with no
# cursor passes the direction instead (put_marker).
LOCAL_DIR = (0.0, -1.0)


def _local_segments(width_mm, direction=LOCAL_DIR):
    """The marker's segments in footprint-local mm (KiCad Y-down): the feed
    arrow (markergeom.arrow_segments) centred on the origin — the feed point —
    a triangle ``width_mm`` wide whose apex points along ``direction`` (the
    feed direction, toward the antenna) with a stem running back the other way,
    half the width long. The triangle height is scaled to the width."""
    w = float(width_mm)
    return markergeom.arrow_segments(0.0, 0.0, w / 2, 0.75 * w, direction)


def _local_dots(width_mm):
    """The marker's filled dots in footprint-local mm as ``((x, y), radius)``
    pairs: the one dot on the feed point at the origin, where the stem meets
    the triangle (markergeom.arrow_dot). Drawn only — the decode reads the
    segments. No direction: the dot sits on the point the arrow turns about."""
    return [markergeom.arrow_dot(0.0, 0.0, float(width_mm) / 2)]


def _local_label(width_mm, port, direction=LOCAL_DIR):
    """The port number written under the marker's stem in footprint-local mm,
    as ``(text, (x, y), size)`` (markergeom.port_label), or None for a marker
    that isn't numbered — a flow driving one port has nothing to tell apart.
    It rides the arrow's own axis, so it takes the same ``direction``."""
    return markergeom.port_label(0.0, 0.0, float(width_mm) / 2, port, direction)


# The feed decode is exactly the shared arrow decode (base centre + direction
# + width); the marker carries nothing else the runner needs (the dot is
# drawn on the point this recovers).
_decode_segments = markergeom.decode_arrow


def _marker_sexpr(name, reference, layer, segments, stroke_mm, dots=(), label=None):
    """A board_only marker footprint drawn as line ``segments`` plus filled
    ``dots`` (``((x, y), radius)`` pairs, the feed point) on ``layer``, as
    .kicad_mod text -- the scaffolding shared by the plugin's markers (the
    feed marker here, the wizard's area marker in area_marker.py). Emitted in
    KiCad 6 syntax with its version token, the oldest format every supported
    KiCad (6..9) still parses (its numbers and text items come from
    kicad/modtext.py, shared with the generated antenna footprint).

    ``label`` is ``(text, (x, y), size)`` -- the port number this marker is
    written with (markergeom.port_label). It goes in the footprint's own
    *reference* field rather than a text item of its own: every footprint has
    one, so numbering a marker adds nothing that would later have to be
    removed from a placed one."""
    if label is None:
        ref = modtext.fp_text("reference", reference, layer="F.SilkS", hide=True)
    else:
        text, at, size = label
        ref = modtext.fp_text("reference", text, at=at, layer=layer, size=size)
    lines = [
        f'(footprint "{name}" (version 20211014) (generator {product.PACKAGE})',
        '  (layer "F.Cu")',
        "  (attr board_only exclude_from_pos_files exclude_from_bom)",
        ref,
        modtext.fp_text("value", name, hide=True),
    ]
    for (x0, y0), (x1, y1) in segments:
        lines.append(
            f"  (fp_line (start {modtext.num(x0)} {modtext.num(y0)}) "
            f"(end {modtext.num(x1)} {modtext.num(y1)}) "
            f'(layer "{layer}") (width {modtext.num(stroke_mm)}))'
        )
    for (x, y), radius in dots:
        # A circle is centre + a point on it; solid fill with no stroke, so
        # the dot is exactly the radius asked for (as _add_filled_circle).
        lines.append(
            f"  (fp_circle (center {modtext.num(x)} {modtext.num(y)}) "
            f"(end {modtext.num(x + radius)} {modtext.num(y)}) "
            f'(layer "{layer}") (width 0) (fill solid))'
        )
    lines.append(")")
    return "\n".join(lines) + "\n"


def footprint_sexpr(user_n, width_mm, port=0):
    """The marker footprint as .kicad_mod text, for cursor placement: the
    text goes on the clipboard and a simulated paste hands it to KiCad's
    native paste tool, which puts it on the cursor (the Python API exposes no
    interactive move). ``port`` writes the port number under the stem, so the
    marker rides the cursor already saying which port it is."""
    return _marker_sexpr(
        MARKER_NAME,
        MARKER_REF,
        f"User.{user_n}",
        _local_segments(width_mm),
        LINE_STROKE_MM,
        _local_dots(width_mm),
        _local_label(width_mm, port),
    )


# --------------------------------------------------------------------------- #
# Board-facing: generate, find, export
# --------------------------------------------------------------------------- #
def user_layer_id(n):
    """pcbnew layer id for User.``n`` (1..9), or None when this KiCad build
    doesn't define it."""
    import pcbnew

    return getattr(pcbnew, f"User_{n}", None)


def _build_footprint(board, name, reference, layer_id, segments, stroke_mm, dots=()):
    """Build a board_only marker footprint (not yet added to the board): the
    line ``segments`` and the filled ``dots`` (``((x, y), radius)`` pairs, the
    feed point) on ``layer_id``, hidden reference/value, excluded from BOM and
    position files. Shared by the feed marker and the wizard's area marker
    (area_marker.py)."""
    import pcbnew

    fp = pcbnew.FOOTPRINT(board)
    fp.SetFPID(pcbnew.LIB_ID("", name))
    fp.SetReference(reference)
    fp.SetValue(name)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    attrs = 0
    for attr in ("FP_EXCLUDE_FROM_BOM", "FP_EXCLUDE_FROM_POS_FILES", "FP_BOARD_ONLY"):
        attrs |= getattr(pcbnew, attr, 0)
    fp.SetAttributes(attrs)

    for seg_mm in segments:
        _add_segment(fp, layer_id, seg_mm, stroke_mm)
    for center_mm, radius_mm in dots:
        _add_filled_circle(fp, layer_id, center_mm, radius_mm)
    return fp


def _new_shape(fp, shape_t):
    """A fresh footprint graphic of type ``shape_t``, parented to ``fp`` but
    not yet added to it (boardshapes.new_shape, which the area marker's
    board-level shapes come from as well)."""
    return boardshapes.new_shape(fp, shape_t)


def _shape_items(fp, shape_t):
    """A footprint's graphics of one shape type, in draw order -- duck-typed
    on ``GetShape`` so text and other non-shape items drop out. Empty for a
    ``shape_t`` of None (a build with neither enum name)."""
    if shape_t is None:
        return []
    items = []
    for item in fp.GraphicalItems():
        shape = getattr(item, "GetShape", None)
        if shape is not None and shape() == shape_t:
            items.append(item)
    return items


def _add_segment(fp, layer_id, seg_mm, stroke_mm):
    """Add one line-segment graphic to ``fp`` on ``layer_id``. ``seg_mm`` is
    an ((x0, y0), (x1, y1)) pair in KiCad mm, in the frame the footprint
    currently sits in -- board coordinates for a placed footprint,
    footprint-local for one still being built at origin (_build_footprint).
    Shared by both, the KiCad-6 FP_SHAPE local-coordinate sync included (the
    geometry itself goes in through boardshapes.set_segment, the writer the
    area marker's board-level shapes use too)."""
    seg = _new_shape(fp, boardshapes.shape_type_id("SHAPE_T_SEGMENT", "S_SEGMENT"))
    boardshapes.set_segment(seg, layer_id, seg_mm, stroke_mm)
    fp.Add(seg)
    return seg


def _add_filled_circle(fp, layer_id, center_mm, radius_mm):
    """Add one solid-filled circle graphic to ``fp`` on ``layer_id`` -- a
    marker's feed-point dot (markergeom.arrow_dot). ``center_mm`` is an
    (x, y) in KiCad mm, in the frame the footprint currently sits in (see
    _add_segment). The outline stroke is zero-width so the drawn dot is
    exactly ``radius_mm``."""
    circle = _new_shape(fp, boardshapes.shape_type_id("SHAPE_T_CIRCLE", "S_CIRCLE"))
    _rewrite_filled_circle(circle, layer_id, center_mm, radius_mm)
    fp.Add(circle)
    return circle


def _rewrite_filled_circle(circle, layer_id, center_mm, radius_mm):
    """Rewrite an existing filled-circle graphic (_add_filled_circle) to a
    fresh centre/radius on ``layer_id``, in place -- a marker reshaped by the
    sliders moves its feed-point dot with the arrow. In place for the same
    reason every other marker shape is (see _rewrite_filled_poly).

    The geometry goes in through boardshapes.set_filled_circle, which spells
    out how a circle is stored and is the same writer the area marker's own
    feed-point dot is written with."""
    return boardshapes.set_filled_circle(circle, layer_id, center_mm, radius_mm)


def _add_filled_poly(fp, layer_id, points_mm):
    """Add one solid-filled polygon graphic to ``fp`` on ``layer_id``.
    ``points_mm`` is a list of (x, y) corners in KiCad mm, in the frame the
    footprint currently sits in (board coordinates for a placed footprint --
    the wizard's antenna preview, preview.draw). The outline stroke is
    zero-width so only the fill shows."""
    poly = _new_shape(fp, boardshapes.shape_type_id("SHAPE_T_POLYGON", "S_POLYGON"))
    _rewrite_filled_poly(poly, layer_id, points_mm)
    fp.Add(poly)
    return poly


def _rewrite_filled_poly(poly, layer_id, points_mm):
    """Rewrite an existing filled-polygon graphic (_add_filled_poly) to fresh
    corners on ``layer_id``, in place — the wizard's antenna preview redrawn
    for another candidate (preview.draw).

    In place for the same reason a marker's own segments are rewritten rather
    than replaced (_rewrite_marker): once the board has been saved and
    reloaded, these shapes are KiCad's, and unlinking one is a use-after-free
    (see _detach_item). Reusing a shape keeps every pointer to it valid. The
    corners go in through boardshapes.set_filled_poly."""
    return boardshapes.set_filled_poly(poly, layer_id, points_mm)


def make_footprint(board, layer_id, width_mm, port=0, direction=LOCAL_DIR, name=None):
    """Build the feed-marker footprint (not yet added to the board), written
    with ``port``'s number if it has one and its apex pointing along
    ``direction`` (footprint-local mm, KiCad Y-down).

    ``name`` is the LIB_ID item name, and the default is the real marker's
    (``MARKER_NAME``) -- the one a run reads its ports off. A caller passing
    another name gets the same arrow *without* it being a port marker: that is
    how a designer sketches where its ports are going to be (it redraws on
    every keystroke, and a sketch a run picked up as a placed port would be a
    port nobody placed). Same drawing, same number, found and cleared under its
    own name."""
    fp = _build_footprint(
        board,
        name or MARKER_NAME,
        MARKER_REF,
        layer_id,
        _local_segments(width_mm, direction),
        LINE_STROKE_MM,
        _local_dots(width_mm),
    )
    _write_label(fp, _local_label(width_mm, port, direction), (0.0, 0.0), layer_id)
    return fp


def check_layer(board, user_n):
    """The pcbnew layer id for User.``n``, raising when this board doesn't
    have that layer enabled."""
    layer_id = user_layer_id(user_n)
    if layer_id is None or not board.IsLayerEnabled(layer_id):
        raise RuntimeError(
            f"layer User.{user_n} is not enabled on this board -- enable it "
            "in Board Setup > Board Editor Layers, or pick another layer"
        )
    return layer_id


def pick_layer(board, preferred):
    """The User layer a new marker goes on, as ``(user_n, layer_id)``: the
    caller's pick where this board has it enabled, else the first User layer it
    does have.

    The pick is a form field and the board is the board: a project that turned
    User.2 off is not a reason to refuse to draw anything, and the marker is
    the same marker on User.5. Which layer it landed on is reported by whoever
    places it, so a fallback is visible rather than silent. Raises
    ``check_layer``'s refusal, in its words, only when the board has no User
    layer at all."""
    last = None
    for n in (preferred, 1, 2, 3, 4, 5, 6, 7, 8, 9):
        try:
            return n, check_layer(board, n)
        except Exception as exc:
            last = exc
    raise last


def footprints_named(board, name):
    """Every placed footprint whose LIB_ID item name is ``name``, in board
    order — the finder shared by the plugin's markers (the feed marker here,
    the wizard's area marker in area_marker.py)."""
    return [
        fp for fp in board.GetFootprints() if str(fp.GetFPID().GetLibItemName()) == name
    ]


def marker_footprints(board):
    """Every placed feed-marker footprint, in board order."""
    return footprints_named(board, MARKER_NAME)


# The name the GUI's two marker sections look their markers up by
# (sections.marker.FeedMarkerSection._markers): this marker is footprints, the
# area marker is groups of board shapes, and the seam is one function name.
placed_markers = marker_footprints


def pasted_as_text(board):
    """The plain-text item a degraded paste left on the board, or None.

    When an asynchronous clipboard manager hands KiCad stale or truncated
    content, the paste's s-expression parse fails and KiCad 9 falls back to
    dropping the raw clipboard text as a PCB_TEXT — the marker appears on
    the board as its own source text. Finding it tells the GUI to stop
    fighting the clipboard and place through the API instead (the text item
    itself is the user's to delete: it came from KiCad's paste tool, so the
    selection/undo stack may point at it — same rule as for footprints)."""
    import pcbnew

    for item in board.GetDrawings():
        if isinstance(item, pcbnew.PCB_TEXT) and item.GetText().lstrip().startswith(
            f'(footprint "{MARKER_NAME}"'
        ):
            return item
    return None


def _rewrite_marker(fp, segments, dots=(), layer_id=None, label=None):
    """Rewrite a placed marker's segments and feed-point dots to fresh local
    geometry, in place.
    The footprint is never removed and re-added: it was placed by KiCad's own
    paste tool, so the editor's selection and undo stack may still hold
    pointers to it, and ``board.Remove`` from a plugin turns those into a
    use-after-free crash. Mutating the geometry keeps every pointer valid.
    ``layer_id`` moves the shapes to another layer (None keeps each where
    it is); ``label`` is the port number written on it (_write_label, None to
    leave the marker unnumbered). Returns the marker's (x, y) in KiCad mm.

    The footprint is squared to 0° while the fresh local coordinates are
    written, then KiCad's own SetOrientationDegrees rotates them back into
    place — no home-grown angle math (whose sign convention differs between
    KiCad versions)."""
    import pcbnew

    from ..kicad.compat import vec2

    segs = _marker_segments(fp)
    if len(segs) != len(segments):
        raise RuntimeError(
            "the placed marker was edited and can't be regenerated in "
            "place; delete it and generate a new one"
        )
    orient = fp.GetOrientationDegrees()
    fp.SetOrientationDegrees(0)
    pos = fp.GetPosition()
    for seg, ((x0, y0), (x1, y1)) in zip(segs, segments):
        if layer_id is not None:
            seg.SetLayer(layer_id)
        seg.SetStart(vec2(pos.x + pcbnew.FromMM(x0), pos.y + pcbnew.FromMM(y0)))
        seg.SetEnd(vec2(pos.x + pcbnew.FromMM(x1), pos.y + pcbnew.FromMM(y1)))
        if hasattr(seg, "SetLocalCoord"):  # KiCad 6 FP_SHAPE keeps local pts
            seg.SetLocalCoord()
    origin_mm = (pcbnew.ToMM(int(pos.x)), pcbnew.ToMM(int(pos.y)))
    _rewrite_dots(fp, dots, origin_mm, layer_id)
    _write_label(fp, label, origin_mm, layer_id)
    fp.SetOrientationDegrees(orient)
    return (round(pcbnew.ToMM(int(pos.x)), 3), round(pcbnew.ToMM(int(pos.y)), 3))


def _rewrite_dots(fp, dots, origin_mm, layer_id=None):
    """Rewrite a placed marker's feed-point dots to fresh local geometry, the
    footprint squared to 0 degrees and its position at ``origin_mm`` (KiCad
    mm) -- the dot half of _rewrite_marker, which owns that orientation dance.

    Dots already on the marker are reused and only the surplus is detached,
    the rule every marker shape follows (see _detach_item); a marker drawn
    before the dot existed simply has one added."""
    ox, oy = origin_mm
    dots, drawn = list(dots), _circle_items(fp)
    for circle, ((x, y), radius) in zip(drawn, dots):
        _rewrite_filled_circle(
            circle,
            circle.GetLayer() if layer_id is None else layer_id,
            (ox + x, oy + y),
            radius,
        )
    if len(dots) > len(drawn):  # a marker drawn before the dot existed
        layer = marker_layer_id(fp) if layer_id is None else layer_id
        for (x, y), radius in dots[len(drawn) :]:
            _add_filled_circle(fp, layer, (ox + x, oy + y), radius)
    for circle in drawn[len(dots) :]:
        _detach_item(fp, circle)


def _write_label(fp, label, origin_mm, layer_id=None):
    """Write the port number on a marker: ``label`` is ``(text, (x, y), size)``
    in footprint-local mm (markergeom.port_label) and the footprint is squared
    to 0 degrees with its position at ``origin_mm``, as _rewrite_marker leaves
    it; None simply hides the field again.

    It is the footprint's own *reference* field, which every footprint already
    has: a marker that gains or loses its number adds and unlinks nothing, so
    the use-after-free rule the marker's graphics live under (see _detach_item)
    never comes into it. The text is kept upright, so a rotated marker's number
    is still read left to right, and it goes on the marker's own layer --
    ``layer_id``, or where the marker is drawn when that is None (the field
    starts life on the silkscreen, which is not where a marker belongs)."""
    import pcbnew

    from ..kicad.compat import vec2

    ref = fp.Reference()
    if label is None:
        ref.SetVisible(False)
        return
    text, (x, y), size = label
    ox, oy = origin_mm
    ref.SetText(text)
    ref.SetVisible(True)
    ref.SetLayer(marker_layer_id(fp) if layer_id is None else layer_id)
    # Width and height separately: KiCad's own text-size vector is a different
    # type per version, where these two setters have been on EDA_TEXT all along.
    ref.SetTextWidth(pcbnew.FromMM(size))
    ref.SetTextHeight(pcbnew.FromMM(size))
    ref.SetTextThickness(pcbnew.FromMM(size * modtext.STROKE_FRAC))
    ref.SetPosition(vec2(pcbnew.FromMM(ox + x), pcbnew.FromMM(oy + y)))
    if hasattr(ref, "SetLocalCoord"):  # KiCad 6 FP_TEXT keeps local pts
        ref.SetLocalCoord()
    if hasattr(ref, "SetKeepUpright"):
        ref.SetKeepUpright(True)


def marker_port(fp):
    """The port a placed marker is written as -- the number in its reference
    field (markergeom.port_label), or 0 for a marker that carries no number.

    This is what makes a marker's port *its own*: the window writes the number
    when it places the marker and reads it back here, so moving a marker in the
    editor moves its port with it (markers.ports.ordered_markers)."""
    text = str(fp.GetReference() or "").strip()
    return int(text) if text.isdigit() else 0


def _detach_item(fp, item):
    """Take one graphic off a placed footprint, leaking the C++ object rather
    than letting it be freed — the only safe way for a plugin to drop a graphic
    while the PCB editor is live.

    ``FOOTPRINT::Remove`` merely unlinks the item; the SWIG proxy then owns the
    C++ object and frees it as soon as Python drops the last reference. For a
    graphic KiCad itself loaded with the board — the wizard's antenna preview,
    saved with it — the editor's view, the connectivity graph,
    the selection and the undo stack all still hold raw pointers to it, so that
    free is exactly the use-after-free ``_rewrite_marker`` exists to avoid
    (a preview redrawn from the sliders in one session is the plugin's own and
    survived it; one reloaded off the board did not). Clearing ``thisown``
    orphans the object instead: those pointers stay valid, and the next
    ``pcbnew.Refresh()`` rebuilds the view without it.

    The cost is a leaked shape (a few hundred bytes) until KiCad closes, so
    callers reuse what they can instead — ``preview.draw`` rewrites every
    preview shape it can (_rewrite_filled_poly) and only comes here for the
    surplus a shorter candidate leaves behind."""
    fp.Remove(item)
    try:
        item.thisown = False
    except AttributeError:  # a binding that never handed ownership over
        pass
    return item


def _detach_footprint(board, fp):
    """Take one whole footprint off the board the way _detach_item takes a
    graphic off a footprint: unlinked, but never freed.

    This is for the plugin's own throwaway drawing — the wizard's antenna
    preview (preview.clear), which the plugin writes and nothing else does. A
    footprint the *user* put on the board is never removed by the plugin: the
    marker footprints are reshaped in place instead (_rewrite_marker), and
    deleting one is the user's own Del.

    The one exception is the conversion of an area marker an older plugin drew
    as a single footprint (legacy/area_marker_v1.py), which comes here for the
    old marker: it has just been replaced, drawing for drawing, by the group
    that took its place, so nothing the user drew is lost — and two markers
    where they have one would be worse than none.

    ``board.Remove`` unlinks the footprint and hands the C++ object to the SWIG
    proxy, which frees it as soon as Python lets go — and the editor's view,
    selection and undo stack may all still point at a footprint KiCad loaded
    with the board. Clearing ``thisown`` orphans it instead: those pointers stay
    valid, the next ``pcbnew.Refresh()`` rebuilds the view without it, and the
    cost is a leaked footprint until KiCad closes."""
    # Out of whatever group holds it first: a marker a flow keeps inside its
    # area marker (the coupler designer's sketched arrows) would otherwise
    # leave the group pointing at an item the board no longer has.
    boardshapes.release(fp)
    board.Remove(fp)
    try:
        fp.thisown = False
    except AttributeError:  # a binding that never handed ownership over
        pass
    return fp


def update_marker(fp, layer_id, width_mm, port=0, direction=LOCAL_DIR):
    """Rewrite an existing feed marker's segments, dot and port number to the
    new width/layer, in place (see _rewrite_marker). Position is kept; a marker
    drawn before the dot existed gains one, and one drawn before the numbers
    existed is written with ``port``'s.

    Rotation is kept too, which is why ``direction`` defaults to the local one:
    the window regenerates a marker the user aimed by turning it in KiCad, and
    writing a direction into the geometry of a turned footprint would add the
    two together. A caller that aims the marker itself (put_marker) squares it
    to 0 degrees first, so the direction it passes is the one on the board."""
    return _rewrite_marker(
        fp,
        _local_segments(width_mm, direction),
        _local_dots(width_mm),
        layer_id,
        _local_label(width_mm, port, direction),
    )


def place_marker(
    board, user_n, width_mm, port=0, at=None, direction=LOCAL_DIR, name=None, owner=""
):
    """Create the feed-marker footprint on ``board`` and add it, at ``at`` in
    KiCad mm with its apex pointing along ``direction``. ``at=None`` drops it
    on the board's bounding-box centre -- the window's fallback when the
    clipboard/cursor path is unavailable, where the user moves and turns it
    themselves.

    ``name`` is the LIB_ID item name the marker is drawn under, defaulting to
    the real one (see make_footprint). ``owner`` goes in its hidden Value field
    (``marker_owner``).

    Only called with no marker of this port on the board; moving or reshaping
    one already there goes through put_marker/update_marker instead (never
    remove + re-add -- see _detach_item). Returns the (x, y) in KiCad mm."""
    import pcbnew

    from ..kicad.compat import vec2

    layer_id = check_layer(board, user_n)
    fp = make_footprint(board, layer_id, width_mm, port, direction, name)
    if owner:
        fp.SetValue(owner)
    if at is None:
        bbox = board.GetBoundingBox()
        pos = vec2(
            bbox.GetX() + bbox.GetWidth() // 2, bbox.GetY() + bbox.GetHeight() // 2
        )
    else:
        pos = vec2(pcbnew.FromMM(float(at[0])), pcbnew.FromMM(float(at[1])))
    board.Add(fp)
    fp.SetPosition(pos)
    pcbnew.Refresh()
    return (round(pcbnew.ToMM(int(pos.x)), 3), round(pcbnew.ToMM(int(pos.y)), 3))


def marker_owner(fp):
    """Whose a placed marker is: the text a flow wrote into its hidden Value
    field when it put the marker down (``put_marker``'s ``owner``), or "" for a
    marker nobody claimed -- one placed by hand, whose Value is its own
    footprint name. Opaque here: what an owner *means* is the flow's."""
    text = str(fp.GetValue() or "").strip()
    return "" if text == str(fp.GetFPID().GetLibItemName()) else text


def put_marker(board, user_n, width_mm, at, toward, port=0, name=None, owner=""):
    """Put the marker for ``port`` at ``at`` (KiCad mm) pointing at ``toward``
    -- placed when the board has none, and *moved and re-aimed* when it already
    carries one.

    ``name`` is the LIB_ID item name the marker lives under, defaulting to the
    real one; a designer sketching where its ports will go passes its own, so
    the arrows follow the form without a run ever reading them as placed ports
    (see make_footprint).

    Two points rather than a point and a direction, and the subtraction is
    here rather than in either caller: which way an arrow points is the one
    thing about this marker that is easy to get backwards (KiCad's Y runs down
    and the gerbers the runner reads negate it), so there is one place that
    turns "it points at that" into a vector, and no caller writes a sign.

    The one way a marker goes down without a cursor, and the reason it is one
    function rather than two: every caller that knows where the port belongs
    (the ``port`` verb, and both of the antenna designer's writing topics) may
    run on a board it has already run on, and a second marker beside the first
    is a second port rather than a placement. A marker is *identified by its
    port number*, which is what makes this right for a multi-port flow too:
    number 2 moves number 2 and leaves number 1 alone. An unnumbered marker is
    port 1 here (``_same_port``) -- what a one-port flow placed before markers
    carried numbers, and what a run reads it as.

    ``owner`` identifies it instead, for a flow with several parts on one
    board, each with its own port 1: the marker carrying that owner
    (``marker_owner``) is moved and **keeps the number it has** -- the user may
    have renumbered it, and the number is the run's indexing, not the part's --
    and a fresh one is numbered ``port`` and labelled with the owner. A marker
    of the same number that is somebody else's is never touched. Without an
    owner it is the number, as it always was.

    The marker already on the board is mutated, never removed and re-added
    (_detach_item spells out why). It is squared to 0 degrees first: the caller
    is aiming it by the geometry written into it, so a rotation the user left
    on it in KiCad would be added to that direction rather than replaced by it.

    Returns ``(x, y)`` in KiCad mm.
    """
    import pcbnew

    from ..kicad.compat import vec2

    direction = (float(toward[0]) - float(at[0]), float(toward[1]) - float(at[1]))
    named = footprints_named(board, name or MARKER_NAME)
    if owner:
        existing = [fp for fp in named if marker_owner(fp) == owner]
    else:
        existing = [fp for fp in named if marker_port(fp) == port] or [
            fp for fp in named if _same_port(marker_port(fp), port)
        ]
    if not existing:
        return place_marker(board, user_n, width_mm, port, at, direction, name, owner)
    fp = existing[0]
    if owner or not port:
        port = marker_port(fp)
    fp.SetOrientationDegrees(0)
    fp.SetPosition(vec2(pcbnew.FromMM(float(at[0])), pcbnew.FromMM(float(at[1]))))
    xy = update_marker(fp, check_layer(board, user_n), width_mm, port, direction)
    pcbnew.Refresh()
    return xy


def _same_port(written, asked):
    """Whether a marker numbered ``written`` is the port ``asked`` for, where
    0 -- no number -- is port 1 on either side."""
    return (written or 1) == (asked or 1)


def _segment_items(fp):
    """A marker footprint's line-segment items on User layers, in draw order
    -- the marker drawing itself (its geometry is read back and reshaped as
    line segments). The feed-point dot is a circle, so it never lands here."""
    user_ids = {user_layer_id(n) for n in range(1, 10)} - {None}
    seg_t = boardshapes.shape_type_id("SHAPE_T_SEGMENT", "S_SEGMENT")
    return [item for item in _shape_items(fp, seg_t) if item.GetLayer() in user_ids]


def _filled_poly_items(fp):
    """A footprint's filled-polygon graphics, in draw order -- the wizard's
    antenna preview (preview.items), and nothing else the plugin draws as a
    polygon.

    Selected by shape rather than by layer, because the preview moves between
    layers: copper while the candidate fits the area, the area marker's own
    User layer while it doesn't (preview.draw). A marker's own drawing is line
    segments, so a stray polygon on one is never taken for marker geometry
    whichever layer it is on."""
    return _shape_items(fp, boardshapes.shape_type_id("SHAPE_T_POLYGON", "S_POLYGON"))


def _circle_items(fp):
    """A marker footprint's filled-circle graphics, in draw order -- its
    feed-point dot(s) (_add_filled_circle), and nothing else the plugin draws
    as a circle. Selected by shape like _filled_poly_items, so it never picks
    up the marker's own line segments or the wizard's antenna preview."""
    return _shape_items(fp, boardshapes.shape_type_id("SHAPE_T_CIRCLE", "S_CIRCLE"))


def _marker_segments(fp):
    """A marker footprint's segment items on User layers, as drawn (the two
    base halves, the two triangle slopes and the stem on a healthy marker).
    The feed-point dot is a circle, so it stays out of the decode."""
    return _segment_items(fp)


def _segment_points_mm(fp):
    """A marker footprint's User-layer segments as ((x0,y0),(x1,y1)) mm
    pairs in board coordinates, ready for _decode_segments."""
    import pcbnew

    pts = []
    for item in _marker_segments(fp):
        s, e = item.GetStart(), item.GetEnd()
        pts.append(
            (
                (pcbnew.ToMM(int(s.x)), pcbnew.ToMM(int(s.y))),
                (pcbnew.ToMM(int(e.x)), pcbnew.ToMM(int(e.y))),
            )
        )
    return pts


def marker_layer_id(fp):
    """The pcbnew layer id a placed marker's segments are drawn on, or None
    when it has none. The area marker's is also where the wizard draws a
    candidate that doesn't fit (area_marker.marker_layer)."""
    segs = _marker_segments(fp)
    return segs[0].GetLayer() if segs else None


def marker_layer_name(fp):
    """The ``User.N`` name of the layer a placed marker's segments sit on, or
    None when it has no segments or they're off the User layers. Shared by the
    feed marker (describe_marker) and the area marker (area_marker.py)."""
    layer = marker_layer_id(fp)
    return (
        None
        if layer is None
        else next(
            (f"User.{n}" for n in range(1, 10) if user_layer_id(n) == layer), None
        )
    )


def describe_marker(fp):
    """Human-readable facts about a placed marker, for the GUI status line:
    position in KiCad mm, its ``User.N`` layer name (None when off the User
    layers), and the decoded width (None when the marker was edited and no
    longer decodes)."""
    import pcbnew

    pos = fp.GetPosition()
    layer = marker_layer_name(fp)
    width = None
    try:
        _, _, width, _, _ = _decode_segments(_segment_points_mm(fp))
    except ValueError:
        pass
    return {
        "x_mm": round(pcbnew.ToMM(int(pos.x)), 2),
        "y_mm": round(pcbnew.ToMM(int(pos.y)), 2),
        "layer": layer,
        "width_mm": width,
    }


def decode_marker(fp):
    """One placed feed-marker footprint as a feed dict: ``{"x_mm", "y_mm",
    "width_mm", "dir_x", "dir_y"}`` in gerber coordinates (KiCad mm with Y
    negated -- the direction too), everything the explicit feed_ports entry
    needs (see feed_dict).

    Split out of find_markers for the caller that needs the *footprint* it came
    from as well as the feed -- a multi-port flow orders its markers by the
    decoded position and then draws on them (markers.ports.ordered_markers)."""
    try:
        x, y, width, dx, dy = _decode_segments(_segment_points_mm(fp))
    except ValueError as exc:
        ref = fp.GetReference() or MARKER_NAME
        raise RuntimeError(f"{ref}: {exc}") from exc
    return {
        "x_mm": round(x, 4),
        "y_mm": round(-y, 4),
        "width_mm": round(width, 4),
        "dir_x": round(dx, 4),
        "dir_y": round(-dy, 4),
    }


def find_markers(board):
    """Every placed feed-marker footprint, decoded (see decode_marker), in
    board order."""
    return [decode_marker(fp) for fp in marker_footprints(board)]


def feed_dict(marker):
    """The feed for ``config.write_yaml`` (an entry of ``params['ports']``) built from a
    decoded marker (a find_markers dict, already gerber mm): the arrow's base
    centre and the direction it points (the runner infers the trace and severs
    a one-cell gap on the grid, so the drawn width is visual). See
    markergeom.explicit_feed, the shared builder the wizard also
    uses."""
    return markergeom.explicit_feed(
        marker["x_mm"], marker["y_mm"], marker["dir_x"], marker["dir_y"]
    )
