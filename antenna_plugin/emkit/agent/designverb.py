"""What every product's ``design`` verb opens with: a board, a form, a design.

Both products' designer verbs take the same three things and resolve them in
the same order -- the board first, so an unreadable one is reported as one
rather than as a missing settings file; then the form beside it; then the
design, which a product whose form records one may take from there
(``form_key``) instead of asking for it twice. The design registry is the
product's, so it arrives as its ``designs`` and its ``by_key``; nothing here
names one.
"""

from . import kicad


def add_args(parser, designs, form_key=""):
    """The flags every topic of a ``design`` verb takes: the board, the
    design, and the settings file the geometry is read from. ``--design`` is
    required unless the form can say (``form_key``)."""
    kicad.add_board_arg(parser)
    parser.add_argument(
        "--design",
        required=not form_key,
        default=None,
        choices=sorted(d.key for d in designs),
        help="Which topology (`guide` describes each one and its knobs)"
        + (f"; the settings file's `{form_key}:` line by default" if form_key else ""),
    )
    kicad.add_settings_arg(parser, "the geometry is read from")


def open_design(args, by_key, holds, form_key="", unset=()):
    """``(board, design, form)``. ``holds`` says what the form is read *for*
    (``kicad.form``); ``form_key`` is where a form records its design, with
    ``unset`` the values that mean it records none."""
    from ..sim import simulate

    board = kicad.board(args.board)
    form = kicad.form(args, str(simulate.output_dir(board)), holds)
    key = args.design
    if not key and form_key:
        key = str(form.get(form_key) or "").strip()
        if key in unset:
            key = ""
    if not key:
        raise RuntimeError(
            "say which design: --design <key>"
            + (f", or `{form_key}: <key>` in the settings file" if form_key else "")
        )
    try:
        return board, by_key(key), form
    except KeyError as exc:
        # ``exc.args[0]``: a KeyError's str() wraps its message in quotes.
        raise RuntimeError(
            f"{exc.args[0]} (the settings file's `{form_key}:`)"
        ) from None
