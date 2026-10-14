"""Which tier a pytest run is: everything but the board tests, or only them.

The board tier needs KiCad's own ``pcbnew`` (kicad_board.py), and the rest of
the suite installs a stand-in under that same name (wx_stub.py) as soon as a
module importing it is *collected* -- so the two cannot share a process.
``make test`` runs the whole suite and the board tests skip, once each, with
the reason; ``make test-kicad`` sets ``EMKIT_TIER=board`` and runs only the
files that ask kicad_board for a real board, under KiCad's interpreter, where
they all run.

A file is a board test when it imports anything from kicad_board but
``board_path`` -- which is a file on disk any interpreter can read; the rest
(``fixture``, ``runnable``, ``pcbnew``) are doors to the real library, and a
helper added there tomorrow will be one too. Decided from the text, before
the file is imported, because importing it is what would drag the stand-in
in.
"""

import os
import re

_IMPORT = re.compile(r"^from kicad_board import ([^\n#]*)", re.M)
_ANYWHERE = {"board_path"}


def is_board_test(path):
    text = path.read_text(encoding="utf-8")
    names = {n.strip() for line in _IMPORT.findall(text) for n in line.split(",")}
    return bool(names - _ANYWHERE - {""})


def pytest_ignore_collect(collection_path, config):
    if os.environ.get("EMKIT_TIER") != "board":
        return None
    if collection_path.suffix != ".py" or not collection_path.name.startswith("test_"):
        return None
    return not is_board_test(collection_path)
