"""``docker`` -- the container a solve can run inside, from a command line.

The bare verb is the one a person types, and six topics are the parts of it
(over ``sim.container`` and ``emkit.hostprefs``)::

    docker            ask, copy a recipe, build what is missing, open a kept
                      bash in this project's container
    docker status     is it ready, and if not, what to do about it
    docker build      build the image for this release
    docker rebuild    delete it and build it again
    docker recipe     copy the Dockerfile into a project, to edit
    docker on / off   remember the answer for this machine

The window has the same things in a tick and three buttons (the About page's
Docker box). Both go through the same modules and neither decides anything of
its own, which is what keeps "Docker isn't running" from being phrased two
ways.

``--board`` is optional on the four topics that take it, and it sharpens rather
than enables: a project folder holding a recipe of its own
(``sim.container.recipe``) has an image of its own, and naming the board is how
these topics find out which of the two they are talking about. Without one they
are about this install's image, which is what a machine being set up has.

**Why a command line needs this at all.** The container exists for the case
where the thing driving a run is a script or an agent, and that caller has no
window to press a button in. Without these topics they could turn the container
on only by editing a JSON file by hand, and could find out it was not ready
only by starting a run and reading the refusal.

The two slow ones say so before they charge it: a build installs KiCad and is
minutes, which is the same bargain ``run start`` makes about a solve.
"""

import os
import sys

from .... import product
from ... import hostprefs
from ...sim import container
from .. import kicad, render, shim

NAME = "docker"
HELP = "Open a shell in this project's container (building it first)"
DESCRIPTION = """Log in to this project's own container, in bash, with the project
folder mounted at /work. The project is --board's folder, or the current one.

Where the project has no `<product>.Dockerfile` yet, it asks first: the
command-line tool's default image, or a Dockerfile of the project's own --
copied there for you to edit, with commented-out lines that install the Claude
Code, Codex and OpenCode command lines. Then it builds whatever image is
missing or out of date (**minutes** the first time: it installs KiCad), and
opens the shell.

The container is kept, not removed on exit: the next `docker` goes back into
the same one, with whatever you installed in it. Once its image has been
rebuilt the old container is refused rather than quietly reused -- --fresh
replaces it (only the container's own changes go; /work is your folder).

Unlike a solve's container this one has a network, since an agent CLI has to
reach its model. Needs a terminal. The topics below are the parts of this, one
at a time, for a script."""

