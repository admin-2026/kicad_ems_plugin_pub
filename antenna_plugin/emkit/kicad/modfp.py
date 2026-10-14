"""Generated copper as a footprint: the pads, the zones, and onto the board.

Both products generate a piece of copper and put it on the user's board -- the
antenna flow's solved candidate, this one's synthesised coupler -- and the
awkward parts of doing that are neither product's. They are KiCad's, they were
learned once, expensively, and they are here so they are learned once:

**Why the copper is a pad and not a drawing.** Filled ``fp_poly`` graphics on a
copper layer look identical on screen and plot identically -- but a copper
*graphic* carries no net, so KiCad's DRC treats it as a foreign copper island:
the moment a track reaches the pad it touches, the clearance test fires
("Clearance violation ... to graphic item") and the router refuses to finish the
connection. Copper that belongs to a pad carries the pad's net, so generated
copper rides on a pad as its custom-shape primitives and a track lands on it
like on any other pad. Generated copper that is DC-connected between two pads
pays for that with a second problem -- a short between two nets -- so a
footprint with more than one pad also declares a ``net_tie_pad_groups``, which
is KiCad 7+'s way of saying the short is deliberate.

**...except where KiCad won't draw a pad.** A pad's view layers are the front
and back pad layers and nothing else, so copper a pad carries on an *inner*
layer is in the file, in the plot, and on no screen -- which from the outside
looks exactly like a plugin that forgot to emit it. There, copper is emitted as
pre-filled zones instead (``zones``), which draw on every copper layer. On a
face it stays a pad, which is the better piece of copper.

**And a zone in a .kicad_mod may only ever say ``net 0``.** A footprint file is
parsed with no board behind it, so a zone naming any other net code *segfaults
the loader* (measured on KiCad 9.0.2). The net arrives when the copper reaches a
board that has one -- after ``place``, against the board (``kicad.nets``).

The s-expression is KiCad 6 syntax (version 20211014), the oldest format every
supported KiCad still parses; the numbers and text items it shares with the
marker generators are ``modtext``'s. (``net_tie_pad_groups`` is a KiCad 7 token
in a file that claims to be older, which is fine on every host the plugins
support -- KiCad 9 upwards -- because the parser reads tokens as it meets them
and never checks them against the declared version.)

Nothing here spells a product, a topology or a library name: what the copper
*is* -- which pads, which rectangles, which library it is filed in, what the
descriptive text says -- is the caller's, and the two callers say different
things. Everything above the "Board-facing" divider is pure text generation and
imports nothing; ``place`` imports pcbnew lazily.
"""

import os

from .modtext import num

# The copper layers KiCad draws a pad on -- the board's two faces. Everything
# between them is a layer whose copper has to be a zone to be seen.
OUTER_LAYERS = ("F_Cu", "B_Cu")


def drawn_as_pad(layer):
    """Whether copper on this layer may ride on a pad, or has to be a zone to
    be visible at all. The one question both products ask of a copper layer,
    and the rule behind every ``if`` in either generator."""
    return layer in OUTER_LAYERS


def layer_name(suffix):
    """A board layer suffix as a .kicad_mod layer name: ``In1_Cu`` ->
    ``In1.Cu``. The two spellings are KiCad's own, one for each side of the
    same fence -- pcbnew's API and the GUI's picks use the underscore, the file
    format the dot."""
    return suffix.replace("_", ".")


def layer_suffix(name):
    """The other way round, for whatever a caller typed: ``In1.Cu`` or
    ``In1_Cu`` -> ``In1_Cu``, the board suffix every reader compares against.
    A settings file or a flag is written by a person who has seen both
    spellings in KiCad, so both are read, and one is compared."""
    return str(name or "").strip().replace(".", "_")


