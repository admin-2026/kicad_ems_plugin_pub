"""A throwaway user with this product installed, and the flows that drive it.

A **sandbox** is a directory outside the checkout holding a whole fake user:

    <sandbox>/home/         HOME for every process: the install, the shortcut
    <sandbox>/project/      a copy of a fixture board, and what the steps wrote
    <sandbox>/artifacts/    session.jsonl (every command, its exit and output)

The product gets there through ``tools/install.py`` -- the same ``install``
and ``install-cli`` the shipped Makefile runs -- with ``HOME`` pointed at the
sandbox, so what is tested is the install: the launcher's re-exec, the copied
solver, the shortcut. Nothing touches the real user's KiCad.

A **flow** is a product's list of ``(state, step)`` pairs, a step a function
of the sandbox (``plugins/<name>/tests/e2e/flows.py``). An e2e test runs a
flow to its end; a **fixture** is the same flow stopped at a named state:

    python3 tests/e2e/sandbox.py <flow> --until <state>     (make sandbox)
    python3 tests/e2e/sandbox.py --list

A failed test keeps its sandbox (``KEEP=always`` keeps every one), and prints
the cheat sheet that says how to drive it -- every failure is a reproduction.

Design: docs/e2e-tests.md. Plain subprocesses only: the test process needs no
pcbnew, the installed shortcut runs KiCad's own Python.
"""

import argparse
import datetime
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
TESTS = HERE.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(HERE))

from bare_package import PRODUCT, ROOT, load, skip  # noqa: E402
from kicad_board import BOARDS  # noqa: E402

# The interpreter the shortcut bakes in: KiCad's, the one with pcbnew.
KICAD_PYTHON = os.environ.get("KICAD_PYTHON", "/usr/bin/python3")
BASE = pathlib.Path(os.environ.get("EMKIT_E2E_DIR", "/tmp/emkit-sandbox"))
KICAD_VER = "9.0"


def _needs_kicad():
    """Skip, with the reason, on a machine that cannot run a sandbox at all."""
    done = subprocess.run(
        [KICAD_PYTHON, "-c", "import pcbnew"], capture_output=True, text=True
    )
    if done.returncode:
        skip(f"no pcbnew under {KICAD_PYTHON} (set KICAD_PYTHON)")


class Failed(AssertionError):
    """A step's expectation did not hold."""


