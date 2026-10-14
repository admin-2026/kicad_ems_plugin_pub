"""What this product's run needs from its board, and what it makes of a report.

The shared run flow is the same for every plugin built out of this repository
-- read the stackup, plot the gerbers, write the config, mesh, solve, archive
-- and two answers in the middle of it are not:

    ``apply_ports``   the board's markers become the config's ports: one per
                      port, numbered -- a single feed marker for an antenna,
                      one per element for an array.
    ``score``         an archived report, judged. An antenna is designed *for*
                      something -- a band, an impedance, a return loss -- so a
                      plot of |S11| is not yet an answer.

Both used to be methods on the wx Run section, which was the only place a run
could start from. Now there are two frontends and they must not answer
differently, so the answers are here: headless (pcbnew, no wx), reached by a
fixed module name the same way ``config.py`` is
(``emkit.sim.simulate.write_config``). The Run section delegates; the command
line calls the same functions.

``form_params``, ``form_starter`` and ``form_target`` are this product's half
of the *form*: a saved settings file holds one flat dict, and the shared core
translates every key of it but this product's own (``emkit.formparams``). Both
frontends come through here, so a form means one thing whether the window read
it or the command line did.

``form_target`` is the design target a run is scored against, and the form is
the only place it comes from. A product with nothing to judge against answers
``None``, and a report there is reported unjudged rather than half-scored.

``guide_sections``, ``form_options``, ``form_notes`` and ``saved_catalogs`` are
the last four, and the only ones that answer nothing about a run: they are this
product's half of ``<cmd> guide`` -- what it can build, what its form may hold,
what each of its own keys means (and in what unit), and which kinds of entry the
user may save. The core may not name a design or a design target
(``emkit/tests/test_agent_layout.py``), so all of them are reached the same way
everything else product-shaped is -- through this module, by fixed name.
"""

# The frequency the guide's worked example is seeded at. Not a default and
# never used by a run: every relative seed is a multiple of the quarter wave,
# so the millimetres below need *a* frequency to be printed at, and the page
# says which one it picked. Nothing reads it back.
GUIDE_F0_GHZ = 2.45


def _ignore(_text):
    """The default ``note``: do the work and say nothing about it."""


def apply_ports(board, params, note=_ignore, warn=None):
    """Resolve the placed port markers into the run's ``feed_ports``: the
    core's reading (``emkit.markers.ports.apply_ports``) at the form's port
    count -- one, unless the form says more.

    Each marker's box centre and the direction its triangle points (toward
    the antenna), in port order; the runner infers the trace under each point
    and severs a one-cell gap on the grid. Markers rotated off a grid axis
    additionally set ``rotation_deg`` -- the whole board is turned so the
    driven traces are axis-aligned again -- when every port shares one axis
    and the form did not turn that off (``auto_rotate``).

    A board with no marker, or too few, leaves the refusal to the config
    writer, so a run started from anywhere is refused in one set of words. A
    marker past the count is warned about (``warn``, the pre-flight's ear):
    the Ports box folds back to one port without deleting anything.
    """
    from .emkit.markers.ports import apply_ports as apply_ports_at
    from .ports import port_set

    return apply_ports_at(board, params, port_set(params).count, note, warn)


def port_warnings(board):
    """What is wrong with a port marker that is nonetheless *there* -- the
    marked area it is supposed to line up with, which only this flow has
    (``markers.area_checks.feed_aim_problems``, check 7).

    Warnings, never blockers: the area marker is a hint about where the antenna
    lives, and a board may legitimately be driven at a point the rectangle does
    not describe. Two markers' decode and no board walk, because the pre-flight
    asking this runs on every banner refresh."""
    from .markers import area_checks

    return area_checks.feed_aim_problems(board)


def score(dump_path, target):
    """Score the report at ``dump_path`` against ``target`` and leave the
    verdicts beside it, so the report page can say how the antenna measured up
    (``design.run_verdicts``). Returns the payload, or None when there was
    nothing to judge -- no target, no frequency, or a run that stopped before
    its first impedance sweep. An empty verdict table would read like a
    verdict."""
    from .design import run_verdicts

    return run_verdicts.write(dump_path, target)


