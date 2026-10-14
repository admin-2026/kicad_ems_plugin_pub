"""A pass folder: the runs in it, and the manifests that browse them.

A designer's pass -- an antenna scan, a coupler sweep -- is a folder of runs:
one candidate directory each, holding the dumps that candidate's solver pass
wrote. Everything shared between the two flows about that folder is here, so
they cannot drift on what is in one or on how it is read back:

    new_pass          a folder for the pass about to run, under its stamp
    passes_in         every pass this design has run, newest first
    prepare_run_dir   a candidate's folder, made and cleared, before it runs
    runs_in           what a folder holds now, labelled where a manifest says
    write_manifest    the view over the whole set, and read/remove beside it
    save_record       what the pass measured, beside the runs it measured it in

**A pass is kept, not overwritten.** Each one runs in ``results/<stamp>/`` under
its design's folder -- the same archive a single run is kept in
(``simulate.run_results_dir``), the same stamp for a name -- so yesterday's
sweep is still there to read beside this morning's, with its own candidates,
its own manifests and its own record. Nothing here deletes an older pass: the
whole tree is regenerated output under ``simulation/``, and which of them is
worth keeping is the user's to say, with a file manager, as it is for runs.

**The folders are the truth, the manifest is the labelling.** Reading a pass
means stepping between its runs under the same axes, which is what the shipped
viewer does when it is pointed at a *manifest* instead of a single dump
(``grid.html?scan=<file>.js``, see ``pub_docs/viewer.md``): the page grows a run
switcher, and everything below it is redrawn from whichever candidate is
selected. So a finished pass writes no pages of its own -- it writes one
manifest per view, naming its runs in the order they should be read. But a
folder whose manifest was never written (an older session, an interrupted pass)
still holds runs somebody can open, and ``runs_in`` finds them anyway.

What a run *is* stays with the flow that ran it: the labels, the star on the
winner and the pass/warn/fail props are built by the caller (the antenna scan's
``design/scan_views.py``, the coupler sweep's ``design/sweep.py``) and copied
into the manifest as they are. Nothing is judged here, and nothing here knows
what was swept.

Pure stdlib -- no wx, no pcbnew -- so a pass stays testable headless.
"""

import json
import time
from pathlib import Path
from typing import NamedTuple

from . import simulate

# Per kind: the manifest written into the sweep folder. The dump each entry
# names comes from simulate.DUMPS, so a sweep and a single run never disagree
# about which file holds what.
MANIFEST_FILES = {simulate.REPORT: "scan_report.js", simulate.GRID: "scan_grid.js"}

# What the manifest is wrapped in for the page to load it as a script.
_ASSIGN = "window.FDTD_SCAN="

# What a pass's own record is called, beside the runs it describes (save_record).
RECORD = "pass.json"


def new_pass(design_dir, stamp=None):
    """A folder for a pass about to run: ``<design_dir>/results/<stamp>/``,
    made empty and returned.

    The archive a single run is kept in, reused for a whole pass
    (``simulate.run_results_dir``): a run keeps its dumps under a timestamp so
    the next one cannot overwrite it, and a pass has exactly the same problem
    with more files. So a designer's folder fills with passes the way a board's
    fills with runs, and "the last sweep" stops meaning "the only sweep anybody
    can still read".

    The stamp is the pass' id, as a run's is: minted here unless the caller has
    one (a test, a flow stamping its log with the same string)."""
    folder = simulate.run_results_dir(
        Path(design_dir), stamp or time.strftime("%Y%m%d-%H%M%S")
    )
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def passes_in(design_dir):
    """Every pass this design has run, newest first: ``[(stamp, folder)]``.

    Off the folder names, which sort lexically because the stamp does -- the
    same rule ``simulate.latest_result`` reads a board's runs by. A folder with
    neither a run nor a record in it is not a pass: an interrupted one that
    never got as far as writing anything has nothing to show, and offering it
    would be offering an empty page."""
    root = simulate.results_dir(Path(design_dir))
    return [
        (folder.name, folder)
        for folder in sorted(_subdirs(root), reverse=True)
        if runs_in(folder) or (folder / RECORD).is_file()
    ]


def latest_pass(design_dir):
    """The newest pass this design has run, or None -- what "the last sweep"
    means to the window that reads its record back."""
    passes = passes_in(design_dir)
    return passes[0][1] if passes else None


def when(pass_dir):
    """When a pass ran, as a person reads it -- parsed from its stamp, the way
    an archived run's time is (``simulate.result_timestamp``, which reads the
    *parent* of a dump, hence the name below it)."""
    return simulate.result_timestamp(Path(pass_dir) / RECORD) or Path(pass_dir).name


