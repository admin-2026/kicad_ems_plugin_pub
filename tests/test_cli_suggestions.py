"""Every command a refusal tells the caller to type, typed back in.

A refusal that says how to fix it ("write a starter: settings init --board
…") is only as good as the line it prints: a caller -- an agent, mostly --
pastes it. So the refusals that name the board are driven on a real board,
the suggested lines are pulled out of the message, and each is fed back to the
parser as a shell would split it. The suggestion has to parse, name the same
board, and be spelled with the shortcut's name the way the guide teaches.

Run on two folders: a plain one (the extraction itself works, and the lines
parse) and one with a space and a ü in it -- where an unquoted path splits in
two (F8).
"""

import pathlib
import re
import shlex
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402
from clirun import payload  # noqa: E402
from kicad_board import runnable  # noqa: E402

cli = load("emkit.agent.cli")
shim = load("emkit.agent.shim")
verbs = load("emkit.agent.verbs")

_VERB = "|".join(re.escape(v.NAME) for v in verbs.VERBS)
# From the verb (or the shortcut's name in front of it) to the end of the line
# -- the shape every suggestion is printed in: a line of its own, or after a
# colon ("Start one with: run start --board …").
_COMMAND = re.compile(
    rf"(?:^|:\s+)((?:{re.escape(shim.STEM)}\s+)?(?:{_VERB})\s.*--board\s.*)$"
)


def _board(folder):
    folder = pathlib.Path(tempfile.mkdtemp(prefix="suggest_")) / folder
    folder.mkdir()
    return runnable("patch_antenna", into=folder).GetFileName()


def refusals(path):
    """The refusals that name the board, as their messages."""
    said = []
    for argv in (
        ("run", "start", "--board", path),  # no settings file yet
        ("results", "show", "--board", path),  # no results yet
        ("settings", "init", "--board", path),
        ("settings", "init", "--board", path),  # the second refuses
    ):
        code, answer = payload(*argv)
        if code:
            said.append(answer["error"])
    assert len(said) >= 3, said
    return said


def suggestions(path):
    found = []
    for message in refusals(path):
        for line in message.splitlines():
            match = _COMMAND.search(line.strip().strip("`"))
            if match:
                found.append(match.group(1).rstrip("`. "))
    assert len(found) >= 3, found
    return found


def _parses_to(command, path):
    words = shlex.split(re.sub(r"<[^>]+>", "PLACEHOLDER", command))
    if words[0] == shim.STEM:
        words = words[1:]
    args = cli.build_parser(as_json=True).parse_args(words)
    assert args.board == path, f"{command!r} names {args.board!r}, not {path!r}"


def test_a_suggested_command_parses_on_a_plain_path():
    path = _board("plain")
    for command in suggestions(path):
        _parses_to(command, path)


def test_a_suggested_command_survives_a_path_with_a_space():
    path = _board("sp ace ü")
    for command in suggestions(path):
        _parses_to(command, path)


def test_a_suggested_command_names_the_program():
    path = _board("plain")
    for command in suggestions(path):
        assert command.startswith(f"{shim.STEM} "), command


if __name__ == "__main__":
    run_module_tests(globals())
