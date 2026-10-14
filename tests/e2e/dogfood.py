"""A dogfood session made about the product, not the mechanics (plan K1-K8).

    python3 tests/e2e/dogfood.py list                      the missions
    python3 tests/e2e/dogfood.py start <mission>           build it, open it, brief
    python3 tests/e2e/dogfood.py ui <sandbox> <command>    drive the window by name
    python3 tests/e2e/dogfood.py report <sandbox>          draft the review
    python3 tests/e2e/dogfood.py replay <sandbox> [--until N]   its commands, again
    python3 tests/e2e/dogfood.py promote <sandbox> --steps A-B --id F14

(``make dogfood MISSION=…``, ``make dogfood-ui SANDBOX=… CMD='…'``,
``make dogfood-report SANDBOX=…`` in the shipped Makefile.)

**Start** builds the mission's sandbox (a product flow stopped at a state,
tests/e2e/sandbox.py), puts a recording shortcut first on the sandbox's
``PATH`` -- every command a person types is appended to
``artifacts/session.jsonl`` with its exit and output -- and, for a window
mission, opens KiCad on the virtual screen with the plugin's window up,
recording what is clicked and typed (``EMKIT_TRACE``, gui/trace.py) and
answering ``ui`` commands (scenarios.serve). Then it prints the brief.

A mission that starts after a solve reads the solved state from a cache
(``~/.cache/emkit-sandbox``) keyed by the board, the form, the solver and the
flow -- so any change misses it. Only this command reads the cache; the e2e
suite always solves fresh.

**Report** drafts ``<mission>-review.md`` in the house shape of the reviews
in docs/: the versions, the session numbered from the recordings, a row per
run measured, and the headings a reviewer fills in. **Replay** re-runs the
recorded commands on a fresh sandbox (the repro attached to a finding);
**promote** turns a stretch of them into a regression test.
"""

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import flows  # noqa: E402
from bare_package import PRODUCT  # noqa: E402
from sandbox import Sandbox  # noqa: E402

CACHE = pathlib.Path(os.environ.get("EMKIT_SANDBOX_CACHE", "~/.cache/emkit-sandbox"))
CACHE = CACHE.expanduser()
# States reached by a solve: worth a cache, since a mission should not open
# with minutes of waiting for something an earlier session already did.
SOLVED = {"solved", "judged"}

# The recording shortcut: first on the sandbox PATH, in front of the real one.
_RECORDER = """#!{python}
import json, subprocess, sys, time
started = time.time()
done = subprocess.run([{real!r}, *sys.argv[1:]], capture_output=True, text=True)
sys.stdout.write(done.stdout)
sys.stderr.write(done.stderr)
with open({log!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"t": started, "argv": sys.argv[1:], "exit": done.returncode,
        "seconds": round(time.time() - started, 3), "stdout": done.stdout,
        "stderr": done.stderr, "by": "person"}}) + "\\n")
sys.exit(done.returncode)
"""


# --------------------------------------------------------------------------- #
# start
# --------------------------------------------------------------------------- #
def start(name):
    mission = flows.MISSIONS[name]
    flow = flows.FLOWS[mission["flow"]]
    until = mission["until"]
    sb = Sandbox.make(f"dogfood-{name}", flow.board)
    if not mission.get("fresh"):
        key = _key(sb, flow, until)  # of the board as the flow starts it
        if until in SOLVED and _restore(sb, key):
            sb.state = until
        else:
            flow.run(until, check=False, sandbox=sb)
            if until in SOLVED:
                _store(sb, key)
    shim = _record(sb)
    (sb.artifacts / "mission.json").write_text(
        json.dumps(dict(mission, name=name, sandbox=str(sb.root)), indent=1)
    )
    if mission["gui"]:
        import gui

        gui.launch(
            sb,
            f"{HERE / 'scenarios.py'}:serve",
            EMKIT_TRACE=str(sb.artifacts / "window.jsonl"),
        )
    brief = _brief(name, mission, sb, shim)
    (sb.artifacts / "brief.md").write_text(brief, encoding="utf-8")
    print(brief)
    return sb


def _record(sb):
    """The recording shortcut in ``home/bin``; its path."""
    real = sb._find_shim()
    bindir = sb.home / "bin"
    bindir.mkdir(exist_ok=True)
    shim = bindir / real.name
    shim.write_text(
        _RECORDER.format(
            python=sys.executable,
            real=str(real),
            log=str(sb.artifacts / "session.jsonl"),
        )
    )
    shim.chmod(0o755)
    return shim


