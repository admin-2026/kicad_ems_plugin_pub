"""Turn a solved candidate into a KiCad footprint, and put it on the board.

The last step of every wizard, and the same for all of them: the winning
:class:`~.geometry.Geometry` becomes a ``.kicad_mod`` -- one SMD pad per
connection point the design declares (the feed for all of them, plus the
ground pin for an inverted-F), with the whole radiator carried by the feed pad
as its custom-shape primitives, plus one more pad for the ground plane a
patch-like design radiates against, on its own layer -- which is written into
the project's own
``antenna.pretty`` library and loaded onto the board through pcbnew's
footprint loader, so the board gets exactly what the file says and the user
keeps a reusable library part.

**How** it is drawn is the core's (``emkit.kicad.modfp``): why generated copper
rides on a pad rather than on a graphic, why it becomes zones on an inner
layer, why a multi-pad part declares a net tie, and why a zone in a footprint
file may only ever say ``net 0``. All of that is KiCad's, not the antenna's,
and the other product's generated copper meets it too. What is left here is
what makes this part an *antenna*: which pads a design declares, that the
radiator rides on the feed pad, that the plane a patch radiates against travels
with it, and the parameter record on F.Fab.

The footprint's origin is the design's feed point, which is where the wizard
places it: the point on the area edge the scan simulated the port at. The
copper is emitted *without* the ground/feed stubs the simulation adds, since
on the real board the user's own feed line and pour connect at the pads.

It also carries **what it was generated from** -- the design, the plugin
version, the target frequency and every geometry knob -- as text on F.Fab.
That is annotation.py's business entirely, reached from one line of ``sexpr``
below; the copper does not depend on it.

Everything above the "Board-facing" divider is pure text generation; ``place``
imports pcbnew lazily like the markers package.
"""

import os

from .. import product
from ..emkit.kicad import modfp
from ..emkit.kicad.modtext import fp_text
from . import annotation

# The copper layers KiCad draws a pad on -- the board's two faces (modfp).
OUTER_LAYERS = modfp.OUTER_LAYERS


def item_name(design, f0_ghz, total_mm):
    """Library item name for a generated antenna, e.g.
    ``L_Monopole_2G45_23p6mm`` (no dots -- they separate lib from item in a
    LIB_ID). The prefix is the design's (``footprint_prefix``), so two designs
    can never collide in the shared library."""
    f = f"{f0_ghz:g}".replace(".", "G")
    return f"{design.footprint_prefix}_{f}_{total_mm:.1f}mm".replace(".", "p")