def pad(number, point, origin, size, rects=(), layer="F.Cu"):
    """One SMD pad on ``layer`` centred on ``point`` (the generator's own frame;
    ``origin`` is the footprint's) as .kicad_mod lines: a plain rectangle of
    ``size`` (``(w_mm, h_mm)``) on its own, or a custom-shape pad whose
    primitives are ``rects`` when it is handed a body of copper to carry.

    Two details in the custom case earn their tokens: ``(clearance outline)``
    measures DRC clearance from the copper actually drawn rather than from a
    convex hull around it, which for a meandered arm or a coupler ring is the
    difference between a keepout the shape of the part and one the shape of its
    bounding box; and the primitives are written relative to the pad, not to the
    footprint origin, because that is the frame KiCad reads them in.

    ``(zone_connect 2)`` -- solid, no thermal spokes -- goes on every pad: what
    was simulated is a pin sitting in unbroken copper, and a pin joined to a
    pour by four thin spokes is a different structure."""
    px, py = point
    ox, oy = origin
    w_mm, h_mm = size
    at = f"(at {num(px - ox)} {num(py - oy)})"
    head = (
        f'  (pad "{number}" smd {"custom" if rects else "rect"} {at} '
        f'(size {num(w_mm)} {num(h_mm)}) (layers "{layer}") (zone_connect 2)'
    )
    if not rects:
        return [head + ")"]
    lines = [
        head,
        "    (options (clearance outline) (anchor rect))",
        "    (primitives",
    ]
    for x0, y0, x1, y1 in rects:
        pts = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        xy = " ".join(f"(xy {num(x - px)} {num(y - py)})" for x, y in pts)
        lines.append(f"      (gr_poly (pts {xy}) (width 0) (fill solid))")
    lines.append("    ))")
    return lines


def zones(layer, rects, origin, name):
    """Copper the footprint carries as filled **zones** rather than as part of a
    pad: one zone per rectangle of ``rects``, on the board layer suffix
    ``layer`` (``In1_Cu`` -- the ``In1.Cu`` of a .kicad_mod file), called
    ``name`` so the user can tell them apart in the zone list.

    The reason a caller comes here rather than to ``pad`` is the module
    docstring's second paragraph: a pad on an inner copper layer loads, plots
    and is drawn nowhere.

    They are written **pre-filled** -- the outline, and the same rectangle again
    as its fill -- because a zone KiCad has not filled yet draws as a hatched
    border and no copper, which is the same "where is my copper?" one keystroke
    further on. That fill is the rectangle that was simulated, clear of nothing;
    the next Edit > Fill All Zones recomputes it properly, pulled back from
    other nets' copper. Rectangles that overlap (a generated body's do) are one
    piece of copper once filled.

    ``net 0``, always -- see the module docstring."""
    ox, oy = origin
    kicad_layer = layer_name(layer)
    lines = []
    for x0, y0, x1, y1 in rects:
        pts = "(pts {})".format(
            " ".join(
                f"(xy {num(x - ox)} {num(y - oy)})"
                for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
            )
        )
        lines += [
            f'  (zone (net 0) (net_name "") (layer "{kicad_layer}") '
            f'(name "{name}") (hatch edge 0.5)',
            "    (connect_pads (clearance 0))",
            "    (min_thickness 0.25)",
            # Without this the fill below is read as a pre-6 one (an outline
            # stroked min_thickness wide), which KiCad converts on load and
            # warns about while it does -- a warning the user did nothing to
            # earn.
            "    (filled_areas_thickness no)",
            "    (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5))",
            f"    (polygon {pts})",
            f'    (filled_polygon (layer "{kicad_layer}") {pts})',
            "  )",
        ]
    return lines