def _brief(name, mission, sb, shim):
    tool = f"python3 {HERE / 'dogfood.py'}"
    rel = (
        "the window is open on :99 (view it with `crews -gui`)"
        if mission["gui"]
        else "no window"
    )
    return "\n".join(
        [
            f"# Dogfood: {name}",
            "",
            f"**Goal.** {mission['goal']}",
            f"**Done when.** {mission['done']}",
            f"**Budget.** {mission['minutes']} minutes. Starting state: "
            f"`{sb.state or 'a fresh board'}`; {rel}.",
            "",
            "Everything is recorded: commands through the shortcut below go to",
            f"`{sb.artifacts / 'session.jsonl'}`, the window to `window.jsonl`.",
            "",
            "```",
            f"export HOME={sb.home} PATH={shim.parent}:$PATH",
            f"{shim.name} guide",
            f"{shim.name} --json preflight --board {sb.board}",
            f"{tool} ui {sb.root} 'buttons'          # the window, by name",
            f"{tool} ui {sb.root} 'shot after-place'",
            f"{tool} report {sb.root}                 # the review, drafted",
            "```",
            "",
            "Pixels and the real mouse are still the tool for the wheel, focus and",
            "layout: `xdotool` on DISPLAY=:99.",
        ]
    )


# --------------------------------------------------------------------------- #
# the solved-state cache (K8)
# --------------------------------------------------------------------------- #
def _key(sb, flow, until):
    """What a solved state depends on: the flow and its stop, the board it
    starts from, and the solver -- any change, and the cache misses."""
    digest = hashlib.sha256(f"{flow.name}:{until}".encode())
    digest.update(sb.board.read_bytes())
    for solver in sorted(sb.plugin_dir.glob("*/binaries/*")):
        digest.update(solver.read_bytes())
    return digest.hexdigest()[:24]


def _store(sb, key):
    CACHE.mkdir(parents=True, exist_ok=True)
    (sb.project / ".sandbox-root").write_text(str(sb.root))
    with tarfile.open(CACHE / f"{key}.tar", "w") as tar:
        tar.add(sb.project, arcname="project")


def _restore(sb, key):
    """The cached project in place of ``sb``'s, every path in its text files
    that named the sandbox it was made in renamed to this one."""
    cached = CACHE / f"{key}.tar"
    if not cached.exists():
        return False
    shutil.rmtree(sb.project)
    with tarfile.open(cached) as tar:
        tar.extractall(sb.root, filter="data")
    old = (sb.project / ".sandbox-root").read_text().strip()
    for path in sb.project.rglob("*"):
        if path.suffix in (".json", ".yaml", ".js", ".log", ".txt") and path.is_file():
            text = path.read_text(encoding="utf-8", errors="ignore")
            if old in text:
                path.write_text(text.replace(old, str(sb.root)), encoding="utf-8")
    return True


# --------------------------------------------------------------------------- #
# ui (K4)
# --------------------------------------------------------------------------- #
def ui(root, command, timeout=60):
    """Send one command to the window of the session at ``root``; its answer."""
    artifacts = pathlib.Path(root) / "artifacts"
    commands, answers = artifacts / "ui-commands", artifacts / "ui-answers"
    if not commands.exists():
        raise SystemExit(
            "no window is serving this sandbox (a GUI mission's start opens one)"
        )
    sent = len(commands.read_text(encoding="utf-8").splitlines()) + 1
    with open(commands, "a", encoding="utf-8") as handle:
        handle.write(command.strip() + "\n")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if answers.exists():
            for line in answers.read_text(encoding="utf-8").splitlines():
                answer = json.loads(line)
                if answer["n"] == sent:
                    return answer
        time.sleep(0.2)
    raise SystemExit(f"the window did not answer {command!r} in {timeout} s")


# --------------------------------------------------------------------------- #
# report (K5)
# --------------------------------------------------------------------------- #
def _jsonl(path):
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def report(root):
    root = pathlib.Path(root)
    artifacts = root / "artifacts"
    mission = json.loads((artifacts / "mission.json").read_text())
    shim = next((root / "home").glob(".config/*/*-agent"))
    env = dict(os.environ, HOME=str(root / "home"))
    versions = json.loads(
        subprocess.run(
            [str(shim), "--json", "versions"], capture_output=True, text=True, env=env
        ).stdout
    )["versions"]
    events = [dict(e, source="cli") for e in _jsonl(artifacts / "session.jsonl")]
    events += [dict(e, source="window") for e in _jsonl(artifacts / "window.jsonl")]
    events.sort(key=lambda e: e["t"])
    lines = [
        f"# {PRODUCT.NAME}: {mission['name']} dogfood review",
        "",
        f"Mission: {mission['goal']} Done when: {mission['done']}",
        "",
        "| | |",
        "|---|---|",
        f"| date | {time.strftime('%Y-%m-%d')} |",
        *[f"| {row['label']} | {row['value']} |" for row in versions],
        "",
        "## The session",
        "",
    ]
    for n, event in enumerate(events, start=1):
        if event["source"] == "cli":
            argv, took = " ".join(event["argv"]), event["seconds"]
            who = "" if event.get("by") == "person" else " (setting up the mission)"
            lines.append(f"{n}. `{argv}` → exit {event['exit']} ({took} s){who}")
        else:
            what = event["name"] or event["label"]
            did = f"{event['kind']} {what} = {event['value']!r}"
            lines.append(f"{n}. window, {event['page']}: {did}")
    shots = sorted(artifacts.glob("shot-*.png"))
    lines += [f"![{p.stem}]({p})" for p in shots]
    lines += [
        "",
        "## What was measured",
        "",
        "| job | state | verdict | wall clock |",
        "|---|---|---|---|",
    ]
    for job in sorted((root / "project" / "simulation").glob("*results/*/job.json")):
        record = json.loads(job.read_text())
        verdicts = job.parent / "run_verdicts.js"
        verdict = "judged" if verdicts.exists() else "—"
        took = record.get("elapsed_s", "")
        lines.append(f"| {record['id']} | {record['state']} | {verdict} | {took} s |")
    lines += [
        "",
        *[
            f"## {h}\n\n_…_\n"
            for h in (
                "Likely bugs",
                "Gaps",
                "Confusions and wording",
                "What worked",
                "Suggested order",
            )
        ],
        "## Running this again",
        "",
        f"    make dogfood MISSION={mission['name']}",
        f"    python3 tests/e2e/dogfood.py replay {root}",
        "",
    ]
    out = artifacts / f"{mission['name']}-review.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