def candidate_dir(workdir, index, suffix=""):
    """Where the ``index``-th candidate of a pass runs: ``cand-07``, or
    ``cand-refine`` for the one a flow adds outside the numbering.

    One naming for both flows, so a pass folder reads the same whichever
    product wrote it -- and, more than cosmetic, so the *next* pass runs into
    the same folders instead of leaving the last one's beside its own (the
    coupler sweep used to name them after the swept knob, and sweeping another
    knob left the first sweep's candidates lying in the folder as if they
    belonged to the second)."""
    return Path(workdir) / (f"cand-{suffix}" if suffix else f"cand-{index:02d}")


def prepare_run_dir(path):
    """One candidate's folder, ready for it to run in: made, and emptied of the
    dumps an earlier pass left there. Returns the folder.

    A pass re-runs into the same folders -- ``cand-01`` is ``cand-01`` again --
    so whatever the last one wrote is still sitting there when this one starts.
    A pass that writes *fewer* files than the last would then leave the
    difference standing as if it were its own: that is how a grid-only pass
    came to offer the previous solve's report beside its freshly meshed
    lattice, and the numbers in it described geometry that had just been
    overwritten.

    Clearing is the honest answer, and it belongs here rather than in either
    flow's candidate loop: a candidate folder holds what the pass that made it
    produced, and a reader of one -- the window's Results box, or a person with
    a file manager -- can take that literally."""
    folder = Path(path)
    folder.mkdir(parents=True, exist_ok=True)
    for names in (simulate.DUMPS, simulate.JSON_DUMPS):
        for dump in names.values():
            (folder / dump).unlink(missing_ok=True)
    return folder


def runs_in(workdir):
    """Every run a pass left in ``workdir``, as the meta dicts a manifest
    carries: ``dir`` (the folder name), ``label``, ``best``, ``error``.

    Off the *folders*, labelled from the manifests where they name one. A
    folder holding a dump is a run somebody can open whether or not a manifest
    mentions it -- a pass from before this flow wrote manifests at all, or one
    that was cancelled before it could -- and a manifest entry whose folder is
    gone names nothing and is dropped. So the two are read together and neither
    is trusted alone.

    Manifest-named runs come first, in the order it lists them (swept order,
    which is the order a sweep reads in); anything else follows by folder name.
    ``[]`` for a folder no pass has run in, which is an ordinary state."""
    workdir = Path(workdir)
    named = {}
    for kind in MANIFEST_FILES:
        for meta in read_manifest(workdir, kind):
            if meta.get("dir"):
                named.setdefault(meta["dir"], meta)
    runs = [meta for name, meta in named.items() if _has_dump(workdir / name)]
    for folder in sorted(_subdirs(workdir)):
        if folder.name not in named and _has_dump(folder):
            runs.append(
                {"dir": folder.name, "label": folder.name, "best": False, "error": None}
            )
    return runs


def _subdirs(workdir):
    try:
        return [p for p in workdir.iterdir() if p.is_dir()]
    except OSError:
        return []  # no pass has ever run here


def _has_dump(folder):
    """Is there anything in this folder a result page could draw? Which is also
    what tells a candidate's folder from the pass' own (its plotted gerbers)."""
    return any((folder / name).is_file() for name in simulate.DUMPS.values())


# --------------------------------------------------------------------------- #
# The pass' own record
# --------------------------------------------------------------------------- #
class Record(NamedTuple):
    """A pass read back off disk: the ``results`` it measured (as the flow's
    own rows), the ``spec`` they were measured under, ``when`` it finished as
    it was written, and the file it came from.

    The spec comes back as JSON left it -- lists for tuples, the design as its
    key -- because what those values *mean* is the flow's (its store decodes
    them); what is shared is that a pass has a record at all, and that a
    record nobody can trust is refused rather than half-read."""

    results: list
    spec: dict
    when: str
    path: Path


