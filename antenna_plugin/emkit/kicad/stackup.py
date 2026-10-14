"""Parse the physical stackup out of a saved .kicad_pcb board file.

Some KiCad builds ship an incomplete swig binding for the stackup manager --
``GetStackupDescriptor()`` comes back as an opaque SwigPyObject with no
``GetList()`` -- so the plugin reads the same data from the board file
itself: the ``(stackup ...)`` block KiCad writes inside ``(setup ...)`` once
Board Setup > Physical Stackup has been configured. The caller
(``simulate.collect_stackup``) is responsible for the file being current;
``gui.on_run`` prompts the user to save when the in-memory board differs
from disk.

Stdlib only, no pcbnew: a tiny s-expression reader scoped to just the
stackup block, so it stays unit-testable off KiCad.
"""

import re

from ..numbers import finite

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\(|\)|[^\s()"]+')


def read_stackup(pcb_path):
    """The ordered ``(layer ...)`` entries of the file's stackup block, top
    to bottom, normalized to dicts:

      {"kind": "copper",     "name", "thickness_mm"}
      {"kind": "dielectric", "name", "sublayers": [(mm, eps, loss_tangent), ...]}
      {"kind": "silk",       "name"}
      {"kind": "paste",      "name"}
      {"kind": "mask",       "name", "thickness_mm"?, "eps"?, "loss_tangent"?}

    Only the layers the simulation models come back (see ``_layer_entry``):
    the copper foils and dielectric gaps it meshes, plus the silk/paste/mask
    overlays. The first two are geometry only and carry a name and nothing
    else; the solder mask is a coating with a thickness and a permittivity of
    its own, which KiCad's stackup states and a run that simulates it meshes
    it with (each optional -- an unset one comes back missing, and it is the
    caller that decides whether it needed one).

    A dielectric's KiCad sublayers (a gap built from prepreg + core plies)
    come through individually for the caller to merge, each as an
    ``(mm, eps, loss_tangent)`` triple. Missing numbers come back as None --
    the caller decides how hard to fail. Returns None when
    the file has no stackup block at all (Physical Stackup never
    configured).
    """
    block = stackup_text(pcb_path)
    if block is None:
        return None
    entries = []
    for node in _parse(block)[1:]:
        if isinstance(node, list) and node[:1] == ["layer"] and len(node) > 1:
            entry = _layer_entry(node)
            if entry:
                entries.append(entry)
    return entries


def stackup_text(pcb_path):
    """The file's raw ``(stackup ...)`` block, or None when absent. Besides
    feeding read_stackup, this is what ``simulate.board_needs_save`` compares
    between the on-disk file and a temp save of the live board -- only the
    stackup is read from disk (gerbers are plotted from the live board), so
    only a stackup difference means stale data."""
    with open(pcb_path, encoding="utf-8") as f:
        return _stackup_block(f.read())


def _stackup_block(text):
    """The balanced "(stackup ...)" substring of the board file, quote-aware
    (a ')' inside a quoted material name must not close the block)."""
    m = re.search(r"\(stackup[\s(]", text)
    if not m:
        return None
    depth, in_str, i = 0, False, m.start()
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[m.start() : i + 1]
        i += 1
    return None


def _parse(text):
    """One balanced s-expression -> nested lists of atoms (strings)."""
    tokens = _TOKEN.findall(text)
    pos = 0

    def node():
        nonlocal pos
        pos += 1  # consume '('
        out = []
        while tokens[pos] != ")":
            if tokens[pos] == "(":
                out.append(node())
            else:
                out.append(_atom(tokens[pos]))
                pos += 1
        pos += 1  # consume ')'
        return out

    return node()


def _atom(tok):
    if tok.startswith('"'):
        return tok[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return tok


# The overlays, by the substring KiCad puts in the layer's `type` ("Top Silk
# Screen", "Bottom Solder Paste", "Top Solder Mask", ...). Their name and their
# position in the stack (which side they belong to) are always read -- see
# simulate.collect_stackup -- plus, for the solder mask, the thickness and
# permittivity that make the coating a dielectric a run can mesh.
_OVERLAY_TYPES = {
    "Silk Screen": "silk",
    "Solder Paste": "paste",
    "Solder Mask": "mask",
}

# The constants an overlay entry carries when the board states them, by the
# name this module answers them under and the property KiCad writes. Only the
# solder mask has any (silk and paste have neither in KiCad's stackup), so
# nothing here has to branch on which overlay it is looking at.
_OVERLAY_PROPS = (
    ("thickness_mm", "thickness"),
    ("eps", "epsilon_r"),
    ("loss_tangent", "loss_tangent"),
)


def _layer_entry(node):
    """Normalize one ["layer", name, props...] node; None for entries the
    simulation models nothing of (the user layers, the adhesive). A bare
    ``addsublayer`` token starts the next sublayer of a dielectric;
    ``(thickness X locked)`` carries an extra token that is simply ignored."""
    name = node[1]
    ltype = ""
    subs = [{}]
    for prop in node[2:]:
        if prop == "addsublayer" or prop == ["addsublayer"]:
            subs.append({})
        elif isinstance(prop, list) and len(prop) >= 2:
            key, val = prop[0], prop[1]
            if key == "type":
                ltype = val
            elif key in ("thickness", "epsilon_r", "loss_tangent"):
                try:
                    subs[-1][key] = float(val)
                except ValueError:
                    pass
    first = subs[0]
    if ltype == "copper":
        return {"kind": "copper", "name": name, "thickness_mm": first.get("thickness")}
    if ltype in ("core", "prepreg"):
        return {
            "kind": "dielectric",
            "name": name,
            "sublayers": [
                (s.get("thickness"), s.get("epsilon_r"), s.get("loss_tangent"))
                for s in subs
            ],
        }
    for fragment, kind in _OVERLAY_TYPES.items():
        if fragment in ltype:
            entry = {"kind": kind, "name": name}
            for key, prop in _OVERLAY_PROPS:
                if first.get(prop) is not None:
                    entry[key] = first[prop]
            return entry
    return None


# --------------------------------------------------------------------------- #
# Writing one, for a board that has none
# --------------------------------------------------------------------------- #
# The overlays KiCad lists around the copper in every stackup it writes, outer
# to inner, as (layer, type). Named and nothing else: the plugin models a mask
# only when a run asks for one, and then its own material pick says what it is
# (a thickness written here would be a number nobody entered).
_TOP = (
    ("F.SilkS", "Top Silk Screen"),
    ("F.Paste", "Top Solder Paste"),
    ("F.Mask", "Top Solder Mask"),
)
_BOTTOM = (
    ("B.Mask", "Bottom Solder Mask"),
    ("B.Paste", "Bottom Solder Paste"),
    ("B.SilkS", "Bottom Silk Screen"),
)


def board_block(copper_suffixes, copper_um, thickness_mm, eps_r, loss_tangent):
    """``(block, copper names, gaps)`` for a board whose copper foils are
    ``copper_suffixes`` (``F_Cu`` ... ``B_Cu``, top first): the foil thickness
    in µm, and the three dielectric columns as a caller typed them -- one
    value for every gap, or a comma-separated list with one per gap. Raises
    ValueError naming the column that does not read."""
    from .modfp import layer_name

    copper = [layer_name(suffix) for suffix in copper_suffixes]
    count = len(copper) - 1
    columns = [
        per_gap(text, what, count)
        for text, what in (
            (thickness_mm, "the dielectric thickness"),
            (eps_r, "the permittivity"),
            (loss_tangent, "the loss tangent"),
        )
    ]
    gaps = list(zip(*columns))
    if not copper_um or copper_um <= 0:
        raise ValueError(f"the copper thickness must be positive (got {copper_um})")
    return stackup_sexpr(copper, copper_um / 1000, gaps), copper, gaps


def per_gap(text, what, count):
    """``text`` as ``count`` positive numbers: one value stated for every gap,
    or a comma-separated list with one per gap."""
    values = [finite(part) for part in str(text).split(",")]
    if None in values:
        raise ValueError(f"{what} '{text}' is not a number or a list of them")
    if any(v <= 0 for v in values):
        raise ValueError(f"{what} must be positive (got {text})")
    if len(values) == 1:
        return values * count
    if len(values) != count:
        raise ValueError(
            f"{what} lists {len(values)} values; this board has {count} dielectric "
            "gap(s) — give one value for all of them, or one per gap"
        )
    return values


def stackup_sexpr(copper, copper_mm, gaps):
    """A ``(stackup ...)`` block, in the shape KiCad writes one, for a board
    whose copper foils are ``copper`` (file names, top first: ``F.Cu``,
    ``In1.Cu`` ... ``B.Cu``), each ``copper_mm`` thick, with ``gaps`` -- one
    ``(thickness_mm, eps_r, loss_tangent)`` per dielectric between two foils,
    top first.

    Every number is the caller's; nothing is filled in. The overlays are named
    without a thickness for the reason ``_TOP`` gives."""
    if len(gaps) != len(copper) - 1:
        raise ValueError(
            f"{len(copper)} copper layers have {len(copper) - 1} dielectric "
            f"gaps between them, and {len(gaps)} were given"
        )
    lines = ["(stackup"]
    lines += _overlays(_TOP)
    for i, name in enumerate(copper):
        lines += [f'\t(layer "{name}"', '\t\t(type "copper")']
        lines += [f"\t\t(thickness {copper_mm:g})", "\t)"]
        if i < len(gaps):
            mm, eps, tand = gaps[i]
            lines += [f'\t(layer "dielectric {i + 1}"', '\t\t(type "core")']
            lines += [f"\t\t(thickness {mm:g})", f"\t\t(epsilon_r {eps:g})"]
            lines += [f"\t\t(loss_tangent {tand:g})", "\t)"]
    lines += _overlays(_BOTTOM)
    lines += ['\t(copper_finish "None")', "\t(dielectric_constraints no)", ")"]
    return "\n".join(lines)


def _overlays(layers):
    out = []
    for name, kind in layers:
        out += [f'\t(layer "{name}"', f'\t\t(type "{kind}")', "\t)"]
    return out


def with_stackup(text, block):
    """The board file ``text`` with ``block`` as the first thing in its
    ``(setup ...)``. Refused for a board that already states a stackup --
    editing one is Board Setup's job, not a text splice's -- and for a file
    with no setup block to put it in."""
    if _stackup_block(text) is not None:
        raise ValueError(
            "this board already has a physical stackup — change it in KiCad "
            "(Board Setup > Physical Stackup) rather than here"
        )
    m = re.search(r"^([ \t]*)\(setup[ \t]*\n", text, re.MULTILINE)
    if not m:
        raise ValueError("the board file has no (setup ...) block to put a stackup in")
    indent = m.group(1) + "\t"
    body = "\n".join(indent + line for line in block.splitlines())
    return text[: m.end()] + body + "\n" + text[m.end() :]
