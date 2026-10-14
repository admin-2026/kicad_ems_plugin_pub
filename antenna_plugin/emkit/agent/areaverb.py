"""The area marker's topic, in the part that is every marker's.

Both flows have one. ``design area`` drops the rectangle a structure is laid
out in: on a User layer, the size the design would take, centred where the
caller says. What the rectangle *is* differs -- the antenna marker carries a
feed arrow on one edge, the coupler's is the reference plane its microstrip is
over -- and what each flow does with it afterwards is that flow's. What does
not differ is this: the four flags every rectangle takes, the refusal a caller
who named no position meets, and the arithmetic turning a centre and a size
into the rectangle every later answer decodes back off the board.

Those were written twice, once per product, and identically enough that the
two copies differed only in the sentence at the end of the refusal -- which is
why that sentence is the one thing passed in.

**The knobs besides the rectangle are declared, not listed here.** A design
says which knobs its marker has (:class:`AreaParam`) and the parser is built
from what the designs declare, so a topology that arrives with a marker of its
own arrives with its flags, its ``--help`` and its guide entry, and nothing in
this module changes. Nothing here names a marker, a knob or a product, which
is what lets it live in the core.

**Why the parser is the union of them.** argparse builds before it parses, so
the flags exist before ``--design`` has been read: every design's knobs are
offered on the one command line and the *chosen* design's are the ones it may
be given (:func:`knobs` refuses the rest by name). The alternative is parsing
twice to find out what to parse, and a ``--help`` that cannot say what the
topic takes until it is told which design -- which is the opposite of what a
help page is for.

They are placement-time inputs and are deliberately *not* read from the saved
form: a marker is placed once and then dragged, so a knob kept in the settings
file is a second copy of a number the board already holds, going stale the
moment somebody moves a corner. Preferences live in the form; geometry lives
on the board.
"""

from typing import Any, Callable, NamedTuple

from .. import numbers
from ..markers import area_rect, boardshapes
from . import kicad

# What every rectangle takes, whatever is drawn in it. Spelled here so that
# both flows ask for a position in the same words -- the help for --at is the
# first thing a caller reads about a topic that refuses to guess one.
AT_HELP = (
    "Where the rectangle's centre goes, as X,Y in KiCad mm — the board's own "
    "coordinates, the ones every answer here prints. Required: run this "
    "without it once and it reports the board's outline to aim inside"
)
LAYER_HELP = (
    "The User layer to draw it on (User.1 … User.9); the form's marker layer by default"
)

# Where :func:`add_args` leaves the designs it built the flags from, so that
# every later step is measured against the same list -- a name with an
# underscore because it is this module talking to itself through argparse and
# not a flag anybody types.
DESIGNS_DEST = "_area_designs"


class AreaParam(NamedTuple):
    """One knob of an area marker that is *not* its rectangle: which edge the
    feed enters from, how far along that edge it sits, and whatever the next
    marker shape needs.

    ``key`` is the knob as the marker's own ``place_marker`` spells it -- it
    becomes the flag (``feed_frac`` -> ``--feed-frac``) and the keyword the
    marker is called with, so the two cannot drift apart. ``kind`` is what
    argparse parses the text into and ``choices`` closes the set when there is
    one; ``reading`` is the knob in a sentence, which is the whole of what
    ``--help`` and the guide say about it.

    ``default`` is what the marker gets when the caller says nothing, and may
    be a callable taking the design -- the antenna's feed position starts
    where *that topology* wants it (``AntennaDesign.feed_frac``: the bend of an
    L wants a third along, a patch wants the middle), which is a fact about
    the design rather than a constant this could hold.

    A knob the *board* decides has no AreaParam at all, for the same reason a
    param it decides has no :class:`Param`: the coupler's rectangle takes
    nothing but its corners, so its designs declare none and their command
    line is the four flags above and no more.
    """

    key: str
    label: str
    kind: Callable[[str], Any] = numbers.flag
    choices: tuple = ()
    default: Any = None
    reading: str = ""

    @property
    def flag(self):
        """The command-line spelling of this knob."""
        return "--" + self.key.replace("_", "-")

    def value(self, design):
        """This knob's default for ``design``, the callable resolved."""
        return self.default(design) if callable(self.default) else self.default


def declared(designs):
    """Every area knob ``designs`` have between them, in declaration order,
    each with the designs that declare it: ``[(AreaParam, (key, ...)), ...]``.

    A key declared twice with a different ``kind`` or ``choices`` is a bug
    rather than a feature: the flag can only be parsed one way, so the two
    designs would disagree about what the caller typed and one of them would
    silently win. Said here, where it is a load-time failure with both names
    in it, rather than found later as a knob that does nothing.
    """
    found = {}
    for design in designs:
        for param in design.area_params:
            if param.key not in found:
                found[param.key] = (param, [design.key])
                continue
            first, owners = found[param.key]
            if (first.kind, first.choices) != (param.kind, param.choices):
                raise ValueError(
                    f"the area knob '{param.key}' is declared twice and "
                    f"differently — by {owners[0]} and by {design.key}. One "
                    "flag is one knob: a knob two designs spell the same way "
                    "has to take the same values, or one of them needs its "
                    "own name."
                )
            owners.append(design.key)
    return [(param, tuple(owners)) for param, owners in found.values()]


