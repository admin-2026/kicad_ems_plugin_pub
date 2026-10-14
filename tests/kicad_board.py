"""The board tier: a real ``.kicad_pcb``, loaded by a real pcbnew.

Most of this suite runs anywhere -- ``wx_stub`` and ``fake_pcbnew`` stand in
for what a headless box lacks. A few tests cannot: reading a stackup, plotting
gerbers and resolving a marker are pcbnew doing the work, and a stub that
answered them would be testing the stub.

So those tests come through here, and on a machine with no KiCad they **skip,
once, with the reason**. A board test that silently passed where pcbnew is
absent would be worse than no test at all: it would report a green suite for
the half of the code nobody had run.

    from kicad_board import fixture

    def test_something(tmp_path):
        board = fixture("patch_antenna", into=tmp_path)

``pcbnew`` ships inside KiCad itself -- there is no ``python3-pcbnew`` package
on Debian or Ubuntu -- and it lands in ``/usr/lib/python3/dist-packages``, so
the interpreter that sees it is ``/usr/bin/python3`` and not whatever
virtualenv happens to be first on PATH.

The boards live in ``boards/`` at the top of the checkout, so they are a
directory somebody can open in KiCad and edit. ``tools/assemble.py`` copies it
into every assembled tree, which is why this file looks *up* for it rather than
beside itself: here that is two levels (``emkit/tests/``), in an assembled
checkout one (``tests/``), and neither number is worth spelling twice.
"""

import pathlib
import shutil

from bare_package import load, skip


def _boards():
    """``boards/`` in the nearest enclosing checkout.

    Not inside the package: these are inputs to a test, never a file an install
    ships. The walk stops at the repository root either way -- an unbounded one
    would happily find some unrelated ``/boards`` on the machine.
    """
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents[:3]:
        if (parent / "boards").is_dir():
            return parent / "boards"
    return here.parent / "boards"  # nothing found: board_path says where it looked


BOARDS = _boards()

_WHY_NO_PCBNEW = (
    "no pcbnew — this needs KiCad's own Python (pcbnew ships inside the "
    "`kicad` package; on Linux that interpreter is /usr/bin/python3, not a "
    "virtualenv's)"
)


def pcbnew():
    """The real ``pcbnew``, or skip.

    Not ``fake_pcbnew``: a test that came through here wants the library, and
    getting the stub instead -- because some earlier import in the same
    process installed it -- would be exactly the silent pass this module
    exists to prevent.
    """
    try:
        import pcbnew as module
    except ImportError:
        skip(_WHY_NO_PCBNEW)
    if not hasattr(module, "GetBuildVersion"):
        skip("pcbnew here is the test stub, not KiCad's own")
    return module


def board_path(name):
    """The fixture board called ``name``, or skip if it is not checked in."""
    found = BOARDS / f"{name}.kicad_pcb"
    if not found.is_file():
        skip(f"no board fixture at {found}")
    return found


def fixture(name, into=None):
    """A fixture board, loaded.

    ``into`` copies it there first, which is what a test that *runs* anything
    wants: the plugin writes its ``simulation/`` folder beside the board, and
    a test must not leave one in the checkout.
    """
    path = board_path(name)
    if into is not None:
        dest = pathlib.Path(into) / path.name
        shutil.copyfile(path, dest)
        path = dest
    loaded = pcbnew().LoadBoard(str(path))
    if loaded is None:
        skip(f"pcbnew could not load {path}")
    return loaded


def runnable(preferred, into=None):
    """A fixture board this flow can actually *start* a run on, loaded.

    The boards are one per topology, and which of them a run can be made of is
    the product's answer rather than this file's: an antenna board carries the
    one feed marker its flow drives, a two-port board two, and each flow
    refuses the other's (``simulate.port_problems``, the product's own words).
    So a test that needs a start to succeed asks for its usual board and gets
    whichever one this flow's ports can be read off -- no flow named here, and
    no second fixture list to keep in step with ``boards/``.

    Blockers only: a marker can also be *warned* about (aimed off-grid, or off
    the marked area's feed edge), and a run starts over a warning. A fixture
    skipped for one would be a board this flow can run on going untested.
    """
    port_problems = load("emkit.sim.simulate").port_problems
    names = [preferred] + [p.stem for p in sorted(BOARDS.glob("*.kicad_pcb"))]
    for name in dict.fromkeys(names):  # the preferred one first, once
        if not [p for p in port_problems(fixture(name)) if p.severity == "block"]:
            return fixture(name, into=into)
    skip(f"no board in {BOARDS} carries the ports this flow drives")


def unstacked(name, into):
    """A writable copy of fixture ``name`` with its ``(stackup ...)`` block
    cut out -- a board Board Setup was never opened on -- as a path."""
    path = fixture(name, into=into).GetFileName()
    stackup = load("emkit.kicad.stackup")
    text = pathlib.Path(path).read_text(encoding="utf-8")
    pathlib.Path(path).write_text(
        text.replace(stackup._stackup_block(text), "", 1), encoding="utf-8"
    )
    return path
