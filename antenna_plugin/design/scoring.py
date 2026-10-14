"""Score a scan candidate against the design target, property by property.

The wizard's parameter scan used to crown a single winner (the ★ the
footprint chooser pre-selects). This module instead judges every candidate on
each property the selected application specifies -- resonance, return loss,
VSWR, bandwidth and input impedance -- and returns a pass / warn / fail verdict
for each, so the result table shows *why* a candidate is (or isn't) usable, not
just which one ranked first.

A :class:`Target` is the desired spec (from the ``applications`` catalog, or a
hand-typed frequency's fallback). :func:`evaluate` measures a result dict
against it and returns one :class:`Verdict` per property plus an ``overall``
status (the worst of the measured ones). Each verdict carries display text that,
for a warn or fail, shows the simulated value next to the desired one
(``"8 (≥10) dB"``), so the table tells the whole story in place.

Pure and free-standing -- stdlib and the core's verdict vocabulary only, no wx
/ pcbnew / applications -- so it stays unit-testable off KiCad and the
``applications`` package (which feeds it targets) can be deleted without
touching it.
"""

import math
from typing import NamedTuple, Optional

from ..emkit import verdicts
from ..emkit.verdicts import FAIL, GLYPH, NONE, PASS, WARN, Verdict  # noqa: F401

# The statuses, the glyphs and the roll-up are the core's -- every flow built
# here judges in the same vocabulary, and only the rules below are an
# antenna's (``emkit/verdicts.py``). Re-exported rather than wrapped: this is
# the module every caller on this side already asks for a status by name.
_RANK = verdicts.RANK
_text = verdicts.text

# Warn bands: how far short of a target still counts as "close" (warn) rather
# than fail. Return loss in dB below target; bandwidth as a fraction of the
# required span; resonance as a fractional f0 offset when no band is given;
# input impedance as a normalized distance |Z - Z0| / Z0.
_MATCH_WARN_DB = 3.0
_BW_WARN_FRAC = 0.8
_RES_PASS_TOL = 0.02
_RES_WARN_TOL = 0.05
_IMP_PASS = 0.20
_IMP_WARN = 0.50


class Target(NamedTuple):
    """The desired antenna spec a scan is judged against -- every field comes
    from the selected application; none is defaulted. A field is ``None`` when
    the target genuinely doesn't specify it (a hand-typed frequency with no
    application): that property is then *shown but not judged* (a NONE verdict)
    rather than scored against an invented value. ``f0_ghz`` is always a real
    input (the frequency field), so resonance is always judged."""

    f0_ghz: float
    band_ghz: Optional[tuple]
    impedance_ohm: Optional[float]
    return_loss_db: Optional[float]

    @property
    def vswr(self):
        """The VSWR the target return loss corresponds to, or None when the
        target doesn't specify a return loss."""
        if self.return_loss_db is None:
            return None
        return _vswr(10.0 ** (-self.return_loss_db / 20.0))

    @property
    def required_bw_mhz(self):
        """The bandwidth the band demands (MHz), or None without a band."""
        if not self.band_ghz:
            return None
        return (self.band_ghz[1] - self.band_ghz[0]) * 1000.0


def _vswr(gamma):
    """VSWR from a reflection magnitude ``gamma`` (|Γ|); infinite at a total
    reflection (|Γ| >= 1)."""
    return math.inf if gamma >= 1.0 else (1.0 + gamma) / (1.0 - gamma)


def resonance(result, target):
    """Does the candidate resonate where it should? In-band (or within a
    tight f0 tolerance when there's no band) passes; just outside warns.

    A dip that never reaches the match depth is reported as the frequency it
    is at, said out loud to be unmatched, and never passed: it is a real
    feature of the sweep and the reader needs to see where it is, but an
    antenna that matches nowhere has not met its target anywhere either. That
    wording is the whole point of the row -- printed bare, an unmatched dip
    reads as a resonance the antenna does not have.

    No dip at all says that instead of showing a dash: a dash is what an
    unmeasured property looks like, and "this sweep resonates nowhere" is a
    measurement, not a gap. Which of the two a row is comes from whether
    anything read its S11 -- the unsimulated row the chooser shows beside the
    scanned ones, and a candidate that failed to solve, have neither number
    and keep their dash.
    """
    fr = result.get("f_res_ghz")
    if fr is None:
        # Either no dip in the sweep (or one at its very edge), or no sweep.
        measured = result.get("s11_db") is not None
        return Verdict(NONE, "none in sweep" if measured else "—")
    status, want = _where(fr, target)
    if result.get("f_res_matched"):
        return Verdict(status, _text(status, f"{fr:g} GHz", want), fr, "GHz")
    # Unmatched: a pass is not available to a dip that never reaches the match
    # depth, wherever it sits, so the best this row can say is "close, but".
    status = max(status, WARN, key=_RANK.get)
    return Verdict(
        status, _text(status, f"{fr:g} GHz unmatched", want), fr, "GHz"
    )


