"""Unit tests for emkit.settings (the flat-YAML form file).

The pages' own snapshot/restore need wx widgets (tests/test_scan_section.py
covers the wizard's rows), so these cover what is pure: the string round-trip
and the page aggregation a save writes. What the file *means* to a run is
tests/test_formparams.py. Loaded through the bare package, which
skips the __init__ that imports pcbnew:  python3 tests/test_settings.py
"""

import pathlib

from bare_package import load

settings = load("emkit.settings")
settings_verb = load("emkit.agent.verbs.settings")


def test_dump_parse_roundtrip():
    data = {
        "app": "2",
        "freq": "2.45",
        "time": "",  # blank field -> "key:" with no value
        "mur": "true",
        "adv.cell_mm": "0.5",
        "materials.metal0.choice": "Rogers RO4003C",  # internal spaces kept
    }
    assert settings._parse(settings._dump(data)) == data


def test_each_material_row_is_named_after_the_stackup_layer_it_is():
    """The rows are positional, and which gap `sub1` is is not in its name --
    so `settings init` writes the layer above each row, a gap named by the two
    foils it separates."""
    stack = {
        "stackup": [
            {"type": "copper", "name": "F_Cu"},
            {"type": "core", "name": "dielectric 1"},
            {"type": "copper", "name": "In1_Cu"},
            {"type": "core", "name": "dielectric 2"},
            {"type": "copper", "name": "B_Cu"},
        ]
    }
    copper, gaps = settings_verb._layers(stack)
    assert copper == ("F_Cu", "In1_Cu", "B_Cu")
    assert gaps == ["F_Cu to In1_Cu", "In1_Cu to B_Cu"]
    notes = settings_verb._row_notes(copper, gaps)
    assert notes["materials.metal1.choice"] == "In1_Cu"
    assert notes["materials.sub1.choice"] == "In1_Cu to B_Cu"


def test_a_note_is_written_above_its_key_and_read_back_as_nothing():
    """``settings init`` names the stackup layer each material row is; a
    comment is invisible to the parser, so the form is unchanged by it."""
    data = {"materials.sub0.choice": "FR-4", "freq": "2.45"}
    text = settings._dump(data, {"materials.sub0.choice": "F_Cu to B_Cu"})
    assert "# F_Cu to B_Cu\nmaterials.sub0.choice: FR-4" in text
    assert settings._parse(text) == data


def test_parse_ignores_comments_and_blanks():
    text = "# a comment\n\nfreq: 5.5\n   \nmodel: 1\n"
    assert settings._parse(text) == {"freq": "5.5", "model": "1"}


def test_parse_keeps_value_after_first_colon():
    # Keys never contain a colon; a value that does must survive intact.
    assert settings._parse("note: a: b\n") == {"note": "a: b"}


def test_load_missing_file_is_empty():
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        assert settings.load(pathlib.Path(d) / "nope") == {}


def test_save_then_load():
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        # Parent dir doesn't exist yet -- save must create it.
        target = pathlib.Path(d) / "cfg"
        settings.save(target, {"freq": "0.915", "mur": "false"})
        assert settings.load(target) == {"freq": "0.915", "mur": "false"}


class _Page:
    """Just the settings side of a page (gui.pages.base.BookPage's contract)."""

    def __init__(self, data):
        self._data = data
        self.restored = None

    def settings_snapshot(self):
        return dict(self._data)

    def settings_restore(self, data):
        self.restored = data


def test_a_save_writes_every_pages_keys():
    """One file holds the whole window: the simulate view's form and each
    designer's scan rows go in together, so a page saving alone can't drop
    another's keys."""
    pages = [
        _Page({"freq": "2.45"}),
        _Page({"scan.l-monopole.length.min": "20"}),
        _Page({"scan.ifa.length.min": "8"}),
    ]
    assert settings.collect(pages) == {
        "freq": "2.45",
        "scan.l-monopole.length.min": "20",
        "scan.ifa.length.min": "8",
    }


if __name__ == "__main__":
    import sys

    fns = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in fns:
        # Skip the fixture-based cases when run without pytest.
        if fn.__code__.co_argcount:
            print(f"SKIP {name} (needs pytest fixtures)")
            continue
        try:
            fn()
            print(f"ok   {name}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL {name}: {exc}")
    sys.exit(1 if failed else 0)