# What each topic is and its own manual, in the order --help lists them: the
# state of things first, then the two that change it, then the preference.
_TOPICS = (
    (
        "status",
        "Is the container ready, and if not what to do",
        """What stands between this machine and a run inside a container.

Answers one state and, when it is not `ready`, what to do about it -- the same
sentence the window's banner shows and the same one a refused run carries. The
states are: no_docker (nothing installed), no_daemon (installed, not running),
denied (running, not talking to this user), no_image (nothing built for this
release yet), stale (an image from an older release -- the plugin's own code is
inside it, so an upgrade means a rebuild), kicad_older (the image's KiCad
predates this host's, so it cannot read boards this KiCad saves), and ready.

There are two more states once --board names a project with a Dockerfile of its
own: no_project_image (that recipe has never been built) and recipe_changed (it
has been edited since it was). `Image` is then that project's image rather than
this install's, which is also the one a run of that board would use.

It also prints the path of the Dockerfile the image is built from, which is the
one thing here that is otherwise hard to find: it lives inside the install, and
editing it and rebuilding is a supported thing to do.

Costs one short call to the engine and nothing else. Safe to poll.""",
    ),
    (
        "build",
        "Build the image for this release",
        """Build the workbench image: KiCad, this plugin, its command line and the
solver.

**Minutes, and a few hundred megabytes**, most of it installing KiCad -- and
it is worth saying that a container run is confined to the directory it is
given, which is the point of paying that once.

The image is tagged with this release's version. A plugin upgrade therefore
asks for a tag that does not exist, which is `status` reporting `stale` and
this topic being the answer.

With --board naming a project that keeps a Dockerfile of its own, this builds
*that* project's image -- and this install's first if it is not there yet,
since a copied recipe is built in the install's own staged context and a small
one is built `FROM` the install's image.""",
    ),
    (
        "rebuild",
        "Delete the image and build it again",
        """Remove the image, then build it.

The removal is what makes it a rebuild rather than a cache hit on whichever
layer was wrong. What it is for: a plugin upgrade (the image carries the
plugin's code), a KiCad in the image that has fallen behind the one on this
machine, an edited project recipe, or an image somebody suspects.""",
    ),
    (
        "recipe",
        "Copy the Dockerfile into a project, to edit",
        """Copy this install's Dockerfile into a project folder, as
`<product>.Dockerfile` beside the board.

That file *is* the opt-in: from then on this board's solves are built from it
and run in an image of that project's own, which is what `status --board` and
`build --board` report and build. There is no setting to turn on -- a switch
saying "use the recipe in this folder" beside a folder that either has one or
has not would be two places saying one thing.

The copy is verbatim, and it carries a header saying what the build context
holds (the plugin, the solver builds and the two licences -- staged by the
plugin, *not* this folder) and how to replace the whole thing with a small
overlay on the image this install already built.

Refuses to overwrite an existing one unless --force: it is yours, and "copy"
is not a word that should be able to lose an afternoon's editing.""",
    ),
    (
        "on",
        "Run solves in a container on this machine from now on",
        """Remember, for this machine, that solves go through a container.

Not for this board: a preference that travelled with a project would be a
setting about somebody else's laptop. It is the same answer the About page's
tick writes, and either can change it.

It does not build anything and does not check anything -- `status` is for
that, and a run that finds the container unready refuses with the reason.""",
    ),
    (
        "off",
        "Run solves natively on this machine from now on",
        """Forget it again: solves run natively.

Refused where there is no native solver to run -- on macOS this product has
none, and a flag quietly ignored would be worse than one refused.""",
    ),
)

TOPICS = tuple(name for name, _help, _description in _TOPICS)


# The topics a board sharpens: which image they are about depends on whether
# that board's project keeps a recipe of its own. `recipe` needs one outright --
# there is nowhere to copy a file to without it -- and the preference topics
# are about the machine, where a board would mean nothing.
_BOARD_TOPICS = ("status", "build", "rebuild", "recipe")


def add_arguments(parser):
    parser.description = DESCRIPTION
    # The bare verb's own two options. Their own dest, because a topic's
    # subparser would otherwise reset `board` to its default on the way past.
    parser.add_argument(
        "--board",
        dest="shell_board",
        metavar="<path.kicad_pcb>",
        help="The board whose project folder this is (default: the current one)",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Replace this project's kept container with a new one",
    )
    topics = parser.add_subparsers(dest="topic", metavar="<topic>")
    for name, help_text, description in _TOPICS:
        topic = topics.add_parser(name, help=help_text, description=description)
        if name in _BOARD_TOPICS:
            kicad.add_board_arg(topic, required=name == "recipe")
        if name == "recipe":
            topic.add_argument(
                "--force",
                action="store_true",
                help="Overwrite a recipe that is already there",
            )


def run(args):
    if args.topic is None:
        return _shell(args.shell_board, fresh=args.fresh)
    if args.shell_board and args.topic in _BOARD_TOPICS and not args.board:
        args.board = args.shell_board  # `docker --board b status` means b too
    project = _project(args)
    return {
        "status": lambda: _status(project),
        "build": lambda: _build(rebuild=False, project=project),
        "rebuild": lambda: _build(rebuild=True, project=project),
        "recipe": lambda: _recipe(project, force=args.force),
        "on": lambda: _prefer(True),
        "off": lambda: _prefer(False),
    }[args.topic]()


def _project(args):
    """The project folder this call is about, or None.

    The board's own folder, without loading the board: every one of these
    topics is answerable on a machine whose Python has no pcbnew, and a
    container that is not ready is exactly the sort of thing somebody debugs
    from whatever shell they have.
    """
    board = getattr(args, "board", None)
    return _project_of(board) if board else None