def plane(layer, rect, origin, number, name):
    """The reference plane a generated part is measured over, as the
    footprint's own copper on ``layer``: **a rectangular pad** on a face,
    filled zones anywhere between them.

    The same rule ``pad`` and ``zones`` already split every other piece of
    generated copper along, written down once because both products' designers
    ship a plane with the part -- a patch radiates against one, a microstrip
    coupler is a line over one -- and a plane is the one shape neither of them
    varies. A pad is the better piece of copper (it carries a net, so DRC reads
    the plane as the user's ground rather than as a foreign island), but KiCad
    hands the view no layers for a pad that isn't on a face, so on an inner
    layer a pad would be copper nobody can see.

    ``number`` is the pad's, past the design's own. It is deliberately *not* in
    the ``net_tie`` group: the plane is a different net from the structure,
    separated by the substrate, and tying them would tell DRC to stop checking
    the one clearance that matters most here."""
    if not drawn_as_pad(layer):
        return zones(layer, [rect], origin, name)
    x0, y0, x1, y1 = rect
    return pad(
        number,
        ((x0 + x1) / 2.0, (y0 + y1) / 2.0),
        origin,
        (abs(x1 - x0), abs(y1 - y0)),
        layer=layer_name(layer),
    )


def net_tie(numbers):
    """The ``net_tie_pad_groups`` line for a footprint whose pads are joined by
    its own copper, and nothing for a single-pad one.

    Once the copper carries a net, KiCad sees two nets shorted inside the
    footprint and DRC says so, over and over, for every pour and every track
    that reaches either pin. Declaring the pads as one net-tie group is the
    answer KiCad provides for exactly this: the short is intended, so the
    clearance and connectivity tests skip collisions inside the tie's own pads.

    Only the pads the copper really does short belong here -- a plane on the
    other side of the substrate is a different net, and tying it in would tell
    DRC to stop checking the one clearance that matters most."""
    return net_tie_groups([numbers])


def net_tie_groups(groups):
    """The same line for a footprint whose pads are shorted in more than one
    *set*: one group per piece of copper, all on the one token KiCad reads.

    A generated part is not always one conductor. A coupler ring is -- every
    port is on the same metal, which is the single group ``net_tie`` writes --
    but a filter is a row of resonators with gaps between them, and its input
    and output pads are on different pieces of copper that are *not* shorted.
    Declaring those two as tied would be a lie in the file, and an expensive
    one: it tells DRC to stop checking the clearance across the coupling gaps,
    which is the dimension the whole filter is.

    So a group of one is not a tie and is dropped, and a footprint whose pads
    are all on their own copper gets no line at all."""
    tied = [[str(n) for n in group] for group in groups]
    tied = [group for group in tied if len(group) > 1]
    if not tied:
        return []
    return [
        "  (net_tie_pad_groups {})".format(
            " ".join('"{}"'.format(", ".join(group)) for group in tied)
        )
    ]


# --------------------------------------------------------------------------- #
# Board-facing: footprint placement (lazy pcbnew)
# --------------------------------------------------------------------------- #
def place(board, text, name, at_mm, pretty_dir, rot_deg=0.0):
    """Write ``text`` into ``pretty_dir``/``name``.kicad_mod and add it to the
    board at ``at_mm`` (KiCad mm), through pcbnew's own footprint loader -- so
    the board gets exactly what the file says, and the user keeps a reusable
    library part.

    ``rot_deg`` is the frame the geometry was generated in, mathematically CCW
    in KiCad's Y-down coordinates; KiCad's own orientation degrees run the other
    way, hence the sign flip.

    Returns ``(path, kiid, footprint)``: the file it wrote, the placed
    footprint's KIID -- the ``(uuid ...)`` KiCad writes beside it, and the only
    thing that tells two placements of the same generated part apart, since they
    share a reference -- and the footprint itself, for whatever the caller has
    to do to it on the board (assigning nets is the usual one, and it can only
    be done here: see the module docstring)."""
    import pcbnew

    from ..markers import boardshapes
    from .compat import vec2

    os.makedirs(pretty_dir, exist_ok=True)
    path = os.path.join(pretty_dir, f"{name}.kicad_mod")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    fp = pcbnew.FootprintLoad(pretty_dir, name)
    if fp is None:
        raise RuntimeError(f"could not load the generated footprint {path}")
    board.Add(fp)
    fp.SetPosition(vec2(pcbnew.FromMM(at_mm[0]), pcbnew.FromMM(at_mm[1])))
    if rot_deg:
        fp.SetOrientationDegrees(-rot_deg)
    return path, boardshapes.kiid(fp), fp