def form_target(form):
    """The design target ``form`` is aiming at, as an ``Application``: the
    application picked on it (a built-in service or one the user saved), or --
    on the ``Custom…`` sentinel -- one synthesized from the frequency /
    bandwidth / impedance fields beside the picker.

    One place, because there is one target. The form already says what the
    antenna is for; a run scored against anything else would be a run judged
    by something the board's own form does not say.

    Resolved the way every other pick on a form is (``SavedCatalog.pick``), so
    an application this install no longer has raises ``ValueError`` naming it
    rather than quietly becoming the first entry in the list.
    """
    from .applications.catalog import Catalog

    catalog = Catalog()
    return catalog.pick(
        form.get("app", catalog.CUSTOM),
        {
            "f0_ghz": _target_number(form, "freq", "GHz"),
            "bandwidth_mhz": _target_number(form, "bandwidth", "MHz"),
            "impedance_ohm": _target_number(form, "impedance", "Ω"),
            # Blank leaves it free -- shown, not judged, never defaulted -- and
            # a free one is also what decides the threshold the match bandwidth
            # is measured at (``design.measure``), so it is a field and not a
            # constant: a target specified at 15 dB is not met by a 10 dB band.
            "return_loss_db": _target_number(form, "return_loss", "dB"),
        },
        "Application",
    )


def _target_number(form, key, unit):
    """One target field: ``None`` when blank (free -- shown, not judged), a
    positive number when it is one, and a ``ValueError`` naming the key when
    it is anything else. A typo is not a blank: read as one, a mistyped
    return loss is a run quietly not judged."""
    from .emkit.formparams import to_float

    text = str(form.get(key) or "").strip()
    if not text:
        return None
    value = to_float(text, None)
    if value is None or value <= 0:
        raise ValueError(f"{key}: '{text}' is not a positive number ({unit})")
    return value


def board_form(board, form):
    """What a form leaves to the board, read off it: nothing here -- the one
    feed marker is the one port, and the target is the form's own."""
    return form


def target_flags():
    """No flags of its own on ``results show``. **None**, and deliberately.

    A target here is not a word: it is a frequency, a band, an impedance and a
    return loss together, and a flag that took one of them would score a run
    against a spec that exists nowhere -- half the form's and half the command
    line's, with nothing on disk saying which. The design target is the form's
    (``form_target``), the picker writes it, and a caller who wants a run
    judged differently edits the settings file, where the answer is then
    readable by everything that reads that board.

    An empty tuple is a legal answer to this seam, and it is what keeps the
    other flow's topologies off this flow's ``--help``.
    """
    return ()


def job_kinds():
    """The detached jobs this product adds to the core's single run, as
    ``{kind: handler(sim_dir, job, log) -> final state}`` (``agent.worker``).
    None: the antenna wizard's scan runs in the window only."""
    return {}


def trace_table(data_path, form, span_pct):
    """``results show --around``: none here. An antenna's one trace is S11,
    and its verdict already says where it resonates and how wide it matches;
    the report page (``--draw``) draws the rest."""
    return None


def log_policy(form):
    """How a run's log is read (``emkit.sim.diagnostics.LogPolicy``): as the
    solver wrote it. The feed is the user's own, so every warning about it is
    advice the user can act on."""
    from .emkit.sim import diagnostics

    return diagnostics.AS_WRITTEN


def form_starter():
    """This product's own keys in a fresh form: the design target, and the
    three fields a hand-typed one is typed into.

    All three are **blank**, and that is the point of them: there is no default
    frequency for an antenna, so a starter settings file says what to fill in
    rather than filling it in. ``form_params`` refuses a run until it is.
    """
    from .applications.catalog import Catalog
    from .emkit.choices import EXCITATION

    return {
        "app": Catalog().CUSTOM,
        "freq": "",
        "bandwidth": "",
        "impedance": "",
        "return_loss": "",
        # What drives the feed (Advanced > Excitation): the pulse, as a
        # fresh Simulate page shows it.
        "excitation": EXCITATION.default,
    }