def add_args(parser, designs):
    """The ``design area`` flags: the rectangle's own four, then one per
    declared knob. A flow adds what *it* owes on top (``--allow-open``, and
    whatever else writing its board costs)."""
    parser.add_argument("--at", default=None, help=AT_HELP)
    parser.add_argument(
        "--width", type=numbers.flag, default=None, help="Rectangle width (mm)"
    )
    parser.add_argument(
        "--height", type=numbers.flag, default=None, help="Rectangle height (mm)"
    )
    parser.add_argument("--layer", default=None, help=LAYER_HELP)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Take the area marker already on the board off first — how one "
        "is resized or moved without the window",
    )
    designs = tuple(designs)
    parser.set_defaults(**{DESIGNS_DEST: designs})
    total = len(designs)
    for param, owners in declared(designs):
        parser.add_argument(
            param.flag,
            dest=param.key,
            type=param.kind,
            choices=list(param.choices) or None,
            default=None,
            help=_knob_help(param, owners, total),
        )


def _knob_help(param, owners, total):
    """A knob's ``--help`` line, and whose knob it is when it is not
    everyone's -- a flag the parser offers for every design has to say which
    designs actually have it, or the help page promises a knob that will be
    refused."""
    whose = "" if len(owners) >= total else f" ({', '.join(owners)} only)"
    return (param.reading or param.label) + whose


def knobs(design, args):
    """What ``design``'s marker is placed with: each declared knob as the
    caller typed it, or as the design would have it.

    Ready to hand straight to ``place_marker`` as keywords -- an empty dict for
    a marker that is nothing but its rectangle.

    A knob some *other* design declares is refused by name rather than ignored:
    the parser offers every design's flags (see the module docstring), so
    ``--feed-frac`` on a coupler parses cleanly and would otherwise be dropped
    on the floor, which is the exact failure this whole surface was built to
    stop happening to a setting.
    """
    mine = {p.key: p for p in design.area_params}
    for param, owners in declared(_siblings(design, args)):
        if param.key in mine or getattr(args, param.key, None) is None:
            continue
        raise RuntimeError(
            f"{param.flag} is not a knob of the {design.key} marker — it "
            f"belongs to {', '.join(owners)}. Every design's marker knobs are "
            "offered on the one command line, so the flag parses; only the "
            "design that has the knob may be given it."
        )
    return {
        key: param.value(design) if getattr(args, key) is None else getattr(args, key)
        for key, param in mine.items()
    }


def centre(text, outline, width, height, belongs):
    """``--at`` as ``(x, y)`` mm, or the refusal that teaches where to aim.

    Refused rather than defaulted, and this is the one place on this surface
    where that costs an extra command. The window's answer -- drop it clear of
    the board and let the user drag it -- is not one a caller without a mouse
    can take up, so the position is an input, like the frequency, and the
    refusal prints what a caller cannot otherwise learn: where this board
    actually is.

    ``belongs`` closes it with why *this* flow's rectangle goes where it goes,
    which is the one sentence of the refusal that is not every marker's.
    """
    if text:
        return kicad.point(text, "--at")
    if not outline:
        where = (
            "This board has no outline (no Edge.Cuts), so there is nothing "
            "here to aim by."
        )
    else:
        mid_x, mid_y = area_rect.middle(outline)
        size = f", and this marker is {width:g} × {height:g} mm" if width else ""
        where = (
            f"The board outline runs ({outline[0]:g}, {outline[1]:g}) … "
            f"({outline[2]:g}, {outline[3]:g}) mm{size}. Its middle is:\n"
            f"  --at {mid_x:g},{mid_y:g}"
        )
    raise RuntimeError(
        "say where the area goes: --at X,Y in KiCad mm, the centre of the "
        "rectangle.\nThe window drops a marker beside the board and lets you "
        "drag it there; with\nno window there is nothing to drag, so the "
        f"position is yours to give.\n{where}\n{belongs}"
    )


def inside(placed, outline):
    """Whether the placed rectangle lies within the board outline, or ``None``
    for a board with no outline to be inside of. Reported, never refused: see
    ``area_rect.contains``."""
    return None if not outline else area_rect.contains(outline, placed)


def marker_layer(board, design, form):
    """The User layer this board's markers belong on: the one its area marker
    is already drawn on, else the form's pick, else the default.

    The area marker and the port markers are read together, and a port drawn
    on a layer the user has turned off is a port nobody can see -- so a board
    that says where its markers live is believed over a form that merely has a
    preference. A board whose marker came from somewhere that left it off the
    User layers falls back rather than refusing: it is not a placement to
    throw away.
    """
    from .verbs import port as port_verb

    markers = design.area_marker.placed_markers(board)
    name = design.area_marker.marker_layer_name(markers[0]) if markers else None
    return name or port_verb.form_layer(form)


