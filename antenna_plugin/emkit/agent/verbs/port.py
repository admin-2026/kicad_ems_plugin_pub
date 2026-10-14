"""``port`` -- put the marker a run is driven through onto the board.

The one thing every run needs and nothing else on this command line could
give it. A run's port is a *placed footprint*: the point the solver drives and
the direction the copper runs in from it, read back off the board at launch
(``markers.feed_marker``, ``runjob.apply_ports``). The window drops one on the
cursor and the user clicks it onto the feed line; a caller with no cursor had
no way to get one down at all, so a board could be laid out from here and then
refused by its own pre-flight, naming a window control as the fix.

**Board only.** No form, no marked area, no settings file -- a flow that lays
copper out from here needs all three and this deliberately needs none. A board
that arrived with its copper already drawn, imported or bought as a module
footprint is the case the guide has always described and the one this serves:
mark the port, `run start`, done. (A flow's own layout verbs place this same
marker through this same function, so the two paths cannot drift.)

**Two points, not a vector.** ``--at`` is the driven point and ``--toward`` is
on the copper it drives -- both in the KiCad millimetres every other answer
here prints, both readable off the board. The arrow is aimed from one to the
other. The alternative spellings are a direction vector or a compass word, and
both ask the caller to get a sign convention right: KiCad's Y runs down, the
gerbers the solver reads negate it, and which frame a `-1` is in is exactly the
question a caller cannot answer from the board in front of them. The
subtraction itself is the marker module's (``feed_marker.put_marker``), which
is both where a sign belongs and what keeps this verb free of arithmetic.

**Placed, or moved.** A board that already carries the marker for this port has
that one moved and re-aimed rather than gaining a second: a second marker is a
second port, so adding would turn a re-run of this command into a board with
one port too many. The port number is the identity, which is what makes one
verb right for a multi-port flow as well -- ``--port 2`` moves port 2 and leaves
port 1 where it is, and an unnumbered marker is port 1.

This verb writes the .kicad_pcb, like every verb ``guide`` lists as a board
writer, so it carries their refusal too: a board KiCad has open is named
rather than overwritten (``kicad.save_board``).
"""

from ... import numbers
from ...markers import feed_marker
from .. import kicad, render

# It saves the board, and has no topics (``verbs.board_writers``).
WRITES = ("",)

NAME = "port"
HELP = "Place the feed marker a run is driven through"

# The two the window opens on (gui/sections/marker.py: MARKER_LAYER_DEFAULT,
# WIDTH_DEFAULT), so a marker placed from either side is the same marker. The
# width is drawn only -- the solver infers the driven trace from the copper
# under the point -- which is why defaulting it is not a silent input.
LAYER_DEFAULT = "User.2"
WIDTH_DEFAULT_MM = 1.0

# Where the window records that pick in a saved form (the core's own marker box,
# gui/sections/marker.py: LAYER_KEY). Spelled here as well because a flow's
# layout verb draws markers too and has no widgets to ask -- the form is the
# only thing that knows what the user picked, and one key has one reader.
LAYER_KEY = "marker_layer"


def form_layer(form):
    """The ``User.N`` a saved form's marker pick names, or :data:`LAYER_DEFAULT`
    for a form that has never said. Not a silent default: it is the layer the
    window itself opens on, and a marker is a drawing rather than a number
    anything is solved from."""
    return str(form.get(LAYER_KEY, "") or "").strip() or LAYER_DEFAULT


