"""The contract every antenna design implements, and what it buys.

A *design* is one antenna topology the wizard can lay out, scan and place: the
L-shaped monopole (lmonopole.py), the meandered inverted-F (ifa.py), the
meandered monopole (meander.py), and whatever comes next. Everything around it
is written against this contract and nothing else -- the scan driver
(wizard_scan.py), the scan's view manifests (scan_views.py), the wizard page and
its Scan / Footprint sections -- so adding a topology is writing one module and
listing it in registry.py, with no edit to the driver, the GUI or the views.

A design supplies three things:

``params``      the geometry knobs the user sets and the scan sweeps, in table
                order. Every design has a *resonant length* (``LENGTH_KEY``,
                the one the frequency-aware ladder and the 1/L refinement act
                on) and a *track width* (``WIDTH_KEY``, which sizes the copper
                and the footprint pads); the rest are the design's own. Each
                carries a :class:`Seed` saying where its slider and its
                min/max start out, so the wizard never hard-codes a number for
                a topology it doesn't know.
``solve``       the antenna itself: values (a dict keyed by param) + the area
                marker's decoded rectangle -> a :class:`~.geometry.Geometry`
                (centerline paths + port + derived metrics). Raises ValueError
                with user-facing guidance when the values don't fit the area.
``capacity_mm`` the longest resonant length that area holds for the other
                values -- what bounds the scan ladder and drops the sweep
                values that cannot fit.

Everything downstream of ``solve`` is shared: copper rectangles, the gerber
splice and the port dict come from the Geometry (geometry.py), the candidate
lengths from sizing.py, the scoring from measure.py + scoring.py, and the
footprint from footprints.py.

Pure: a design module may not import wx or pcbnew, so every topology stays
unit-testable off KiCad (tests/test_designs.py checks the contract itself).
"""

import inspect
from typing import NamedTuple

from ..emkit.agent import areaverb
from ..emkit.numbers import mm, positive  # noqa: F401  (shared spellings)
from . import geometry, sizing


class Seed(NamedTuple):
    """Where a parameter's row starts out in the wizard: the min / max bounds
    and the slider's value inside them. ``relative`` (the default) reads the
    three as multiples of the free-space quarter wave at the target frequency,
    so a design describes its geometry in wavelengths and the wizard re-seeds
    it whenever the frequency changes; an absolute seed (the track width) is
    plain mm."""

    lo: float
    hi: float
    value: float
    relative: bool = True

    def at(self, quarter_wave_mm):
        """The seed as ``(lo, hi, value)`` in mm for this quarter wave."""
        if not self.relative:
            return (self.lo, self.hi, self.value)
        q = quarter_wave_mm
        return (self.lo * q, self.hi * q, self.value * q)


class Param(NamedTuple):
    """One geometry knob of a design: its ``key`` (how the scan spec, the
    result rows and the sweep refer to it), the ``label`` the wizard shows,
    the :class:`Seed` its row starts at, ``icon``, the picture of it, and
    ``reading``, the same thing in a sentence.

    ``icon`` names a PNG bundled under ``assets/icons/`` (drawn by
    tools/icons/designs/) showing which piece of *this* antenna the sweep
    moves: the words on a row can say "stem length", only the drawing can say
    which line that is. The Scan section puts it beside the row, and it is the
    *whole* of what the wizard says about a knob -- no hint, no paragraph
    under it.

    ``reading`` is for the reader who cannot see the drawing: it is what
    ``AntennaDesign.guide`` prints for the command line, and the wizard must
    never show it (tests/test_designs.py holds ``gui/`` to that). A picture
    beats a sentence at a dialog and is worth nothing down a pipe, so the two
    are not alternatives -- they are the same fact for two different readers.

    A shipped design illustrates and describes every knob (tests/test_designs.py
    holds it to both). Both fields still default to empty, which costs a row
    nothing but its picture, so a topology under development is not blocked on
    somebody drawing for it.
    """

    key: str
    label: str
    seed: Seed
    icon: str = ""
    reading: str = ""


class Column(NamedTuple):
    """A derived-geometry column of the result table: which key of a
    Geometry's ``metrics`` to show, its heading, and the suffix to print
    after the value (``" mm"``, or ``""`` for a count)."""

    key: str
    label: str
    suffix: str = " mm"


