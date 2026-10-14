"""``preflight`` -- what would stop a run, before one is started.

The same blockers the window's banner shows, from the same two functions
(``sim.simulate.preflight`` for the board, ``container_problems`` for the
machine's container), serialised rather than drawn.

It takes ``--settings`` for the same reason ``run start`` does, and it has to:
a blocker can be about what the *run* asks for rather than about the board (a
run that includes the solder mask needs a material stated for it, one that does
not needs nothing), so a pre-flight with no form in it is checking a run nobody
is going to start. Without the flag it reads the board's own settings file
(``simulation/<settings.FILENAME>``) -- the window's, and the one to copy
rather than edit -- so "would this copy be refused?" is a question that can now be
asked of the copy.

**What it does not cover, and why that has to be said.** Pre-flight is about
the *board*: an outline, a stackup with thicknesses, a feed marker, a file on
disk that matches what is being edited. The mesh is decided later, by the
solver, out of knobs pre-flight never looks at -- so a clean answer here is
"nothing about this board will stop a run", not "this run will start". A
person reads that distinction off the banner's position on screen; a caller
cannot, and will read "ok" as a promise unless told otherwise.

That is not hypothetical. The patch fixture passes pre-flight and then has the
meshing pass refuse it twice, once because the feed stub is finer than the
cell the lattice sampled it at (FEED-019) and once because auto-ground then
had no source-side copper to strap (AUTO_GND-006). Both are real, both are the
solver's to find, and neither is a pre-flight failure.

So the clean answer names where the other half of the question is answered:
``run log --severity warning``, which is the solver's own diagnostics without
the flood around them. Otherwise "No problems with the board itself" is the
last thing a caller reads on the subject, and a ``WARNING [GND-004]`` printed
a minute into the run is one nobody goes looking for.
"""

from ... import formparams, settings
from .. import kicad

NAME = "preflight"
HELP = "What would stop a run"

# What pre-flight looked at, in a caller's words. Not a list of check ids: the
# point is the *boundary*, and an id-by-id inventory would invite reading the
# absence of an id as a guarantee about it.
COVERS = (
    "the board outline and copper layers",
    "the physical stackup and its thicknesses",
    "the port markers",
    "whether the saved file matches the board being edited",
    "what the form asks of the stackup (a run including the solder mask needs "
    "a material on it)",
)

DEFERS = (
    "the mesh, its cell sizes and its memory budget",
    "the port's geometry and the copper around it",
    "anything that depends on a knob set in the window",
)

# ...and where what it decides is read back. Carried on the answer rather than
# left to the guide: this verb's clean line is the one a caller stops reading
# at, so the pointer has to be on it.
SOLVER_SAYS = (
    "What it finds it prints with an id (WARNING [GND-004]: ...) into the run's "
    "log; read those alone with: run log --severity warning --board <board>."
)


def add_arguments(parser):
    kicad.add_board_arg(parser)
    kicad.add_settings_arg(
        parser,
        "the run being checked would be built from",
        note=(
            "Spelled the same way as on `run start`, and for the same reason "
            "-- some blockers are about what the form asks for."
        ),
    )


def run(args):
    from ...sim import simulate

    board = kicad.board(args.board)
    # Not every blocker is a fact about the board: whether the solder mask has
    # to state a material is a question about the *run*, and the run comes from
    # a form. So pre-flight is asked the same question `run start` asks, off the
    # same file and through the same translation -- otherwise the only form this
    # verb could check is the window's own, which is the one file the guide says
    # to copy rather than edit.
    form_path, params, refusal = _form(args, simulate.output_dir(board), board)

    # The board's own blockers, plus the one that is about this machine: a
    # container that is not ready stops every run started here, and a caller
    # asking "would a run start?" is asking about that too. Named separately
    # because preflight() is a board check and this is not one (see
    # simulate.container_problems).
    problems = simulate.preflight(board, params)
    if refusal is not None:
        # A form that cannot be turned into a run at all (a field filled in
        # with something that is not a value, a blank the flow refuses to
        # guess) is a row here rather than an exception: it is precisely a
        # thing that would stop a run, which is the question, and raising it
        # would throw away the board's own answers on the way out.
        problems.insert(0, simulate.Problem("form-refused", "block", refusal))
    problems += simulate.container_problems(kicad.project_dir(args.board))
    return {
        # Which form was checked, "" when there was none to check. On the
        # answer because it changes what the answer means: a clean pre-flight
        # of no form at all has not looked at anything a form decides.
        "settings": form_path,
        "ok": not any(p.severity == "block" for p in problems),
        "problems": [
            {
                "id": p.id,
                "severity": p.severity,
                "message": p.message,
                "help": p.help,
            }
            for p in problems
        ],
        # Carried on every answer, not just the clean one: a board with a
        # warning is just as easy to mistake for a fully checked board.
        "covers": list(COVERS),
        "defers_to_solver": list(DEFERS),
        "solver_says": SOLVER_SAYS,
    }


def _form(args, sim_dir, board=None):
    """``(path, params, refusal)`` for the run this pre-flight is about.

    A file the caller *named* is read strictly -- an unreadable one is their
    typo, and silently checking the board's own file instead would answer a
    question nobody asked. The board's own is best-effort, the way the window
    reads it: a board nobody has opened the window on has no form, and the
    board-only half of pre-flight is exactly what such a board wants answered
    (`settings init` is the fix, and `run start` is where having no form is an
    error rather than a gap).

    ``refusal`` is what the translation said when the form is there and is not
    a run -- the same message ``run start`` would fail with, reported instead of
    raised (see :func:`run`).
    """
    from .... import runjob

    path = str(args.settings) if args.settings else str(settings.path(sim_dir))
    form = settings.read(args.settings) if args.settings else settings.load(sim_dir)
    if not form:
        return "", {}, None
    try:
        # What `run start` would run: the form with what it leaves to the
        # board read off it.
        if board is not None:
            form = runjob.board_form(board, form)
        return path, formparams.params(form), None
    except (RuntimeError, ValueError) as exc:
        return path, {}, str(exc)


def lines(payload):
    if payload["problems"]:
        out = [
            f"{p['severity']:<5} {p['id']}: {p['message']}" for p in payload["problems"]
        ]
    else:
        out = ["No problems with the board itself."]
    out.append("")
    out.append(
        f"Form: {payload['settings']}"
        if payload["settings"]
        else f"Form: none — this board has no {settings.FILENAME}, so nothing "
        "a form decides was checked (settings init writes one)."
    )
    out.append("Checked: " + "; ".join(payload["covers"]) + ".")
    out.append(
        "Not checked here — the solver decides these once a run starts: "
        + "; ".join(payload["defers_to_solver"])
        + "."
    )
    out.append(payload["solver_says"])
    return out