class Sandbox:
    def __init__(self, root, board_name):
        self.root = pathlib.Path(root)
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.artifacts = self.root / "artifacts"
        self.board = self.project / f"{board_name}.kicad_pcb"
        self.state = None

    # -- making one ---------------------------------------------------------
    @classmethod
    def make(cls, name, board="blank_2layer"):
        _needs_kicad()
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        sb = cls(BASE / f"{name}-{stamp}", board)
        for folder in (sb.home, sb.project, sb.artifacts):
            folder.mkdir(parents=True)
        shutil.copyfile(BOARDS / f"{board}.kicad_pcb", sb.board)
        # An empty library table each, or KiCad's first start sits on a modal
        # dialog asking where they are.
        config = sb.home / ".config" / "kicad" / KICAD_VER
        config.mkdir(parents=True)
        for table in ("fp-lib-table", "sym-lib-table"):
            (config / table).write_text(f"({table.replace('-', '_')}\n)\n")
        # ...and a settings file, or KiCad 9's first start asks where to
        # import settings from ("Configure KiCad Settings Path").
        (config / "kicad_common.json").write_text("{}\n")
        sb._install()
        return sb

    def env(self, **extra):
        env = {
            k: v for k, v in os.environ.items() if not k.startswith(("XDG_", "PYTHON"))
        }
        env.update(HOME=str(self.home), **extra)
        return env

    @property
    def plugin_dir(self):
        return self.home / ".local/share/kicad" / KICAD_VER / "scripting/plugins"

    def _install(self):
        installer = ROOT / "tools" / "install.py"
        for python, verb in (
            (sys.executable, "install"),
            (KICAD_PYTHON, "install-cli"),
        ):
            done = subprocess.run(
                [python, str(installer), verb, "--plugin-dir", str(self.plugin_dir)],
                env=self.env(),
                capture_output=True,
                text=True,
            )
            (self.artifacts / f"{verb}.log").write_text(done.stdout + done.stderr)
            if done.returncode:
                raise Failed(f"{verb} failed:\n{done.stdout}{done.stderr}")

    def _find_shim(self):
        found = sorted(self.home.glob(f".config/*/{PRODUCT.NAME_KEY}-agent"))
        if not found:
            raise Failed(f"install-cli wrote no shortcut under {self.home}/.config")
        return found[0]

    # -- driving one ----------------------------------------------------------
    def cli(self, *words, expect=0, timeout=600, **flags):
        """One command through the installed shortcut, as a subprocess, with
        ``--json``: the payload. ``board=True`` (the default for every verb
        but guide/versions) adds ``--board <the sandbox board>``.

        ``expect`` is the exit code it must answer with (None: any)."""
        argv = [str(self._find_shim()), "--json", *words]
        if flags.pop("board", True) and words and words[0] not in ("guide", "versions"):
            argv += ["--board", str(self.board)]
        for name, value in flags.items():
            argv += ["--" + name.replace("_", "-")]
            if value is not True:
                argv.append(str(value))
        started = time.time()
        done = subprocess.run(
            argv,
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=self.project,
        )
        record = {
            "t": started,
            "argv": argv[1:],
            "exit": done.returncode,
            "seconds": round(time.time() - started, 3),
            "stdout": done.stdout,
            "stderr": done.stderr,
        }
        with open(self.artifacts / "session.jsonl", "a", encoding="utf-8") as log:
            log.write(json.dumps(record) + "\n")
        try:
            payload = json.loads(done.stdout)
        except ValueError:
            why = f"{' '.join(words)}: stdout is not JSON: {done.stdout[:500]}"
            raise Failed(why) from None
        if expect is not None and done.returncode != expect:
            raise Failed(
                f"{' '.join(words)}: exit {done.returncode}, wanted {expect}: "
                f"{payload.get('error', payload)}"
            )
        return payload

    @property
    def settings(self):
        """The board's own settings file (its name is the product's:
        ``workfiles.SETTINGS``)."""
        return self.project / "simulation" / load("emkit.workfiles").SETTINGS

    def edit_settings(self, **lines):
        """Set ``key: value`` lines in the board's settings file, the way a
        caller with a text editor would: a line rewritten in place, or added."""
        text = self.settings.read_text(encoding="utf-8").splitlines()
        for key, value in lines.items():
            key = key.replace("__", ".")
            new = f"{key}: {value}"
            hits = [i for i, line in enumerate(text) if line.split(":", 1)[0] == key]
            if hits:
                text[hits[0]] = new
            else:
                text.append(new)
        self.settings.write_text("\n".join(text) + "\n", encoding="utf-8")

    def wait(self, job, timeout=600, poll=2.0):
        """Until ``job`` is not running; its last status."""
        deadline = time.time() + timeout
        while True:
            answer = self.cli("run", "status", job=job)
            status = next(j for j in answer["jobs"] if j["id"] == job)
            if status["state"] != "running":
                return status
            if time.time() > deadline:
                self.cli("run", "stop", job=job, expect=None)
                raise Failed(f"job {job} still running after {timeout} s")
            time.sleep(poll)

    # -- reading one ------------------------------------------------------------
    def describe(self):
        shim = self._find_shim() if self.home.exists() else "<not installed>"
        return "\n".join(
            [
                f"sandbox  {self.root}",
                f"board    {self.board}    (state: {self.state})",
                f"cli      HOME={self.home} {shim} --json preflight"
                f" --board {self.board}",
                f"gui      HOME={self.home} PYTHONHOME=/usr DISPLAY=:99"
                f" pcbnew {self.board}",
                f"log      {self.artifacts / 'session.jsonl'}",
            ]
        )

    def remove(self):
        shutil.rmtree(self.root, ignore_errors=True)


