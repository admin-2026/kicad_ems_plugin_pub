"""Getting at a board from a command line, and saying so when you cannot.

Two things, both about the same fact: the board-reading verbs need ``pcbnew``,
which lives only in KiCad's own Python. One module owns both because they are
one sentence -- "this needs that interpreter, and here is which" -- and
because the message is the likeliest thing a first-time caller will ever read
from this program.

The recorded answer (``hostpy``) comes first, because it is the only one that
cannot rot: it is the interpreter the window itself ran on. The table below is
the fallback for a machine where the window has never been opened, and it is
pinned to KiCad 9.0, which is exactly why it is second.

The board is always loaded from a path (``pcbnew.LoadBoard``), never taken
from a running pcbnew: the Python API offers no handle on the board a user has
open. So a board somebody is editing is read as it was last *saved* --
including its zone fills, which nothing here refills -- and the few verbs that
write one (``verbs.board_writers``) go through :func:`save_board`, which
refuses a board KiCad has open rather than race its editor.

And that load fails silently -- ``None``, no message, for a missing file, a
file that is not a board and a board from a newer KiCad alike. So the third
thing here is the sentence saying which (:func:`_unreadable`), which is the
same job as the two above: a caller told what is wrong rather than left to
guess at the program.
"""

import glob
import os
import sys

from .. import settings
from . import hostpy, render

# What the flag is *for*, on the two verbs that just read a run's form: the
# window rewrites its own file, so an edit belongs in a copy.
EDIT_A_COPY = "Point it at a copy you edited — the window rewrites its own"

# Where KiCad keeps the Python that has pcbnew in it. Named rather than
# searched for: the failure this answers happens once, on somebody's first
# command, and "not that python, this one" is the whole of the fix.
#
# No package to install on Linux -- pcbnew ships inside `kicad` itself, and
# there is no python3-pcbnew on Debian or Ubuntu to point anyone at.
INTERPRETERS = (
    "Linux:   /usr/bin/python3 (pcbnew ships inside the `kicad` package)",
    "Windows: C:\\Program Files\\KiCad\\9.0\\bin\\python.exe",
    "macOS:   /Applications/KiCad/KiCad.app/Contents/Frameworks/"
    "Python.framework/Versions/Current/bin/python3",
)

# The trap that costs the most time, and the one a list of paths does not
# cover: `python3` is whatever comes first on PATH, and a virtualenv or a
# pyenv shim does not see the system dist-packages KiCad installed into.
SHADOWING = (
    "If `python3` is a virtualenv or pyenv Python, it will not see KiCad's "
    "pcbnew however it was installed -- name the interpreter above outright "
    "rather than installing anything."
)


def missing_message():
    """What to tell somebody whose interpreter has no pcbnew."""
    recorded = hostpy.interpreter()
    if recorded:
        return (
            "this verb reads a board, which needs KiCad's own Python (the one "
            "pcbnew lives in). This plugin has run inside KiCad on "
            f"{recorded} -- use that interpreter.\n"
            f"This one is {sys.executable}."
        )
    return (
        "this verb reads a board, which needs KiCad's own Python (the one "
        "pcbnew lives in) -- run it with that interpreter:\n  "
        + "\n  ".join(INTERPRETERS)
        + f"\n{SHADOWING}"
        + f"\nThis one is {sys.executable}."
        + "\nOpening the plugin's window once records the right one, and then "
        "any Python will do."
    )


# The application object this process was missing, kept for as long as it runs.
# wx owns exactly one, and a collected one is worse than never having made it.
_app = None


def wx_app():
    """Settle wx for a process that is about to use pcbnew: the application
    object its C++ side assumes there is, and the assertions it fires anyway.

    Loading or saving a board reaches ``wxStandardPaths::Get()``, which asks
    the application object for its traits -- and with none ever constructed
    that is an assertion, ``create wxApp before calling this``, which on a
    build with assertions live ends the command before it has printed
    anything. KiCad's window makes one on the way up; a command line has to
    make its own.

    ``AppConsole`` rather than ``App``: it needs no display, so this stays
    true over ssh and in CI, where ``wx.App()`` exits with "Unable to access
    the X Display". Nothing here draws -- the assert is about the object
    existing, not about a GUI.

    And then the assertions. KiCad's own libraries fire some on the way in --
    a KiCad 10 build asserts "No enum choices defined" out of PROPERTY_ENUM
    while registering its property descriptors, which is what a run inside the
    container meets -- and wx prints every one of them to stderr. They are
    assertions in code this program does not own and cannot repair, in a build
    somebody else made with them live, and none of them is anything a caller
    can act on: what they do here is make a working command look broken. So
    they are switched off, which is exactly the "carry on" wx itself takes
    when it prints one.

    Best effort: a Python with pcbnew but no wx is not one this can fix, and
    the message that pcbnew's own absence earns is the more useful one.
    """
    global _app
    try:
        import wx

        if _app is None and wx.GetApp() is None:
            _app = wx.AppConsole()
            # With an app in place wx has somewhere to log, and pcbnew's
            # import chatters a dozen "Adding duplicate image handler" lines
            # onto stderr. A verb's output is read by a program; warnings and
            # errors are worth interrupting it for, and nothing below them is.
            wx.Log.SetLogLevel(wx.LOG_Warning)
        # Last, so that a wx without it still gets the app above.
        wx.DisableAsserts()
    except Exception:
        pass


