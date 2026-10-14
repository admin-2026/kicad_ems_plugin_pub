"""The runner YAML for the antenna flow: the monopole schema, its feed ports.

Everything about *writing* a config -- the YAML scalars, the block order, the
board facts, the mesh knobs, the shared validation -- is the core's
``emkit.config.ConfigWriter``. What is here is what makes this flow's config
this flow's: the schema version its own binary reads, and the ports -- one, or
an array's.

The runner's RunConfig loader (``src/config/PcbRunConfig.cpp`` in the
simulator) is the only reader and understands exactly this schema;
``ems/schema/monopole.yaml`` is the annotated reference. Keep the two in step.
"""

from . import beams
from .emkit import portset
from .emkit.config import ConfigWriter, kv
from .emkit.markers.ports import numbering_refusal
from .ports import port_set

# Config schema version (semver), written as the first line of every emitted
# YAML. Kept in lockstep with kConfigVersionMajor/Minor in
# ems/src/config/PcbRunConfig.hpp; ems/schema/monopole.yaml is the annotated
# reference. The reader refuses a config whose MAJOR differs from the build's
# (CFG-005), so this writer must track the major -- and a major bump is not
# always a key change: the schema also majors when the same config on the same
# board comes out different, a derived mesh that moves or geometry that is now
# read (the holes below), because carrying it over unchanged would silently
# simulate another board.
#
# 16.0.0: the solver writes data, not pages. Every HTML view moved out of the
# binary into a checked-in static app, which this plugin ships its own copy of
# (antenna_plugin/viewer/), so `report_grid` / `report_html` are gone and every
# run writes both dumps unconditionally.
#
# 17.0.0: a lattice over `mesh_budget_gb` is re-meshed instead of refused. The
# solver has named the finest cell_mm that would have fitted inside MESH-014
# for a while; now it takes that cell and resolves the whole run again at it,
# warning MESH-028. The new `mesh_fit_cell` key (below) is the switch. A major
# with one key added, because the same config on the same board now produces
# results where it used to produce an error.
#
# 17.1.0: `cell_max_mm`, a ceiling on the base cell (0 = none). A minor, not a
# major: an untouched config still emits 0 and still meshes exactly as it did.
# The key composes with `cell_mm` instead of replacing it -- with the cell auto
# it joins the automatic rule as a third term (so the cell can come out finer
# than lambda/20 and the driven copper alone would have made it), and with the
# cell pinned it bounds how far the budget re-mesh above may coarsen it. The
# pair's rules live in emkit.cellsize.knobs: the two fields and the two
# combinations the runner refuses at load (an empty range, CFG-042; a feature
# floor above the ceiling, CFG-043), which write_yaml raises here before a run
# is prepared.
#
# 18.0.0: the substrate z cell is a property of each SLAB, not one number for
# the whole stackup. No key changed -- each dielectric is now cut in its own
# permittivity and its own thickness, and `substrate_cell_mm` became a CEILING
# on all of them (0 = none, the normal case) rather than the cell itself -- but
# the same config on the same board meshes differently, which is what a major
# says.
#
# 19.0.0: a mask entry that gives `thickness_mm` and `eps` is MESHED as a thin
# dielectric coating on that face of the board, where before the two were
# accepted and ignored and the layer was only drawn. No key changed here
# either: this writer has emitted both on every included mask since the
# coating became an option (`include_mask`, the Materials tick), so the same
# form now simulates a layer it used to draw -- a different lattice and a much
# smaller time step, because the coating is one z cell of its own thickness and
# that is then the finest cell the run has. A run that wants the old picture
# turns the mask off, which drops the entries entirely (_apply_overrides), not
# their material. The loss stays optional (a coating with neither sigma nor
# loss_tangent is lossless and the run says so, CFG-045); giving one of
# thickness_mm/eps without the other is refused (CFG-044), which is the
# pre-flight blocker the mask row already raises before a run is prepared.
#
# 20.0.0: a gerber that declares its own polarity is read that way, so
# `is_negative:` is an override rather than the only way to say it. This is the
# one that matters most for a KiCad board and it is why nothing here changed:
# pcbnew exports a solder mask as the OPENINGS and stamps the file
# `TF.FilePolarity,Negative` (X2 `%TF%` or the X1 `G04 #@!` comment form --
# simulate.plot_gerbers writes X1, which carries the same attribute), so the
# coating is now meshed everywhere the mask actually is instead of over the
# pads. Copper, paste and outline exports all declare Positive and are
# unaffected. This writer states no `is_negative` on any entry and should not
# start: the key is for correcting a file that got its own polarity wrong, and
# what KiCad writes is right.
#
# 20.1.0 / 20.2.0: both are the SCATTERING flow's, and neither is anything this
# writer emits -- `excite:` (a port that is measured but never driven) and
# `pair:` (two ports declared a differential pair) are keys of a `feed_ports:`
# entry there. This flow drives the one port it has, so it has no use for
# either; the runner would refuse them here (CFG-046) rather than ignore them,
# which is the right answer and not one this plugin should ever provoke. The
# version moves because the schema the two runners share moved, and a config
# that names an older minor than the build reading it is a warning nobody needs.
#
# 20.3.0: a feed port may carry `wave: <field> <slice>`, and the solve it
# drives then records that field on that slice for the viewer's wave.html
# (pcb_wave.js). The line is the runner's whole switch; this writer emits it
# when the form ticks Record wave animation (``ConfigWriter.wave_extra``).
#
# 20.4.0: the line may name `volume` -- the whole space inside the absorber,
# merged into voxels and drawn in 3D -- as well as `along`, the vertical cut
# through the feed, and the field may be `e` / `h`, the strength |E| / |H|.
# Advanced > Animation picks both (this flow starts on `e volume`, the
# radiation in every direction: product.WAVE_FIELD / WAVE_REGION), and its
# memory field writes the optional top-level `wave_budget_mb`.
#
# 20.5.0: a feed port may carry `excitation: pulse | cw`. `cw` drives a
# continuous wave at fpattern_ghz, runs until the port is steady (not until it
# rings down), records 10 periods and reports that one frequency. The
# Simulate page's Advanced > Excitation picks it (``excitation``); this writer
# always spells it out, `pulse` included.
#
# 20.6.0: `output_snp: true` also writes the S11 as Touchstone, pcb.s1p --
# not with an ideal source (CFG-051): ConfigWriter.touchstone_problem then
# writes `output_snp: false` and says why. The Advanced pane's tick beside the
# bare-JSON one, on by default.
#
# 20.7.0 - 20.11.0: this flow takes several feed ports -- a MIMO antenna, an
# array, an array behind its feed network -- with `excite:`, `beams:` to
# combine them and `solve: per_beam`, plus an optional top-level `flow:`. All
# optional, and none of it is written here: the window places one feed, and a
# one-port config is the same bytes in every dump.
#
# 20.12.0: the scattering flow's `role:`, which this runner refuses
# (CFG-046). Nothing here.
#
# 20.13.0 / 20.14.0: a `vias:` entry may name its span and its barrel type,
# and `via_cells` resolves a barrel. Optional, none written: KiCad's drill
# file states its own span, and the window has no via knobs.
#
# 20.15.0: `report_y` / `report_origin_*_mm` -- the frame the log prints
# positions in. Written, as KiCad's (``ConfigWriter.geometry``).
#
# 20.16.0: the scattering flow's `charts:`. Nothing here.
#
# 20.17.0: optional `port_measure: gap | line`. Not written: absent is `gap`,
# what every run has measured so far.
#
# 20.18.0: optional `margin_faces_mm:` -- the air on each of the six faces,
# overriding margin_mm there. Written when Advanced > Air around the board
# gives a face (emkit.airfaces); otherwise every face takes margin_mm.