# --------------------------------------------------------------------------- #
# flows
# --------------------------------------------------------------------------- #
def flows():
    """The product's flows: ``{name: Flow}`` (tests/e2e/flows.py)."""
    import flows as product_flows

    return product_flows.FLOWS


class Flow:
    """A board to start from and ``(state, step)`` pairs. A step is
    ``step(sandbox, check)``: ``check`` False while building a fixture, so a
    fixture of a state a test fails at can still be built and looked at."""

    def __init__(self, name, board, steps):
        self.name, self.board, self.steps = name, board, list(steps)

    def states(self):
        return [state for state, _step in self.steps]

    def run(self, until=None, check=True, sandbox=None):
        if until is not None and until not in self.states():
            raise SystemExit(f"{self.name} has no state {until!r}: {self.states()}")
        sb = sandbox or Sandbox.make(self.name, self.board)
        for state, step in self.steps:
            step(sb, check)
            sb.state = state
            if state == until:
                break
        return sb


# --------------------------------------------------------------------------- #
# the steps flows are written in
# --------------------------------------------------------------------------- #
def cli(*words, then=None, expect=0, **flags):
    """A step: one command. ``then(payload, sandbox)`` is the assertion, run
    only when checking; the payload is kept as ``sandbox.last``."""

    def step(sb, check):
        sb.last = sb.cli(*words, expect=expect if check else None, **flags)
        if check and then is not None:
            then(sb.last, sb)

    step.__name__ = " ".join(words)
    return step


def settings(**lines):
    """A step: lines of the board's settings file set as a caller would."""

    def step(sb, _check):
        sb.edit_settings(**lines)

    return step


def pasted(*words, **flags):
    """A step: a command that refuses with ``key: value`` lines to paste --
    pasted in, and the command asked again. What a caller with no window does
    with a refusal that prints its fix; the step fails if pasting does not
    make the command go."""

    def step(sb, check):
        answer = sb.cli(*words, expect=None, **flags)
        if answer.get("ok") is False:
            from hostile import pasted_lines

            lines = pasted_lines(answer["error"])
            if not lines:
                raise Failed(
                    f"{' '.join(words)} refused with nothing to paste: {answer}"
                )
            sb.edit_settings(**lines)
            answer = sb.cli(*words, expect=0 if check else None, **flags)
        sb.last = answer

    return step


def run(then=None, timeout=600, **flags):
    """A step: ``run start`` (flags as given), then wait for the job; its
    final status must be ``done``. ``then(status, sandbox)`` asserts more."""

    def step(sb, check):
        started = sb.cli("run", "start", expect=0 if check else None, **flags)
        if "job" not in started:
            sb.last = started
            return
        status = sb.wait(started["job"], timeout)
        sb.last = status
        if check and status.get("state") != "done":
            log = sb.cli("run", "log", job=started["job"], expect=None)
            raise Failed(f"job ended {status.get('state')}: {str(log)[-2000:]}")
        if check and then is not None:
            then(status, sb)

    return step


def run_test(flow, until=None):
    """A flow as a test: run it, keep the sandbox when it fails (or always,
    under ``KEEP=always``), print the cheat sheet for a kept one."""
    sb = Sandbox.make(flow.name, flow.board)
    try:
        flow.run(until, sandbox=sb)
    except BaseException:
        print(f"\nfailed at the step after {sb.state!r}; kept:\n{sb.describe()}")
        raise
    if os.environ.get("KEEP") == "always":
        print(sb.describe())
    else:
        sb.remove()
    return sb


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build a sandbox fixture.")
    parser.add_argument("flow", nargs="?")
    parser.add_argument("--until", help="the state to stop at (default: the end)")
    parser.add_argument("--list", action="store_true", help="every flow and its states")
    args = parser.parse_args(argv)
    found = flows()
    if args.list or not args.flow:
        for name, flow in found.items():
            print(f"{name:14} {' → '.join(flow.states())}")
        return 0
    if args.flow not in found:
        raise SystemExit(f"no flow {args.flow!r}; there are: {', '.join(found)}")
    sb = found[args.flow].run(args.until, check=False)
    print(sb.describe())
    return 0


if __name__ == "__main__":
    sys.exit(main())
