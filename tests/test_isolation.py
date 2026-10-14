"""Two flows on one board, and neither able to touch the other's things.

Both plugins built out of this core may be installed at once and opened on the
*same board* -- a filter on a board that also carries an antenna is an ordinary
thing to have. So nothing either one writes may be readable by the other as its
own, overwritable by it, or emptied under it: not the drawings on the board,
not the files beside it. The mechanism is one prefix per namespace, declared in
``product.py`` and unique per product (tests/test_products.py):

    MARKER_PREFIX   what this flow's footprints and groups are called
    WORK_PREFIX     what it calls its files in the board's simulation folder

Both are checked the same way, and the check is the point: a *new* drawing or a
*new* work file is held to the rule the day it lands, without anybody
remembering this file exists. Uniqueness across the two products is the root
test's half of it -- given that, everything below reduces to "wears its own
prefix", which is a question one installed package can answer on its own.

See docs/plugin-isolation.md for what each name is and what sharing one
costs.

    python3 tests/test_isolation.py   (or pytest)
"""

import ast
import os
import pathlib
import re
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import PRODUCT, load, modules, run_module_tests  # noqa: E402

feed_marker = load("emkit.markers.feed_marker")
preview = load("emkit.markers.preview")
runcontrol = load("emkit.sim.runcontrol")
runlock = load("emkit.sim.runlock")
settings = load("emkit.settings")
simulate = load("emkit.sim.simulate")
workfiles = load("emkit.workfiles")

# What a board-drawing's name looks like: one CamelCase word ending in the kind
# of thing it is. Every footprint id and group name the two flows place is one
# of these ("AntennaFeedMarker", "CouplerPortPreview"), which is what makes the
# sweep below possible without a registry nobody would keep up to date.
DRAWING = re.compile(r"^[A-Z][A-Za-z0-9]*(Marker|Preview)$")


def _literals(path):
    """Every string literal in ``path`` that is not a docstring and not part of
    an f-string, as ``(line, text)``.

    Docstrings are left out because this rule is explained in prose all over
    the tree, and a grep cannot tell "never name the antenna's marker here"
    from naming it. An f-string's own pieces are left out because a name *built*
    around the prefix (``f"{product.MARKER_PREFIX}FeedMarker"``) is the
    compliant case -- what is being looked for is a whole name written out.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = {
        id(piece)
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for piece in node.values
    }
    skip |= {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
        and isinstance(node.body[0].value.value, str)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in skip:
                yield node.lineno, node.value


# --------------------------------------------------------------------------- #
# The board: footprints and groups
# --------------------------------------------------------------------------- #
def test_the_port_marker_is_this_flows_own():
    """The one that bit: both flows read their ports off footprints by name,
    so a shared name is each one finding the other's markers -- and refusing
    the board over them ("2 ports needed, 1 marker(s)"), which is the failure
    a user cannot do anything about."""
    assert feed_marker.MARKER_NAME.startswith(PRODUCT.MARKER_PREFIX)
    assert feed_marker.MARKER_NAME != PRODUCT.MARKER_PREFIX, "a prefix is not a name"


def test_the_sketch_is_this_flows_own():
    """A preview is cleared by name, and clearing is the destructive half:
    whoever drew last would otherwise take the other's sketch off the board."""
    assert preview.PREVIEW_NAME.startswith(PRODUCT.MARKER_PREFIX)


def test_every_drawing_named_in_the_package_wears_this_products_prefix():
    """The sweep: any CamelCase ``...Marker`` / ``...Preview`` string in the
    whole install, core and product alike (:data:`DRAWING`).

    A name spelled in the product's own modules is legal -- it is the product's
    own namespace -- and this is what says it stayed inside it. The core is
    held to the stronger rule by construction: it has no such literal at all,
    it reads the prefix off the manifest, which the layout test's ban on
    product names in shared code is the other half of.
    """
    guilty = []
    for dotted, path in sorted(modules().items()):
        for line, text in _literals(path):
            if DRAWING.match(text) and not text.startswith(PRODUCT.MARKER_PREFIX):
                guilty.append(f"{dotted}:{line}: {text!r}")
    assert not guilty, (
        f"a drawing not in this flow's namespace ({PRODUCT.MARKER_PREFIX}...): "
        "two products on one board would place, find and clear each other's\n  "
        + "\n  ".join(guilty)
    )