def form_owns():
    """Which config keys this product's own form owns outright, and so which
    the shared Advanced pane must not ask for a second time
    (``emkit.options.form_owns``).

    **None.** A target may leave its impedance free -- the catalog requires a
    frequency and nothing else -- and then ``Advanced > Feed port > Port
    resistance`` is the only place a run can be told what to drive the port at
    (``form_params``, which refuses the run when neither says). The excited
    band is the pane's for the same kind of reason: this form aims at a centre
    frequency, and how far either side of it the port is excited is a separate
    question with an automatic answer.
    """
    return {}


def form_notes():
    """What this product's own keys are, and the unit each is in -- the note
    ``<cmd> guide`` prints beside them.

    A number in a settings file is worth nothing without its unit, and these
    four names do not carry one: ``freq: 2.44`` is gigahertz and
    ``bandwidth: 100`` is megahertz, and nothing but this says so to a caller
    who has never seen the window's labels. The picked key beside them
    (``app``) is described by its own list (``form_options``).

    Here rather than in the core because ``freq`` is a different frequency in
    every flow that has one: an antenna computes a pattern at it, a sweep
    analyses at it.
    """
    return {
        # All four are read on the Custom… target only: a named application
        # carries its own frequency, band, impedance and return loss, which is
        # what picking it is for (``form_params``).
        "freq": (
            "the frequency the radiation pattern is computed at, in GHz (Custom… only)"
        ),
        "bandwidth": "the band the target spans, in MHz (Custom… only)",
        "impedance": (
            "the impedance the target is matched to — and the one the feed "
            "port is driven through, so also what S11 is measured against — "
            "in Ω (Custom… only)"
        ),
        "return_loss": (
            "the return loss the match is judged against — and the depth the "
            "bandwidth is measured at — in dB (Custom… only; blank leaves the "
            "match shown but not judged, and the bandwidth read at 10 dB)"
        ),
    }


def form_params(form, params):
    """This product's half of a form, as run parameters: the pattern
    frequency, parsed strictly and named when it doesn't parse.

    The shared half -- the Advanced pane, the materials, the pass knobs -- is
    ``emkit.formparams``; this is what only an antenna has. Both frontends come
    through here (the wx Design-target section over its own snapshot, the
    command line over a settings file), so a form means one thing whoever read
    it.

    **A named application is the frequency.** The design target beside the
    field (``app``) is not itself a run parameter -- the solver is handed a
    geometry and a frequency, never a purpose -- but a picked one carries the
    frequency it is designed at, and that is the frequency the run solves at.
    The window says this by filling the field from the pick and then hiding it
    (``gui.sections.pattern_freq``): there the field is not the target either.
    Reading the field instead would leave the two halves of one form free to
    disagree -- solving at the typed 2.44 GHz while ``form_target`` judges the
    result against the pick's 2.45 GHz, which is one curve read at two points
    and no warning that it happened.

    So the field is read on ``Custom…`` -- where it *is* the target -- and
    beside a named pick it may only agree, or be blank. A number that does not
    is refused naming both, rather than one of them quietly winning.
    """
    from . import beams
    from .applications.catalog import Catalog
    from .emkit import formparams, portset
    from .emkit.formparams import to_float
    from .ports import MAX_PORTS

    text = form.get("freq", "")
    typed = to_float(text, None)
    catalog = Catalog()
    picked = catalog.get(form.get("app", catalog.CUSTOM))
    if picked is not None:
        # Compared as the window prints it into the field, so a form the window
        # wrote can never disagree with itself over the last digit of a float.
        spelled = f"{picked.f0_ghz:g}"
        if text.strip() and (typed is None or f"{typed:g}" != spelled):
            raise RuntimeError(
                f"Pattern frequency: '{text}' is not what the picked "
                f"Application says ({picked.name} is designed at {spelled} "
                f"GHz). A named application carries its own frequency — leave "
                f"the field blank, or pick '{catalog.CUSTOM}' to type your own."
            )
        params["fpattern_ghz"] = picked.f0_ghz
    elif typed is None or typed <= 0:
        raise RuntimeError(
            f"Pattern frequency: '{text}' is not a positive number (GHz)"
        )
    else:
        params["fpattern_ghz"] = typed
    _port_resistance(form, params)
    formparams.excitation(form, params)
    # The Ports box's two keys and the Beam box's five, straight through:
    # blank is one port, every port driven, no beam (ports.port_set,
    # beams.read) -- what a form from before arrays says by saying nothing.
    # The config writer refuses what they cannot mean, naming the field.
    for key in (portset.COUNT_KEY, portset.DRIVEN_KEY, *beams.KEYS):
        params[key] = form.get(key, "")
    # ...and each port's Feed layer, where the box wrote one (blank: the
    # form's feed_layer, as for a single port).
    for n in range(1, MAX_PORTS + 1):
        if form.get(f"port{n}_layer"):
            params[f"port{n}_layer"] = form[f"port{n}_layer"]
    return params


