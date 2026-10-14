"""Run a GUI scenario in real KiCad, on the virtual screen, in a sandbox.

    result = gui.run(sandbox, "<file>.py:<function>", timeout=300)

The scenario runs inside pcbnew (kicad_driver.py, copied into the sandbox's
plugin folder); this side launches pcbnew on the sandbox's board with the
environment that has to be exactly so, waits for the driver's result file,
and then kills KiCad -- SIGKILL to the whole process group, solvers included
(a SIGTERM is the solver's graceful stop, which keeps writing).

The sandbox's own gotchas (docs/e2e-tests.md): ``PYTHONHOME=/usr`` on the
pcbnew process only (without it the plugin's ctypes import segfaults KiCad);
``PYTHONFAULTHANDLER=1`` so a crash leaves a stack; the display is
``EMKIT_E2E_DISPLAY`` (``:99`` here). One scenario at a time per display.
"""

import json
import os
import pathlib
import shutil
import signal
import subprocess
import time

from bare_package import PRODUCT, skip
from sandbox import Failed

HERE = pathlib.Path(__file__).resolve().parent
DISPLAY = os.environ.get("EMKIT_E2E_DISPLAY", ":99")


def _needs_a_screen():
    if not shutil.which("pcbnew"):
        skip("no pcbnew executable (KiCad) on PATH")
    done = (
        subprocess.run(
            ["xdpyinfo"], env=dict(os.environ, DISPLAY=DISPLAY), capture_output=True
        )
        if shutil.which("xdpyinfo")
        else None
    )
    if done is not None and done.returncode:
        skip(f"no X display at {DISPLAY} (set EMKIT_E2E_DISPLAY)")


def launch(sb, scenario, **extra_env):
    """Start pcbnew on ``sb``'s board running ``scenario``; ``(process,
    result file, stderr file, stamp)``. The caller waits and kills -- or, for
    a dogfood session, leaves KiCad up for a person."""
    _needs_a_screen()
    shutil.copyfile(HERE / "kicad_driver.py", sb.plugin_dir / "emkit_e2e_driver.py")
    stamp = time.strftime("%H%M%S")
    result = sb.artifacts / f"gui-{stamp}.json"
    stderr = open(sb.artifacts / f"gui-{stamp}.stderr", "w")
    env = sb.env(
        DISPLAY=DISPLAY,
        PYTHONHOME="/usr",
        PYTHONFAULTHANDLER="1",
        EMKIT_E2E_SCENARIO=scenario,
        EMKIT_E2E_RESULT=str(result),
        EMKIT_E2E_PACKAGE=PRODUCT.PACKAGE,
        EMKIT_E2E_SHIM=str(sb._find_shim()),
        **extra_env,
    )
    proc = subprocess.Popen(
        ["pcbnew", str(sb.board)],
        env=env,
        cwd=sb.project,
        stdout=stderr,
        stderr=stderr,
        start_new_session=True,
    )
    return proc, result, stderr, stamp


def run(sb, scenario, timeout=300):
    """Run ``scenario`` (``"<path>:<function>"``) against ``sb``'s board in
    pcbnew; the driver's result dict. Raises :class:`Failed` with the
    driver's traceback, a screenshot and KiCad's stderr in the artifacts."""
    proc, result, stderr, stamp = launch(sb, scenario)
    deadline = time.time() + timeout
    try:
        while not result.exists():
            if proc.poll() is not None:
                raise Failed(
                    f"pcbnew exited {proc.returncode} before the scenario ended"
                )
            if time.time() > deadline:
                raise Failed(f"the scenario ran past {timeout} s")
            time.sleep(0.5)
        time.sleep(0.2)  # the driver's write, finished
        outcome = json.loads(result.read_text(encoding="utf-8"))
    except BaseException:
        _screenshot(sb, stamp)
        raise
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        stderr.close()
    if not outcome.get("ok"):
        _screenshot(sb, stamp)
        trace = "\n  ".join(outcome.get("trace", []))
        raise Failed(f"{outcome.get('error')}\nsteps:\n  {trace}")
    return outcome


def _screenshot(sb, stamp):
    if shutil.which("import"):
        subprocess.run(
            ["import", "-window", "root", str(sb.artifacts / f"gui-{stamp}.png")],
            env=dict(os.environ, DISPLAY=DISPLAY),
            capture_output=True,
        )
