"""The process a detached run happens in.

    <python> <install>/<package>/emkit/run_agent.py --worker <sim-dir> <job-id>

Not a verb. ``run start`` does all the board work -- pre-flight, stackup,
gerbers, the ports, the config -- and then spawns this, which does the one
thing left: sit through the solver's run and record how it went. The
split is on the line that matters, because **this half needs no pcbnew.**
Everything that required KiCad's Python has already happened by the time it
starts; what is left is the bundled binary and a folder full of files.

It is reached by a flag rather than by being a verb so that ``--help`` never
has to mention it and no caller can reach it by accident. The exchange with
``run start`` is entirely the job file: the parent writes it before spawning,
and this rewrites it as the run moves on and once more when it ends, whichever
way it ended. **The last write is the answer.**

Nothing is printed. The solver's own output is a flood and a detached process
has nowhere useful to put it, so it goes to the job's log -- in the run's own
folder, beside the dumps it is about -- where ``run log`` can reach it.
"""

import os
import sys
import time

from ..sim import (
    diagnostics,
    jobs,
    launch,
    runinfo,
    runlock,
    runner,
    runsession,
    simulate,
)

# What this pass calls itself in the board's lock directory -- the phrase a
# window's "something else is already running" warning will show. A noun
# phrase somebody can act on, and it names the frontend, because "stop it"
# means going somewhere different for each.
LABEL = "a simulation run started from the command line"


def claim_label(job):
    """``LABEL``, and which pass it is when the job says (its own label --
    a product's sweep names the part and the knob it walks), so a window's
    warning names the pass rather than only the frontend."""
    return f"{LABEL} ({job.label})" if job.label else LABEL


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: run_agent.py --worker <sim-dir> <job-id>", file=sys.stderr)
        return 2
    sim_dir, job_id = argv
    job = jobs.read(sim_dir, job_id)
    if job is None:
        print(f"no job {job_id} under {sim_dir}", file=sys.stderr)
        return 1

    # The first act: claim the pid. Until this lands the job reads as starting
    # rather than as running, and after the startup grace as lost -- which is
    # what makes a worker that dies before it gets here reportable at all.
    job = job._replace(pid=os.getpid(), state=jobs.RUNNING)
    jobs.write(sim_dir, job)
    # Line-buffered and explicitly UTF-8: a poller reads this while it is
    # being written, and the solver's output is not guaranteed to be ASCII on
    # a console whose codepage is not.
    log = _Kept(
        open(
            jobs.log_path(sim_dir, job_id),
            "w",
            encoding="utf-8",
            errors="replace",
            buffering=1,
        ),
        diagnostics.policy_for(job.form),
    )
    # Claimed *here*, not by ``run start``: the claim names a pid, and the
    # process that started this one is already gone. Until this lands the job
    # file is the only record, which is what its startup grace is for.
    claim = runlock.claim(sim_dir, claim_label(job))
    try:
        if job.kind == jobs.Job._field_defaults["kind"]:
            _solve(sim_dir, job, log)
        else:
            # A kind the product registered: it does the work and says how it
            # ended, and the record is written here as for any run.
            _finish(sim_dir, job, _handler(job.kind)(sim_dir, job, log), "")
    except Exception as exc:  # every failure ends the job; none escape silently
        log.write(f"ERROR: {exc}\n")
        _finish(sim_dir, job, jobs.FAILED, str(exc))
        return 1
    finally:
        runlock.release(claim)
        log.close()
    return 0


class _Kept:
    """The job's log, with the lines the flow expects said as notes
    (``diagnostics.LogPolicy.shown``) -- whichever kind of job is writing."""

    def __init__(self, log, policy):
        self._log, self._policy = log, policy

    def write(self, text):
        self._log.write(
            "".join(self._policy.shown(line) for line in text.splitlines(keepends=True))
        )

    def close(self):
        self._log.close()


def _handler(kind):
    """The product's worker for a job of ``kind`` (``runjob.job_kinds``),
    refused by name when this install has none -- a job file written by
    another version, or by another product sharing the board."""
    from ... import runjob

    handler = dict(runjob.job_kinds()).get(kind)
    if handler is None:
        raise RuntimeError(f"this install cannot run a job of kind {kind!r}")
    return handler


