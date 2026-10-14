"""Every command the guide teaches is one the parser takes.

Doc-as-test, at the cheapest tier: the guide page (``<cmd> guide``, the
core's half and the product's) is rendered, every command line in its code
blocks pulled out -- continuations joined, the comment after a ``#``
dropped, each ``<placeholder>`` given a value of its kind -- and handed to
``build_parser()`` as a shell would split it. A flag the guide spells that no
verb has, or a verb renamed under it, fails here rather than in a reader's
terminal. (Running the loop *as written* on a board is the e2e flows' job.)
"""

import pathlib
import re
import shlex
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: F401,E402  (a product's guide may import wx-shaped modules)
from bare_package import load, run_module_tests  # noqa: E402

cli = load("emkit.agent.cli")
guide = load("emkit.agent.guide")
shim = load("emkit.agent.shim")
registry = load("design.registry")

DESIGN = registry.DESIGNS[0]
# What a placeholder stands for, by what it is called.
PLACEHOLDERS = {
    "x": "1",
    "y": "1",
    "id": "20260101-000000",
    "key": DESIGN.key,
    "knob": DESIGN.params[0].key,
    "offset": "0",
    "mm": "1",
}


def commands():
    """``[(line as written, argv)]`` for every command the guide shows."""
    lines, out, pending = guide.page().splitlines(), [], ""
    for raw in lines:
        if not raw.startswith("  ") and not pending:
            continue
        line = pending + raw.strip()
        pending = ""
        if line.endswith("\\"):
            pending = line[:-1] + " "
            continue
        line = re.sub(r"^while\s+", "", line).split(" | ")[0].split("; do")[0]
        words = line.split(" # ")[0].strip()
        if not words.startswith(shim.STEM + " "):
            continue
        filled = re.sub(
            r"<([^>]+)>", lambda m: PLACEHOLDERS.get(m.group(1), "X"), words
        ).replace("$f", "2.4")
        out.append((line, shlex.split(filled)[1:]))
    return out


def test_the_guide_shows_commands():
    assert len(commands()) > 20


def test_every_command_the_guide_teaches_parses():
    refused = []
    for line, argv in commands():
        try:
            cli.build_parser().parse_args(argv)
        except SystemExit:
            refused.append(line)
    assert not refused, refused


if __name__ == "__main__":
    run_module_tests(globals())