# --------------------------------------------------------------------------- #
# The footprint
# --------------------------------------------------------------------------- #
def sexpr(design, geo, values, f0_ghz, feed_layer, ground=None):
    """The solved candidate as .kicad_mod text: the design's pads
    (``design.footprint_pads``) on ``feed_layer`` with the radiator carried by
    the first of them as custom-shape primitives, all in a local frame whose
    origin is the feed point, and the ``values`` it was solved from written on
    F.Fab (annotation.py).

    ``values`` is the design's geometry knobs in mm -- the same dict
    ``design.solve`` was handed for ``geo``, which is also where the track
    width comes from (``design.WIDTH_KEY``): the pads are the width of the
    trace they terminate, so there is no second place to state it.

    ``feed_layer`` is the copper the antenna is drawn on, as a board layer
    suffix (``F_Cu``, ``In2_Cu``) -- the wizard's Feed layer pick, the layer
    the scan spliced the candidate into and the preview drew it on. It is
    required and never guessed: copper on the wrong layer is a board that comes
    back wrong. On an inner layer the radiator cannot ride on its pad
    (``_radiator``).

    ``ground`` is the plane a design that radiates against one is placed with
    (``wizard_scan.ground_rect`` -- ``(layer suffix, rect)`` in the solved
    frame), and None for the designs that radiate against the pour they reach
    through the feed edge (``_plane``)."""
    (fx, fy) = geo.feed
    name = item_name(design, f0_ghz, geo.total_mm)
    trace_w_mm = values[design.WIDTH_KEY]
    # Exactly the track width, square: a pad wider than the antenna is a step
    # of copper at the port the simulation never saw, and a narrower one is a
    # neck the antenna's own current has to squeeze through. Either way what
    # the board ends up with is not the geometry that was scanned, so the pad
    # is the same width as the trace it terminates -- no floor, no padding.
    pad = trace_w_mm
    pads = design.footprint_pads(geo)
    lines = [
        f'(footprint "{name}" (version 20211014) (generator {product.PACKAGE})',
        # The footprint's own layer is the *side* it sits on, and it stays the
        # front whatever copper the antenna is drawn on: a footprint declared
        # on the back is one KiCad mirrors as it reads it, which would flip
        # geometry that is already in board coordinates. Only the pads and
        # zones below name the copper layer, and an unflipped footprint writes
        # them where the scan put them.
        '  (layer "F.Cu")',
        f'  (descr "{design.name}, {round(geo.total_mm, 2):g} mm for '
        f"{f0_ghz:g} GHz, "
        'generated by the Antenna Designer wizard")',
        "  (attr smd exclude_from_pos_files exclude_from_bom)",
    ]
    lines += _net_tie(pads)
    lines += [
        fp_text("reference", "AE**", (0, pad + 1)),
        fp_text("value", name, (0, pad + 2.2), hide=True),
    ]
    # The one line the parameter record costs this module: what it says, how
    # it stacks and how it reads back are annotation.py's, and deleting this
    # leaves the same copper.
    lines += annotation.fab_text(design, values, f0_ghz, below_mm=pad + 2.2)
    body = geo.copper_rects(trace_w_mm, 0.0, include_stub=False)
    lines += _radiator(pads, body, (fx, fy), pad, feed_layer)
    if ground is not None:
        lines += _plane(ground[0], ground[1], (fx, fy), str(len(pads) + 1))
    lines.append(")")
    return "\n".join(lines) + "\n"


def _plane(layer, rect, origin, number):
    """The ground plane a design radiates against, placed with the antenna as
    the footprint's own copper on ``layer``.

    A pad on a face, filled zones between them, and never in the net tie: the
    rule and the reasons behind it are the core's (``modfp.plane``), shared
    with the coupler designer's own reference plane. ``number`` is the pad's,
    past the design's own -- a patch's feed is 1, so its plane is 2."""
    return modfp.plane(layer, rect, origin, number, "antenna ground plane")


def _radiator(pads, body, origin, pad_mm, feed_layer):
    """The antenna's own copper: the design's pads on ``feed_layer``, and the
    ``body`` rectangles either riding on the feed pad or laid beside it as
    zones -- which of the two is the one thing the feed layer decides.

    **On F.Cu or B.Cu** the radiator is the feed pad's custom-shape primitives,
    which is the arrangement this module exists for: copper that is part of a
    pad carries the pad's net, so the user's track lands on it like on any
    other pad instead of on a netless island DRC keeps warning about.

    **On an inner layer** that arrangement is invisible. KiCad only ever hands
    the view the front and back pad layers, so a pad whose copper is on
    In1.Cu is in the file, in the plot and nowhere on the screen (the ground
    plane hit this first -- ``_zones``). So the copper moves off the pad and
    becomes filled zones, which draw on every copper layer; the pads stay,
    small and unseen, because they are what the net tie is declared over and
    what a track is routed to by net. It costs the zone/pad net story: the
    zones land with no net, so DRC has an opinion until the user gives them
    one -- which the placement says out loud (gui/sections/footprint.py).

    One pad shape either way: exactly the track's width, square. A pad wider
    than the antenna is a step of copper at the port the simulation never saw,
    and a narrower one is a neck the antenna's own current has to squeeze
    through -- either way the board is not the geometry that was scanned."""
    inner = not modfp.drawn_as_pad(feed_layer)
    lines = []
    # The radiator rides on the first pad -- the feed, for every design. It is
    # one connected blob of copper (each segment overlaps the next by a
    # half-width, and the feed stub starts at the feed point), so it also
    # satisfies what a custom pad demands: every primitive connected to the
    # anchor. A second pad sits inside that blob and needs no copper of its own.
    for i, (number, point) in enumerate(pads):
        rects = () if inner else (body if i == 0 else ())
        size = (pad_mm, pad_mm)
        lines += modfp.pad(
            number, point, origin, size, rects, modfp.layer_name(feed_layer)
        )
    if inner:
        lines += modfp.zones(feed_layer, body, origin, "antenna")
    return lines