def pcbnew():
    """The ``pcbnew`` module, or a :class:`RuntimeError` naming the Python that
    has one. Every board-touching verb goes through here rather than importing
    pcbnew itself, so there is one copy of that message -- and one place that
    settles what pcbnew needs around it (:func:`wx_app`)."""
    wx_app()
    try:
        import pcbnew as module
    except ImportError as exc:
        raise RuntimeError(missing_message()) from exc
    return module


def board(path):
    """The board saved at ``path``, or a refusal that says what is wrong with
    it.

    ``LoadBoard`` answers a bare ``None`` for every way of failing there is --
    a path with no file at it, a file that is not a board, and a board saved by
    a KiCad newer than this one -- and prints nothing on the way. So the reason
    is worked out here, from the file itself, and the caller is told which of
    the three it has: the last one in particular looks like a broken plugin
    from the outside, and is not.
    """
    _hold(path)
    loaded = pcbnew().LoadBoard(path)
    if loaded is None:
        raise RuntimeError(_unreadable(path))
    _stamps[os.path.abspath(str(path))] = _stamp(path)
    return loaded


# The board files this process holds, by absolute path: a lock each, taken at
# the load and kept until the process ends (every verb is one process).
_held = {}


def _hold(path):
    """Wait for, then hold, this board's lock -- so one process at a time is
    between loading a board and saving it back.

    The stamp :func:`save_board` compares cannot do that alone: it is a time
    and a size, two writers that each add a port marker change neither
    distinguishably within the clock's tick, and the compare and the write
    are two steps. Four `port` commands started together lost one marker in
    about one round in three (F37). A reader waits behind a writer too, which
    costs it the writer's second and reads the board as it is after.

    In the temporary folder rather than beside the board: a lock file in
    somebody's project is a file a refused command left behind.
    ponytail: POSIX flock only; Windows runs unlocked (msvcrt.locking if a
    Windows caller ever runs writers side by side)."""
    key = os.path.abspath(str(path))
    if key in _held or os.name != "posix":
        return
    import fcntl
    import hashlib
    import tempfile

    name = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    handle = open(os.path.join(tempfile.gettempdir(), f"emkit-board-{name}.lock"), "a")
    fcntl.flock(handle, fcntl.LOCK_EX)
    _held[key] = handle


# What each board file looked like when this process read it, by absolute path
# -- :func:`save_board`'s half of the load it is undoing. Here rather than
# handed back to the caller because every verb that writes a board already
# goes load -> change -> save through these two functions, and a stamp threaded
# through all of them is four call sites that can forget it.
_stamps = {}