class AntennaDesign:
    """One antenna topology. Subclasses set the class attributes below and
    implement ``solve`` / ``capacity_mm``; the rest is provided here."""

    # --- identity -------------------------------------------------------------
    key = ""  # registry key; also names the scan's work folder
    name = ""  # "L-shaped monopole" -- prose, used in sentences
    short_name = ""  # "L-monopole" -- the name under the sidebar tab's
    # drawing, which is as wide as the sidebar gets
    title = ""  # the wizard page's heading
    icon = ""  # the bundled PNG for its sidebar tab
    summary = ""  # one line under the heading: what it designs
    wiring = ""  # what to route where once the footprint is placed
    footprint_prefix = ""  # library item-name prefix (see footprints.py)

    # Whether this topology radiates against a ground plane on another copper
    # layer rather than against the pour it reaches through the feed edge. A
    # patch does; a monopole and an inverted-F do the opposite and want that
    # layer clear. It is the one structural fact about a topology the *GUI*
    # asks for -- the wizard grows a Ground-layer picker for a design that says
    # yes (gui/sections/area.py) and the area checks then hold the board to
    # that plane instead of warning about it (markers/area_checks.py). No
    # *solved* geometry depends on it -- it is the marked area's own rectangle,
    # never anything patch-shaped -- but it is drawn: spliced into the scan's
    # gerbers, sketched by the preview and placed as copper of the generated
    # footprint (design/wizard_scan.py ground_rect, design/footprints.py).
    needs_ground_plane = False

    # Where a freshly placed area marker's feed arrow sits along its edge, as a
    # fraction from the smaller coordinate (gui/sections/area.py places it
    # there, and ``area_hint_mm`` sizes the rectangle around it). 30% leaves
    # the bend of an L or an F more room than the middle does, which is what
    # every wire design here wants; a patch is centred on its feed and wants
    # the middle, or the starter rectangle has to be twice as wide as the
    # antenna to hold it. Only the *starter* -- from the drop on, the arrow is
    # wherever it is dragged.
    feed_frac = 0.3

    # --- geometry knobs -------------------------------------------------------
    LENGTH_KEY = "length"  # the resonant parameter (auto ladder + refine)
    WIDTH_KEY = "width"  # the track width (sizes copper and pads)

    params = ()  # tuple[Param], in table order
    columns = ()  # tuple[Column]: derived metrics worth a column

    # --- the area marker ------------------------------------------------------
    # What this topology's marker takes besides its rectangle. Declared rather
    # than spelled out in the command line that offers it, so a topology that
    # wants a marker of a different shape brings its own knobs with it and the
    # verb keeps working: `design area` builds its flags from what the designs
    # here declare (emkit/agent/areaverb.py).
    #
    # Both of these are the *arrow*, which is what this flow's marker carries
    # and the coupler's does not. They are on the base class because every
    # antenna topology is laid out in the same marker -- a design overrides
    # them when it grows a different one, not to change a word of the help.
    area_params = (
        areaverb.AreaParam(
            "feed_edge",
            "Feed edge",
            kind=str,
            choices=geometry.EDGES,
            default=geometry.EDGES[0],
            reading=(
                "Which side of the rectangle the feed enters from, and so "
                "which way the antenna runs (bottom = the max-Y side, as "
                "KiCad draws it). The starter rectangle is turned with it"
            ),
        ),
        areaverb.AreaParam(
            "feed_frac",
            "Feed position",
            default=lambda design: design.feed_frac,
            reading=(
                "Where along that edge the feed enters, 0..1 from the edge's "
                "smaller coordinate (left to right, or top to bottom). The "
                "design's own starting position by default; the answer "
                "reports where it actually landed, which is slid clear of the "
                "corners"
            ),
        ),
    )

    @property
    def area_marker(self):
        """The marker module this topology's area is drawn and read with --
        ``placed_markers`` / ``place_marker``, and the rest of what
        ``markers/area_marker.py`` is.

        Named by the design rather than imported by whatever wants one, so
        that "which marker does this topology use" is answered in the same
        place as every other fact about it. A property with the import inside
        it because this package may import neither wx nor pcbnew, and a marker
        module is the board's side of the fence even when it happens to reach
        pcbnew lazily itself.
        """
        from ..markers import area_marker

        return area_marker

    def area_starter_mm(self, f0_ghz, knobs):
        """How big a fresh marker for this topology is drawn, ``(width,
        height)`` in mm at ``f0_ghz``, with the marker's own knobs to hand.

        A design measures its starter as *along the feed edge* by *in front of
        it* (``area_hint_mm``), which is a width and a height only while the
        feed is on a horizontal edge. Feed from a side and the two swap --
        otherwise a marker asked for on the left is the one shape the design
        cannot lie down in, and the first thing the caller would meet is
        `design show` reporting that it does not fit.

        That swap lives here and not in the thing placing the marker: it is a
        fact about this marker's arrow, and the arrow is what this design
        declared. A topology whose marker has no edge to feed from answers
        without ever looking at ``knobs``.
        """
        along, deep = self.area_hint_mm(f0_ghz)
        if knobs.get("feed_edge") in geometry.SIDE_EDGES:
            along, deep = deep, along
        return (along, deep)

    # --- solving --------------------------------------------------------------
    def solve(self, area, edge, frac, values):
        """The candidate geometry for ``values`` (a dict keyed by param key)
        inside the decoded area marker: ``area`` (x0, y0, x1, y1 KiCad mm, the
        marker's derotated frame), the ``edge`` the feed enters from and
        ``frac``, the feed's position along it. Returns a
        :class:`~.geometry.Geometry`; raises ValueError, with a message the
        user can act on, when the values don't fit."""
        raise NotImplementedError

    def capacity_mm(self, area, edge, frac, values):
        """The longest resonant length this area can hold for ``values``'
        other parameters -- the ceiling the scan ladder is clipped to and the
        test that drops infeasible sweep values. Raises ValueError when the
        area cannot hold the antenna at all (too narrow for the track)."""
        raise NotImplementedError

    def footprint_pads(self, geo):
        """The generated footprint's pads as ``(number, point)`` pairs in the
        solved frame. Pad 1 is the feed for every design; a topology with a
        second connection (an inverted-F's ground pin) adds it.

        Pads the antenna's own copper *connects*, that is: the ground plane a
        patch radiates against travels on the same footprint and gets a pad of
        its own there, but never one of these -- it is a different net, and
        what these declare is the net tie (design/footprints.py)."""
        return (("1", geo.feed),)

    # --- provided -------------------------------------------------------------
    def param(self, key):
        """The :class:`Param` for ``key``."""
        for p in self.params:
            if p.key == key:
                return p
        raise KeyError(f"{self.key} design has no '{key}' parameter")

    def param_label(self, key):
        return self.param(key).label

    def seed_values(self, f0_ghz):
        """Every parameter's starting ``(lo, hi, value)`` in mm for a target
        frequency -- the wizard's row seeding, one call (see Seed)."""
        q = sizing.quarter_wave_mm(f0_ghz)
        return {p.key: p.seed.at(q) for p in self.params}

    def default_values(self, f0_ghz):
        """Every parameter's starting slider value in mm -- the geometry a
        preview shows before the user touches anything."""
        return {
            key: value for key, (_lo, _hi, value) in self.seed_values(f0_ghz).items()
        }

    def describe(self, geo):
        """A one-line summary of a solved geometry for the preview status
        line, e.g. "stem 4 + arm 8 mm". The default lists every derived
        column."""
        return ", ".join(
            f"{c.label.lower()} {mm(geo.metrics[c.key])}{c.suffix}"
            for c in self.columns
            if geo.metrics.get(c.key) is not None
        )

    def area_hint_mm(self, f0_ghz):
        """The starter area rectangle (width, height in mm) the wizard sizes a
        freshly placed area marker to: big enough that the design's default
        geometry fits with room to scan. Sized off the quarter wave, so it
        follows the target frequency."""
        raise NotImplementedError

    def guide(self, f0_ghz):
        """This topology explained to a reader with no screen: what it is, how
        it is wired, every knob and where that knob starts at ``f0_ghz``.

        Provided here and not overridden -- a design that needs different
        words has a different docstring, not a different method. Everything
        below is already declared; the only thing this adds is a reading
        order.

        The explanation comes from the design *module's* docstring, drawing
        included: that is where each topology is actually written down (the
        classes carry no docstring of their own), and taking the class's would
        silently print this one for every design, since ``getdoc`` inherits.
        It is the one docstring in this package that is load-bearing rather
        than merely helpful.

        ``f0_ghz`` is an argument because every relative seed is a multiple of
        the quarter wave: the millimetres are meaningless without a frequency,
        and inventing one here would be this repository's one forbidden move.
        The caller says which frequency it is working, and says so on the page.
        """
        q = sizing.quarter_wave_mm(f0_ghz)
        out = [
            f"{self.name} — design key `{self.key}`",
            "",
            self.summary,
            "",
            f"Wiring: {self.wiring}",
            f"Its generated footprints are named {self.footprint_prefix}_…",
            "",
            inspect.getdoc(inspect.getmodule(type(self))) or "",
            "",
            "Knobs, under the settings-file key that sets each one. The value "
            f"is this design's\nown starting point at {f0_ghz:g} GHz and the "
            "range after it is what the window's row\nopens on -- every "
            "number is in mm, and a relative seed scales with 1/frequency.\n"
            "As everywhere on this page, the note after the `#` is the page's: "
            "write the key\nand the value only (`design show` prints the "
            "missing ones ready to paste):",
        ]
        for p in self.params:
            lo, hi, value = p.seed.at(q)
            out.append(
                f"  {settings_key(self, p.key)}: {mm(value)}"
                f"   # {p.label}, {mm(lo)} … {mm(hi)} mm{self._role(p)}"
            )
            out.append(f"      {p.reading}")
        if self.needs_ground_plane:
            out.append(
                f"  {settings_key(self, 'ground_layer')}: B_Cu"
                "   # a KiCad copper layer, not a millimetre"
            )
            out.append(
                "      The layer this design radiates against. It is placed "
                "with the antenna and simulated under every candidate, so it "
                "is required rather than defaulted."
            )
        out.append(
            f"  {settings_key(self, 'feed_net')}:"
            "   # a board net name, not a millimetre — optional"
        )
        out.append(
            "      The net the placed copper joins on the feed layer, where "
            "that layer is an inner one and the copper is placed as filled "
            "zones. Left blank the copper lands netless; nothing is inferred "
            "from a net's name. On the top or bottom copper the antenna is a "
            "pad, whose net is the board's to give, and this is ignored."
        )
        if self.needs_ground_plane:
            out.append(
                f"  {settings_key(self, 'ground_net')}:"
                "   # a board net name — optional, same rule"
            )
            out.append(
                "      The net the placed ground plane joins, on an inner ground layer."
            )
        out.append("")
        out.append(
            "A form the window has saved carries three more keys per design. "
            "They are the\nwindow's scan rows, kept between launches, and "
            "nothing on this command line reads\nany of them:"
        )
        out.append(
            f"  {settings_key(self, '<knob>', 'min')} / "
            f"{settings_key(self, '<knob>', 'max')}   # that row's bounds, in mm"
        )
        out.append(f"  {settings_key(self, 'param')}   # which knob the scan sweeps")
        out.append(
            f"  {settings_key(self, 'count')}   # how many candidates that sweep solves"
        )
        out.append(
            "      A bound pair is not a limit on the knob: only the swept "
            "row's is read, as the two ends of the sweep (blank on the "
            "resonant length sweeps a band around the quarter wave instead), "
            "and every other row's is greyed out beside a value that may sit "
            "anywhere. `design show` and `design place` read the bare "
            f"`{settings_key(self, '<knob>')}` above and fit it to the *area "
            "marker*, so a value outside its own min/max is placed without "
            "comment."
        )
        if self.columns:
            out.append("")
            out.append(
                "Derived geometry reported per candidate: "
                + ", ".join(f"{c.key} ({c.label.lower()})" for c in self.columns)
            )
        return "\n".join(out)

    def _role(self, param):
        """What the shared machinery does with this knob, for the two it
        singles out. Everything else is the design's own and the reading is
        the whole story."""
        if param.key == self.LENGTH_KEY:
            return "  [the resonant length: what a scan sweeps]"
        if param.key == self.WIDTH_KEY:
            return "  [the track width: sizes the copper and the pads]"
        return ""