#
# Still 20.18.0, and the 20.7.0 - 20.11.0 keys start being written: a form with
# a port count above one writes a `feed_ports:` entry per numbered port marker,
# `flow: antenna` above them, and `excite: false` on each port it does not
# drive (no `excitation:` or `wave:` there -- CFG-050, WAVE-005). One port
# writes exactly what it always did. Two or more need a finite
# port_resistance (CFG-053) and at least one driven port (CFG-047), both
# refused here first; Touchstone beside a receiving port is skipped with a note
# (CFG-052), as si's is.
#
# Still 20.18.0, and `beams:` (20.8.0) is written: one entry from the Simulate
# page's Beam box -- steered to (theta, phi), theta perhaps a `from:step:to`
# scan, or fixed `amp@deg` weights -- after the ports it combines. None is no
# block, and the file is byte for byte what it was. What the solver would
# refuse (CFG-054/055) is refused here first, naming the field (beams.read).

CONFIG_VERSION = "20.18.0"


def port_refusal(params):
    """Why ``params`` cannot drive this flow's ports, or None.

    The words a run with too few markers is refused in, and the *only* copy
    of them: the config writer raises this below, and pre-flight asks it of
    the board before anything is plotted (``emkit.sim.simulate.port_problems``),
    so the banner, the ``preflight`` verb and ``run start`` all say the same
    sentence about the same board.
    """
    placed = params.get("ports") or []
    wanted = port_set(params).count
    if not placed:
        return (
            "no feed specified: place a feed marker on the feed line — the "
            "Feed marker box in the window, or `port --at <x>,<y> --toward "
            "<x>,<y>` on the command line (`design area` and `design place` "
            "place one for you)"
        )
    if len(placed) < wanted:
        return (
            f"{wanted} ports needed, {len(placed)} marker(s) on the board — "
            "place one port marker on each element's feed line, numbered "
            "1..N: the Ports box in the window, or `port --port <n> --at "
            "<x>,<y> --toward <x>,<y>` on the command line"
        )
    return numbering_refusal(placed) or beam_refusal(params)


