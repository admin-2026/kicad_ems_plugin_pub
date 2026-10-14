"""The saved form: one flat YAML file per board, both frontends' input.

Serialises the shell's widget state to a small YAML file in the board's
``simulation`` folder and restores it when the window opens, so the last-used
application, frequency, speed toggles, Advanced fields, feed-marker sliders,
material picks and each designer's scan rows come back on the next run -- kept
per-project alongside that board's gerbers, config and results. Everything is
stored as flat ``key: value`` string pairs -- no PyYAML dependency (KiCad's
bundled Python may lack it, which is why ``config.py`` hand-writes the runner
YAML too).

**And it is what a run is made of.** ``formparams`` turns this dict into the
run's parameters, so ``run start`` reads this file -- the board's own, or
another one handed to it with ``--settings`` -- and the window reads its live
widgets through the same translation. One vocabulary, two frontends; the file
is the seam and it can be written by hand (``settings init`` writes a starter).

The keys are the form's own, and the value of a *picked* one is the word the
config takes rather than the caption the widget drew beside it (emkit.choices);
``guide`` prints the whole vocabulary, so this file can be read and edited by
something that has never seen the window.

The serialization layer (``path``/``load``/``save``/``read``) takes the target
from the caller, so it stays board-decoupled; ``board_dir`` is the one place
that asks pcbnew where the file goes. ``load`` is best-effort -- a missing or
corrupt file just yields an empty dict and the pages open on their built-in
defaults -- while ``read`` is for a file a caller *named* and so says why it
could not be read.

The widget side is a two-method contract every page implements
(pages.base.BookPage's no-op default; the form pages override)::

    settings_snapshot() -> dict   the page's persisted keys, flat strings
    settings_restore(data)        set them back (and re-derive dependent UI)

A page just aggregates its sections, which each own the mapping between their
own widgets and the flat dict (``snapshot``/``restore``, also the shared
FormModel's shape -- gui.model). One file holds the whole window, so a save
writes every page's keys together (``save_pages``): a page saving its own would
drop the others'.
"""

from pathlib import Path

from .. import product
from . import workfiles

# What the file is called: this flow's own (``workfiles``), not a name spelled
# here. Two plugins built out of this core may be installed at once and opened
# on the same board, and they do not hold the same form -- one shared name is
# each window overwriting the other's whenever it closes. Everything that has
# to *say* the name (a verb's --help, the guide, the help pages) reads it from
# here rather than spelling it again.
FILENAME = workfiles.SETTINGS

_HEADER = (
    f"# {product.NAME} saved settings -- the form a run is built from.\n"
    "# The window rewrites THIS file whenever it closes or starts a run, so\n"
    "# edit a copy and run that (`run start --settings <copy>`) instead.\n"
    "# Every key, and what a picked value may be: `guide`.\n"
)


def path(directory):
    """Where the settings live -- :data:`FILENAME` inside the board's
    ``simulation`` folder, so each project keeps its own form."""
    return Path(directory) / FILENAME


# --------------------------------------------------------------------------- #
# Flat "key: value" YAML (all values are strings)
# --------------------------------------------------------------------------- #
def _dump(data, notes=None):
    lines = []
    for key, val in data.items():
        if notes and key in notes:
            # A comment line: what a writer has to say *about* a key, e.g.
            # which stackup layer a material row is. Rewritten away by the
            # window's own save, like every other comment here.
            lines.append(f"# {notes[key]}")
        lines.append(f"{key}:" if val == "" else f"{key}: {_quoted(val)}")
    return _HEADER + "\n".join(lines) + "\n"


def _quoted(value):
    """``value`` as it has to be written to read back as itself: in quotes
    when, bare, it would read as something else -- a ``#`` after a space (a
    comment), a quote at either end, or space at either end."""
    bare = (
        " #" in value
        or "\t#" in value
        or value[:1] in "'\"#"
        or value[-1:] in "'\""
        or value != value.strip()
    )
    if not bare:
        return value
    # ponytail: no escapes -- a value holding both kinds of quote and a
    # comment marker would not round-trip; nothing the plugin writes does.
    return f"'{value}'" if '"' in value else f'"{value}"'


def _value(text):
    """A value as YAML reads a plain flow scalar: one pair of matching quotes
    taken off (and whatever follows the closing one is a comment), otherwise
    cut at a ``#`` that follows whitespace."""
    text = text.strip()
    if text[:1] in ("'", '"'):
        end = text.find(text[0], 1)
        if end > 0:
            return text[1:end]
    for i, char in enumerate(text):
        if char == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i].rstrip()
    return text


def _parse(text, strict=False):
    """The form in ``text``. ``strict`` (a file somebody named) refuses a key
    written twice, naming both lines, rather than letting the last one win
    unnoticed."""
    data, seen = {}, {}
    for number, line in enumerate(text.lstrip("\ufeff").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        if strict and key in seen:
            raise RuntimeError(
                f"{key} is set twice, on lines {seen[key]} and {number} — say it once"
            )
        seen[key] = number
        data[key] = _value(val)
    return data


def load(directory):
    """The saved settings dict (string values), or ``{}`` if none/unreadable."""
    try:
        return _parse(path(directory).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return {}


def read(file_path):
    """The form saved in ``file_path``, raising RuntimeError naming the file.

    The named-file half of ``load``: a caller that pointed at a settings file
    (``run start --settings``) is told why that one could not be read, rather
    than being handed the empty dict a missing file means to the window."""
    try:
        text = Path(file_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"cannot read the settings file {file_path}: {exc}") from exc
    try:
        data = _parse(text, strict=True)
    except RuntimeError as exc:
        raise RuntimeError(f"{file_path}: {exc}") from None
    if not data:
        raise RuntimeError(f"{file_path} holds no settings: it is empty")
    return data


def write(file_path, data, notes=None):
    """Write ``data`` as the flat form file at ``file_path``. ``notes`` maps a
    key to a comment line written above it."""
    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_dump(data, notes), encoding="utf-8")
    return str(target)


def save(directory, data):
    write(path(directory), data)


def board_dir():
    """This board's ``simulation`` folder -- where the per-project settings
    file lives, beside its gerbers, config and results."""
    import pcbnew

    from .sim import simulate

    return simulate.output_dir(pcbnew.GetBoard())


# --------------------------------------------------------------------------- #
# pages <-> the saved file
# --------------------------------------------------------------------------- #
def collect(pages):
    """Every page's persisted keys in one flat string dict -- what a save
    writes (the pages' key namespaces don't overlap)."""
    data = {}
    for page in pages:
        data.update(page.settings_snapshot())
    return data


def load_into(page):
    """Restore ``page`` from the saved file at launch; a missing or unreadable
    file just leaves its built-in defaults in place. Best-effort: a settings
    file can never keep the window from opening."""
    try:
        data = load(board_dir())
        if data:
            page.settings_restore(data)
    except Exception as exc:
        page.log(f"Could not load saved settings: {exc}")


def save_pages(pages):
    """Write ``pages``' combined form (called when the window closes, when a
    run starts, and when a fresh area marker drops the scan rows); never let a
    save failure interrupt the window."""
    try:
        save(board_dir(), collect(pages))
    except Exception as exc:
        pages[0].log(f"Could not save settings: {exc}")