# --------------------------------------------------------------------------- #
# replay / promote (K6)
# --------------------------------------------------------------------------- #
def _commands(root):
    """The commands a person typed in a session, with its sandbox's paths as
    placeholders: ``(argv, exit)`` each."""
    root = str(pathlib.Path(root))
    return [
        ([word.replace(root, "{sandbox}") for word in e["argv"]], e["exit"])
        for e in _jsonl(pathlib.Path(root) / "artifacts" / "session.jsonl")
        if e.get("by") == "person"  # the setup is the mission's, built anew
    ]


def replay(root, until=None):
    """The session's commands again, on a fresh sandbox of the same mission;
    a list of where an exit differs from the recording."""
    mission = json.loads(
        (pathlib.Path(root) / "artifacts" / "mission.json").read_text()
    )
    flow = flows.FLOWS[mission["flow"]]
    sb = Sandbox.make(f"replay-{mission['name']}", flow.board)
    if not mission.get("fresh"):
        flow.run(mission["until"], check=False, sandbox=sb)
    shim = sb._find_shim()
    differs = []
    for n, (argv, recorded) in enumerate(_commands(root)[:until], start=1):
        words = [w.replace("{sandbox}", str(sb.root)) for w in argv]
        done = subprocess.run(
            [str(shim), *words], capture_output=True, text=True, env=sb.env()
        )
        if done.returncode != recorded:
            differs.append((n, " ".join(argv), recorded, done.returncode))
    print(sb.describe())
    return differs


def promote(root, steps, finding):
    """A regression test from steps ``A-B`` of a session: those commands, in
    order, on the mission's state -- with the assertion left for the
    reviewer to state."""
    mission = json.loads(
        (pathlib.Path(root) / "artifacts" / "mission.json").read_text()
    )
    first, _, last = steps.partition("-")
    chosen = _commands(root)[int(first) - 1 : int(last or first)]
    body = "\n".join(
        f"    _again(sb, {[w for w in argv if w != '--json']!r}, expect={code})"
        for argv, code in chosen
    )
    title = f"Regression for {finding}: steps {steps} of the {mission['name']} session."
    text = f'''"""{title}"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import flows  # noqa: E402
from bare_package import run_module_tests  # noqa: E402


def _again(sb, argv, expect):
    words = [w.replace("{{sandbox}}", str(sb.root)) for w in argv]
    return sb.cli(*words, board=False, expect=expect)


def test_{finding.lower()}():
    sb = flows.FLOWS[{mission["flow"]!r}].run({mission["until"]!r})
{body}
    raise AssertionError("state what {finding} broke, then delete this line")


if __name__ == "__main__":
    run_module_tests(globals())
'''
    out = HERE / f"e2e_regress_{finding}.py"
    out.write_text(text, encoding="utf-8")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="verb", required=True)
    sub.add_parser("list")
    sub.add_parser("start").add_argument("mission")
    p = sub.add_parser("ui")
    p.add_argument("sandbox")
    p.add_argument("command")
    sub.add_parser("report").add_argument("sandbox")
    p = sub.add_parser("replay")
    p.add_argument("sandbox")
    p.add_argument("--until", type=int)
    p = sub.add_parser("promote")
    p.add_argument("sandbox")
    p.add_argument("--steps", required=True)
    p.add_argument("--id", required=True)
    args = parser.parse_args(argv)
    if args.verb == "list":
        for name, m in flows.MISSIONS.items():
            where = "window" if m["gui"] else "shell"
            print(f"{name:16} {where:6} {m['minutes']:3} min  {m['goal']}")
    elif args.verb == "start":
        start(args.mission)
    elif args.verb == "ui":
        print(json.dumps(ui(args.sandbox, args.command), indent=1, ensure_ascii=False))
    elif args.verb == "report":
        print(report(args.sandbox))
    elif args.verb == "replay":
        for row in replay(args.sandbox, args.until):
            print("differs: step {} `{}`: exit {} then, {} now".format(*row))
    elif args.verb == "promote":
        print(promote(args.sandbox, args.steps, args.id))
    return 0


if __name__ == "__main__":
    sys.exit(main())
