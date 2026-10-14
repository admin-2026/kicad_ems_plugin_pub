"""``board`` -- what a board needs before anything can be simulated on it.

    board stackup   write a physical stackup into a board that has none

**Why this exists.** Every width a designer computes and every layer a run
meshes comes off the board's physical stackup, and a board KiCad never opened
Board Setup on has none: pre-flight refuses it, naming a dialog. Nothing but
that dialog can write one -- ``kicad-cli pcb`` has no stackup command, and the
SWIG binding hands ``GetStackupDescriptor()`` back as an opaque object -- so a
caller with no window was left splicing a block out of another board by hand.
This writes it, in the shape KiCad writes it (``kicad.stackup``).

**Narrow on purpose.** A board that already has a stackup is refused: changing
one is Board Setup's job, where every other setting that hangs off it is in
view. And every number is the caller's -- the foil thickness, and a thickness,
permittivity and loss tangent for each dielectric -- because a stackup this
guessed would be a substrate nobody entered, which is copper at the wrong width
that looks exactly like copper at the right one.

It writes the .kicad_pcb, so it carries the refusals every board-writing verb
does (``kicad.save_board``).
"""

from ... import numbers
from ...kicad import stackup
from ...sim import simulate
from .. import kicad

# The topic that saves the board (``verbs.board_writers``).
WRITES = ("stackup",)

NAME = "board"
HELP = "Give a board what it needs before a run: a physical stackup"

TOPICS = ("stackup",)


def add_arguments(parser):
    parser.add_argument("topic", choices=TOPICS)
    kicad.add_board_arg(parser)
    parser.add_argument(
        "--copper-um",
        type=numbers.flag,
        required=True,
        help="Every copper foil's thickness, µm",
    )
    for flag, what in (
        ("--dielectric-mm", "thickness, mm"),
        ("--er", "relative permittivity"),
        ("--tand", "loss tangent"),
    ):
        parser.add_argument(
            flag,
            required=True,
            help=f"Each dielectric's {what}: one value for every gap, or a "
            "comma-separated list, one per gap from the top",
        )
    kicad.add_allow_open_arg(parser)


def run(args):
    board = kicad.board(args.board)  # validates the file, and stamps it
    suffixes = [suffix for suffix, _id in simulate.copper_layers(board)]
    with open(args.board, encoding="utf-8") as handle:
        text = handle.read()
    try:
        block, copper, gaps = stackup.board_block(
            suffixes, args.copper_um, args.dielectric_mm, args.er, args.tand
        )
        text = stackup.with_stackup(text, block)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from None
    written = kicad.write_board_text(args.board, text, args.allow_open)
    return {
        "board": written,
        "copper": copper,
        "copper_um": args.copper_um,
        "gaps": [
            {"thickness_mm": mm, "eps_r": er, "tand": tand} for mm, er, tand in gaps
        ],
        # What pre-flight will make of it, asked the way pre-flight asks.
        "problems": [
            p.message
            for p in simulate.stackup_problems(stackup.read_stackup(written), suffixes)
        ],
    }


def lines(payload):
    out = [
        f"Stackup written: {payload['board']}",
        f"  copper {payload['copper_um']:g} µm",
    ]
    pairs = zip(payload["copper"], payload["copper"][1:], payload["gaps"])
    for above, below, gap in pairs:
        out.append(
            f"  {above} – {below}: "
            f"{gap['thickness_mm']:g} mm, εr {gap['eps_r']:g}, tan δ {gap['tand']:g}"
        )
    out.append("")
    if payload["problems"]:
        out += [f"⚠ {problem}" for problem in payload["problems"]]
    else:
        out.append("Pre-flight has nothing more to say about the stackup.")
    out.append("Reload the board in KiCad if you have it open there.")
    return out