def beam_refusal(params):
    """Why the Beam box's keys cannot be written, or None -- the one reading
    (``beams.read``) the writer makes too, asked here so the pre-flight says
    it first."""
    try:
        beams.read(params, port_set(params))
    except RuntimeError as exc:
        return str(exc)
    return None


class AntennaConfig(ConfigWriter):
    """One antenna run's config: its feed ports, driven by markers or a
    wizard -- one, unless the form says more."""

    CONFIG_VERSION = CONFIG_VERSION

    # The Ports box's two keys, as run parameters: how many ports, and which
    # of them are driven (blank = all). Not keys of the emitted file -- they
    # decide how many `feed_ports:` entries are written and which say
    # `excite: false` (ports.port_set).
    DEFAULTS = dict(
        ConfigWriter.DEFAULTS,
        **{portset.COUNT_KEY: "", portset.DRIVEN_KEY: ""},
        **dict.fromkeys(beams.KEYS, ""),
    )

    def port_count(self):
        return port_set(self.p).count

    def validate(self):
        """The core's checks, plus a run of several ports with none driven
        (the runner's CFG-047), named while the window is still open."""
        super().validate()
        ports = port_set(self.p)
        if ports.count > 1 and not ports.driven():
            raise RuntimeError(
                "No port is driven — tick Drive on at least one port "
                f"({portset.DRIVEN_KEY}); every solve is one driven port"
            )
        why = beam_refusal(self.p)
        if why:
            raise RuntimeError(why)

    def touchstone_problem(self):
        """The core's reasons, then a port that only receives (CFG-052)."""
        if not self.p["output_snp"]:
            return None
        ports = port_set(self.p)
        idle = [n for n in range(1, ports.count + 1) if not ports.excited(n)]
        why = super().touchstone_problem()
        if why or not idle:
            return why
        names = " and ".join(f"port {n}" for n in idle)
        return (
            f"{names} only receives, so its column of S is never measured and "
            f"a .sNp cannot carry it — Drive every port to get one"
        )

    def ports(self):
        """The ``feed_ports:`` list: one entry per port, in port order, from
        ``params['ports']`` -- each a point on the feed line plus the direction
        vector (dir_x/dir_y toward the antenna), gerber mm. That is the whole
        port: the runner infers the trace axis and width from the copper under
        the point and severs a one-cell gap on the simulation grid. Both the
        placed markers (``emkit.markers.ports.read_ports``) and the wizards
        (``design.geometry.Geometry.feed_dict``) produce these.

        A driven port says what drives it and, when the form records one, its
        wave; a receiving one says ``excite: false`` and nothing else. One port
        is always driven, and the file is then what it was before arrays: no
        `flow:` and no `excite:`.
        """
        why = port_refusal(self.p)
        if why:
            raise RuntimeError(why)
        ports = port_set(self.p)

        def extra_for(n, port, layer):
            if not ports.excited(n):
                return (("excite", False),)
            return self.excitation_extra(self.p["excitation"]) + self.wave_extra(layer)

        several = ports.count > 1
        return [
            *self.port_list(
                self.p["ports"][: ports.count],
                extra_for,
                title="feed ports" if several else "feed port",
                before=[kv("flow", "antenna")] if several else [],
            ),
            *beams.lines(beams.read(self.p, ports)),
        ]


def write_yaml(gerbers, stack, params, yaml_path):
    """Write the runner config to ``yaml_path``; returns its notes
    (``ConfigWriter.write``).

    ``gerbers`` is the dict from ``plot_gerbers`` (resolved paths by role),
    ``stack`` the ``collect_stackup`` result, ``params`` the GUI knobs. This is
    what ``simulate.write_config`` calls -- the one entry point every flow's
    ``config`` module offers the core.
    """
    return AntennaConfig(gerbers, stack, params).write(yaml_path)
