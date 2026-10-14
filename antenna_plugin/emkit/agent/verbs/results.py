"""``results show`` -- what the last run of this board came to.

The dump the solver writes is several hundred kilobytes of browser payload and
is not even JSON. This is the small answer: how far the run got, and -- where
there is something to judge it against -- the same pass/warn/fail table the
report page shows, from the same scorer. A run that cannot be read back is a
run an agent cannot learn from, which is why the slice is not useful without
this verb.

**One vocabulary for "which run": ``--job <id>``,** the same id ``run start``
answers and ``run status``/``log``/``stop`` take. It needs no path because the
id *is* the folder its outputs were archived into. Without one, the newest run
of this board.

**What the board is for is the form's to say.** Nothing in a dump knows it:
the binary is handed a geometry and a frequency, never a purpose. So the
target is read off the form -- the same design-target field the window's
picker writes -- and never asked for again here. **The run's own copy of that
form**, the one ``run start`` recorded with it, rather than the board's file as
it stands now: the file is rewritten whenever the window closes, so reading it
would score a run against whatever the board has been retargeted to since, and
disagree with the sidecar the report page draws from (which the worker wrote
from the record). A run that kept no record is the window's, and the board's
file is the best there is for it. A flow whose form has no such field, or a run
too short to have a sweep in it, comes back unjudged, and says
which.

**A flow may let the caller type over that form for one reading**, through the
flags it declares (``runjob.target_flags``; ``--design <topology>`` is the one
that exists). A flow whose boards are drawn as often as they are designed has
a form that is usually silent about what the board *is*, and re-running a
solve to add a line to a settings file is minutes of solver spent on numbers
already on disk. The override lives as long as the command does: nothing here
writes a settings file, because a read-only verb that changed what the next
run does would be a trap.

**Two timestamps, not one.** ``stamp`` is the run's -- the id, minted when it
started -- and ``written`` is the report's own, off the file. A solve is
minutes and ``run sample`` writes a report mid-flight, so the two differ by
however long the run had been going, and a reader asking how fresh a reading
is means the second one.

It carries ``data``: the run's own numbers as bare JSON. Every run ``run
start`` starts writes one (``output_json`` is forced on there), because the
``.js`` dump is a page's payload and this side is not a page. Nothing is
re-serialized here -- the answer to "where are the arrays" is a path to the
file the solver wrote.

Where the board has the viewer installed -- which the *window* does, on its way
to opening a result; a command-line run writes no pages -- the payload also
carries the ``viewer_url`` of the page that draws this exact dump, so an agent
can hand the human the graphical view of what it just described. That is the
two frontends meeting.
"""

import os

from ... import numbers, settings, workfiles
from ...cellsize import scan as cellscan
from ...cellsize import used as cellused
from ...sim import jobs, results, simulate
from .. import kicad, render

NAME = "results"
HELP = "What the last run came to"

TOPICS = ("show", "cells")

# How many ids a refusal names before it stops listing. Enough to recognise the
# one meant, short enough that a board with a hundred runs still prints a
# message rather than a directory.
_LISTED = 5


def add_arguments(parser):
    from .... import runjob

    parser.add_argument("topic", choices=TOPICS)
    kicad.add_board_arg(parser)
    parser.add_argument(
        "--job",
        default=None,
        type=jobs.id_arg,
        help=(
            "Which run: the id run start answered, e.g. 20260905-162223 -- "
            f"which is also the folder it wrote under simulation/{workfiles.RESULTS}/. "
            "The newest run of this board by default"
        ),
    )
    parser.add_argument(
        "--draw",
        action="store_true",
        help="Put the report page beside the board (simulation/, copied once) "
        "and answer with its address -- a run started here writes none",
    )
    parser.add_argument(
        "--around",
        type=numbers.flag,
        default=None,
        metavar="PCT",
        help="Also print the driven port's traces as a table across the "
        "analysis frequency +-PCT %% -- where a dip really is, without a script",
    )
    for flag in runjob.target_flags():
        parser.add_argument(
            flag["flag"],
            default=None,
            choices=flag.get("choices"),
            help=flag["help"],
        )


def _overrides(runjob, args):
    """What the caller said about the target on the command line, as form keys
    -- the flags the flow declared (``runjob.target_flags``), for the ones that
    were actually given.

    The core never spells one: which flags a flow offers, and which form key
    each types over, is the flow's answer the same way its verbs and its closed
    lists are. A flow with nothing to override declares nothing and this is
    empty, which is the shape it had before any flow did.
    """
    out = {}
    for flag in runjob.target_flags():
        value = getattr(args, flag["flag"].lstrip("-").replace("-", "_"), None)
        if value is not None:
            out[flag["key"]] = value
    return out


