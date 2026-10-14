"""The verbs that save the board, end to end: what they write, and what not.

Generic: each product names its runnable flow (``flows.RUNNABLE``), the
design it places (``flows.DESIGN``) and how many port markers its board may
carry (``flows.PORTS``). Every board a test leaves is read back by
``kicad-cli`` -- not this plugin's code -- and must export its gerbers.

- ``--dry-run`` leaves the board byte for byte as it was, mtime included;
- placing twice leaves one footprint, not two;
- KiCad's lock file refuses a write, ``--allow-open`` overrides it;
- a port marker drawn at any angle decodes back to that angle;
- writers running at once lose nothing: each one's marker is on the board,
  or that writer said why not (``round_of_writers``, run by a product whose
  board carries several ports).
"""

import math
import pathlib
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import flows  # noqa: E402
from bare_package import run_module_tests  # noqa: E402
from sandbox import Failed, Sandbox  # noqa: E402

FLOW, _STATE = flows.RUNNABLE


def _ready(state="knobs"):
    flow = flows.FLOWS[FLOW]
    return flow.run(until=state, sandbox=Sandbox.make(f"writers-{FLOW}", flow.board))


def _kicad_reads(board):
    """``kicad-cli`` exports the board's gerbers: KiCad itself can read it."""
    out = tempfile.mkdtemp(prefix="gerbers_")
    done = subprocess.run(
        ["kicad-cli", "pcb", "export", "gerbers", "-o", out, str(board)],
        capture_output=True,
        text=True,
    )
    if done.returncode or not any(pathlib.Path(out).iterdir()):
        raise Failed(f"kicad-cli could not export {board}: {done.stderr[-500:]}")


def kept(state, fn):
    sb = _ready(state)
    try:
        fn(sb)
        _kicad_reads(sb.board)
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


def _place(sb, *flags, expect=0):
    extra = {flag: True for flag in flags}
    return sb.cli("design", "place", design=flows.DESIGN, expect=expect, **extra)


def _middle(sb):
    """The middle of the board's outline, from the plugin's own answer."""
    said = sb.cli("port", expect=1)["error"]
    x0, y0, x1, y1 = (
        float(v) for v in re.findall(r"-?\d+\.?\d*", said.split("runs")[1])[:4]
    )
    return (x0 + x1) / 2, (y0 + y1) / 2


def _markers(sb):
    """``{port: (x, y, dir_x, dir_y)}`` as the port verb lists them."""
    said = sb.cli("port", expect=1)["error"]
    found = re.findall(
        r"port (\d+): \(([-\d.]+), ([-\d.]+)\) mm, pointing \(([-\d.e]+), ([-\d.e]+)\)",
        said,
    )
    return {int(n): tuple(float(v) for v in rest) for n, *rest in found}


def test_a_dry_run_writes_nothing():
    def check(sb):
        before = sb.board.read_bytes(), sb.board.stat().st_mtime_ns
        _place(sb, "dry_run")
        assert (sb.board.read_bytes(), sb.board.stat().st_mtime_ns) == before

    kept("knobs", check)


def test_placing_twice_leaves_one_footprint():
    def check(sb):
        first = _place(sb)
        _place(sb, expect=None)  # placed again over itself, or refused
        name = first["footprint"]
        text = sb.board.read_text(encoding="utf-8")
        count = len(
            re.findall(rf'^\s*\(footprint "(?:[^"]*:)?{re.escape(name)}"', text, re.M)
        )
        assert count == 1, f"{count} footprints called {name}"

    kept("knobs", check)


def test_kicads_lock_file_refuses_and_allow_open_overrides():
    def check(sb):
        lock = sb.board.with_name(f"~{sb.board.name}.lck")
        lock.write_text("{}")
        before = sb.board.read_bytes()
        refused = _place(sb, expect=1)
        assert "open" in refused["error"].lower(), refused
        assert sb.board.read_bytes() == before
        _place(sb, "allow_open")
        lock.unlink()

    kept("knobs", check)


def test_a_port_at_any_angle_decodes_to_that_angle():
    def check(sb):
        x, y = _middle(sb)
        for angle in (0, 90, 45, -30, 359.9, 137):
            a = math.radians(angle)
            toward = f"{x + 5 * math.cos(a):.4f},{y - 5 * math.sin(a):.4f}"
            sb.cli("port", port=1, at=f"{x},{y}", toward=toward)
            _px, _py, dx, dy = _markers(sb)[1]
            got = math.degrees(math.atan2(-dy, dx)) % 360  # listed in KiCad's y-down
            assert abs((got - angle + 180) % 360 - 180) < 0.5, (angle, got)

    kept("settings", check)


def round_of_writers(sb):
    """Every port written at once; each must be on the board, or refused."""
    x, y = _middle(sb)
    shim = sb._find_shim()
    procs = []
    for n in range(1, flows.PORTS + 1):
        at = f"{x - 20 + 10 * n},{y}"
        argv = [
            str(shim),
            "--json",
            "port",
            "--board",
            str(sb.board),
            "--port",
            str(n),
            "--at",
            at,
            "--toward",
            f"{x - 20 + 10 * n},{y - 5}",
        ]
        procs.append(
            (
                n,
                subprocess.Popen(argv, env=sb.env(), stdout=subprocess.PIPE, text=True),
            )
        )
    refused = {}
    for n, proc in procs:
        out, _ = proc.communicate(timeout=120)
        if proc.returncode:
            refused[n] = out
    kept = _markers(sb)
    lost = [n for n in range(1, flows.PORTS + 1) if n not in kept and n not in refused]
    assert not lost, f"ports {lost} were written, said so, and are not on the board"


if __name__ == "__main__":
    run_module_tests(globals())