def _net_tie(pads):
    """The ``net_tie_pad_groups`` line for a design with more than one pad, and
    nothing for a single-pad one (a monopole shorts nothing).

    An inverted-F's ground pin and its feed are one piece of copper -- that is
    what makes it an inverted-F -- so the two pads are a deliberate short and
    KiCad has to be told (``modfp.net_tie``). The ground *plane* a patch
    radiates against is never in the group: it is a different net across the
    substrate, and tying it in would tell DRC to stop checking the one clearance
    that matters most here -- which is why this is handed the design's own pads
    and not every pad the footprint carries."""
    return modfp.net_tie(number for number, _point in pads)


# --------------------------------------------------------------------------- #
# Board-facing: footprint placement (lazy pcbnew)
# --------------------------------------------------------------------------- #
def place(board, text, name, at_mm, lib_dir, rot_deg=0.0, nets=None):
    """Add a generated antenna footprint to the board at ``at_mm`` (the feed
    point, KiCad mm). ``rot_deg`` is the area marker's off-grid rotation (the
    frame the footprint was solved in, mathematically CCW in KiCad's Y-down
    coordinates -- KiCad's own orientation degrees run the other way, hence
    the sign flip). The .kicad_mod ``text`` is written into
    ``lib_dir``/antenna.pretty and loaded through pcbnew's own footprint
    loader, so the board gets exactly what the file says (and the user keeps
    a reusable library). Returns ``(.kicad_mod path, the placed footprint's
    KIID)`` -- the id KiCad writes beside it in the board file, and the only
    thing that tells two placements of the same design apart afterwards (the
    generated footprints share one reference, ``AE**``).

    ``nets`` is the user's net pick per copper layer (``{"In1_Cu": "GND"}``,
    from the wizard's Net pickers) and is applied once the footprint is on the
    board (``_assign_nets``); a layer with no pick keeps the netless copper
    this has always placed."""
    import pcbnew

    pretty = os.path.join(str(lib_dir), "antenna.pretty")
    path, uuid, fp = modfp.place(board, text, name, at_mm, pretty, rot_deg)
    _assign_nets(board, fp, nets or {})
    pcbnew.Refresh()
    return path, uuid


def _assign_nets(board, fp, nets):
    """Put the zones the placed footprint carries on each layer on the board
    net the user picked for that layer. ``nets`` maps a copper suffix
    (``In1_Cu``) to a net name, and a layer that isn't in it is left netless.

    Zones, because a net is only ever picked for a layer whose copper *is*
    zones -- an inner one. What the placement puts on a face is a pad, and a
    pad's net is the board's business: the track routed to it, the netlist
    behind it. The wizard doesn't ask (gui/sections/area.py NetPick), so
    nothing here has to answer.

    The feed pad goes with the zones on its own layer all the same: it sits
    inside the copper they fill, and a netless pad in net'd copper is a
    clearance error the user did nothing to earn. No other pad -- an
    inverted-F's short pin is a second net, which is the whole reason the
    footprint declares a net tie, and the one pick made for the antenna cannot
    name it. Which items those are is the only thing this knows that the shared
    net-picking does not (emkit/kicad/nets.py, the same two lines the drawn
    preview joins its net by).

    Done here, against the board, rather than written into the .kicad_mod: a
    footprint file is parsed with no board behind it, so a zone naming any net
    code but 0 **segfaults the loader** (measured on KiCad 9.0.2). The file
    always says ``net 0``; the net arrives when the copper reaches a board that
    has one."""
    from ..emkit.kicad import nets as netpicks

    items = list(fp.Zones())
    feed = fp.FindPadByNumber("1")
    if feed is not None:
        items.append(feed)
    netpicks.assign(board, items, nets)
