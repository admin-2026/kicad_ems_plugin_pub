"""A design's knobs, turned into copper on the board -- the step both
frontends share.

The wizard's last section (gui/sections/footprint.py) and the command line's
``design`` verb (agent/design.py) ask the same question of the same four
inputs: the area marker as it is drawn, the target the form is aiming at, the
design's geometry knobs, and the copper layers the antenna is made of. What
they do *around* it differs -- one shows a chooser and a status line, the other
answers JSON and saves the file -- but the answer itself must not, so it is
written once here:

    ``area_spec``     the placed area marker, decoded (the frame a candidate is
                      solved in)
    ``context``       that frame plus the target and the layers: the ``ctx``
                      every candidate travels with, the same dict a scan spec
                      carries and ``scan_store`` saves
    ``form_values``   the design's knobs as a saved form holds them
    ``solve``         the values put to the area, or the fit's own refusal
    ``problems``      the advisory overlap check against existing copper
    ``place``         the .kicad_mod, written and placed at the feed point

No wx: the window's section calls these with its widgets' numbers and the verb
calls them with a settings file's, the way ``emkit.formparams`` is the one
translation behind both frontends' run parameters. pcbnew is reached lazily
(through markers/ and footprints.py), so the pure half -- ``context``,
``form_values``, ``solve`` -- is testable off KiCad.

Nothing here decides *which* candidate goes down: that is the caller's (the
chooser's two tables, the verb's ``--from``). What it decides is that whichever
one does is placed identically from either surface.
"""

from ..emkit.markers import markergeom
from ..emkit.numbers import finite
from ..emkit.sim import passfolder, simulate
from . import base, fit, footprints, scan_store, wizard_scan

# --------------------------------------------------------------------------- #
# The form's half: which keys hold a design's geometry
# --------------------------------------------------------------------------- #
# Where a design's knobs live in the form (``scan.<design>.<knob>``), as the
# contract itself spells it: ``guide`` prints those lines for a caller to type
# and this module reads them back, so the two cannot disagree. Re-exported
# rather than wrapped -- this is where the rest of the form-to-copper story is,
# and it is where every caller already looks for it.
settings_key = base.settings_key


def form_values(design, form, f0_ghz):
    """The design's geometry knobs (mm) as ``form`` holds them, or a refusal
    that names every missing one and prints the design's own starting values
    beside it.

    Not defaulted: a form that says nothing about a knob is a form nobody has
    filled in, and placing copper at a number this module chose would be metal
    on somebody's board that no one asked for. The seeds are *printed* instead
    -- the same ones the window's rows open on at this frequency -- so the fix
    is a paste rather than a hunt (design/base.py's Seed).

    **Every missing line at once**, the ground layer a plane-fed design needs
    included, even though that one is not a millimetre and not a param: a
    caller with no window fills this file in from what the refusal says, and a
    second refusal after the first paste is a second round trip for a fact
    that was already known."""
    values, missing = {}, []
    for param in design.params:
        text = str(form.get(settings_key(design, param.key), "")).strip()
        value = finite(text, 0.0)
        if value > 0:
            values[param.key] = value
        else:
            missing.append(param)
    lines, named = [], [p.label.lower() for p in missing]
    seeds = design.seed_values(f0_ghz)
    for p in missing:
        # The label on its own line: the pasted line stays `key: number`,
        # which reads the same in any editor's idea of a comment.
        lines.append(f"# {p.label} (mm)")
        lines.append(f"{settings_key(design, p.key)}: {round(seeds[p.key][2], 2):g}")
    if design.needs_ground_plane and not form_ground_layer(design, form):
        named.append("ground layer")
        lines.append("# The copper layer it radiates against — a KiCad layer name")
        lines.append(f"{settings_key(design, 'ground_layer')}: B_Cu")
    if lines:
        raise RuntimeError(
            f"the form says nothing usable about the {design.name}'s "
            + ", ".join(named)
            + ".\nEach is one line of the settings file; the millimetres below "
            f"are this design's\nown starting values at {f0_ghz:g} GHz:\n"
            + "\n".join(lines)
        )
    return values


def form_ground_layer(design, form):
    """The copper layer a plane-fed design radiates against, as the form holds
    it (``scan.<design>.ground_layer``, the wizard's own Area-box pick), and
    ``""`` for a design that radiates against the pour beside it.

    Empty is not refused here: ``wizard_scan.ground_rect`` is the one place
    that refuses a plane-fed design with no layer, and it says so in the words
    both frontends already use."""
    if not design.needs_ground_plane:
        return ""
    return str(form.get(settings_key(design, "ground_layer"), "")).strip()


def nets(ctx, feed_net, ground_net):
    """Which net the copper on each layer joins, as ``place`` wants it
    (``{"In1_Cu": "GND"}``): the antenna's own layer and the plane's, with a
    layer nobody picked a net for left out -- and with it, the netless copper
    this has always placed.

    The *layers* are the candidate's, as it was scanned; the nets are not.
    A net is board wiring the simulation never saw, so it is whatever the form
    (or the window's picker) says at the moment the copper goes down."""
    picks = {ctx.get("feed_layer"): feed_net, ctx.get("ground_layer"): ground_net}
    return {layer: net for layer, net in picks.items() if layer and net}


def form_nets(design, form, ctx):
    """``nets`` from the saved form: the Area box's net picks as the settings
    file holds them (``scan.<design>.feed_net`` / ``...ground_net``, saved by
    pages/wizard.py).

    Not defaulted and not refused -- a form that names no net is a board whose
    wiring nobody has decided yet, and copper placed on a guessed net is worse
    than copper placed on none."""
    return nets(
        ctx,
        *(
            str(form.get(settings_key(design, key), "")).strip()
            for key in ("feed_net", "ground_net")
        ),
    )