def _where(fr, target):
    """How a resonance at ``fr`` stands against where the target wanted one,
    as ``(status, desired text)`` -- in the band (or within a tight f0
    tolerance when there is no band) passes, one bandwidth out warns."""
    if target.band_ghz:
        lo, hi = target.band_ghz
        margin = hi - lo  # one bandwidth of slack -> warn
        status = (
            PASS
            if lo <= fr <= hi
            else WARN
            if lo - margin <= fr <= hi + margin
            else FAIL
        )
        return status, f"{lo:g}–{hi:g} GHz"
    d = abs(fr - target.f0_ghz) / target.f0_ghz
    status = PASS if d <= _RES_PASS_TOL else WARN if d <= _RES_WARN_TOL else FAIL
    return status, f"~{target.f0_ghz:g} GHz"


def _match_status(s11_db, target):
    """The pass/warn/fail of the in-band match -- shared by the return-loss
    and VSWR verdicts, which are two views of the same S11 (so they can never
    disagree). NONE when the target doesn't specify a return loss (nothing to
    judge against -- never an injected default)."""
    if target.return_loss_db is None:
        return NONE
    rl = -s11_db  # return loss (dB) from S11 at f0
    return (
        PASS
        if rl >= target.return_loss_db
        else WARN
        if rl >= target.return_loss_db - _MATCH_WARN_DB
        else FAIL
    )


def return_loss(result, target):
    """Return loss at f0 vs the target (higher is better); shown but not judged
    when the target has no return-loss spec."""
    s11 = result.get("s11_db")
    if s11 is None:
        return Verdict(NONE, "—")
    status = _match_status(s11, target)
    want = "" if target.return_loss_db is None else f"≥{target.return_loss_db:g}"
    return Verdict(status, _text(status, f"{-s11:g} dB", want), -s11, "dB")


def vswr(result, target):
    """VSWR at f0 vs the target (lower is better); shares return loss's status,
    shown but not judged without a target."""
    s11 = result.get("s11_db")
    if s11 is None:
        return Verdict(NONE, "—")
    status = _match_status(s11, target)
    v = _vswr(10.0 ** (s11 / 20.0))
    sim = "∞" if math.isinf(v) else f"{v:.2f}"
    want = "" if target.vswr is None else f"≤{target.vswr:.2f}"
    return Verdict(status, _text(status, sim, want), None if math.isinf(v) else v)


def bandwidth(result, target):
    """The match bandwidth around the resonance the row above reports, vs the
    band the application needs. Without a band (a hand-typed frequency) the
    value is shown but not judged.

    Measured at the depth the *target* asks for (``measure.match_db``), not at
    a fixed -10 dB: a band a target must hold at 15 dB is not held by a 10 dB
    one, and the -10 dB span is always the wider of the two -- which is how a
    GPS antenna matched to 12 dB used to pass this row. The threshold is not
    repeated in the cell: the target line over the table already names the
    return loss it belongs to.

    ``None`` -- the dip never reaches that depth -- stays "shown, not judged".
    A target that strict is failed on the Return loss row above, which is where
    the shortfall is a number rather than an absence. It is said as "none"
    rather than as a dash, for the reason :func:`resonance` says it: a run that
    was measured and held no band at all is not a run nobody measured."""
    bw = result.get("bw_mhz")
    if bw is None:
        measured = result.get("s11_db") is not None
        return Verdict(NONE, "none at that depth" if measured else "—")
    req = target.required_bw_mhz
    if req is None:
        return Verdict(NONE, f"{bw:g} MHz", bw, "MHz")
    status = PASS if bw >= req else WARN if bw >= req * _BW_WARN_FRAC else FAIL
    return Verdict(status, _text(status, f"{bw:g} MHz", f"≥{req:g}"), bw, "MHz")