def _project_of(board):
    # Not loaded, but still a board: a recipe written beside a path that is
    # missing, a folder or some other file is a Dockerfile in the wrong place.
    # Its head is enough to tell, and needs no pcbnew.
    if not _looks_like_a_board(board):
        raise RuntimeError(f"{board} is not a KiCad board file (.kicad_pcb)")
    return kicad.project_dir(board)


def _looks_like_a_board(path):
    try:
        with open(path, "rb") as handle:
            head = handle.read(64)
    except OSError:
        return False
    return head.lstrip().startswith(b"(kicad_pcb")


# --------------------------------------------------------------------------- #
# shell
# --------------------------------------------------------------------------- #
# States no build can get past: the remedy is the user's to carry out.
_UNBUILDABLE = (
    container.INSIDE,
    container.NO_DOCKER,
    container.NO_DAEMON,
    container.DENIED,
)


def _shell(board=None, fresh=False):
    """Ask, build, and hand this terminal to the project's kept container.

    The one form of this verb that talks to the user and prints as it goes
    (to stderr, so ``--json`` still answers one document): a shell is a
    terminal's to have.

    Whether there is a Docker at all is asked before anything else -- before
    the board, before the terminal -- because it is the one answer every
    other step depends on, and its remedy is per OS (probe).
    """
    found = container.status()
    if found.state in _UNBUILDABLE:
        raise RuntimeError(f"{found.detail}. {found.remedy}")
    project = _project_of(board) if board else os.getcwd()
    if not sys.stdin.isatty():
        raise RuntimeError("docker needs a terminal to open the shell in")
    # A project with a recipe -- there already, or copied now -- has states
    # of its own image to add to the ones asked above.
    if container.recipe.find(project) is not None or (
        container.shell.existing(project) is None and _ask_for_recipe(project)
    ):
        found = container.status(project=project)
    for step in container.build.plan(found, project):
        _say(f"Building {_tag(step)} -- minutes the first time.")
        if not container.image_build(on_line=_say, project=step):
            raise RuntimeError(f"Could not build {_tag(step)}; its log is above.")
    code = container.shell.enter(container.shell.attach_argv(project, fresh=fresh))
    return {
        "container": container.shell.name(project),
        "image": container.shell.tag(project),
        "exit": code,
    }


def _ask_for_recipe(project):
    """No recipe here: default image, or copy one to edit? True once copied."""
    _say(f"This project has no {container.recipe.filename()}. Run in:")
    _say(f"  1) the {shim.STEM} default image ({container.image.tag()})")
    _say("  2) a Dockerfile of this project's own (copied beside the board,")
    _say("     with Claude Code / Codex / OpenCode install lines to uncomment)")
    while True:
        answer = input("Which one? [1/2] ").strip()
        if answer in ("1", "2"):
            break
    if answer == "1":
        return False
    written = container.recipe.copy(project)
    input(f"Wrote {written}. Edit it now if you like, then press Enter to build. ")
    return True


