"""The command line's contract, over every verb it has, generated.

Not a list of verbs: the matrix is walked out of ``build_parser()`` itself, so
a verb, topic or flag added tomorrow is covered the day it lands. Each cell
asks one promise of ``cli.py`` and the guide:

- with ``--json`` the answer is one JSON document on stdout, whatever went
  wrong and at whatever depth, and stderr stays empty;
- exits are 0 (answered), 1 (the plugin refused) or 2 (the arguments were
  wrong), and an unknown flag is a 2;
- every usage line is spelled with the shortcut's name;
- ``--help`` answers on stdout with exit 0.

What it does not do is run a verb that changes this machine when asked with
no arguments (``docker build`` builds an image): those cells are the usage
errors alone.
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402
from clirun import leaves, run  # noqa: E402

cli = load("emkit.agent.cli")
shim = load("emkit.agent.shim")

BOGUS = "--no-such-flag-anywhere"

# Leaves that do something to this machine when nothing stops them: asked with
# no arguments they would act, so they only get the cells that stop at parsing.
ACTS = {
    ("docker", "build"),
    ("docker", "rebuild"),
    ("docker", "on"),
    ("docker", "off"),
}


def _json(out, cell):
    assert out.strip(), f"{cell}: nothing on stdout"
    try:
        return json.loads(out)
    except ValueError as exc:
        why = f"{cell}: stdout is not one JSON document: {out[:300]!r}"
        raise AssertionError(why) from exc


def _usage_is_ours(usage, cell):
    assert usage.startswith(f"usage: {shim.STEM}"), f"{cell}: usage is {usage[:80]!r}"


def test_the_matrix_is_the_whole_surface():
    """Guard for the generator itself: it found the verbs the guide teaches,
    and every one a caller can name."""
    names = {leaf[0] for leaf in leaves()}
    assert {"guide", "settings", "preflight", "run", "results", "versions"} <= names
    assert ("run", "start") in leaves() and ("settings", "init") in leaves()


def test_json_with_no_arguments_is_json_and_a_documented_exit():
    for leaf in leaves():
        if leaf in ACTS:
            continue
        cell = " ".join(leaf)
        code, out, err = run(["--json", *leaf])
        assert code in (0, 1, 2), f"{cell}: exit {code}"
        payload = _json(out, cell)
        assert err == "", f"{cell}: stderr {err[:200]!r}"
        if code:
            assert payload["ok"] is False and payload["error"], (cell, payload)
        if code == 2:
            _usage_is_ours(payload["usage"], cell)


def test_an_unknown_flag_is_exit_2_in_json():
    for leaf in leaves():
        cell = " ".join(leaf)
        code, out, err = run(["--json", *leaf, BOGUS])
        assert code == 2, f"{cell}: exit {code}"
        payload = _json(out, cell)
        assert err == "", f"{cell}: stderr {err[:200]!r}"
        _usage_is_ours(payload["usage"], cell)


def test_an_unknown_flag_without_json_is_exit_2_on_stderr():
    for leaf in leaves():
        cell = " ".join(leaf)
        code, out, err = run([*leaf, BOGUS])
        assert code == 2, f"{cell}: exit {code}"
        assert out == "", f"{cell}: stdout {out[:200]!r}"
        assert err.startswith("error: "), f"{cell}: {err[:200]!r}"
        assert f"usage: {shim.STEM}" in err, f"{cell}: {err[:300]!r}"


def test_an_unknown_subcommand_is_exit_2_in_json_at_every_depth():
    for path in {leaf[:depth] for leaf in leaves() for depth in range(len(leaf))}:
        cell = " ".join(path) or "<root>"
        code, out, err = run(["--json", *path, "no-such-command"])
        assert code == 2, f"{cell}: exit {code}"
        _usage_is_ours(_json(out, cell)["usage"], cell)
        assert err == "", cell


def test_help_answers_on_stdout_with_our_name():
    for leaf in leaves():
        cell = " ".join(leaf)
        code, out, err = run([*leaf, "--help"])
        assert code == 0, f"{cell}: exit {code}"
        assert out.startswith(f"usage: {shim.STEM}"), f"{cell}: {out[:80]!r}"
        assert err == "", cell


def test_json_after_the_verb_means_json():
    """``preflight --json`` is a caller asking for JSON (F9: it used to be
    refused as an unknown argument, in JSON). Every cell with the flag after
    the verb must answer exactly as with it before."""
    for leaf in leaves():
        cell = " ".join(leaf)
        before = run(["--json", *leaf, BOGUS])
        after = run([*leaf, "--json", BOGUS])
        assert before[0] == after[0], f"{cell}: exit {before[0]} vs {after[0]}"
        assert _json(before[1], cell)["error"] == _json(after[1], cell)["error"], cell


if __name__ == "__main__":
    run_module_tests(globals())
