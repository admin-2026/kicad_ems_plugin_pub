"""Splicing generated copper into a plotted gerber.

How a sweep simulates a shape that is not on the board. Both products do the
same thing and for the same reason: plot the board's real copper once, and then
draw each candidate into a *copy* of that plot rather than onto the board.
Nothing the user can see is touched, the candidate is meshed against the real
stackup, real drills and real outline, and when the sweep ends there is nothing
to undo -- which is what makes it safe to try thirty geometries on somebody's
open project.

The candidate arrives as corner polygons in KiCad millimetres (Y downward) and
leaves as dark ``G36`` regions in the gerber frame (Y negated), inserted just
before the file's closing ``M02``. The 4.6/mm coordinate format is asserted
rather than parsed: it is what KiCad plots, and the region coordinates written
below are in it.

``splice_regions`` is that, pure text in and pure text out -- no pcbnew, no
files -- so a sweep's splice is testable with a gerber in a string.
``copper_file`` and ``splice_layer`` are the paperwork around it that both
products had written twice: find the plot for one copper layer in what
``simulate.plot_gerbers`` returned, and hand back the same mapping with a
patched copy standing in for it.
"""

from pathlib import Path


def copper_file(gerbers, layer, what):
    """The plotted gerber for copper ``layer``, as a Path, or a refusal naming
    ``what`` that layer was wanted for ("feed", "ground")."""
    for name, path in gerbers["copper"]:
        if name == layer:
            return Path(path)
    have = ", ".join(name for name, _ in gerbers["copper"])
    raise RuntimeError(
        f"the plotted gerbers have no {layer} copper layer for the {what} "
        f"(have: {have})"
    )


def splice_layer(gerbers, layer, polys, label, stem, what="copper"):
    """``gerbers`` with ``polys`` spliced into ``layer``'s plot: the patched
    copy is written beside the original as ``stem``.gbr and stands in for it.

    For the copper a whole sweep shares -- the plane a design is measured over
    -- which is one rectangle for every candidate, so it is patched once here
    rather than into each candidate's own copy. Spliced rather than
    substituted, since a gerber is additive: the shape merges with whatever the
    user already poured there and the simulation sees the union."""
    plotted = copper_file(gerbers, layer, what)
    patched = plotted.parent / f"{stem}.gbr"
    patched.write_text(
        splice_regions(plotted.read_text(encoding="utf-8"), polys, label),
        encoding="utf-8",
    )
    return dict(
        gerbers,
        copper=[
            (name, str(patched) if name == layer else path)
            for name, path in gerbers["copper"]
        ],
    )


def splice_regions(gerber_text, polys_kicad, label):
    """``gerber_text`` with ``polys_kicad`` added as dark regions.

    ``label`` goes in the ``G04`` comment above them, so a plot that gets kept
    says which generated shape it is carrying and which tool put it there."""
    if "%FSLAX46Y46*%" not in gerber_text or "%MOMM*%" not in gerber_text:
        raise RuntimeError(
            "unexpected copper gerber coordinate format (want 4.6 mm, as "
            "KiCad plots); cannot splice the generated copper"
        )
    idx = gerber_text.rfind("M02*")
    if idx < 0:
        raise RuntimeError("copper gerber has no M02* end-of-file marker")
    lines = [f"G04 {label} candidate copper*", "%LPD*%"]
    for poly in polys_kicad:
        lines.extend(_region_lines([(x, -y) for (x, y) in poly]))
    return gerber_text[:idx] + "\n".join(lines) + "\n" + gerber_text[idx:]


def _region_lines(poly_gerber):
    """One closed G36/G37 polygon region (coordinates in gerber 4.6 mm
    ints)."""
    pts = [(int(round(x * 1e6)), int(round(y * 1e6))) for x, y in poly_gerber]
    lines = ["G36*", f"X{pts[0][0]}Y{pts[0][1]}D02*", "G01*"]
    lines += [f"X{x}Y{y}D01*" for x, y in pts[1:] + pts[:1]]
    lines.append("G37*")
    return lines