def add_arguments(parser):
    kicad.add_board_arg(parser)
    parser.add_argument(
        "--at",
        default=None,
        help=(
            "The driven point, as X,Y in KiCad mm — on the feed line, where "
            "the port belongs. Required: run this without it once and it "
            "reports the board's outline and whatever markers are on it"
        ),
    )
    parser.add_argument(
        "--toward",
        default=None,
        help=(
            "A point on the copper this port drives, as X,Y in KiCad mm — the "
            "arrow is aimed from --at to here, and only the direction is "
            "kept, so anywhere along that copper will do"
        ),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Which port this marker is, 1 up (default 0: unnumbered — right "
        "for a flow that drives one port; a flow that drives several needs "
        "every marker numbered)",
    )
    parser.add_argument(
        "--width",
        type=numbers.flag,
        default=WIDTH_DEFAULT_MM,
        help=f"The arrow's drawn width in mm (default {WIDTH_DEFAULT_MM:g}). "
        "Visual only — the solver measures the copper under the point",
    )
    parser.add_argument(
        "--layer",
        default=LAYER_DEFAULT,
        help=f"The User layer to draw it on, User.1 … User.9 (default {LAYER_DEFAULT})",
    )
    kicad.add_allow_open_arg(parser)


def run(args):
    board = kicad.board(args.board)
    at = _point(args.at, "--at", board)
    toward = _point(args.toward, "--toward", board)
    if _round(at) == _round(toward):
        raise RuntimeError(
            f"--at and --toward are the same point ({at[0]:g}, {at[1]:g}) mm, "
            "so there is no direction to aim the marker in. --toward is on the "
            "copper this port drives, away from the driven point."
        )
    moved = bool(_markers(board).get(args.port))
    placed = feed_marker.put_marker(
        board,
        user_layer_n(args.layer),
        args.width,
        at,
        toward,
        args.port,
    )
    return {
        "board": kicad.save_board(board, args.board, args.allow_open),
        "at_mm": list(placed),
        "toward_mm": [round(v, 3) for v in toward],
        "port": args.port,
        "layer": args.layer,
        "width_mm": round(float(args.width), 3),
        # Whether this command made a marker or moved the one that was there.
        # The board looks the same either way, and a caller re-running it wants
        # to know which of the two happened.
        "moved": moved,
    }


# --------------------------------------------------------------------------- #
# The inputs
# --------------------------------------------------------------------------- #
def _point(text, flag, board):
    """``--at`` / ``--toward`` as ``(x, y)`` mm, or the refusal that teaches
    where to aim.

    Refused rather than defaulted, for the reason every input on this surface
    is: a port put somewhere nobody chose is a run measured somewhere nobody
    chose, and the number would look just as plausible on the answer. So the
    refusal prints what a caller cannot otherwise learn -- where this board is,
    and what is already marked on it."""
    if text:
        return kicad.point(text, flag)
    raise RuntimeError(
        "say where the port goes: --at X,Y on the feed line and --toward X,Y "
        "on the copper\nit drives, both in KiCad mm. The marker is drawn at "
        "the first and points at the\nsecond.\n" + _where(board)
    )


def _where(board):
    """The board facts a caller needs before they can name a point: its
    outline, and every marker already on it. With no window there is nothing
    to click, so the coordinates have to come from somewhere -- and a flow's
    own layout verbs print the same outline for the same reason.

    Where the guide says a flow places this marker for you is the guide's
    business: a flow that lays copper out has verbs to name here and one that
    does not has none, and this module may not know which it is talking to."""
    outline = kicad.outline_mm(board)
    if not outline:
        out = ["This board has no outline (no Edge.Cuts) to aim by."]
    else:
        x0, y0, x1, y1 = outline
        out = [f"The board outline runs ({x0:g}, {y0:g}) … ({x1:g}, {y1:g}) mm."]
    marked = _markers(board)
    if marked:
        out.append("Already marked on it:")
        out += [
            f"  port {port}: ({feed['x_mm']:g}, {-feed['y_mm']:g}) mm, pointing "
            f"({feed['dir_x']:g}, {-feed['dir_y']:g})"
            for port, feed in sorted(marked.items())
        ]
        out.append("Naming one of those ports again moves that marker here.")
    else:
        out.append("Nothing is marked on it yet.")
    guide = render.command("guide")
    out.append(f"`{guide}` is the page that says where a port belongs.")
    return "\n".join(out)


def _markers(board):
    """``{port number: decoded feed}`` for every marker already on the board.

    Decoded rather than counted, because that is what the refusal prints -- and
    the decode is in gerber mm (Y negated), which is why every reader here
    negates it back before printing a KiCad coordinate."""
    found = {}
    for fp in feed_marker.marker_footprints(board):
        try:
            found[feed_marker.marker_port(fp)] = feed_marker.decode_marker(fp)
        except RuntimeError:
            # A marker nobody can decode is still a marker in the way: it is
            # named by its port here, and the run refuses it in its own words.
            found[feed_marker.marker_port(fp)] = None
    return {port: feed for port, feed in found.items() if feed}


def user_layer_n(layer):
    """The 1-based N of a ``User.N`` layer name, refused by name when it is not
    one: the markers are drawn on the user layers and nowhere else. ``User_N``
    is read the same, as KiCad spells the layer both ways."""
    name = str(layer).strip().replace("_", ".")
    if name.startswith("User."):
        try:
            n = int(name.split(".", 1)[1])
        except ValueError:
            n = 0
        if 1 <= n <= 9:
            return n
    raise RuntimeError(f"'{layer}' is not a user layer — User.1 … User.9")


def _round(point):
    return (round(point[0], 4), round(point[1], 4))


# --------------------------------------------------------------------------- #
# The answer, as lines
# --------------------------------------------------------------------------- #
def lines(payload):
    which = "Port marker" if not payload["port"] else f"Port {payload['port']} marker"
    verb = "moved to" if payload["moved"] else "placed at"
    x, y = payload["at_mm"]
    tx, ty = payload["toward_mm"]
    return [
        f"{which} {verb} ({x:g}, {y:g}) mm on {payload['layer']}, pointing "
        f"toward ({tx:g}, {ty:g}) — {payload['width_mm']:g} mm wide, drawn only.",
        "",
        "The solver drives that point and infers the trace under it, so it has "
        "to sit on the copper being fed. `preflight` says whether anything "
        "else would stop a run; the solver itself reports the port it found "
        "once one starts (run log --severity error).",
        f"Saved: {payload['board']}",
    ]