def run(args):
    from .... import runjob

    sim_dir = kicad.sim_dir(args.board)
    if args.topic == "cells":
        return _cells(sim_dir, args)
    job = jobs.read(sim_dir, args.job) if args.job else None
    if job is not None and job.kind != jobs.Job._field_defaults["kind"]:
        return _job_answer(job, args)
    dump = _dump(sim_dir, args)
    overrides = _overrides(runjob, args)
    verdicts, target, unjudged = _judge(runjob, sim_dir, dump, overrides)
    payload = results.read(sim_dir, dump, verdicts=verdicts, draw=args.draw)
    payload["target"] = target
    if args.around is not None:
        form = dict(_form(sim_dir, dump) or {}, **overrides)
        payload["table"] = _table(runjob, payload["data"], form, args.around)
    # Said out loud rather than left as an empty space: a reader who saw no
    # table would not know whether the run passed or was never judged.
    payload["unjudged"] = unjudged
    return payload


def _job_answer(job, args):
    """A job of the product's own kind (a designer's sweep) is many runs, not
    one: its answer is the summary it left in its record -- a ranking and its
    winner -- rather than a report, with where its runs are and its log for
    the detail. A job that has not left one yet says so."""
    return {
        "job": job.id,
        "kind": job.kind,
        "state": job.state,
        "label": job.label,
        "workdir": job.workdir,
        "summary": list(job.summary),
        "log": render.command("run", "log", board=args.board, job=job.id),
    }


def _dump(sim_dir, args):
    """The report to read, as a path: the run ``--job`` named, or the newest.

    Checked here, before anything opens it, because the next thing that
    happens to this path is the product's scorer -- and a wrong id reaching
    that comes back as its ``FileNotFoundError`` rather than as a sentence
    about which runs this board has.
    """
    job_id = args.job
    if not job_id:
        newest = results.latest(sim_dir)
        if newest is None:
            raise RuntimeError(
                f"this board has no results yet -- nothing under {sim_dir}. "
                f"Start one with: {render.command('run', 'start', board=args.board)}"
            )
        return newest
    dump = results.for_job(sim_dir, job_id)
    if os.path.isfile(dump):
        return dump
    if os.path.isfile(_scan_of(sim_dir, job_id)):
        raise RuntimeError(
            f"{job_id} was a --cell-scan run: it planned the board at a range "
            "of cell sizes and solved nothing. Read it with:\n"
            f"  {render.command('results', 'cells', board=args.board, job=job_id)}"
        )
    if results.grid_only(sim_dir, job_id):
        raise RuntimeError(
            f"{job_id} was a --grid-only run: it wrote the lattice and no "
            "report, so there are no numbers to show.\n"
            "What it made of the board is in its log:\n"
            f"  {render.command('run', 'log', board=args.board, job=job_id)}"
        )
    if os.path.isdir(os.path.dirname(dump)):
        # A real run of this board that archived nothing: it failed, or it was
        # stopped during the mesh pass, which is the one stop that keeps no
        # report. Its id is good and the list below would not help.
        raise RuntimeError(
            f"{job_id} is a run of this board but wrote no report -- it ended "
            "before the first one.\n"
            f"What became of it:\n"
            f"  {render.command('run', 'status', board=args.board, job=job_id)}"
        )
    raise RuntimeError(
        f"this board has no run {job_id} -- nothing at {dump}.{_had(sim_dir)}"
    )


def _had(sim_dir):
    """The ids this board does have, as a tail for the refusal above. A caller
    who got the id wrong is one listing away from the right one, and the list
    is the run folders themselves -- so a run started from the window, which
    keeps no job record, is in it."""
    have = results.stamps(sim_dir)
    if not have:
        return " It has never run."
    # Sliced rather than counted: this package does no arithmetic, and the
    # rest of the list is the thing being described anyway.
    newest, older = have[:_LISTED], have[_LISTED:]
    more = f", and {len(older)} older" if older else ""
    return f"\nRuns it does have: {', '.join(newest)}{more}"


def _table(runjob, data, form, span_pct):
    """The traces around the analysis frequency, as the flow reads its own
    dump (``runjob.trace_table``) -- ``{"columns", "rows"}``, or a refusal
    saying why there is none."""
    if not data or not os.path.isfile(data):
        raise RuntimeError("this run wrote no bare-JSON numbers to tabulate")
    if not span_pct or span_pct <= 0:
        raise RuntimeError("--around wants a positive percentage, e.g. 10")
    table = runjob.trace_table(data, form or {}, span_pct)
    if table is None:
        raise RuntimeError("this flow has no trace table; read the JSON instead")
    return table


