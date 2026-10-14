"""Hostile values, and the one way a form is asked to refuse them.

Shared by the core's hostile-number tests and each product's: the tables are
the plan's (execution_plan/plugin-tests.md, "Hostile tables"), and the check
is the same everywhere -- the form is turned into a run's parameters the way
both frontends turn it (``formparams.params``), and a value that is not a
value must be refused *by name*, never accepted and never answered with a
Python message.
"""

from bare_package import load

formparams = load("emkit.formparams")

# Not numbers at all.
WORDS = ("two", "2,44", "1e", "--1", "0x10")
# Numbers float() takes that no knob means: not finite, or overflowing to it.
NON_FINITE = ("nan", "NaN", "inf", "-inf", "1e309", "9" * 400)
# Below zero: every knob these tables are applied to is a size, a frequency, a
# count, an impedance or a memory ceiling.
NEGATIVE = ("-1", "-0.5")

# What a message must never be: Python (or SWIG) talking instead of the plugin.
PYTHON_SAYS = (
    "Traceback",
    "could not convert",
    "invalid literal",
    "cannot convert float",
    "object has no attribute",
    "in method '",
    "NoneType",
    "unsupported operand",
)

# A fresh form for a two-copper-layer board, with what a starter leaves blank
# filled in: the form every hostile value is put into, one key at a time. The
# same one test_agent_run starts its runs from.
LAYERS = ("F_Cu", "B_Cu")


def form(**edits):
    base = dict(
        formparams.starter(LAYERS, 1),
        freq="2.44",
        impedance="50",
        **{"adv.cell_mm": "0.5", "materials.sub0.choice": "FR-4"},
    )
    base.update(edits)
    return base


def numeric_keys(keys):
    """The keys of a starter form among ``keys`` that hold a number: not a
    tick (``true``/``false``), not a pick (a starter value that is a word),
    not a material row (``materials.*``, asked separately), and not a layer
    (``*_layer``, which a starter may leave blank)."""
    starter = formparams.starter(LAYERS, 1)
    for key in keys:
        value = starter[key]
        if key.startswith("materials.") or key.endswith("_layer"):
            continue
        if value in ("true", "false"):
            continue
        if value.strip() and formparams.to_float(value, None) is None:
            continue
        yield key


def with_value(key, value):
    """``form()`` with ``key`` set to ``value``, and whatever else makes the
    form *read* that key (the run time only when the auto time is off, the
    wave fields only when the wave is recorded)."""
    edits = {key: value}
    if key == "time":
        edits["time_auto"] = "false"
    if key.startswith("wave"):
        edits["wave"] = "true"
    return form(**edits)


def refusal(the_form, also=None):
    """The message ``the_form`` is refused with, or ``None`` if it was turned
    into parameters -- and, given ``also``, read by it too (a product's
    design target, which a run is judged against: ``runjob.form_target``)."""
    try:
        formparams.params(the_form)
        if also is not None:
            also(the_form)
    except (RuntimeError, ValueError) as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 -- anything else is Python talking
        return f"Traceback: {type(exc).__name__}: {exc}"
    return None


def unrefused(keys, values, also=None):
    """``[(key, value, why)]`` for every pair the form takes, or refuses in
    Python's words rather than its own."""
    bad = []
    for key in keys:
        for value in values:
            said = refusal(with_value(key, value), also)
            if said is None:
                bad.append((key, value[:12], "accepted"))
            elif any(phrase in said for phrase in PYTHON_SAYS):
                bad.append((key, value[:12], said[:120]))
    return bad


# --------------------------------------------------------------------------- #
# a design's knobs, through `design show` (board tier)
# --------------------------------------------------------------------------- #
# What a caller types for a placeholder a refusal prints instead of a value
# (``design.hairpin.fbw_pct: <%>``): a plausible number per unit. A closed
# list (``<3|5|7|9>``) takes its first entry.
TYPED = {"%": "10", "dB": "0.1"}


def pasted_lines(message):
    """The ``key: value`` lines a refusal prints to be pasted in, with each
    placeholder typed over the way a caller would."""
    found = {}
    for line in message.splitlines():
        key, sep, value = line.partition(": ")
        value = value.strip()
        if not (sep and " " not in key and "." in key and value):
            continue
        if value.startswith("<") and value.endswith(">"):
            inner = value[1:-1]
            value = inner.split("|")[0] if "|" in inner else TYPED[inner]
        found[key] = value
    return found


def design_board(design):
    """``(board path, settings file, form)`` for ``design``: a fresh board
    with an area drawn for it and a form ``design show`` takes -- built the
    way a caller builds it, by pasting in the lines each refusal prints, so
    this also checks that those lines are enough."""
    import tempfile

    from clirun import payload
    from kicad_board import runnable

    settings = load("emkit.settings")
    board = runnable("patch_antenna", into=tempfile.mkdtemp(prefix="knobs_"))
    middle = board.GetBoardEdgesBoundingBox().GetCenter()
    path = board.GetFileName()
    code, said = payload("settings", "init", "--board", path)
    assert code == 0, said
    the_form, file = form(), said["file"]
    settings.write(file, the_form)
    at = f"{middle.x / 1e6},{middle.y / 1e6}"
    area = ("design", "area", "--board", path, "--design", design.key, "--at", at)
    drawn = False
    for _ in range(4):
        if not drawn:
            code, said = payload(*area)
            drawn = code == 0
        if drawn:
            code, said = show(path, design)
            if code == 0:
                return path, file, the_form
        pasted = pasted_lines(said["error"])
        assert pasted, said["error"]
        the_form.update(pasted)
        settings.write(file, the_form)
    raise AssertionError(f"{design.key}: the pasted lines never made a form: {said}")


class Hang(BaseException):
    """A command ran past its budget. A BaseException so that the command
    line's own ``except Exception`` cannot turn it into a refusal."""


def _alarm(_signum, _frame):
    raise Hang()


def show(path, design, budget_s=10):
    """``design show``, given ``budget_s`` seconds (where the platform has an
    alarm): a hostile knob can loop forever, and a test must say so rather
    than join it."""
    import signal

    from clirun import payload

    timed = hasattr(signal, "SIGALRM")
    if timed:
        previous = signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(budget_s)
    try:
        return payload("design", "show", "--board", path, "--design", design.key)
    finally:
        if timed:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)


def knob_unrefused(design, values, budget_s=10):
    """``[(knob, value, what show said)]`` for every hostile value a knob of
    ``design`` took, or refused in Python's words."""
    settings = load("emkit.settings")
    placement = load("design.placement")
    path, file, base = design_board(design)
    bad = []
    for param in design.params:
        key = placement.settings_key(design, param.key)
        for value in values:
            settings.write(file, dict(base, **{key: value}))
            try:
                code, said = show(path, design, budget_s)
            except Hang:
                bad.append((key, value[:12], "hangs"))
                continue
            message = said.get("error", "") if code else "accepted"
            if code != 1 or any(p in message for p in PYTHON_SAYS):
                bad.append((key, value[:12], message[:120]))
            elif key not in message and param.key not in message:
                bad.append((key, value[:12], "not named: " + message[:100]))
    settings.write(file, base)
    return bad
