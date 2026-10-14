"""Hostile numbers on the command line: every number-taking flag, generated.

The flags come out of ``build_parser()`` -- every ``type=float`` action of
every verb, and every ``X,Y`` position (``--at``, ``--toward``) -- so a flag
added tomorrow is covered the day it lands. Each is given a value no flag
means, on a real board with a form, and the answer must be a refusal *naming
the flag*: exit 2 with argparse's usage, or exit 1 with the plugin's own
sentence. Never Python's words (``cannot convert float NaN to integer``, F3)
and never SWIG's (``in method 'new_VECTOR2I'``, F4).
"""

import argparse
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hostile  # noqa: E402
from bare_package import load, run_module_tests  # noqa: E402
from clirun import leaves, payload, run  # noqa: E402
from kicad_board import runnable, unstacked  # noqa: E402

cli = load("emkit.agent.cli")
registry = load("design.registry")
settings = load("emkit.settings")
numbers = load("emkit.numbers")

# How argparse is told a flag takes a number: the plain way, and the plugin's
# own finite one (emkit/numbers.py).
NUMBER_TYPES = (float, numbers.flag)
run_verb = load("emkit.agent.verbs.run")

DESIGN = registry.DESIGNS[0]
# What a required flag is given when it is not the one under test: something
# the verb takes, so the value under test is what it trips on.
FILL = {
    "--copper-um": "35",
    "--dielectric-mm": "1.6",
    "--er": "4.4",
    "--tand": "0.02",
    "--design": DESIGN.key,
    "--param": DESIGN.params[0].key,
    "--port": "1",
}
POINTS = ("--at", "--toward")
# Leaves whose float flag needs a finished run to be read at all: the solve
# tier's (results show --around is asked of a real run there).
NEEDS_A_RUN = {("results", "show")}
# Past KiCad's int32 nanometres (about ±2147 mm), or not a place at all.
FAR = ("9999,9999", "-9999,0", "0,3000")
NOT_A_PLACE = ("nan,nan", "inf,0", "0,1e309")


def _board(leaf):
    """A fresh board for one command, and a point in the middle of it: one
    with a form for every verb, and one with no stackup for the verb that
    writes one (it refuses a board that has one, before reading a number)."""
    folder = tempfile.mkdtemp(prefix="hostile_")
    if leaf == ("board", "stackup"):
        return unstacked("patch_antenna", folder), "0,0"
    board = runnable("patch_antenna", into=folder)
    middle = board.GetBoardEdgesBoundingBox().GetCenter()
    path = board.GetFileName()
    code, said = payload("settings", "init", "--board", path)
    assert code == 0, said
    settings.write(said["file"], hostile.form())  # the starter, filled in
    return path, f"{middle.x / 1e6},{middle.y / 1e6}"


def _parser_of(leaf):
    parser = cli.build_parser(as_json=True)
    for word in leaf:
        subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
        if not subs or word not in subs[0].choices:  # a topic, not a subcommand
            break
        parser = subs[0].choices[word]
    return parser


def flags(kind):
    """``[(leaf, flag)]`` for every float flag (``kind="float"``) or every
    position flag (``kind="point"``) the command line has."""
    found = []
    for leaf in leaves():
        for action in _parser_of(leaf)._actions:
            if not action.option_strings:
                continue
            flag = action.option_strings[-1]
            if leaf in NEEDS_A_RUN:
                continue
            if (kind == "float" and action.type in NUMBER_TYPES) or (
                kind == "point" and flag in POINTS
            ):
                found.append((leaf, flag))
    return found


def _argv(leaf, flag, value):
    """The command, with every flag it needs to get as far as ``flag`` filled
    in with something it takes."""
    board, middle = _board(leaf)
    argv = ["--json", *leaf, "--board", board]
    for action in _parser_of(leaf)._actions:
        opt = action.option_strings[-1] if action.option_strings else None
        if opt == flag:
            continue
        if opt in FILL and (action.required or opt == "--design"):
            argv += [opt, FILL[opt]]
        elif opt == "--at":
            argv += [opt, middle]
        elif opt == "--toward":
            argv += [opt, middle.replace(",", "1,", 1)]  # a little to the right
    return [*argv, f"{flag}={value}"]


def _has(leaf, flag):
    return any(flag in a.option_strings for a in _parser_of(leaf)._actions)


def unrefused(pairs, values):
    """``[(command, value, what it said)]`` for every hostile value that was
    not refused naming its flag."""
    bad = []
    for leaf, flag in pairs:
        for value in values:
            code, out = _without_a_worker(_argv(leaf, flag, value))
            said = json.loads(out).get("error", "") if code else "accepted"
            named = flag in said
            python = any(phrase in said for phrase in hostile.PYTHON_SAYS)
            if code not in (1, 2) or not named or python:
                bad.append((" ".join(leaf) + " " + flag, value[:12], said[:160]))
    return bad


def _without_a_worker(argv):
    """``(code, stdout)`` for one command, with the detached worker a run or a
    sweep would start held back: an accepted value is the finding, and the
    minutes of solve behind it are not what is being tested."""
    real = run_verb.spawn_worker
    run_verb.spawn_worker = lambda sim_dir, job_id: None
    try:
        code, out, _err = run(argv)
    finally:
        run_verb.spawn_worker = real
    return code, out


def test_the_generator_finds_the_flags():
    found = {f for _leaf, f in flags("float")}
    assert {"--width", "--copper-um"} <= found, found
    assert {f for _leaf, f in flags("point")} == set(POINTS)


def test_a_float_flag_refuses_what_no_number_is():
    assert unrefused(flags("float"), hostile.NON_FINITE[:5]) == []


def test_a_position_off_any_board_is_refused_naming_the_flag():
    # --toward is a direction: a far point is a fine way to say one
    at = [(leaf, flag) for leaf, flag in flags("point") if flag == "--at"]
    assert unrefused(at, FAR) == []


def test_a_position_that_is_not_a_place_is_refused_naming_the_flag():
    assert unrefused(flags("point"), NOT_A_PLACE) == []


if __name__ == "__main__":
    run_module_tests(globals())