def _say(line):
    print(line, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- #
# status
# --------------------------------------------------------------------------- #
def _status(project=None):
    found = container.status(project=project)
    payload = found.as_dict()
    # What the *preference* says, which is a different question from whether
    # the container works: a machine can be ready and set to run natively, and
    # a caller deciding whether to trust a run's confinement needs both.
    payload["enabled"] = hostprefs.use_docker()
    payload["forced"] = hostprefs.docker_forced()
    # Where the recipe is. Printed because it is otherwise genuinely hard to
    # find -- it lives inside an install whose path KiCad chose -- and because
    # editing it and rebuilding is a supported thing to do.
    payload["dockerfile"] = container.image.dockerfile()
    return payload


# --------------------------------------------------------------------------- #
# build
# --------------------------------------------------------------------------- #
def _build(rebuild, project=None):
    """Build (or rebuild) the image, streaming the engine's output to stdout.

    Streamed rather than captured: it is minutes long, and a caller staring at
    a silent terminal cannot tell a slow apt from a wedged one. The lines are
    the engine's own -- nothing here interprets them.

    Where the project has a recipe, that is what gets built -- preceded by this
    install's own image if the engine has not got one, because a copied recipe
    stages the install's context and a small one is built ``FROM`` its image.
    Two builds from one command and not two commands, for the same reason the
    window's one button does both: "build what this board runs in" is one job.
    """
    steps = container.build.plan(container.status(project=project), project, force=True)
    lines = []
    removed = None
    ok = False
    attempted = steps[0]
    for step in steps:
        attempted = step  # what `image` names: the one it got to
        if rebuild:
            removed = container.image_remove(project=step) or removed
        ok = container.image_build(on_line=lines.append, project=step)
        if not ok:
            break
    return {
        "image": _tag(attempted),
        "images": [_tag(step) for step in steps],
        "rebuilt": bool(rebuild),
        "removed": removed,
        "ok": ok,
        "output": lines,
    }


def _tag(project):
    """What the image built for *project* (or for this install) is called."""
    return container.image.project_tag(project) if project else container.image.tag()


# --------------------------------------------------------------------------- #
# the project's own recipe
# --------------------------------------------------------------------------- #
def _recipe(project, force=False):
    """Copy the install's Dockerfile into *project*, and say where it went.

    A refusal is re-raised with the flag that would have gone through: the file
    is the caller's, and "it is already there" without "--force" is a message
    that makes somebody go and read the help for one word.
    """
    try:
        written = container.recipe.copy(project, force=force)
    except FileExistsError as exc:
        raise RuntimeError(f"{exc}. Pass --force to replace it.") from exc
    return {
        "recipe": written,
        "image": container.image.project_tag(project),
        "product": product.NAME_KEY,
    }


# --------------------------------------------------------------------------- #
# the preference
# --------------------------------------------------------------------------- #
def _prefer(wanted):
    refusal = hostprefs.refused(None if wanted else False)
    if refusal:
        raise RuntimeError(refusal)
    written = hostprefs.save(hostprefs.DOCKER, wanted)
    return {"docker": wanted, "saved_to": written, "product": product.NAME_KEY}


# --------------------------------------------------------------------------- #
# reading it back
# --------------------------------------------------------------------------- #
def lines(payload):
    if "container" in payload:
        return [f"Left {payload['container']} (kept; `docker` goes back in)."]
    if "state" in payload:
        return _status_lines(payload)
    if "saved_to" in payload:
        state = "in a container" if payload["docker"] else "natively"
        return [f"Solves on this machine now run {state}.", f"  {payload['saved_to']}"]
    if "recipe" in payload:
        return [
            f"Copied the recipe to {payload['recipe']}.",
            "  Edit it, then build this project's own image:",
            f"    {render.command('docker', 'build', board='<this board>')}",
            f"  It is built as {payload['image']}, and this board's solves run "
            "in it from now on.",
        ]
    return _build_lines(payload)


def _status_lines(payload):
    rows = [
        {"label": "State", "value": payload["state"]},
        {"label": "Image", "value": payload["image"]},
    ]
    if payload["arch"]:
        rows.append({"label": "Container", "value": payload["arch"]})
    if payload["solver"]:
        rows.append({"label": "Solver", "value": payload["solver"]})
    if payload["kicad"]:
        rows.append({"label": "KiCad in it", "value": payload["kicad"]})
    # This project's own recipe where there is one, and the install's where
    # there is not: the file the image in the row above was built from.
    found = payload.get("recipe") or payload.get("dockerfile")
    if found:
        rows.append({"label": "Recipe", "value": found})
    rows.append(
        {
            "label": "Solves run",
            "value": (
                "in a container (this OS has no native solver)"
                if payload["forced"]
                else ("in a container" if payload["enabled"] else "natively")
            ),
        }
    )
    out = render.columns(rows, (14, "label"), (0, "value"))
    if payload["detail"]:
        out.append(f"  {payload['detail']}")
    if payload["remedy"]:
        out.append(f"  {payload['remedy']}")
    return out


def _build_lines(payload):
    verb = "Rebuilt" if payload["rebuilt"] else "Built"
    if not payload["ok"]:
        # The engine's last few lines are where the reason is; the whole log
        # went to stdout as it happened.
        tail = [f"  {line}" for line in payload["output"][-5:]]
        return [f"Could not build {payload['image']}."] + tail
    return [f"{verb} {payload['image']}."]