def _port_resistance(form, params):
    """The resistance the feed port is driven through -- the design target's
    impedance, for the same reason the pattern frequency is the target's
    frequency.

    **It is not only what drives the port.** The solver normalizes the ``S11``
    and ``VSWR`` columns it writes to this resistance (it is the dump's
    ``geometry.zref``), and the verdict table reads those columns straight out
    of the dump (``design.measure``). Return loss, VSWR and the -10 dB
    bandwidth are therefore all measured against it, while the line over them
    names the *target's* impedance -- so a target scored at one and a port
    driven at another is one curve labelled with a reference it was never
    computed against, and nothing in the report says so.

    A target may leave its impedance free -- ``applications.catalog.check``
    requires a frequency and nothing else, and a free field is shown rather
    than judged. Then there is nothing here to take, and the Advanced field is
    the other place it can be said; ``formparams.advanced`` writes it after
    this, so leaving the key out is how it gets its turn. With neither, the run
    is refused rather than driven at a number this plugin picked for the user.
    """
    ohms = form_target(form).impedance_ohm
    if ohms:
        # As text, which is the shape the Advanced field writes and the shape
        # the config writer passes straight through -- the runner also takes
        # "inf" there, so the key has never been a float and must not become
        # one on only one of the two paths that fill it.
        params["port_resistance"] = f"{ohms:g}"
    elif not str(form.get("adv.port_resistance") or "").strip():
        raise RuntimeError(
            "Impedance: the design target names none, so there is nothing to "
            "drive the feed port at — and S11 has no reference to be measured "
            "against. Give the target an impedance (Ω), or fill in Advanced > "
            "Feed port > Port resistance."
        )


def form_options():
    """This product's closed lists, as ``emkit.choices.Choices`` -- the values
    a settings file may hold for them, which ``<cmd> guide`` prints.

    Two. The design target the form is built around -- its values are the
    catalog's, built-ins and the user's own saved targets, read at the moment
    of asking the way the picker reads them, so a target saved in the window is
    offered here as soon as it is saved. Each is captioned with the spec line
    the window shows under the picker (the band, the impedance, the return
    loss), because a caller reading a bare name has no way to know what picking
    it would aim the run at.

    The sentinel is in the list and captioned as what it means: it is a legal
    saved value, and one a caller will see in a settings file.

    And the feed's excitation (``emkit.choices.EXCITATION``): the core's
    vocabulary, but an antenna's pick -- a sweep picks one per port instead.
    """
    from .applications.catalog import Catalog
    from .emkit.choices import EXCITATION, Choices

    catalog = Catalog()
    options = []
    for name in catalog.choices():
        entry = catalog.get(name)  # None for the sentinel: the fields are it
        options.append((name, entry.spec_line if entry else _TYPED_TARGET))
    return (
        Choices(
            key="app",
            label="Application",
            what=(
                "What the antenna is for. The pick carries the frequency a "
                "run is solved at and the band, impedance and return loss it "
                "is scored against — all four, so the frequency/bandwidth/"
                "impedance keys beside it are read on 'Custom…' only."
            ),
            options=tuple(options),
            default=catalog.CUSTOM,
        ),
        EXCITATION,
    )


