"""Run one command-line verb in-process, with both streams captured.

Every suite that exercises ``agent/`` wants the same twelve lines -- swap the
streams, call ``cli.main``, catch the SystemExit argparse raises, put the
streams back -- and had its own copy of them. One copy here, so a test module
about a verb is about the verb.

In-process on purpose: a subprocess would test the launcher (that is
test_agent_cli's own business, once) rather than the verb, and would need an
interpreter that can find the package.

    code, out, err = clirun.run(["--json", "form", "options"])
"""

import argparse
import io
import json
import sys

from bare_package import load

cli = load("emkit.agent.cli")


def run(argv):
    """One command. Returns ``(exit code, stdout, stderr)`` -- the code
    argparse exited with, if it did, and the code ``main`` returned if it did
    not."""
    out, err = io.StringIO(), io.StringIO()
    real = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out, err
    try:
        code = cli.main(argv)
    except SystemExit as exc:
        code = exc.code
    finally:
        sys.stdout, sys.stderr = real
    return code, out.getvalue(), err.getvalue()


def payload(*argv):
    """One command with ``--json`` in front, as a caller parsing stdout sees
    it: ``(exit code, the JSON document)``."""
    code, out, _err = run(["--json", *argv])
    return code, json.loads(out)


def leaves(parser=None, path=()):
    """Every command a caller can type, as the argv words that name it:
    subcommands, and a positional ``topic`` with choices counts as one too
    (``board stackup``, ``results show``)."""
    parser = parser or cli.build_parser()
    found = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                found += leaves(sub, (*path, name))
            return found
    topic = next((a for a in parser._actions if a.dest == "topic" and a.choices), None)
    if topic is not None:
        return [(*path, choice) for choice in topic.choices]
    return [path]
