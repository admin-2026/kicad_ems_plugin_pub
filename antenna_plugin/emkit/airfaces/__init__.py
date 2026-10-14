"""The air around the board: ``margin_mm`` and its per-face overrides.

``margin_mm`` is the air on every face of the domain (0 = auto, lambda/8 at
the pattern frequency). ``margin_faces_mm:`` (schema 20.18) is a block beside
it that sets the air on any of the six faces outright -- 0 included -- and
leaves the others at ``margin_mm``. The runner's faces are its lattice axes:
x and y in the gerber frame, measured from the outline's bounding box (on a
board turned by ``rotation_deg``, the turned one's), z from the stack, z_hi on
the top-copper side.

Unlike every other Advanced field, a face's blank is not the config's 0: 0 is
a real face (the absorber against the board), so blank means "not written --
this face takes margin_mm". formparams leaves a blank field out of the params
already, which is exactly that.

Pure stdlib -- read by ``options`` (the pane's field table), ``config`` (the
YAML block) and the command line. ``ui`` draws the box.
"""

MARGIN = "margin_mm"
BLOCK = "margin_faces_mm"

# The Advanced group: the air margin and the faces that override it.
TITLE = "Air around the board"

# (face, what it is as KiCad draws the board), in the runner's face order.
# Gerber x is KiCad's x; gerber y is KiCad's negated, so y_lo is the bottom.
FACES = (
    ("x_lo", "left edge"),
    ("x_hi", "right edge"),
    ("y_lo", "bottom edge"),
    ("y_hi", "top edge"),
    ("z_lo", "under the stack"),
    ("z_hi", "over the stack"),
)


def face_key(face):
    """The Advanced field key of ``face``: ``margin_faces_mm.x_lo``. Dotted,
    so formparams nests it as ``params[BLOCK][face]`` -- the config's shape."""
    return f"{BLOCK}.{face}"


# (config key, field label, what a blank field resolves to) -- the ADV_FIELDS
# row shape, so the pane snapshots, restores and reads these like any field.
MARGIN_FIELD = (MARGIN, "Air margin (mm)", "0 = auto")
FACE_FIELDS = tuple(
    (face_key(face), f"Air past the {where} (mm)", f"blank = {MARGIN}")
    for face, where in FACES
)
FIELDS = (MARGIN_FIELD, *FACE_FIELDS)


def lines(faces):
    """The ``margin_faces_mm:`` block for ``{face: mm}``, in face order, or no
    lines at all when no face is set -- every face then takes margin_mm.
    Raises naming a face the runner has not got, or a negative one (it would
    refuse them, CFG-075 / CFG-074)."""
    known = [face for face, _where in FACES]
    unknown = sorted(set(faces) - set(known))
    if unknown:
        raise RuntimeError(
            f"{BLOCK}: no face {', '.join(unknown)} -- the faces are " + " ".join(known)
        )
    for face, mm in faces.items():
        if float(mm) < 0:
            raise RuntimeError(f"{BLOCK}: {face} is {mm} -- a face's air is >= 0 mm")
    if not faces:
        return []
    return [f"{BLOCK}:"] + [
        f"  {face}: {float(faces[face])!r}" for face in known if face in faces
    ]