def save_record(workdir, design_key, results, spec, version):
    """Write a pass' ``results`` and the ``spec`` they were measured under into
    ``workdir``; returns the path.

    The expensive part of a designer is the pass -- a solver run per candidate,
    minutes at a time -- and until this was written down the numbers lived only
    in the open window: the candidates' dumps and the view manifests stayed on
    disk and reopened days later, but what the pass *measured* went away with
    the dialog. So every flow writes one of these, in one format, beside the
    runs.

    Overwrites the previous record: the folder describes one pass, the way its
    manifests do. ``version`` is the flow's own -- its rows are its own shape,
    and a reader of another version refuses rather than guessing.

    Raises when the spec holds something JSON cannot carry, which is a bug in
    the caller rather than something to paper over; a caller logs it and keeps
    the finished pass."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": version,
        "design": design_key,
        "when": time.strftime("%Y-%m-%d %H:%M"),
        "spec": dict(spec, design=design_key),
        "results": list(results),
    }
    out = workdir / RECORD
    out.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    return out


def load_record(workdir, version, design_key=None):
    """The pass ``workdir`` last recorded, as a :class:`Record`, or None when
    it holds none.

    Raises ValueError when there is a file but it cannot be trusted -- another
    version, another design, no results, not readable JSON. A half-understood
    record would put numbers on screen (or copper on a board) that nobody
    checked, so it is refused with the reason; the caller says so and carries
    on as though no pass had been recorded."""
    path = Path(workdir) / RECORD
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"{path} is not readable JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path} does not hold a saved pass")
    if payload.get("version") != version:
        raise ValueError(
            f"{path} was written by another version of the plugin "
            f"(format {payload.get('version')}, this one reads {version})"
        )
    stored_key = payload.get("design")
    if design_key is not None and stored_key != design_key:
        raise ValueError(f"{path} holds a pass of {stored_key}, not of {design_key}")
    spec, results = payload.get("spec"), payload.get("results")
    if not isinstance(spec, dict) or not isinstance(results, list) or not results:
        raise ValueError(f"{path} holds no results")
    return Record(results, spec, str(payload.get("when") or ""), path)


def write_manifest(workdir, kind, runs, title, subtitle):
    """Write ``kind``'s manifest into ``workdir``; returns the path.

    ``runs`` is one dict per candidate, in the order the switcher lists them.
    Its ``dir`` is the candidate's folder name under ``workdir`` (the manifest
    names dumps relative to itself, so the folder stays portable as a whole);
    every other key is meta the viewer paints -- ``label``, ``best``, ``error``,
    and the scored ``props`` for a flow that has them (js/runs.js).

    A candidate that wrote no dump of this kind (a failed run) still gets an
    entry, without one: it is part of the set's story, and the page says so when
    it is selected rather than leaving it out of the list.

    An assignment rather than JSON because the page loads it as a classic
    ``<script src>``: a subresource load, which ``file://`` allows, where a
    fetch of the same file would be CORS-blocked."""
    workdir = Path(workdir)
    dump = simulate.DUMPS[kind]
    entries = []
    for run in runs:
        entry = {"meta": {k: v for k, v in run.items() if k != "dir"}}
        if run["dir"] and (workdir / run["dir"] / dump).is_file():
            entry["data"] = f"{run['dir']}/{dump}"
        entries.append(entry)
    out = workdir / MANIFEST_FILES[kind]
    page = {"title": title, "subtitle": subtitle}
    out.write_text(
        _ASSIGN + json.dumps({"page": page, "runs": entries}) + ";\n",
        encoding="utf-8",
    )
    return str(out)


def read_manifest(workdir, kind):
    """The runs a manifest names, read back: the meta dicts it was written from
    (``label``, ``best``, ``error``…) with ``dir`` put back on each -- the
    folder its dump sits in, empty for a candidate that wrote none.

    The counterpart of :func:`write_manifest`, and the reason a pass needs no
    second record of what it ran: the window's Results box lists the candidates
    of the last pass from this, months after the session that ran it, and
    reaches each one's *other* dumps through the same folder.

    ``[]`` when there is no manifest of that kind, or it is not one: a folder
    with nothing to browse is an ordinary state (no pass has run there yet),
    said by the box that asked rather than raised at it."""
    try:
        text = (Path(workdir) / MANIFEST_FILES[kind]).read_text(encoding="utf-8")
    except OSError:
        return []
    if not text.startswith(_ASSIGN):
        return []
    try:
        payload = json.loads(text[len(_ASSIGN) :].strip().rstrip(";"))
    except ValueError:
        return []
    runs = []
    for entry in payload.get("runs") or []:
        meta = dict(entry.get("meta") or {})
        data = entry.get("data") or ""
        meta["dir"] = data.rsplit("/", 1)[0] if "/" in data else ""
        runs.append(meta)
    return runs


def remove_manifest(workdir, kind):
    """Delete a manifest if it is there. Used to retire a view whose data is
    about to be (or has been) overwritten by runs it doesn't describe -- the
    folder's views must always match the candidates in it."""
    (Path(workdir) / MANIFEST_FILES[kind]).unlink(missing_ok=True)