def _judge(runjob, sim_dir, dump, overrides=None):
    """This run scored against what the board's form says it is for, as
    ``(verdicts, target name, why there is no table)`` -- the last two of them
    strings, empty when there is nothing to say.

    The target is resolved before the dump is read, so a form naming one this
    install no longer has is a message about the form rather than a table with
    a hole in it. ``score`` also writes the sidecar the report page reads, so
    asking for a verdict here is what puts one on the page a human opens next.

    ``overrides`` is what the caller typed over that form (:func:`_overrides`).
    Over the *read* copy and nowhere else: a settings file this verb rewrote
    would change what the next run of the board is, which is a thing a
    read-only verb must not do to answer a question about a run that is over.
    """
    form = _form(sim_dir, dump)
    if form and overrides:
        form = dict(form, **overrides)
    if not form:
        return (
            None,
            "",
            f"Not scored — this run recorded no form, and there is no "
            f"{settings.path(sim_dir)} either; a form is what says what this "
            "board is for.",
        )
    try:
        target = runjob.form_target(form)
    except ValueError as exc:
        return None, "", f"Not scored — {exc}"
    if target is None:
        return (
            None,
            "",
            "Not scored — this flow's numbers are the answer; its form has "
            "nothing it is designed for.",
        )
    try:
        verdicts = runjob.score(dump, target)
    except RuntimeError as exc:
        # Numbers that would be judged wrongly, not numbers with nothing to
        # judge them by -- an older run solved against another impedance, say.
        # The refusal says which, so print it rather than the fallback below.
        return None, target.name, f"Not scored against {target.name} — {exc}"
    if verdicts:
        return verdicts, target.name, ""
    return (
        None,
        target.name,
        f"Not scored against {target.name} — the run carries nothing this "
        "target is read from yet (it may have stopped before its first sweep, "
        "or not have driven every port the target is measured across).",
    )


def _form(sim_dir, dump):
    """The form this run was built from: its own record first (``sim.jobs``
    keeps the whole form beside the dumps, which is why nothing here has to
    guess), the board's settings file only for a run that kept none.

    A run started from the window is that second case -- it archives its dumps
    and records no job -- and so is a record written before the form was kept
    in one. Both are scored against the board as it stands, which is all there
    is to go on and is what this verb always did.
    """
    job = jobs.read(sim_dir, results.job_of(dump))
    if job is not None and job.form:
        return job.form
    return settings.load(sim_dir)


# --------------------------------------------------------------------------- #
# cells
# --------------------------------------------------------------------------- #
def _scan_of(sim_dir, job_id):
    return os.path.join(
        str(simulate.run_results_dir(sim_dir, job_id)), simulate.CELLSCAN_DUMP
    )


def _cells(sim_dir, args):
    """``results cells``: the cell-size scan -- ``--job``'s, or the newest
    this board has, the window's included -- and the cell the lattice of that
    run (or the newest one) was built at."""
    if args.job:
        scan_path = _scan_of(sim_dir, args.job)
        grid = results.for_job(sim_dir, args.job, simulate.GRID)
    else:
        scan_path = next(iter(results.cell_scans(sim_dir)), "")
        grid = results.latest(sim_dir, simulate.GRID) or ""
    found = cellscan.read(scan_path) if scan_path else None
    built = cellused.read(grid)
    if found is None and built is None:
        raise RuntimeError(
            ("run " + args.job if args.job else "this board")
            + " has no cell-size scan and no lattice to read. Scan with:\n"
            f"  {render.command('run', 'start', board=args.board)} --cell-scan"
        )
    payload = {"topic": "cells", "scan": None, "used": None}
    if found is not None:
        payload["scan"] = {
            "path": scan_path,
            "written": simulate.dump_written(scan_path),
            "range": found.range,
            "rows": [row.data for row in found.rows],
            "captions": [cellscan.caption(row, found) for row in found.rows],
            "auto_mm": found.auto.cell_mm if found.auto else None,
            "stops": [row.cell_mm for row in cellscan.stops(found)],
        }
    if built is not None:
        payload["used"] = dict(built._asdict(), grid=grid)
    return payload


def _cells_lines(payload):
    out = []
    scan = payload["scan"]
    if scan:
        out.append(f"Cell-size scan {scan['path']} (written {scan['written']})")
        rng = scan["range"]
        if rng.get("fine_why"):
            out.append(f"  finest   {rng.get('fine_mm')} mm: {rng['fine_why']}")
            out.append(f"  coarsest {rng.get('coarse_mm')} mm: {rng['coarse_why']}")
        out.append("")
        # Coarsest first, the way the window's slider reads.
        for row, caption in reversed(list(zip(scan["rows"], scan["captions"]))):
            mark = "*" if row.get("config") else ("✗" if row.get("refused") else " ")
            out.append(f"  {mark} {caption}")
        out.append("  (* the cell Auto resolves to; ✗ over the memory budget)")
    used = payload["used"]
    if used:
        out.append("")
        how = "pinned" if used["pinned"] else "Auto"
        line = f"Last lattice: built at {used['cell_mm']:g} mm ({how})"
        if used["refit_from"]:
            line += f", re-meshed from {used['refit_from']:g} mm (memory budget)"
        out.append(line)
        if used["auto_mm"]:
            terms = "; ".join(used["terms"])
            out.append(f"  Auto on this board: {used['auto_mm']:g} mm ({terms})")
        out.append(f"  from {used['grid']}")
    out.append("")
    out.append(
        "To pin a cell, set adv.cell_mm in the settings file; leave it blank for Auto."
    )
    return out


