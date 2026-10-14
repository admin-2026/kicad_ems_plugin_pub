"""Why a board would not open, in words, without pcbnew.

``pcbnew.LoadBoard`` returns a bare ``None`` for every way of failing there is
and prints nothing: a path with no file at it, a file that is not a board, and
-- the expensive one -- a board saved by a newer KiCad than the one running.
That last one looks exactly like a broken plugin from the outside, and cost an
afternoon before this existed. So the reason is worked out from the file, and
these are the sentences it comes back with.

Text only: nothing here loads a board, which is what makes it run everywhere
rather than only where KiCad is installed.

    python3 tests/test_agent_board.py   (or pytest)
"""

import os
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

kicad = load("emkit.agent.kicad")
version = load("emkit.kicad.version")

# A board file's first lines, which is all any of this reads.
HEAD = (
    '(kicad_pcb\n\t(version {})\n\t(generator "pcbnew")\n\t(generator_version "{}")\n'
)


def _file(text, name="b.kicad_pcb"):
    path = os.path.join(tempfile.mkdtemp(prefix="agent_board_"), name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def test_a_board_from_a_newer_kicad_says_so_and_says_which():
    """The refusal this is all for. A KiCad 10 board handed to a KiCad 9
    pcbnew is unreadable and unfixable from here, and the only thing that helps
    is knowing *that* -- both versions named, and neither the board nor this
    program blamed for it."""
    path = _file(HEAD.format(20260206, "10.0"))
    said = kicad._unreadable(path, host=(9, 0))
    assert "10.0" in said and "9.0" in said
    assert "Python" in said  # ...and what would read it


def test_a_board_this_kicad_could_have_read_is_not_blamed_on_its_version():
    """The other half: an older board that will not open has something else
    wrong with it, and a version sentence would send the reader after a
    mismatch that is not there."""
    path = _file(HEAD.format(20221018, "6.0"))
    said = kicad._unreadable(path, host=(9, 0))
    assert "6.0" not in said and "saved by" not in said
    assert "could not read a board" in said


def test_a_path_with_no_board_at_it_says_what_is_there_instead():
    empty = tempfile.mkdtemp(prefix="agent_board_none_")
    missing = os.path.join(empty, "nope.kicad_pcb")
    assert "nothing is there" in kicad._unreadable(missing, host=(9, 0))
    # A folder is the near miss worth naming: a board is often referred to by
    # the project directory holding it.
    assert "a folder is there" in kicad._unreadable(empty, host=(9, 0))


def test_a_file_that_is_not_a_board_is_told_which_files_are():
    """The other near miss: a schematic or a project handed to --board. Both
    are in the same folder as the board and neither is what a run is plotted
    from."""
    said = kicad._unreadable(_file("(kicad_sch\n", "b.kicad_sch"), host=(9, 0))
    assert "not a KiCad board" in said and ".kicad_sch" in said


def test_which_kicad_wrote_a_board_is_read_off_its_own_header():
    assert version.board_saved_by(HEAD.format(20260206, "10.0")) == (10, 0)
    assert version.board_saved_by(HEAD.format(20241229, "9.0")) == (9, 0)
    # Before KiCad 7 there is no such header -- and those files a KiCad 9 opens
    # anyway, so "no newer version wrote this" is the true answer.
    assert version.board_saved_by("(kicad_pcb (version 20171130)\n") is None


# --------------------------------------------------------------------------- #
# What every board-reading verb shares: a position, and a form
# --------------------------------------------------------------------------- #
def _args(board, settings_path=None):
    """The two attributes :func:`kicad.form` reads off a parsed command line."""
    import types

    return types.SimpleNamespace(board=board, settings=settings_path)


def test_a_position_is_x_y_in_millimetres_and_says_so_when_it_is_not():
    """One parser behind every ``--at`` on this surface (`port`, and each
    flow's own layout verb), so the sentence a caller meets when they get it
    wrong is one sentence -- and it names the flag they typed rather than the
    one it was written for."""
    assert kicad.point("117.77,106.883", "--at") == (117.77, 106.883)
    assert kicad.point(" 1 , -2 ", "--at") == (1.0, -2.0)
    for text in ("117.77", "a,b", "1,2,3", ""):
        try:
            kicad.point(text, "--toward")
        except RuntimeError as exc:
            # The flag as typed, and an example: a caller who wrote a distance
            # where a point goes cannot tell which from "invalid value".
            assert "--toward" in str(exc) and "X,Y in KiCad mm" in str(exc)
        else:
            raise AssertionError(f"{text!r} is not a position")


def test_the_form_falls_back_to_the_boards_own_and_says_how_to_write_one():
    """A board nobody has opened the window on has no settings file, and the
    answer to that is the command that writes a starter -- not a run, or a
    placement, assembled out of guesses."""
    folder = tempfile.mkdtemp(prefix="agent_form_")
    try:
        kicad.form(_args("/b/b.kicad_pcb"), folder, "the form a run is made of")
    except RuntimeError as exc:
        assert "the form a run is made of" in str(exc)
        assert "settings init --board /b/b.kicad_pcb" in str(exc)
    else:
        raise AssertionError("a folder with no form in it is not a form")
    # ...and with one there, it is read: the fallback is a path, not a policy.
    settings = load("emkit.settings")
    settings.save(folder, {"freq": "2.45"})
    assert kicad.form(_args("/b/b.kicad_pcb"), folder, "x")["freq"] == "2.45"


def test_a_settings_file_the_caller_named_keeps_its_own_message():
    """--settings with a typo in it is not a board that never had a form, and
    telling somebody to write a starter would send them to fix the wrong
    thing."""
    named = os.path.join(tempfile.mkdtemp(prefix="agent_form_"), "nope.yaml")
    try:
        kicad.form(_args("/b/b.kicad_pcb", named), "/unused", "the form")
    except RuntimeError as exc:
        assert named in str(exc) and "settings init" not in str(exc)
    else:
        raise AssertionError("a named file that is not there is an error")


# --------------------------------------------------------------------------- #
# Saving one back
#
# Still no pcbnew: a load and a save are two calls, and the refusals under test
# happen before either of them. So the module's one way in (`kicad.pcbnew`) is
# stood in for, which is also what keeps these runnable everywhere.
# --------------------------------------------------------------------------- #
class _Pcbnew:
    """A load answers the path (any non-None is a board to the code here) and a
    save writes it, so the file on disk really moves."""

    def __init__(self):
        self.saved = []

    def LoadBoard(self, path):  # noqa: N802 -- pcbnew's own spelling
        return path

    def SaveBoard(self, path, board_obj):  # noqa: N802
        self.saved.append(path)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(str(board_obj))


def _with_stub(fn):
    """Run ``fn(pcbnew)`` with the module's pcbnew stood in for."""
    real, fake = kicad.pcbnew, _Pcbnew()
    kicad.pcbnew = lambda: fake
    try:
        return fn(fake)
    finally:
        kicad.pcbnew = real


def test_a_board_rewritten_under_a_command_is_not_overwritten_by_it():
    """A verb here is load, change, save on a copy in memory, so anything that
    wrote the board in between would be overwritten whole -- another of these
    commands running alongside, or a KiCad that saved since the load. The lock
    check cannot see that: it answers "is an editor holding it now", not "is
    this still the file I read"."""
    path = _file(HEAD.format(20240108, "8.0.4"))

    def check(fake):
        kicad.board(path)  # read: the stamp is taken here
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("somebody else's whole board, which is longer\n")
        try:
            kicad.save_board("mine", path)
        except RuntimeError as exc:
            assert "changed on disk" in str(exc)
            assert "Re-run this command" in str(exc)  # ...and what to do
        else:
            raise AssertionError("a board that moved under the command is saved")
        # Nothing was written: the other writer's board is still the one there.
        assert fake.saved == []
        assert "somebody else's" in open(path, encoding="utf-8").read()

    _with_stub(check)


def test_a_board_this_command_read_and_nobody_else_touched_is_saved():
    """The other half, and the one that must not become a false alarm: the
    check has to pass for the ordinary case, including a second save from the
    same command -- which is this process colliding with itself."""

    def check(fake):
        path = _file(HEAD.format(20240108, "8.0.4"))
        kicad.board(path)
        assert kicad.save_board("mine", path) == os.path.abspath(path)
        assert kicad.save_board("mine again", path)  # not a collision with us
        assert fake.saved == [os.path.abspath(path)] * 2
        # ...and a board this process never read through `board` is saved as it
        # always was: there is nothing to compare it against.
        other = _file(HEAD.format(20240108, "8.0.4"), name="other.kicad_pcb")
        assert kicad.save_board("mine", other)

    _with_stub(check)


if __name__ == "__main__":
    run_module_tests(globals())