# What the sentinel pick means, said as a caption rather than as a name: the
# three fields under the picker are the target, instead of describing one.
_TYPED_TARGET = "the frequency, bandwidth and impedance below are the target"


def saved_catalogs():
    """The kinds of saved entry this product offers beyond the shared
    materials: the design target, which only an antenna has.

    The core carries every catalog's *code* -- one copy, nested in every
    plugin -- so shipping a kind and offering it are two different things, and
    this is where the second one is said. Without it ``<cmd> guide`` told a
    signal-scattering user where their design targets were kept, of which there
    are none.
    """
    from .applications.catalog import Catalog

    return (Catalog,)


def verbs():
    """This product's own verbs on the command line, in help order.

    The core's five are about a *run*, which is the same five questions for
    every plugin built here. Designing an antenna is not one of them -- it
    names this product's own topologies, and the core may not know they exist
    -- so the verbs for it are this product's, reached through this seam the
    way everything else product-shaped is (``agent/``).
    """
    from .agent import design

    return (design,)


def guide_sections():
    """This product's half of ``<cmd> guide``: ``(title, body)`` pairs, in
    reading order.

    One section per registered topology, iterated rather than listed, so a
    fourth design is guided by the line it already adds to ``design/registry``
    -- and one section before them on what a design *is* here, because the
    command line cannot draw one and an agent otherwise learns three
    topologies it has no way to place -- and one on arrays, because nothing
    else on the page says that a port count and a beam are lines of the
    settings file, or where in the dump an array's answer is.
    """
    from .design import registry
    from .ports import MAX_PORTS

    sections = [
        ("Designing an antenna, if the board has none yet", _DESIGNING),
        (
            "Simulating a phased array or a MIMO antenna",
            _ARRAYS.replace("{{max_ports}}", str(MAX_PORTS)),
        ),
        ("Where this product's own code is", _code_map()),
    ]
    for design in registry.DESIGNS:
        sections.append((f"Design: {design.name}", design.guide(GUIDE_F0_GHZ)))
    return tuple(sections)