def lines(payload):
    if payload.get("topic") == "cells":
        return _cells_lines(payload)
    if "summary" in payload:
        return _job_lines(payload)
    out = [payload["dump"]]
    when = _when(payload)
    if when:
        out.append(when)
    out.append("")
    if payload["run"]:
        out.append(payload["run"]["summary"])
    out.append("")
    verdicts = payload["verdicts"]
    if verdicts:
        out.append(f"{verdicts['overall_glyph']} {verdicts['target']}")
        for prop in verdicts["props"]:
            # Where the scorer said a row was read, printed where it said one:
            # a stacked table otherwise reads as one operating point, and half
            # of these rows are at the target while the other half are at
            # whatever the run actually did.
            at = f"  at {prop['at']}" if prop.get("at") else ""
            out.append(
                f"  {prop['glyph'] or '·'} {prop['label']:<14} {prop['text']}{at}"
            )
    else:
        out.append(payload["unjudged"])
    for caveat in payload.get("caveats") or ():
        out.append(
            f"⚠ {caveat['text']} ({caveat['id']}, run.log line {caveat['line']})."
        )
    if payload.get("table"):
        out.append("")
        out += _table_lines(payload["table"])
    if payload["viewer_url"]:
        out.append("")
        out.append(f"Draw it: {payload['viewer_url']}")
    for wave in payload.get("waves") or ():
        where = wave["viewer_url"] or wave["dump"]
        out.append(f"Wave animation ({wave['label']}): {where}")
    for path in payload.get("touchstone") or ():
        out.append(f"Touchstone: {path}")
    out.append("")
    out.append(_read_it(payload))
    return out


def _table_lines(table):
    """``{"columns", "rows"}`` as aligned text, the analysis frequency's row
    marked."""
    widths = [
        max(len(str(c)), *(len(f"{row[i]:g}") for row in table["rows"]))
        for i, c in enumerate(table["columns"])
    ]
    out = ["  ".join(f"{c:>{w}}" for c, w in zip(table["columns"], widths))]
    for row in table["rows"]:
        mark = "  <- f0" if row[0] == table.get("f0") else ""
        out.append("  ".join(f"{v:>{w}g}" for v, w in zip(row, widths)) + mark)
    return out


def _job_lines(payload):
    """A job's own answer (:func:`_job_answer`)."""
    head = f"{payload['job']}: {payload['kind']} {payload['state']}"
    out = [head + (f" -- {payload['label']}" if payload["label"] else ""), ""]
    out += payload["summary"] or [
        "No summary yet -- it has not finished a candidate. Follow it with:"
    ]
    if payload["workdir"]:
        out += ["", f"Its runs: {payload['workdir']}"]
    return out + [f"  {payload['log']}"]


def _when(payload):
    """The one line of clock under the dump's path: when the run started, and
    when this report was written.

    Both, because the gap between them is the answer to a question a reader of
    a long run actually has -- is this the report the solve finished with, or
    the one ``run sample`` asked for four minutes in? Naming the run's stamp
    "written" (which this line used to do) answers it wrongly and confidently.
    A dump under a folder that is not a run stamp has neither, and gets no
    line rather than a half one.
    """
    said = []
    if payload.get("stamp"):
        said.append(f"started {payload['stamp']}")
    if payload.get("written"):
        said.append(f"written {payload['written']}")
    return " · ".join(said)


def _read_it(payload):
    """Where this run's numbers are for a reader that is not a browser, or how
    to have the next one write them.

    The dump above is a page's payload -- an assignment with an unquoted key,
    which no JSON parser will take -- so a caller holding a terminal has
    nothing to open unless the run wrote the bare-JSON flavour beside it.
    ``run start`` asks for one every time, so a run without one was started
    from the window (or before this side did): the answer is a line the caller
    can act on rather than a fact about a file.
    """
    if payload["data"]:
        return f"Read it: {payload['data']}"
    return (
        "Read it: nothing to — the dump above is a page's payload, not JSON. "
        "This run was not started from here; every run start writes the "
        "numbers as bare JSON beside the dump. Run it again with:\n"
        f"  {render.command('run', 'start', board='<board>')}"
    )