def settings_key(design, *parts):
    """Where a design's own knobs live in the saved form:
    ``scan.<design>.<part>…``.

    Every designer page has its own rows and they all share one settings file,
    so the keys are namespaced by design key. Here, on the contract, because
    three unrelated readers need the same spelling -- the window's Scan
    section, the command line that reads a form without one, and ``guide``,
    which prints the line a caller types (design/placement.py re-exports it,
    being where the rest of the form-to-copper story is).

    ``design`` is the design or just its key, so a reader holding a payload
    rather than the object still spells the key one way."""
    key = design if isinstance(design, str) else design.key
    return ".".join(("scan", key) + parts)


def min_pitch_mm(trace_w_mm):
    """The smallest centerline spacing two parallel runs of the same antenna
    may have: the track width plus a fixed clearance. Shared by the designs
    that fold copper back on itself, or run two pins side by side (see
    geometry.TRACK_GAP_MM)."""
    return trace_w_mm + geometry.TRACK_GAP_MM


def min_edge_gap_mm(trace_w_mm):
    """The closest a run travelling *parallel to the feed edge* may put its
    centerline to it: half the track, plus the same clearance two of the
    antenna's own runs keep (see geometry.TRACK_GAP_MM).

    The feed edge is the one border a candidate is allowed to cross -- the
    pins do, that is what makes them pins -- so it carries no keepout of its
    own (geometry.edge_frame). Copper that merely *runs along* it is a
    different matter: the board's ground pour is on the other side, and a run
    whose half-width reaches over the edge merges with it. That shorts out
    exactly the gap the knob setting it exists to open (an inverted-F's
    height, an L-monopole's stem), so it is refused rather than drawn."""
    return trace_w_mm / 2 + geometry.TRACK_GAP_MM