def impedance(result, target):
    """Input impedance at f0 vs the desired value: how close ``R + jX`` sits to
    the desired resistance (with zero reactance), as a distance normalized by
    the desired impedance."""
    r, x = result.get("r_ohm"), result.get("x_ohm")
    if r is None or x is None:
        return Verdict(NONE, "—")
    z0 = target.impedance_ohm
    sim = f"{r:.0f}{x:+.0f}j Ω"
    if not z0:  # no desired impedance -> not judged
        return Verdict(NONE, sim, [r, x], "Ω")
    d = math.hypot(r - z0, x) / z0
    status = PASS if d <= _IMP_PASS else WARN if d <= _IMP_WARN else FAIL
    return Verdict(status, _text(status, sim, f"~{z0:g} Ω"), [r, x], "Ω")


# The properties a candidate is judged on, in table order: (key, display
# label, verdict function). The single ordering + labelling shared by the wx
# chooser columns and the HTML views' verdict table.
PROPERTIES = (
    ("resonance", "Resonance", resonance),
    ("return_loss", "Return loss", return_loss),
    ("vswr", "VSWR", vswr),
    ("bandwidth", "Bandwidth", bandwidth),
    ("impedance", "Input Z", impedance),
)


# The properties read *at the target frequency*, as against the two read off
# wherever the sweep resonates. One table holds both, and a reader who is not
# told takes the whole of it for one operating point -- so serialize says, per
# row, which frequency that row was measured at (the ``at`` field). Kept here
# rather than as a fourth element of PROPERTIES, which three callers unpack as
# a triple.
_AT_F0 = ("return_loss", "vswr", "impedance")


def evaluate(result, target):
    """Judge ``result`` against ``target``: a dict of one :class:`Verdict` per
    property (``resonance``/``return_loss``/``vswr``/``bandwidth``/
    ``impedance``) plus ``overall`` -- the worst measured status (PASS when all
    measured pass, NONE when nothing could be measured)."""
    judged = {key: fn(result, target) for key, _label, fn in PROPERTIES}
    judged["overall"] = verdicts.worst(v.status for v in judged.values())
    return judged


def target_from_spec(spec):
    """A :class:`Target` from a wizard scan spec / footprint ctx dict -- the
    desired-spec fields ``scan._target_fields`` stashes there (``band_ghz`` /
    ``impedance_ohm`` / ``return_loss_db``) plus the always-present
    ``f0_ghz``. Absent fields stay ``None`` (shown but not judged, never
    defaulted). Shared by the footprint chooser and the HTML scan views so the
    spec-to-target mapping lives in one place."""
    band = spec.get("band_ghz")
    return Target(
        f0_ghz=spec["f0_ghz"],
        band_ghz=tuple(band) if band else None,
        impedance_ohm=spec.get("impedance_ohm"),
        return_loss_db=spec.get("return_loss_db"),
    )


def target_from_application(app):
    """A :class:`Target` from an ``applications.Application`` -- the design
    target a *run* was started for, where :func:`target_from_spec` takes the
    one a scan was stored with. Same four fields either way, so a single run
    and a scan candidate are judged by exactly the same rules; a field the
    application leaves free stays None (shown but not judged).

    Duck-typed on purpose: this module stays free of the ``applications``
    package, which is the one that may be deleted."""
    return Target(
        f0_ghz=app.f0_ghz,
        band_ghz=tuple(app.band) if app.band else None,
        impedance_ohm=app.impedance_ohm,
        return_loss_db=app.return_loss_db,
    )


def serialize(result, target):
    """Evaluate ``result`` for a data-only consumer (the HTML scan views' run
    meta): ``overall`` status + glyph and a per-property list
    ``[{key,label,status,glyph,text,at}, ...]`` in table order. The
    pass/warn/fail logic and glyphs stay here; the JS only paints what this
    returns.

    ``at`` is the frequency that row was read at, empty for the rows that
    *are* a frequency (see ``_AT_F0``). A renderer stacking the rows vertically
    -- a single run's table, where they read as one narrative rather than as
    columns over one target -- shows it; the scan table, where every row is
    already known to be against one target, ignores it.
    """
    judged = evaluate(result, target)
    return verdicts.serialize(
        (
            key,
            label,
            judged[key],
            f"{target.f0_ghz:g} GHz" if key in _AT_F0 else "",
        )
        for key, label, _fn in PROPERTIES
    )
