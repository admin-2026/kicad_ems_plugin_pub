"""What an array's ports do together: the Beam box's keys, read and written.

Deliberately headless -- stdlib only -- like ``ports.py``: the window's Beam
box writes five keys of the saved form, a headless run reads the same five
back, and both come through ``read``. The solver combines the per-port solves
into each beam (config `beams:`, ems/schema/monopole.yaml); nothing here
solves anything.

Three modes:

    none      no `beams:` block. The run reports the S matrix and every
              element's embedded pattern -- all a MIMO antenna wants.
    steer     the solver phases each driven port so the beam points at
              (theta, phi); either may be a scan, `from:step:to`, one beam per
              angle. The amplitudes are a taper.
    weights   every driven port's amplitude and phase as given (`amp@deg`) --
              an array whose phases come from its feed network.

A receiving port is written `0` whatever its cell says (CFG-054). Every field
a mode needs and the form left blank is refused naming it: there is no
default angle and no default phase. Amplitude 1 is not a guess but the
definition of an untapered array, so a blank amplitude list is all ones.
"""

from typing import NamedTuple

MODE_KEY = "beam"
THETA_KEY = "beam_theta_deg"
PHI_KEY = "beam_phi_deg"
AMPLITUDE_KEY = "beam_amplitude"
PHASE_KEY = "beam_phase_deg"
KEYS = (MODE_KEY, THETA_KEY, PHI_KEY, AMPLITUDE_KEY, PHASE_KEY)

NONE, STEER, WEIGHTS = "none", "steer", "weights"
MODES = (NONE, STEER, WEIGHTS)


class Beam(NamedTuple):
    mode: str  # STEER or WEIGHTS
    theta: str  # the steer angle as written: "30", or "-30:15:30"
    phi: str
    amplitudes: tuple  # one per port; 0 on a receiving port
    phases: tuple  # one per port under WEIGHTS, else ()


def _number(text, field):
    try:
        value = float(str(text).strip())
    except ValueError:
        raise RuntimeError(f"{field}: '{text}' is not a number") from None
    if value != value or value in (float("inf"), float("-inf")):
        raise RuntimeError(f"{field}: '{text}' is not a number")
    return value


# The most angles one range may hold: the solver's own ceiling (BeamSpec.cpp).
MAX_ANGLES = 3601


def _range(text, field):
    """``from:step:to`` as its three numbers, the way the solver reads it:
    the step above 0 and ``to`` not below ``from``."""
    parts = text.split(":")
    if len(parts) != 3 or not all(p.strip() for p in parts):
        raise RuntimeError(
            f"{field}: '{text}' — a scan is from:step:to, three angles (°)"
        )
    start, step, stop = (_number(p, field) for p in parts)
    if step <= 0:
        raise RuntimeError(f"{field}: '{text}' — a scan's step is above 0")
    if stop < start:
        raise RuntimeError(
            f"{field}: '{text}' — a scan runs up: its 'to' is not below its 'from'"
        )
    if angle_count(start, step, stop) > MAX_ANGLES:
        raise RuntimeError(f"{field}: '{text}' — more than {MAX_ANGLES} angles")
    return start, step, stop


def angle_count(start, step, stop):
    """How many angles ``from:step:to`` holds: from, from+step ... up to to."""
    return int((stop - start) / step + 1e-9) + 1


def angles(text):
    """How many angles a steer field asks for -- 1, the range's count, or
    None when it is not one yet (the Beam box's readout; ``read`` names why)."""
    try:
        if ":" not in str(text):
            _number(text, "")
            return 1
        return angle_count(*_range(str(text), ""))
    except RuntimeError:
        return None


def _angle(form, key, field):
    """A steer angle, refused when blank; either may be ``from:step:to``."""
    text = str(form.get(key) or "").strip()
    if not text:
        raise RuntimeError(f"{field}: blank — Steer needs the angle to steer to (°)")
    if ":" not in text:
        return f"{_number(text, field):g}"
    start, step, stop = _range(text, field)
    return f"{start:g}:{step:g}:{stop:g}"


def _list(form, key, field, count):
    """One number per port, or None when blank."""
    words = str(form.get(key) or "").replace(",", " ").split()
    if not words:
        return None
    if len(words) != count:
        raise RuntimeError(
            f"{field}: {len(words)} value(s) for {count} ports — one per port, "
            "in port order"
        )
    return tuple(_number(w, field) for w in words)


def read(form, ports):
    """The beam ``form`` asks for over ``ports`` (a ``PortSet``), or None for
    no beam. Raises RuntimeError naming the field for anything it cannot be."""
    mode = str(form.get(MODE_KEY) or NONE).strip().lower()
    if mode not in MODES:
        raise RuntimeError(
            f"Beam: '{form.get(MODE_KEY)}' is not one of {', '.join(MODES)}"
        )
    if mode == NONE:
        return None
    driven = ports.driven()
    if len(driven) < 2:
        raise RuntimeError(
            f"Beam: {mode} needs two driven ports, and driven_ports drives "
            f"{len(driven)} — tick Drive on another port, or set Beam to none"
        )
    count = ports.count
    amplitudes = _list(form, AMPLITUDE_KEY, "Beam amplitude", count) or (1.0,) * count
    for n in driven:
        if amplitudes[n - 1] <= 0:
            raise RuntimeError(
                f"Beam amplitude: port {n} is {amplitudes[n - 1]:g} — a driven "
                "port's amplitude is above 0; untick its Drive instead"
            )
    amplitudes = tuple(
        a if ports.excited(n) else 0.0 for n, a in enumerate(amplitudes, start=1)
    )
    if mode == STEER:
        theta = _angle(form, THETA_KEY, "Beam θ")
        phi = _angle(form, PHI_KEY, "Beam φ")
        return Beam(mode, theta, phi, amplitudes, ())
    phases = _list(form, PHASE_KEY, "Beam phase", count)
    if phases is None:
        raise RuntimeError(
            "Beam phase: blank — Fixed weights needs one phase per port (°)"
        )
    return Beam(mode, "", "", amplitudes, phases)


def lines(beam):
    """The ``beams:`` block for ``beam`` (none for None)."""
    if beam is None:
        return []
    if beam.mode == STEER:
        entries = [f"{a:g}" for a in beam.amplitudes]
        body = [
            f"    steer_theta_deg: {beam.theta}",
            f"    steer_phi_deg: {beam.phi}",
        ]
    else:
        entries = [
            f"{a:g}@{p:g}" if a else "0" for a, p in zip(beam.amplitudes, beam.phases)
        ]
        body = []
    return [
        "beams:",
        f"  - name: {beam.mode}",
        *body,
        f"    ports: {', '.join(entries)}",
    ]
