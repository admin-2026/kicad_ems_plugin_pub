"""The shared form (gui.model): one value behind every page that shows it.

The run page and each designer build their own band, Speed and Advanced
widgets over one datastore, which the shell syncs as the user switches pages
and flushes before it saves. A page that answers nothing to that sync
(``shared_snapshot`` left at BookPage's no-op) opens every other page on a
blank band and never takes an edit made there -- the si window did exactly
that, so the sweep's mesh ceiling never reached its Simulate page and the same
copper was judged on two different meshes.

This builds the product's real window on the wx stand-in and switches pages
through the shell's own ``_select``, over a book that remembers its pages.

    python3 tests/test_shared_form.py   (or pytest)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fake_pcbnew  # noqa: E402,F401  (a pcbnew with a board in it)
import wx_stub  # noqa: E402,F401  (installs the empty wx / pcbnew)
from bare_package import load, run_module_tests  # noqa: E402
from test_window import _shell  # noqa: E402

settings = load("emkit.settings")
options = load("emkit.options")

# The field typed in these tests: the Advanced pane's mesh ceiling, which every
# product's pages share -- and the one whose loss judged the same si copper on
# two meshes.
FIELD = options.adv_key("cell_max_mm")


class _Book:
    """The page book, as far as the shell's switching reads it."""

    def __init__(self, pages):
        self.pages = pages
        self.selection = 0

    def GetSelection(self):
        return self.selection

    def ChangeSelection(self, index):
        self.selection = index

    def GetPage(self, index):
        return self.pages[index]

    def GetCurrentPage(self):
        return self.pages[self.selection]


def _window():
    window = _shell()
    window.book = _Book(window.pages())
    return window


def _form_pages(window):
    """Every page carrying the shared form, the primary first."""
    return [page for page in window.pages() if page.shared_snapshot()]


def _type(page, key, value):
    """Edit one shared field on ``page`` the way its own widgets would hold
    it -- through the page's snapshot, so the test names no widget."""
    data = page.shared_snapshot()
    data[key] = value
    page.shared_restore(data)


def test_every_form_page_shares_with_the_primary():
    window = _window()
    pages = _form_pages(window)
    assert pages[0] is window.primary, "the primary page carries no shared form"
    assert len(pages) > 1, "no designer shares the form with the primary page"


def test_the_model_opens_on_the_primary_pages_form():
    """A designer opened first shows the form the settings file holds -- the
    band above all -- not a blank one: the model is seeded from the primary
    page as it loads."""
    window = _window()
    primary = window.primary.shared_snapshot()
    assert primary and window.model.data.items() >= primary.items()


def test_a_field_typed_on_one_page_is_the_field_on_every_other():
    window = _window()
    pages = _form_pages(window)
    for source in pages:
        window._select(window.pages().index(source))
        _type(source, FIELD, "0.25")
        for target in pages:
            if target is source:
                continue
            window._select(window.pages().index(target))
            assert target.shared_snapshot()[FIELD] == "0.25", (
                f"{type(source).__name__} -> {type(target).__name__}"
            )
            window._select(window.pages().index(source))
        _type(source, FIELD, "")


def test_a_save_from_a_designer_writes_what_it_shows():
    """The shell flushes the visible page into the model and the model onto
    the primary page, whose snapshot is what the file holds."""
    window = _window()
    designer = _form_pages(window)[1]
    window._select(window.pages().index(designer))
    _type(designer, FIELD, "0.3")
    saved = {}
    real = settings.save_pages
    settings.save_pages = lambda pages: saved.update(settings.collect(pages))
    try:
        window.save_settings()
    finally:
        settings.save_pages = real
    assert saved[FIELD] == "0.3"


def test_the_excitation_is_the_run_pages_own():
    """What drives a run (Advanced > Excitation) is saved with the Simulate
    page and drawn on no designer's pane: a scan scores a band, which only the
    pulse measures. The Touchstone tick beside the bare-JSON one is the shared
    pane's, so every page has it."""
    window = _window()
    keys = set(window.primary.excitation.snapshot())
    assert keys and keys <= set(window.primary.settings_snapshot())
    for page in _form_pages(window)[1:]:
        assert getattr(page, "excitation", None) is None
        assert not keys & set(page.settings_snapshot())
        assert "output_snp" in page.shared_snapshot()


if __name__ == "__main__":
    run_module_tests(globals())