def _stamp(path):
    """Enough of a file to notice it being rewritten: when, and how big. None
    where there is no file yet (a board being created), which compares equal to
    nothing and so refuses nothing."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


# Enough of a board file to hold its header (`(kicad_pcb (version …)
# (generator_version …)`), and no more: the rest is megabytes of a file this
# has already established nothing can read.
_HEAD_BYTES = 4096


def _unreadable(path, host=None):
    """Why ``LoadBoard`` refused ``path``, as a sentence. ``host`` is the
    running KiCad's ``(major, minor)``, asked of pcbnew when not handed in --
    a parameter so this is testable without one."""
    from ..kicad import version

    if not os.path.isfile(path):
        what = "a folder" if os.path.isdir(path) else "nothing"
        return f"there is no board at {path} -- {what} is there."
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            head = handle.read(_HEAD_BYTES)
    except OSError as exc:
        return f"could not read {path}: {exc}"
    if "(kicad_pcb" not in head:
        return (
            f"{path} is not a KiCad board -- a .kicad_pcb file starts with "
            "`(kicad_pcb`. A schematic (.kicad_sch) and a project (.kicad_pro) "
            "are different files, and a run is plotted from the board."
        )
    saved = version.board_saved_by(head)
    host = host or version.get_kicad_version()
    if saved and host and saved > host:
        return (
            f"{path} was saved by KiCad {saved[0]}.{saved[1]}, and the pcbnew "
            f"running this is KiCad {host[0]}.{host[1]}. A newer board format "
            "is the one thing pcbnew refuses without a word -- it is not the "
            "board and it is not this program.\n"
            f"Run it with KiCad {saved[0]}.{saved[1]}'s own Python (the "
            "interpreter inside that install), which is the only thing that "
            "can read this file."
        )
    return (
        f"could not read a board from {path} -- pcbnew refused it and said "
        "nothing, and its header explains nothing either. Opening it in KiCad "
        "is the fastest way to see what it makes of the file."
    )


def sim_dir(path):
    """The ``simulation/`` folder beside the board at ``path`` -- where its
    config, its claims and one folder per run all live."""
    from ..sim import simulate

    return str(simulate.output_dir(board(path)))


def project_dir(path):
    """The KiCad project folder holding the board at ``path``.

    A string operation, unlike :func:`sim_dir`: it does not load the board, so
    it is answerable for a board this interpreter could not read and cheap
    enough for a verb that only wants to know which folder the project's own
    Dockerfile would be in (``sim.container.recipe``).
    """
    return os.path.dirname(os.path.abspath(str(path)))


def locks(path):
    """KiCad's lock files for the board at ``path``: it writes ``~<name>.lck``
    beside a board it has open (FILEEXT::LockFilePrefix / LockFileExtension).
    Globbed rather than spelled exactly, so a build that puts the extension
    after the whole file name is found too."""
    folder, name = os.path.split(os.path.abspath(str(path)))
    stem = os.path.splitext(name)[0]
    return sorted(glob.glob(os.path.join(folder, "~" + stem + "*.lck")))


def save_board(board_obj, path, allow_open=False):
    """Save ``board_obj`` back to ``path``, unless KiCad has it open.

    The refusal is the point: pcbnew gives no handle on a board somebody is
    editing, so the one every verb here works on was loaded from the file
    (:func:`board`) and saving it back while the editor holds its own copy
    means the next save in KiCad silently throws the change away. KiCad says it
    has the file by leaving a lock beside it, so that is what is looked for.

    Here rather than in the verb that first needed it: every verb that writes
    a board owes this same sentence, and a second copy of it is a second
    wording of the one thing that can quietly lose somebody's work.

    **And the file must still be the one that was read.** A verb here is
    load, change, save on a copy in memory, so anything that wrote the board in
    between is overwritten whole -- another of these commands run alongside
    this one (they may be: docs/parallel-runs.md), a KiCad that saved and
    closed since the load, a checkout. The lock above cannot see any of that:
    it answers "is an editor holding it *now*", not "is this still the file I
    read". So the file is compared against what it was at :func:`board` time
    and a save onto something else is refused with nothing written.

    ``--allow-open`` does not cover this one. It means "I know KiCad has it and
    I will revert there", which is a decision somebody made about a *file they
    can see*; a board that changed under a running command is not something
    they could have been asked about.
    """
    path = _writable(path, allow_open)
    pcbnew().SaveBoard(path, board_obj)
    # What was just written is what this process now holds, so a second save
    # from the same command (or the same session) is not a collision with
    # itself.
    _stamps[path] = _stamp(path)
    return path


def write_board_text(path, text, allow_open=False):
    """Write ``text`` over the board file at ``path`` -- for the one change
    pcbnew's binding cannot make (a stackup: ``kicad.stackup.with_stackup``) --
    behind exactly the refusals :func:`save_board` gives. The file must have
    been read through :func:`board` first, which is what records the state it
    is compared against."""
    path = _writable(path, allow_open)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    _stamps[path] = _stamp(path)
    return path


def _writable(path, allow_open):
    """``path`` made absolute, or the refusal for writing it: KiCad has it
    open, or it changed on disk since this process read it (see
    :func:`save_board`, whose two refusals these are)."""
    path = os.path.abspath(str(path))
    held = locks(path)
    if held and not allow_open:
        raise RuntimeError(
            f"KiCad has this board open ({os.path.basename(held[0])} is "
            "beside it). It holds its own copy, and the next save there would "
            "overwrite what this writes.\n"
            "Close the board in KiCad — or pass --allow-open and reload it "
            "there afterwards (File > Revert)."
        )
    # ponytail: compare-and-swap, not a lock. It leaves a window between this
    # check and the write -- but it needs no file of its own, so nothing it
    # does can outlive the process and wedge a board the way a stale lock
    # would, and it catches every writer rather than only the ones that agreed
    # to take a lock. O_EXCL locking is the upgrade if two writers at once ever
    # stop being an accident.
    was = _stamps.get(path)
    if was is not None and _stamp(path) != was:
        raise RuntimeError(
            f"{os.path.basename(path)} changed on disk while this command was "
            "working on it — something else saved it. Nothing was written "
            "here: saving now would throw that away, since this holds the "
            "board as it was read.\n"
            "Re-run this command; it will read the board as it stands."
        )
    return path


def add_allow_open_arg(parser):
    """``--allow-open``, the flag every board-writing verb offers -- the answer
    to :func:`save_board`'s refusal, spelled one way."""
    parser.add_argument(
        "--allow-open",
        action="store_true",
        help="Save even though KiCad has this board open (it will overwrite "
        "the change when it next saves; revert the board there afterwards)",
    )


