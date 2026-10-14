"""The settings reference as data: what each knob does, read off the page.

``help/settings.html`` -- the guide the About page opens, with this product's
half spliced in on the way into the package -- is the one place a knob is
explained. Every row of it that is a knob is tagged with the key it is known by
(``<tr data-key="cell_mm">``), and this module reads those rows back as plain
text, so the two other places that explain a knob say what the page says:

    tip       the knob's tooltip in the window
    comment   the comment above its line in the run's config.yaml
              (config.ConfigWriter)

There is no second copy to keep in step: edit the row. The key is the one the
window shows in brackets -- the config key, or for a knob with no line of its
own in the config the form key (``include_mask``, ``auto_rotate``). A product's
half is spliced in above the shared tables, so where both describe one key (a
flow whose own box owns ``fmax_ghz``) the product's row, the one describing the
box actually drawn, comes first and wins.

Pure stdlib, like everything the command line reads.
"""

import functools
import html.parser
import os
import textwrap
from typing import NamedTuple

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "help", "settings.html")

# The width config.yaml's comments are wrapped to.
WIDTH = 79


class Row(NamedTuple):
    """One knob's row, as plain text."""

    where: str  # the heading it sits under: "Advanced · Mesh"
    label: str  # what the window calls it
    what: str  # what it does
    default: str  # what it is when left alone


class _Reader(html.parser.HTMLParser):
    """Every tagged row's three cells, with the heading above the table."""

    def __init__(self):
        super().__init__()
        self.rows = {}
        self._heading = ""
        self._key = None  # the tagged row being read
        self._cells = []
        self._text = None  # the heading or cell being collected

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._key = dict(attrs).get("data-key")
            self._cells = []
        elif tag == "h2" or (tag == "td" and self._key):
            self._text = []

    def handle_endtag(self, tag):
        if tag == "h2" and self._text is not None:
            self._heading = _plain(self._text)
            self._text = None
        elif tag == "td" and self._text is not None:
            self._cells.append(_plain(self._text))
            self._text = None
        elif tag == "tr" and self._key:
            cells = (self._cells + ["", "", ""])[:3]
            self.rows.setdefault(self._key, Row(self._heading, *cells))
            self._key = None

    def handle_data(self, data):
        if self._text is not None:
            self._text.append(data)


def _plain(parts):
    """Collected text with the page's line wrapping (and its no-break spaces)
    folded to single spaces."""
    return " ".join("".join(parts).split())


@functools.cache
def rows():
    """Every tagged row of the installed page, by key. Empty when the page is
    missing: a partial install loses its explanations, not its runs."""
    reader = _Reader()
    try:
        with open(PAGE, encoding="utf-8") as handle:
            reader.feed(handle.read())
    except OSError:
        return {}
    return reader.rows


def tip(key):
    """The tooltip for knob ``key``: what it does, then its default -- "" for
    a key the page has no row for."""
    row = rows().get(key)
    return f"{row.what}\nDefault: {row.default}" if row else ""


def comment(key, indent=""):
    """The comment config.yaml carries above ``key``'s line: where the knob is
    in the window and what it is called there, then its tooltip -- wrapped,
    every line at ``indent``. [] for a key the page has no row for."""
    row = rows().get(key)
    if row is None:
        return []
    prefix = indent + "# "
    lines = []
    for text in (f"{row.where}: {row.label}", *tip(key).splitlines()):
        lines += textwrap.wrap(
            text,
            WIDTH,
            initial_indent=prefix,
            subsequent_indent=prefix,
            break_on_hyphens=False,
        )
    return lines