def same_tag(markers, name, tag):
    """The markers among ``markers`` that a new one labelled ``tag`` would
    stand beside: every one, for a flow whose markers carry no tag (one to a
    board), and the ones carrying that tag for a flow that tags them (one per
    tag) -- ``name`` being the markers' identity (``area_rect.tag_of``)."""
    if tag is None:
        return list(markers)
    return [m for m in markers if area_rect.tag_of(m, name) == tag]


def place(board, design, args, form, *, sized_for, belongs, editing, tag=None):
    """Drop this design's area marker where ``args`` says, and answer with
    ``(payload, placed, knobs)``: the keys every flow reports about a fresh
    marker, whatever that marker's own ``place_marker`` handed back, and the
    knobs it was drawn with.

    The whole of `design area` that is not the drawing inside the rectangle --
    refuse a second marker, work out how big this design's is, refuse a
    missing position, pick the layer, place -- written once because both flows
    had it and neither had a word of it that was theirs. What *is* theirs
    arrives as three things: ``sized_for`` (a callable answering whatever that
    flow measures a starter from, handed to ``design.area_starter_mm``
    untouched and never looked at here), ``belongs`` and ``editing``, the two
    sentences of the refusals that name a drawing rather than a rectangle.

    **The outline comes first.** A caller with no ``--at`` is told where the
    board is before anything else is asked of the form -- that is what they
    need to take the next step, and a starter size the form cannot yet answer
    (no band, no layer) is left out of the refusal rather than standing in
    front of it. That is why ``sized_for`` is a callable.

    **It does not save.** A flow may still have something to draw -- this one
    leaves a port marker on the antenna's feed -- and a board saved before
    that is a board missing half of what the topic promised. The caller saves
    last and puts the path under ``board``.

    The payload is a base, not an answer: a flow adds what its own marker
    carries (the feed arrow's edge and position, the ground layer it will be
    poured on) to what comes back.

    ``tag`` labels the marker (``area_rect.label``) for a flow that keeps
    several on one board: then a second marker is refused only beside one of
    the same tag, and ``--replace`` takes only that one off.
    """
    markers = design.area_marker.placed_markers(board)
    earlier = same_tag(markers, design.area_marker.MARKER_NAME, tag)
    if earlier and not args.replace:
        one = "one to a board" if tag is None else f"[{tag}] has one"
        raise RuntimeError(
            f"this board already carries that area marker — {one}. "
            f"{editing}, or run this again with --replace to draw it anew."
        )
    knobs_ = knobs(design, args)
    outline = kicad.outline_mm(board)
    if not args.at:
        try:
            width, height = _starter(design, args, sized_for, knobs_)
        except (RuntimeError, ValueError):
            width = height = None
        centre(None, outline, width, height, belongs)  # raises
    width, height = _starter(design, args, sized_for, knobs_)
    at = centre(args.at, outline, width, height, belongs)
    layer = args.layer or marker_layer(board, design, form)
    # Off only now, every refusal above behind it -- and after the layer was
    # read off the marker it replaces, so the new one lands where it was.
    for marker in earlier:
        boardshapes.detach_group(board, marker)
    placed = _draw(board, design, layer, width, height, at, knobs_, tag)
    at = placed["at"]
    rect = area_rect.centred_rect(at, width, height)
    return (
        {
            "topic": "area",
            "replaced": len(earlier),
            "design": design.key,
            "name": design.name,
            "layer": layer,
            "size_mm": [round(width, 3), round(height, 3)],
            "at_mm": [round(v, 3) for v in at],
            "rect_mm": rect,
            "board_outline_mm": outline,
            "inside_outline": inside(rect, outline),
        },
        placed,
        knobs_,
    )


def _starter(design, args, sized_for, knobs_):
    """The marker's ``(width, height)``: the flags where given, the design's
    starter where not."""
    if args.width and args.height:
        return args.width, args.height
    width, height = design.area_starter_mm(sized_for(), knobs_)
    return (args.width or width, args.height or height)


def _draw(board, design, layer, width, height, at, knobs_, tag=None):
    """``place_marker`` on the design's own marker, with its declared knobs as
    keywords. The one call in this module that reaches a product's code, and
    it reaches it by the names that product declared."""
    from .verbs import port as port_verb

    tagged = {} if tag is None else {"tag": tag}
    return design.area_marker.place_marker(
        board, port_verb.user_layer_n(layer), width, height, at=at, **knobs_, **tagged
    )


def _siblings(design, args):
    """The designs whose knobs this parser was built from -- what a flag
    belonging to another design is refused against.

    Off the parsed command line, where :func:`add_args` left them, rather than
    handed in a second time: the caller has already said which designs there
    are once, when the parser was built, and a verb passing a list that
    disagrees with the one the flags came from would refuse the wrong things.
    """
    return getattr(args, DESIGNS_DEST, None) or (design,)
