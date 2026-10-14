"""Pass, warn, fail -- the one vocabulary every flow judges a run in.

A run's numbers are not an answer on their own. The binary is handed a
geometry and a frequency, never a purpose, so nothing in its dump knows what
"good" would have been: the judging happens here, in the plugin, against what
the board's own form says it is for. Every flow that judges anything does it
the same way -- a status per property, a glyph per status, the worst measured
one rolled up, and the lot written into the sidecar the report page loads --
and only the *rules* differ. This module is that sameness. The rules stay with
whatever knows what was being aimed at:

    plugins/antenna/design/scoring.py   an antenna against its application
    plugins/si/design/scoring.py        a coupler or a filter against what its
                                        topology promises

so the table a reader sees on the command line, the table the report page
draws and the glyphs in both have one source and cannot drift.

Nothing here names a product, a solver, a property or a threshold: it is four
statuses, a roll-up and a file. **NONE is "not measured"** -- an em dash, no
glyph -- and it is deliberately distinct from a measured-but-bad FAIL and left
out of the roll-up: a property the target does not pin down is *shown and not
judged*, never scored against an invented value.

Pure stdlib -- no wx, no pcbnew -- so judging stays unit-testable off KiCad.
"""

import json
from pathlib import Path
from typing import NamedTuple

PASS, WARN, FAIL, NONE = "pass", "warn", "fail", "none"

# How bad each status is, for the roll-up. NONE sorts below PASS so a table of
# unmeasured rows never comes out as an overall verdict.
RANK = {NONE: -1, PASS: 0, WARN: 1, FAIL: 2}

# The glyph shown before a verdict (none for NONE, i.e. "not judged"). One
# source of truth for the wx tables, the command line and the report pages --
# the pages are handed the glyph (:func:`serialize`) rather than mapping a
# status to one again in JS.
GLYPH = {PASS: "✓", WARN: "⚠", FAIL: "✗", NONE: ""}

# The sidecar's name, written beside the dump it judges. Fixed by convention on
# both sides: the page names it in its boot config and resolves it relative to
# the dump it was pointed at, so nothing has to be passed in the URL
# (``viewer/js/dump.js``, ``viewer/js/report.js``).
FILENAME = "run_verdicts.js"


class Verdict(NamedTuple):
    """One property's judgement: a status and the cell text to show for it
    (the simulated value, plus the desired one when not a pass) -- and, for a
    caller that parses rather than reads, the same thing as data.

    ``value`` is the number the cell prints (a list where one number is not
    the reading, as an impedance is ``[R, X]``), ``unit`` what it is in,
    ``note`` the few words that explain its scale, and ``advice`` what to
    change when it says something should be (a knob and which way, or the
    settings line that sets it). ``display`` is the text with the last two
    worked in, which is what every table prints."""

    status: str
    text: str
    value: object = None
    unit: str = ""
    note: str = ""
    advice: str = ""

    @property
    def display(self):
        out = self.text
        if self.note:
            out += f" ({self.note})"
        if self.advice:
            out += f" — {self.advice}"
        return out


def worst(statuses):
    """The overall verdict over ``statuses``: the worst *measured* one, PASS
    when every measured one passes, NONE when nothing could be measured."""
    measured = [s for s in statuses if s != NONE]
    return max(measured, key=RANK.get) if measured else NONE


def text(status, sim, want):
    """A verdict's cell text: just the simulated value on a pass, the desired
    one alongside it (``"8 (≥10) dB"``) on a warn or fail, so the shortfall is
    visible in the table rather than only in whatever the reader remembers the
    target was."""
    if status in (WARN, FAIL) and want:
        return f"{sim} ({want})"
    return sim


def serialize(rows):
    """``rows`` -- ``(key, label, Verdict, at)`` in table order -- as the
    payload a data-only consumer takes: ``overall`` status and glyph, plus a
    per-property list ``[{key,label,status,glyph,text,value,unit,note,advice,
    at}, ...]``.

    Every row also carries its ``value``, ``unit``, ``note`` and ``advice``
    apart (:class:`Verdict`), so a caller parsing ``--json`` reads numbers
    rather than prying them out of ``text``, which is the whole display.

    ``at`` is the frequency that row was read at, empty for a row that *is* a
    frequency. A renderer stacking the rows vertically -- one run's table,
    where they read as a narrative rather than as columns over one target --
    shows it; a table already known to be against one target ignores it.
    """
    rows = tuple(rows)
    overall = worst(verdict.status for _key, _label, verdict, _at in rows)
    return {
        "overall": overall,
        "overall_glyph": GLYPH[overall],
        "props": [
            {
                "key": key,
                "label": label,
                "status": verdict.status,
                "glyph": GLYPH[verdict.status],
                "text": verdict.display,
                "value": verdict.value,
                "unit": verdict.unit,
                "note": verdict.note,
                "advice": verdict.advice,
                "at": at,
            }
            for key, label, verdict, at in rows
        ],
    }


def write(dump_path, payload):
    """Leave ``payload`` in the sidecar beside the dump at ``dump_path``, and
    return it; ``None`` removes the sidecar instead and returns None.

    Beside the dump rather than in the run folder's index, because an archived
    result is a folder somebody copies: the verdicts travel with the numbers
    they are about. An assignment rather than JSON because the page loads it as
    a classic ``<script src>`` -- a subresource load, which ``file://`` allows,
    where a fetch of the same file would be CORS-blocked.

    The removal is the half that is easy to forget and matters most: a run
    re-scored against a target it can no longer be judged by must not leave the
    previous answer sitting next to numbers it is no longer about.
    """
    out = Path(dump_path).parent / FILENAME
    if payload is None:
        out.unlink(missing_ok=True)
        return None
    out.write_text(
        "window.FDTD_VERDICTS=" + json.dumps(payload) + ";\n", encoding="utf-8"
    )
    return payload