def _solve(sim_dir, job, log):
    # How this machine starts a solve -- natively, or inside a container, and
    # in which image (the project may keep a recipe of its own beside the
    # board, which is what job.board's folder is asked about). The decision is
    # made here, in the process that launches it, and not by `run start`: the
    # two are different processes and a preference could have changed between
    # them, but more to the point a launcher names a container that only this
    # process can kill.
    launcher = launch.prepare(job.docker, project=os.path.dirname(job.board))
    log.write(launcher.label + "\n")
    # The run's own folder, which is where `run start` put everything this
    # needs: the config, the gerbers it names, and the outdir the solver writes
    # its dumps into. So the run drives that folder rather than the board's,
    # and nothing it touches belongs to another run on the same board
    # (docs/parallel-runs.md). No stamp goes with it for the same reason --
    # the dumps land where they are kept, so there is nothing to archive.
    work = jobs.directory(sim_dir, job.id)
    reports = []  # every report archived, newest last
    session = runsession.RunSession(
        on_line=lambda text: log.write(text + "\n"),
        on_outputs=lambda sample: _archive(work, job, log, reports),
    )
    runner.solve(
        session,
        launcher,
        work,
        None,
        mode=job.mode,
        cell_range=job.cell_range or None,
        on_phase=lambda phase: _phase(sim_dir, job, phase),
        on_grid=lambda path: log.write(f"archived the grid preview to {path}\n"),
    )
    # A cooperative stop ends the solver cleanly and still writes its report,
    # so it lands here rather than in the failure path -- and is recorded as a
    # stop, because "done" would claim a run that was cut short finished.
    _finish(sim_dir, job, _ended(reports), "")


def _ended(reports):
    """How the run ended, as the *solver* recorded it in the report it wrote.

    Not as this process believes it ended. ``run stop`` posts a line to the
    control file from whatever shell the caller happened to be in, so the
    session driving the solver here never learns a stop was asked for -- its
    own ``stop_requested`` is only set by the window, which asks through the
    session it holds. Reading the run series instead means one answer whoever
    asked, and it is the answer the report page shows.
    """
    if not reports:
        return jobs.DONE  # a grid-only run or a cell scan: no report
    info = runinfo.read(reports[-1])
    return jobs.STOPPED if info and info.stop == "interrupted" else jobs.DONE


def _archive(work, job, log, reports):
    """One set of outputs has landed -- a mid-run snapshot, or the run's final
    ones, which an interrupted run writes exactly the same way. Keep it, and
    score it against what the form this run was started from was aiming at.

    The solver wrote it into ``work``, which is already the folder this run is
    kept in, so "archiving" it is finding it there; what this is really for is
    the scoring below and the log line that says a report exists.

    Never fatal: a run whose report could not be archived still ran, and the
    job should say so rather than look like a crash.
    """
    try:
        dump = simulate.archive_dump(work, simulate.REPORT)
    except OSError as exc:
        log.write(f"could not archive the report: {exc}\n")
        return
    reports.append(dump)
    log.write(f"archived the report to {dump}\n")
    # No viewer is installed here. A run started from a command line is read
    # back as the bare JSON `run start` asks every one of its runs for, so
    # copying three quarters of a megabyte of pages into the project would be
    # for a reader that isn't coming. The window installs them when it opens a
    # result, and `results show` links them where it finds them.
    try:
        from ... import runjob

        # The job carries the form rather than a path to one, so this is what
        # the run was asked for and not what the board's file says now.
        target = runjob.form_target(job.form)
        if target is None:
            return  # a flow with nothing to judge against; the numbers are it
        payload = runjob.score(dump, target)
    except Exception as exc:
        # Scoring is a convenience laid beside the numbers; a run nobody can
        # score still has a report to read.
        log.write(f"could not score the report: {exc}\n")
        return
    if payload:
        log.write(f"against {payload['target']}: {payload['overall']}\n")


def _phase(sim_dir, job, phase):
    """The run moved on. Re-read first: the file is the exchange, and a stop
    posted from another process may have changed something since."""
    current = jobs.read(sim_dir, job.id) or job
    jobs.write(sim_dir, current._replace(phase=phase))


def _finish(sim_dir, job, state, error):
    current = jobs.read(sim_dir, job.id) or job
    jobs.write(
        sim_dir,
        current._replace(state=state, error=error, ended=time.time()),
    )
