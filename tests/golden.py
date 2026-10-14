"""Golden files: text a refactor must leave byte for byte as it was.

``check(name, text)`` compares ``text`` with ``tests/golden/<name>``. A change
that is *meant* to move one regenerates it: run the suite with
``GOLDEN_WRITE=1`` in the assembled tree, read the diff, and copy the file back
to ``plugins/<name>/tests/golden/`` -- the assembled tree is a copy.
"""

import os
import pathlib

GOLDEN = pathlib.Path(__file__).resolve().parent / "golden"


def check(name, text):
    path = GOLDEN / name
    if os.environ.get("GOLDEN_WRITE"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    want = path.read_text(encoding="utf-8")
    assert text == want, f"{name} is not what it was (GOLDEN_WRITE=1 to accept)"