def add_settings_arg(parser, what, note=EDIT_A_COPY):
    """``--settings PATH``, spelled the same way on every verb built from a
    form -- and, more to the point, naming the default file in one place.

    Three verbs offer it (``run start``, ``preflight``, and the designer's
    topics) and each says the same two things about it: what this verb reads
    the form *for*, which is *what*, and that without the flag it reads the
    board's own file -- whose name is the product's (``settings.FILENAME``),
    not a string a verb may spell.
    """
    parser.add_argument(
        "--settings",
        default=None,
        help=(
            f"The settings file {what}; the board's own simulation/"
            f"{settings.FILENAME} by default. {note}"
        ),
    )


def form(args, folder, holds):
    """The saved form a verb is built from, or the refusal that says where one
    comes from.

    ``args.settings`` when the caller named a file, and ``folder``'s own
    settings file otherwise (the board's ``simulation/``, which the caller
    already has in hand -- this does not load the board a second time);
    ``holds`` is the half-sentence saying what this verb reads it *for* ("the
    form a run is made of"), which is the only thing that differs between the
    callers.

    A board nobody has opened the window on has no settings file at all, and
    the answer to that is a starter written for it rather than a run -- or a
    placement -- assembled out of guesses. A file the *caller* named keeps its
    own message instead: a path with a typo in it is not a board that never had
    a form.

    Here because every verb that reads a form owes this same paragraph, and
    the three that do had two copies of it between them.
    """
    path = args.settings or settings.path(folder)
    try:
        return settings.read(path)
    except RuntimeError as exc:
        if args.settings:
            raise  # a file the caller named: its own message is the answer
        raise RuntimeError(
            f"{exc}\n"
            f"That file is {holds}. The window writes it whenever it closes or "
            "starts a run; with no window, write a starter and fill in what it "
            "leaves blank:\n"
            f"  {render.command('settings', 'init', board=args.board)}"
        ) from None


def point(text, flag):
    """``--at``-style ``X,Y`` as ``(x, y)`` mm, or the refusal that names the
    flag and shows one.

    Every position on this surface is in KiCad millimetres -- the ones every
    answer here prints -- and every verb that takes one parses it the same way,
    so the sentence a caller meets when they get it wrong is written once.

    ``None``/empty is *not* handled here: a missing position is refused with
    the board facts the caller needs to choose one, and which facts those are
    is the verb's (a port wants the markers already down, an area wants the
    outline)."""
    from ..kicad.compat import REACH_MM
    from ..numbers import finite

    parts = [finite(part) for part in str(text).split(",")]
    if len(parts) != 2 or None in parts:
        raise RuntimeError(
            f"{flag} '{text}' is not a position — it is X,Y in KiCad mm, "
            f"e.g. {flag} 117.77,106.883"
        )
    if any(abs(v) > REACH_MM for v in parts):
        raise RuntimeError(
            f"{flag} '{text}' is off any board KiCad can draw — a position "
            f"is within ±{REACH_MM:g} mm of the origin"
        )
    return tuple(parts)


def outline_mm(board_obj):
    """The board outline's bounding box as ``[x0, y0, x1, y1]`` in KiCad mm, or
    ``[]`` for a board with no Edge.Cuts on it yet.

    The one board fact a caller needs before they can say where anything goes,
    and nothing else on this command line reports it: every other verb is
    handed a point or a marker that is already somewhere. Every verb that
    refuses a missing position prints it."""
    edges = board_obj.GetBoardEdgesBoundingBox()
    if edges.GetWidth() <= 0 or edges.GetHeight() <= 0:
        return []
    to_mm = pcbnew().ToMM
    return [
        round(to_mm(edges.GetX()), 3),
        round(to_mm(edges.GetY()), 3),
        round(to_mm(edges.GetX() + edges.GetWidth()), 3),
        round(to_mm(edges.GetY() + edges.GetHeight()), 3),
    ]


def add_board_arg(parser, required=True):
    """``--board PATH``, spelled the same way on every verb that needs one.

    Optional for the verbs a board only *sharpens* -- ``docker``, which has
    something to say about this machine with or without one, and more to say
    about a project that keeps a recipe of its own.
    """
    parser.add_argument("--board", required=required, help="Path to a .kicad_pcb file")
