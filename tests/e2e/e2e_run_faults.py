"""A run's life cycle when things go wrong, through the installed command line.

Generic: each product names the flow whose board is ready to run
(``flows.RUNNABLE``), and every test here starts from that state. The run is
lengthened (a fixed 40 ns instead of the ring-down) where a test needs it to
be still going while it is poked at.

- ``run log --since`` chunks are the whole log, nothing lost or doubled;
- ``sample`` leaves the run going; ``stop`` ends it with a report, twice is
  a clear answer, and so is stopping a run that is over;
- a worker killed with SIGKILL is reported as such, and its claim on the
  board goes with it;
- a stale claim from a dead process neither blocks nor lingers;
- a solver that is missing is refused before anything is started;
- an id that is not one is refused as malformed, not as "no such run";
- a cell scan ends done with no report, and ``results cells`` reads it;
- two runs at once both finish, each in its own folder, each told of the
  other.
"""

import json
import os
import pathlib
import signal
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import flows  # noqa: E402
from bare_package import run_module_tests  # noqa: E402
from sandbox import Failed, Sandbox  # noqa: E402

FLOW, STATE = flows.RUNNABLE
LONG = {"time_auto": "false", "time": "40"}


def _ready(**lines):
    """A fresh sandbox at the runnable state, its form edited by ``lines``."""
    flow = flows.FLOWS[FLOW]
    sb = flow.run(until=STATE, sandbox=Sandbox.make(f"faults-{FLOW}", flow.board))
    if lines:
        sb.edit_settings(**lines)
    return sb


def _started(sb, **flags):
    return sb.cli("run", "start", **flags)["job"]


def _running(sb, job, timeout=60):
    """Until the solver of ``job`` is stepping (past the mesh)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = _status(sb, job)
        if status["state"] != "running" or status.get("phase") == "solve":
            return status
        time.sleep(0.5)
    raise Failed(f"{job} never reached its solve")


def _status(sb, job):
    answer = sb.cli("run", "status", job=job)
    return next(j for j in answer["jobs"] if j["id"] == job)


def _kept(fn):
    """Run ``fn(sb)`` on a fresh sandbox; remove it on success."""
    sb = _ready(**LONG)
    try:
        fn(sb)
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


def test_log_chunks_are_the_whole_log():
    def check(sb):
        job = _started(sb)
        chunks, since = [], 0
        while True:
            state = _status(sb, job)["state"]
            part = sb.cli("run", "log", job=job, since=since)
            chunks += part["lines"]
            since = part.get("next", since + len(part["lines"]))
            if state != "running":
                break
            time.sleep(1)
        part = sb.cli("run", "log", job=job, since=since)
        chunks += part["lines"]
        whole = sb.cli("run", "log", job=job)["lines"]
        assert chunks == whole, (len(chunks), len(whole))

    sb = _ready()
    try:
        check(sb)
    finally:
        sb.remove()


def test_sample_keeps_it_going_and_stop_ends_it_with_a_report():
    def check(sb):
        job = _started(sb)
        _running(sb, job)
        sample = sb.cli("run", "sample", job=job)
        assert sample["posted"], sample
        time.sleep(3)
        assert _status(sb, job)["state"] == "running"
        stop = sb.cli("run", "stop", job=job)
        assert stop["posted"], stop
        again = sb.cli("run", "stop", job=job, expect=None)  # twice: an answer
        assert isinstance(again, dict)
        status = sb.wait(job, timeout=120)
        assert status["state"] == "stopped", status
        shown = sb.cli("results", "show", job=job)
        assert shown["run"]["stop"] == "interrupted", shown["run"]
        over = sb.cli("run", "stop", job=job, expect=1)  # on a run that is over
        assert job in over["error"] or "running" in over["error"], over

    _kept(check)


def test_a_killed_worker_is_reported_and_lets_go_of_the_board():
    def check(sb):
        job = _started(sb)
        status = _running(sb, job)
        os.kill(status["pid"], signal.SIGKILL)
        deadline = time.time() + 30
        while _status(sb, job)["state"] == "running":
            if time.time() > deadline:
                raise Failed("a killed worker is still reported as running")
            time.sleep(1)
        assert _status(sb, job)["state"] in ("lost", "failed")
        # the solver it ran must not outlive it unnoticed: the next run starts
        # without being told something is still going on this board
        nxt = sb.cli("run", "start", grid_only=True)
        assert not nxt["also_running"], nxt["also_running"]
        sb.wait(nxt["job"], timeout=120)

    _kept(check)


def test_a_stale_claim_neither_blocks_nor_lingers():
    def check(sb):
        claims = sb.project / "simulation" / "running"
        claims.mkdir(parents=True, exist_ok=True)
        stale = claims / "999999-stale.json"
        stale.write_text(json.dumps({"pid": 999999, "label": "a ghost", "started": 0}))
        started = sb.cli("run", "start", grid_only=True)
        assert not started["also_running"], started["also_running"]
        sb.wait(started["job"], timeout=120)
        assert not stale.exists(), "the dead process's claim is still there"

    _kept(check)


def test_a_missing_solver_is_refused_before_anything_starts():
    def check(sb):
        binaries = list(sb.plugin_dir.glob("*/binaries/*"))
        assert binaries, sb.plugin_dir
        for path in binaries:
            path.unlink()
        refused = sb.cli("run", "start", expect=1)
        assert "simulator binary" in refused["error"].lower(), refused
        assert not (sb.project / "simulation" / "results").exists() or not any(
            (sb.project / "simulation").glob("*results/*/job.json")
        ), "a job was written for a run that could not start"

    _kept(check)


def test_an_id_that_is_not_one_is_refused_as_such():
    def check(sb):
        for bad in ("../../etc", "20261007", "latest; rm -rf /"):
            said = sb.cli("run", "status", job=bad, expect=2)
            assert "not a job id" in said["error"], (bad, said["error"])

    _kept(check)


def test_a_grid_only_run_has_no_report_and_says_so():
    def check(sb):
        job = _started(sb, grid_only=True)
        sb.wait(job, timeout=120)
        said = sb.cli("results", "show", job=job, expect=1)
        assert "grid-only" in said["error"], said

    _kept(check)


def test_a_cell_scan_solves_nothing_and_results_cells_reads_it():
    # Solver 1.67.0+; only the aarch64 builds carry 1.68.0 so far
    # (docs/cell-size-slider.md), so elsewhere this is an older solver's
    # refusal of the flag rather than a plugin failure.
    def check(sb):
        sb.edit_settings(**{"adv.cell_mm": "0.3"})  # the scan plans Auto anyway
        job = _started(sb, cell_scan=True)
        assert sb.wait(job, timeout=300)["state"] == "done"
        cells = sb.cli("results", "cells", job=job)
        scan = cells["scan"]
        assert scan["auto_mm"] and scan["auto_mm"] != 0.3, scan["auto_mm"]
        assert len(scan["rows"]) >= 3 and scan["stops"][0] >= scan["stops"][-1]
        said = sb.cli("results", "show", job=job, expect=1)
        assert "results cells" in said["error"], said

    _kept(check)


def test_two_runs_at_once_both_finish_each_in_its_own_folder():
    def check(sb):
        sb.edit_settings(time_auto="true")
        first = sb.cli("run", "start")
        second = sb.cli("run", "start")
        assert first["job"] != second["job"]
        assert second["also_running"], second
        for job in (first["job"], second["job"]):
            assert sb.wait(job, timeout=600)["state"] == "done"
        assert first["config"] != second["config"]

    _kept(check)


if __name__ == "__main__":
    run_module_tests(globals())