_DESIGNING = """\
**A run simulates whatever antenna the board already has.** The copper can be
drawn by hand, imported, bought as a module footprint or generated by one of
the designs below -- the solver reads plotted gerbers and knows nothing about
where the shape came from. All a board needs to be simulated is a feed marker
saying which point is driven and which way the antenna runs from it, and
`preflight` names that -- and anything else -- that is missing.

That marker is what `port` places, and it is the whole of what a board with
its antenna already on it needs:

    {{command}} port --board <board>   # says where the board is and what is
    #     marked on it, then refuses until you say where the port goes:
    {{command}} port --board <board> --at <x>,<y> --toward <x>,<y>

`--at` is the driven point, on the feed line. `--toward` is any point on the
antenna the feed runs into -- the arrow is aimed from the first at the second
and only the direction is kept, so anywhere along the copper will do. Both are
KiCad millimetres, the coordinates every answer here prints and the ones
KiCad's own status bar shows. Two points rather than an angle or a direction,
because a sign in the wrong frame is the easiest thing on this page to get
wrong and the hardest to see on the board.

Run it again and the marker *moves* rather than gaining a second. The designs
below place the same marker for you, so nothing after this is needed for a
board you are designing from scratch.

An array or a MIMO antenna has one marker per element, numbered -- see
*Simulating a phased array or a MIMO antenna* below.

The designs are a *convenience for a board that has no antenna yet*, not a
catalog of what can be simulated. A design is a topology: the shape the copper
is drawn in. The flow, so that the numbers a run reports have somewhere to
come from:

  1. Mark the area the antenna may use: an *area marker*, a rectangle plus an
     arrow footprint saying where the copper may go and which edge the feed
     enters from. `design area --at <x>,<y>` draws one, centred where you say
     in the board's own millimetres -- run it without `--at` and it reports
     the board outline to aim inside. `--feed-edge bottom|top|left|right` says
     which side the feed comes in from, and so which way the antenna runs;
     the starter rectangle turns with it. `--feed-frac 0..1` says where along
     that edge the feed enters, measured from the edge's smaller coordinate;
     it is slid clear of the corners and the answer says where it ended up.
     A port marker goes down on that feed point with it, so an area marked
     here is already enough to simulate whatever copper ends up inside it.
  2. Pick a topology and a target frequency. Every knob below is seeded from
     the quarter wave at that frequency, and each one is a line of the
     settings file -- `scan.<design>.<knob>`, in mm. `design show` prints the
     ones that are missing, already filled in, to be pasted in.
  3. Scan, or sweep by hand. The window's Scan step sweeps one knob --
     solving each candidate and scoring it against the target -- and *what* it
     sweeps is lines of the settings file rather than anything it asks for:

         scan.<key>.param: <knob>       # which knob is swept, by its key
         scan.<key>.count: 5            # how many candidates, 1..50
         scan.<key>.<knob>.min: <mm>    # the two ends of the ladder, on the
         scan.<key>.<knob>.max: <mm>    #   swept row only
         scan.<key>.<knob>: <mm>        # every other row's fixed value

     Write those and the Scan step runs exactly that sweep: it reads them when
     the window opens. Only the swept row's bounds are read, and leaving them
     blank on the resonant-length row sweeps a band around the quarter wave
     instead. Two things to know: the window *rewrites* this file when it
     closes and when it starts a run, so edit it with the window shut, and
     placing a fresh area marker in the window clears the saved sweep (its
     rows described an area that is gone) -- so mark the area first and set
     the sweep after. Nothing on this command line reads any of these keys,
     and no verb here starts a scan.

     With no window, a sweep is the loop the section above describes, one
     board copy per candidate: `cp` the board into its own folder, write the
     candidate's geometry into that copy's settings file, `design place`, `run
     start`, and compare the reports. That loop sweeps anything, not one knob,
     and every candidate stays on its own board. Many solver runs either way
     -- this is the expensive step, and a `--grid-only` pass on the first copy
     is worth the minute it costs.
  4. Place the footprint: `design place`. It is generated -- the radiator is
     the pad, so it carries a net, and pad 1 is always the feed. A board that
     has been scanned places the scan's measured winner; one that has not
     places the geometry the settings file describes, and says that nothing
     simulated it. The answer carries the placed footprint's id (its uuid in
     the .kicad_pcb), which is how it is found again -- every generated
     antenna reads AE**. The port marker moves onto the feed the geometry was
     solved to, so `preflight` has nothing left to say about ports.
  5. Simulate the whole board. That is what `run start` does, and what
     `results show` reads back.

Steps 1, 2 and 4 are `design area` / `design show` / `design place` here, and
a board that arrived with its antenna already on it skips all of them -- it
needs `port` and nothing else. `design area`, `design place` and `port` are
the only commands on this command line that *write* the board file, so the
board must not be open in KiCad while they run (they say so rather than losing
the placement).

That loop, as commands (`<key>` is a design key from the sections below):

    {{command}} design area  --board <board> --design <key>   # says where the
    #     board is and refuses until you say where the area goes; then:
    {{command}} design area  --board <board> --design <key> --at <x>,<y>
    {{command}} design show  --board <board> --design <key>   # reads only
    # it refuses until this design's knobs are in the settings file, and
    # prints the lines to add -- one per knob, in mm:
    #     scan.<key>.<knob>: <mm>
    {{command}} design show  --board <board> --design <key>   # ...again, to check
    {{command}} design place --board <board> --design <key>   # writes the board,
    #     copper and port marker both; `port` moves that marker afterwards
    {{command}} preflight    --board <board> --settings <file>  # ...then the loop
    #     above, which is where that settings file gets run

`design show` is the one to run first and after every edit. It refuses a form
whose knobs are missing and prints them filled in with this design's own
starting values — on their own lines, ready to paste, which the sections below
are not (their `#` notes are this page's). Given a complete form it prints the
marker as it decodes, the geometry the knobs come to inside it, the footprint
that would be written, and any copper already under it. Both it and `design
place` take `--settings <file>` like `run start` and `preflight`, and
`--from form` /
`--from scan` to say whose geometry to place when the board has a saved scan.

What is *not* here: starting a sweep. Step 3 is the window's, so a board with
no scan places the geometry the form describes and every answer about it says
that nothing simulated it. `run start` then measures what was placed, which is
the honest version of the same question one candidate at a time.

**Replacing an antenna this placed.** No verb removes one, because there is
nothing special to remove: the copper is an ordinary footprint on the board,
and `design place` already answered with the id that finds it --

    Id:      <uuid> (the footprint's uuid in the .kicad_pcb)

the `footprint_id` field under `--json`. Keep it: every generated antenna
carries the reference `AE**`, so on a board that has held two of them nothing
else tells them apart, and the overlap refusal reports coordinates rather than
the footprint in the way. With the id, the delete is mechanical --
`grep -n <id> <board>.kicad_pcb` lands inside the `(footprint ...)` block that
is the antenna, and dropping that block removes it; in KiCad, it is the
footprint at the feed point the same answer printed. Then place again. The
area marker and the port marker are separate footprints and stay where they
are; the next `design place` moves the port onto the new feed. Place twice
without that delete and it is refused, because the new copper lands on the
old: `--allow-overlap` would put both antennas in the area at once, which is
not a variant of either.

So for anything more than one replacement, don't delete -- copy. A pristine
board file per candidate (step 3 above) keeps every variant placed, simulated
and readable side by side, and the copies are what let them run at the same
time."""