# --------------------------------------------------------------------------- #
# The folder beside the board
# --------------------------------------------------------------------------- #
# What lives in a board's simulation folder and is *not* one flow's: the run
# locks, deliberately one namespace so either window can say something else is
# already solving on this machine (docs/concurrent-runs.md). Named here so
# that the sweep below has exactly one exception and anything else appearing in
# that folder has to be declared in workfiles -- where it gets the prefix.
SHARED = (runlock.DIRNAME,)


class _Board:
    """Just enough board for the path helpers: they ask for its file."""

    def __init__(self, path):
        self._path = str(path)

    def GetFileName(self):
        return self._path


def test_every_name_this_flow_keeps_beside_a_board_wears_its_prefix():
    assert workfiles.EVERY, "the flow keeps nothing beside a board?"
    for name in workfiles.EVERY:
        assert name.startswith(PRODUCT.WORK_PREFIX), name
        assert name != PRODUCT.WORK_PREFIX, "a prefix is not a name"
    assert len(set(workfiles.EVERY)) == len(workfiles.EVERY), "two of them, one name"


def test_the_core_takes_all_of_them_from_workfiles():
    """The regression this stops: a name written back into the module that
    uses it. Each of these was a literal until two products had to share one
    folder, and a fresh one would go unnoticed until a user had both windows
    open on one board -- which is not when anybody is reading this code."""
    with tempfile.TemporaryDirectory() as directory:
        assert settings.path(directory).name == workfiles.SETTINGS
        assert simulate.config_path(directory).name == workfiles.CONFIG
        assert simulate.gerber_dir(directory).name == workfiles.GERBERS
        assert simulate.results_dir(directory).name == workfiles.RESULTS
        assert simulate.viewer_dir(directory).name == workfiles.VIEWER
        board = _Board(os.path.join(directory, "board.kicad_pcb"))
        assert simulate.scan_dir(board, "shape").parent.name == workfiles.WIZARD


def test_the_control_file_follows_the_config_it_steers():
    """It has no name of its own: it is the config's, with another suffix, so
    the flow that posts `stop` reaches its own solver and not the other's."""
    control = runcontrol.control_path(simulate.config_path("/tmp/board/simulation"))
    assert os.path.basename(control).startswith(PRODUCT.WORK_PREFIX)
    assert os.path.basename(control) != os.path.basename(workfiles.CONFIG)


def test_a_simulation_folder_holds_only_names_this_flow_declared():
    """The whole folder, made the way the flow makes it, listed.

    This is the one that catches the *next* file: something written beside a
    board through a path this module does not know about shows up here as a
    name that is neither declared nor shared -- and the fix is to declare it,
    which is what gives it the prefix. (An empty prefix is a legal answer, so
    "wears its prefix" is vacuous for the product that owns the bare names;
    "was declared at all" is not.)
    """
    with tempfile.TemporaryDirectory() as directory:
        board = _Board(os.path.join(directory, "board.kicad_pcb"))
        sim = simulate.output_dir(board)
        settings.save(sim, {"freq": "2.44"})
        simulate.gerber_dir(sim).mkdir(parents=True)
        simulate.config_path(sim).write_text("# runner config\n", encoding="utf-8")
        open(runcontrol.control_path(simulate.config_path(sim)), "w").close()
        simulate.run_results_dir(sim, "20260101-000000").mkdir(parents=True)
        simulate.scan_dir(board, "shape").mkdir(parents=True)
        simulate.install_viewer(sim)
        runlock.claim(sim, "a pass")
        stray = [
            name
            for name in sorted(os.listdir(sim))
            if name not in workfiles.EVERY
            and name not in SHARED
            and name != os.path.basename(runcontrol.control_path(workfiles.CONFIG))
        ]
    assert not stray, (
        "beside the board and named by nobody -- a second flow on this board "
        f"would write the same: {stray} (declare it in emkit/workfiles.py)"
    )


if __name__ == "__main__":
    run_module_tests(globals())
