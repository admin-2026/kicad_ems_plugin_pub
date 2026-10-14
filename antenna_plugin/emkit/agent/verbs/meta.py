"""``versions`` -- what this installation is made of.

The same list the About page shows (``emkit.versions``), which is the list of
things that have to agree when something misbehaves: the plugin, the solver
binary, the config schema they speak, and the KiCad, Python and wx it is all
running inside.

Worth a verb of its own because two of the rows cannot be inferred from
anywhere else. **The bundled binary's version string does not track the config
schema major** -- they are separate numbers -- so an agent puzzled by a solver
refusing its config has no way to check the pairing without asking. That
matters most on Windows, where the bundled ``.exe`` has repeatedly lagged the
Linux build: a stale one means either a loud refusal (CFG-005) or, worse, a
key accepted and silently ignored.

The one row that is not a fact but a *judgement* is the KiCad advisory
(``kicad.version.kicad_version_warning``), printed under the table: a host
older than the one this plugin is written against misbehaves quietly rather
than refusing, and "KiCad 7.0.11" and "Written for KiCad 9.0 or later" sitting
next to each other is a comparison only a person makes. The window says it in a
dialog at launch; this is the same sentence for the caller who has no window.

It needs no board, which makes it the one verb that proves the entry point on
a machine with no KiCad state at all. Every row is free to read: the solver's
version is what this release declares (``product.BINARY_VERSION``), checked
against the binary when it is copied in rather than by launching it here, so
there is no ``--probe-solver`` and nothing costs a process.
"""

from ... import versions
from .. import render

NAME = "versions"
HELP = "What this installation is made of"


def add_arguments(parser):
    """No arguments: there is nothing to opt into. Kept so this verb has the
    same shape as every other one the registry loads."""


def run(args):
    return {
        "versions": [
            {"label": label, "value": value} for label, value in versions.entries()
        ],
        # The two KiCad rows next to each other are a comparison a reader makes
        # and a program does not, so the comparison itself is on the answer --
        # the same sentence the window shows at launch, from the same function.
        # Empty when the host is new enough, or when there is no pcbnew here to
        # ask (a command line on a machine with no KiCad has nothing to warn
        # about, and the "KiCad" row above already reads "unknown").
        "kicad_warning": versions.kicad_warning(),
    }


def lines(payload):
    out = render.columns(payload["versions"], (24, "label"), (0, "value"))
    if payload["kicad_warning"]:
        out += ["", payload["kicad_warning"]]
    return out