_ARRAYS = """\
**An array is a board with several feeds, and the settings file says how many.**
There is no array design: draw or place the elements as for one antenna --
`design place` puts a designed element down as port 1 -- copy them however
KiCad copies, and mark each element's feed with its own numbered port marker.
Up to {{max_ports}} ports. The same keys serve a MIMO pair: two ports, no beam.

    {{command}} port --board <board> --port 1 --at <x>,<y> --toward <x>,<y>
    {{command}} port --board <board> --port 2 --at <x>,<y> --toward <x>,<y>
    #   ...one per element. A marker's number is its port, and port order is
    #   the order of every per-port list below. An unnumbered marker (one
    #   `port` placed without --port) is port 1, so --port 1 moves it.

Then the settings file -- none of these keys is in a starter, so add them:

    port_count: 4              # how many ports the run has; blank is 1
    driven_ports:              # e.g. 1 3; blank drives every port
    adv.port_resistance: 50    # blank takes the target's impedance; ports a
                               #   solve does not drive are terminated in it,
                               #   so inf or none is refused at two ports
    port2_layer:               # port 2's copper layer (F_Cu, In1_Cu ...) when
                               #   not feed_layer's; one key per port
    beam: steer                # none | steer | weights; blank is none
    beam_theta_deg: -30:15:30  # steer: tilt from broadside, a value or
                               #   from:step:to (one beam per angle)
    beam_phi_deg: 90           # steer: which way it tilts, a value or a range
    beam_amplitude:            # one per port, in port order; blank is all 1
    beam_phase_deg:            # weights: one per port, in degrees; required

**The angles, in the board's frame.** θ 0 is broadside, straight out of the
F.Cu side; 90 is along the board. φ is measured around the board's normal from
KiCad +x (right): φ 0 tilts the beam toward +x, φ 90 toward KiCad −y -- up the
screen, since KiCad's y grows downward. So a row of elements along KiCad's y
steers in φ 90, one along x in φ 0. Both angles may be ranges at once: every
θ, φ pair is a beam.

**The modes.** `none` reports each element's own (embedded) pattern and the S
matrix between the ports -- all a MIMO antenna wants. `steer` phases the
driven ports so the beam points at θ, φ; `beam_amplitude` is then a taper
(lower outer ports: weaker side lobes, a wider beam). `weights` drives every
port at `beam_amplitude` and `beam_phase_deg` as given -- an array whose
phases come from its feed network. A beam needs two driven ports; a port not
driven is written amplitude 0 whatever its cell says, and a driven port's
amplitude must be above 0 (untick it in `driven_ports` instead). Every refusal
names the key.

**What it costs.** One solve per *driven* port: a four-element array is four
single-element runs back to back (a 1 x 4 patch on a 0.5 mm cell: 830 s). A
beam costs no solve of its own -- the solver combines the per-port solves
into it -- so a scan of thirty angles costs what one beam does. The flip side:
the beam is fixed when the run starts, and asking another one later is the
whole solve again. Put every angle you will want in one run, as a range.

    {{command}} preflight  --board <board> --settings my.yaml
    {{command}} run start  --board <board> --settings my.yaml --grid-only
    #   the run's own config, simulation/{{results}}/<id>/{{config}}, should hold
    #   one feed_ports entry per port, flow: antenna, and the beams: block
    {{command}} run start  --board <board> --settings my.yaml

`preflight` refuses a port count the markers do not reach and numbering that
skips or repeats; a marker past the count is named in a warning and left out.

**Reading an array's answer.** `results show`'s pass/warn/fail table is port
1's -- port 1 driven, the others terminated -- not the array's. The array's
numbers are in the file its `Read it:` line names (`data` under `--json`),
the run's bare JSON; any JSON reader will do:

    .ports[]       {port, data}  each element's embedded pattern; data.metrics
                   .gain is its peak gain in dBi
    .beams.list[]  one per beam: name, steer [θ, φ] asked, peak [θ, φ] reached,
                   entries (the amp@phase each port was driven at), tarc,
                   active[] {port, db, vswr} -- each driven port's reflection
                   with every port on -- and data, the beam's own report
                   (data.metrics.gain is its gain in dBi)
    .sparams       fGHz plus s11, s21, s21p ... -- the S matrix in dB and degrees
    .mimo          ecc (port pairs, from the patterns), eccS (from S), totalEff
                   per port, at fGHz

Three things that read wrong the first time. `tarc` is linear: 20·log10 of it
is the dB the report page shows. `peak` keeps θ at or above 0, so a beam
steered to θ −30, φ 90 reports a peak near θ 25, φ 267 -- the same direction.
And a peak short of the angle steered to is real: the element's own pattern
pulls the product toward broadside (5° short at ±30° on the 1 x 4 patch).
`results show --draw` answers with the report page, which draws every
element, every beam and the scan as tables and plots for a person."""


def _code_map():
    """Where this product's own modules are, resolved off this file so the
    paths are true wherever the plugin was installed. Read-only pointers: the
    install is the shipped artifact, and the place to *change* any of it is
    the repository these were assembled from."""
    import os

    root = os.path.dirname(os.path.abspath(__file__))
    rows = [
        ("design/", "one module per topology; its docstring is the explanation"),
        ("design/registry.py", "the list of them"),
        (
            "design/placement.py",
            "a design's knobs turned into copper on the board — what the "
            "window's Footprint step and `design place` share",
        ),
        ("markers/", "the area and feed markers a board carries"),
        ("config.py", "the runner YAML a run writes, key by key"),
        ("runjob.py", "this file: the answers the shared run flow asks a product for"),
    ]
    lines = ["The topologies and the config writer are this product's own:", ""]
    for name, what in rows:
        lines.append(f"  {os.path.join(root, name)}")
        lines.append(f"      {what}")
    return "\n".join(lines)