# --------------------------------------------------------------------------- #
# The board's half: the marker, decoded
# --------------------------------------------------------------------------- #
def area_spec(board):
    """The placed area marker's ``area`` / ``edge`` / ``frac`` (in its
    derotated frame) and its off-grid ``rot_deg`` / ``pivot``. Raises with
    guidance when the marker is missing, duplicated or broken.

    The feed ``gap_mm`` a scan sizes its ground stub from is not here: it is a
    *scan* input, fixed at the runner's default, and a placement never reads
    one (the runner severs its own gap on the grid)."""
    from ..legacy import area_marker_v1
    from ..markers import area_marker

    markers = area_marker.placed_markers(board)
    if len(markers) > 1:
        raise RuntimeError("multiple area markers on the board; keep exactly one")
    if not markers:
        if area_marker_v1.find(board):
            raise RuntimeError(
                "this board carries an area marker drawn by an older version "
                "of the plugin; open the wizard once and it is converted to "
                "the draggable one everything here reads"
            )
        raise RuntimeError(
            "place the area marker first — it marks where the antenna may go "
            "and where the feed enters"
        )
    decoded = area_marker.read(markers[0])
    return {
        "area": decoded["area"],
        "edge": decoded["edge"],
        "frac": decoded["frac"],
        "rot_deg": decoded["rot_deg"],
        "pivot": decoded["pivot"],
    }


def context(area, design, f0_ghz, feed_layer, ground_layer, target):
    """The ``ctx`` a candidate is solved, scored and placed in: the decoded
    area marker (``area_spec``), the design, the frequency it is sized for,
    the two copper layers it is made of, and the desired spec it is judged
    against.

    The same dict a scan spec carries and ``scan_store`` saves, which is what
    makes a candidate from this session's rows and one read back off disk
    interchangeable everywhere downstream.

    ``target`` is the form's design target (an ``applications.Application``);
    its fields are copied out rather than the object kept, because this dict
    is written to JSON. A field the target leaves free stays None -- shown,
    not judged, never defaulted."""
    ctx = dict(area)
    ctx.update(
        {
            "design": design,
            "f0_ghz": f0_ghz,
            "feed_layer": feed_layer,
            "ground_layer": ground_layer,
            "band_ghz": list(target.band) if target.band else None,
            "impedance_ohm": target.impedance_ohm,
            "return_loss_db": target.return_loss_db,
        }
    )
    return ctx


# --------------------------------------------------------------------------- #
# The candidate
# --------------------------------------------------------------------------- #
def solve(design, ctx, values):
    """``values`` laid out in the marked area, or a raise saying why they
    don't fit -- the design's own message, with the longest resonant length
    the area does hold when that is what overflowed (design/fit.py)."""
    state = fit.check(design, ctx["area"], ctx["edge"], ctx["frac"], values)
    if not state.ok:
        raise RuntimeError(state.detail or "the geometry doesn't fit the area")
    return state.geo


def saved_scan(board, design):
    """The last scan this board saved for ``design`` (``scan_store.Saved``), or
    None when it has none. Raises when there is a file that can't be trusted --
    the caller says so and carries on as if there were none."""
    folder = passfolder.latest_pass(simulate.scan_dir(board, design.key))
    return None if folder is None else scan_store.load(folder, design.key)


def problems(board, ctx, geo, trace_w_mm):
    """The advisory check a placement owes the user: existing metal inside the
    area the antenna's own copper would land on
    (``markers.area_checks.antenna_problems``, the same warning the wizard's
    banner shows). A list, empty when there is nothing to say.

    The stub is left out of the rects, as it is everywhere else: it is the
    piece that deliberately reaches across the feed edge into the pour."""
    from ..markers import area_checks

    return area_checks.antenna_problems(
        board,
        ctx["feed_layer"],
        ctx,
        geo.copper_rects(trace_w_mm, 0.0, include_stub=False),
    )


def place(board, design, geo, values, ctx, nets=None):
    """Write the solved candidate into the project's ``antenna.pretty`` and
    place it on the board at its feed point; returns ``(item name, path,
    footprint id)``, the id being the placed footprint's KIID -- the ``(uuid
    ...)`` KiCad saves beside it, and how a caller finds this placement again
    on a board that may carry several.

    Both layers the antenna is made of travel with it: the copper goes on the
    ctx's feed layer and the plane a patch-like design radiates against on its
    ground layer -- half of what was simulated is half of what gets placed.
    The geometry was solved in the marker's derotated frame, so an off-grid
    marker places the footprint at the rotated feed point with the matching
    orientation.

    ``nets`` is the net pick per copper layer (``{"In1_Cu": "GND"}``); a layer
    with no pick keeps the netless copper this has always placed."""
    text = footprints.sexpr(
        design,
        geo,
        values,
        ctx["f0_ghz"],
        ctx["feed_layer"],
        ground=wizard_scan.ground_rect(design, ctx),
    )
    name = footprints.item_name(design, ctx["f0_ghz"], geo.total_mm)
    rot = ctx.get("rot_deg") or 0.0
    pivot = ctx.get("pivot") or (0, 0)
    path, uuid = footprints.place(
        board,
        text,
        name,
        markergeom.rotate_pt(geo.feed, rot, pivot),
        simulate.library_dir(board),
        rot_deg=rot,
        nets=nets or {},
    )
    return name, path, uuid
