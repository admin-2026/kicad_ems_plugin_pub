"""Hostile board files, through every verb that takes ``--board``.

The verbs are walked out of ``build_parser()`` (every leaf with a ``--board``
flag), the boards are the ways a path can be wrong -- nothing there, a folder,
an empty file, half a board, random bytes, a schematic -- plus boards that are
real but awkward: a symlink, a folder with a space and a ü, a ``simulation``
that cannot be made, a board with no outline, with four copper layers, with
no stackup.

Every answer must be the plugin's own: exit 0, 1 or 2, never Python's or
SWIG's words, and a refusal of a broken file names the file. And a refusal
leaves nothing behind: the folder is byte for byte what it was (no
``simulation/`` made by a command that then said no).
"""

import argparse
import json
import pathlib
import random
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hostile  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from clirun import leaves, run  # noqa: E402
from kicad_board import pcbnew, runnable, unstacked  # noqa: E402

cli = load("emkit.agent.cli")
registry = load("design.registry")
run_verb = load("emkit.agent.verbs.run")

DESIGN = registry.DESIGNS[0]
FILL = {
    "--copper-um": "35",
    "--dielectric-mm": "1.6",
    "--er": "4.4",
    "--tand": "0.02",
    "--design": DESIGN.key,
    "--param": DESIGN.params[0].key,
    "--port": "1",
    "--at": "0,0",
    "--toward": "1,0",
}


def _parser_of(leaf):
    parser = cli.build_parser(as_json=True)
    for word in leaf:
        subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
        if not subs or word not in subs[0].choices:
            break
        parser = subs[0].choices[word]
    return parser


def board_verbs():
    """Every command taking ``--board``, with the flags it needs filled."""
    found = []
    for leaf in leaves():
        actions = _parser_of(leaf)._actions
        if not any("--board" in a.option_strings for a in actions):
            continue
        extra = []
        for action in actions:
            opt = action.option_strings[-1] if action.option_strings else None
            if opt in FILL and (action.required or opt == "--design"):
                extra += [opt, FILL[opt]]
        found.append((leaf, extra))
    return found


# --------------------------------------------------------------------------- #
# the boards
# --------------------------------------------------------------------------- #
def _folder(name="board"):
    folder = pathlib.Path(tempfile.mkdtemp(prefix="hostile_board_")) / name
    folder.mkdir()
    return folder


def _real(folder):
    return pathlib.Path(runnable("patch_antenna", into=folder).GetFileName())


def broken():
    """``{what: path}`` for paths that are not a board at all."""
    boards = {}
    folder = _folder()
    boards["missing"] = folder / "nothing.kicad_pcb"
    (folder / "dir.kicad_pcb").mkdir()
    boards["a folder"] = folder / "dir.kicad_pcb"
    boards["empty"] = folder / "empty.kicad_pcb"
    boards["empty"].write_bytes(b"")
    real = _real(_folder())
    boards["half a board"] = folder / "half.kicad_pcb"
    data = real.read_bytes()
    boards["half a board"].write_bytes(data[: len(data) // 2])
    boards["random bytes"] = folder / "noise.kicad_pcb"
    boards["random bytes"].write_bytes(random.Random(7).randbytes(4096))
    boards["a schematic"] = folder / "x.kicad_sch"
    boards["a schematic"].write_text(
        '(kicad_sch (version 20231120) (generator "eeschema"))\n', encoding="utf-8"
    )
    return boards


def awkward():
    """``{what: path}`` for real boards in awkward places or shapes."""
    boards = {}
    real = _real(_folder())
    link_folder = _folder()
    (link_folder / "link.kicad_pcb").symlink_to(real)
    boards["a symlink"] = link_folder / "link.kicad_pcb"
    boards["a space and a ü"] = _real(_folder("sp ace ü"))
    blocked = _real(_folder())
    (blocked.parent / "simulation").write_text("not a folder", encoding="utf-8")
    boards["no room for simulation/"] = blocked
    boards["no stackup"] = pathlib.Path(unstacked("patch_antenna", _folder()))
    boards["no outline"] = _without_outline(_real(_folder()))
    four = _real(_folder())
    board = pcbnew().LoadBoard(str(four))
    board.SetCopperLayerCount(4)
    pcbnew().SaveBoard(str(four), board)
    boards["four copper layers"] = four
    return boards


def _without_outline(path):
    """The board at ``path`` with every Edge.Cuts drawing cut out of the file
    (in the text: taking items off a loaded board through SWIG frees them
    under pcbnew's feet)."""
    text, out, i = path.read_text(encoding="utf-8"), [], 0
    while True:
        start = text.find("(gr_", i)
        if start < 0:
            break
        depth, end = 0, start
        for end in range(start, len(text)):
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            if depth == 0:
                break
        item = text[start : end + 1]
        out.append(text[i:start] + ("" if '"Edge.Cuts"' in item else item))
        i = end + 1
    path.write_text("".join(out) + text[i:], encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# the commands
# --------------------------------------------------------------------------- #
def _tree(folder):
    """Every file under ``folder`` with its bytes: what a refusal must leave
    exactly as it found it."""
    return {
        str(p.relative_to(folder)): (p.read_bytes() if p.is_file() else None)
        for p in sorted(folder.rglob("*"))
    }


def _ask(argv):
    real = run_verb.spawn_worker
    run_verb.spawn_worker = lambda sim_dir, job_id: None
    try:
        code, out, err = run(argv)
    finally:
        run_verb.spawn_worker = real
    return code, json.loads(out), err


def _answers(boards, must_name_the_file, only=None):
    bad = []
    for what, path in boards.items():
        for leaf, extra in board_verbs():
            if only is not None and leaf not in only:
                continue
            folder = path.parent
            before = _tree(folder)
            argv = ["--json", *leaf, "--board", str(path), *extra]
            code, said, err = _ask(argv)
            message = said.get("error", "") if code else ""
            where = f"{what}: {' '.join(leaf)}"
            if code not in (0, 1, 2) or err:
                bad.append((where, code, err[:100]))
            elif any(phrase in message for phrase in hostile.PYTHON_SAYS):
                bad.append((where, code, message[:120]))
            elif code and must_name_the_file and path.name not in message:
                bad.append((where, code, "file not named: " + message[:100]))
            if code == 1 and _tree(folder) != before:
                bad.append((where, code, "a refusal left files behind"))
            if code == 0:  # an answer may write; put the folder back
                shutil.rmtree(folder / "simulation", ignore_errors=True)
    return bad


def test_the_board_verbs_are_found():
    names = {" ".join(leaf) for leaf, _extra in board_verbs()}
    assert {"preflight", "run start", "settings init", "port"} <= names, names


# Verbs that do not load the board -- and so once wrote beside a path that
# was not one: `docker recipe` put a Dockerfile next to a missing board (F30).
UNLOADED = {("docker", "recipe")}


def test_a_path_that_is_not_a_board_is_refused_naming_it():
    loaded = {leaf for leaf, _extra in board_verbs()} - UNLOADED
    assert _answers(broken(), must_name_the_file=True, only=loaded) == []


def test_a_verb_that_does_not_load_the_board_still_refuses_a_non_board():
    # ...from its head, which is all such a verb reads: half a board starts
    # like a whole one.
    boards = {k: v for k, v in broken().items() if k != "half a board"}
    assert _answers(boards, must_name_the_file=True, only=UNLOADED) == []


def test_an_awkward_real_board_gets_the_plugins_own_answers():
    assert _answers(awkward(), must_name_the_file=False) == []


if __name__ == "__main__":
    run_module_tests(globals())
