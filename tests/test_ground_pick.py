"""The Area box's Ground-layer pick and its two Net pickers (no KiCad, no wx).

A design that radiates against a plane rather than against the pour beside it
(``AntennaDesign.needs_ground_plane`` -- the patch) grows one more control in
the Antenna area box, naming the copper layer the board's own pour has to cover
the area on. It draws nothing; it is the answer the advisory checks need before
they can tell "a plane is detuning this antenna" from "this antenna has no
plane" (markers/area_checks.py, check 5) -- and the layer the scan splices that
plane onto (design/wizard_scan.py).

So what is checked here is the seam: the picker exists for the designs that
want it and for no others, it defaults to the layer that is nearly always
right, it never offers the layer the antenna is fed on, it survives a save --
the section's, and the designer page's own trip to the settings file -- and the
pick reaches the page every other reader asks.

Beside each layer picker, on the same row, sits a **net** picker -- the other
half of the same question, and one class for both rows (``area.NetPick``). The
copper the wizard places on a layer is a pad on a face and filled zones between
them (design/footprints.py); a pad's net is the board's to give, a zone's is
nobody's until somebody picks one, so each row asks for a net exactly while its
own layer is an inner one. Neither guesses a net from its name.

    python3 tests/test_ground_pick.py
"""

import contextlib
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: F401,E402  (installs wx / pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

area = load("gui.sections.area")
board_mod = load("emkit.gui.board")
marker = load("emkit.gui.sections.marker")
placement = load("design.placement")
registry = load("design.registry")
wizard_page = load("gui.pages.wizard")
wx = wx_stub.wx


PATCH = registry.by_key("patch")


@contextlib.contextmanager
def _stackup(copper):
    """Pretend the open board has these copper layers -- off the board the
    plugin reads the two-layer fallback, and the pick this file is about only
    has room to move on a board with more than two."""
    original = board_mod.board_layer_names
    board_mod.board_layer_names = lambda: (list(copper), max(1, len(copper) - 1))
    try:
        yield
    finally:
        board_mod.board_layer_names = original


class _Page:
    """Just what the area section reads off its designer page."""

    class _Host:
        def target_freq_ghz(self, default=None):
            return 2.45

    def __init__(self, design):
        self.scroll = object()
        self.design = design
        self.host = self._Host()
        self.wrapped = []

    def register_wrap(self, label):
        self.wrapped.append(label)

    def _relayout_scroll(self):
        pass

    def refresh_area_checks(self):
        pass


def _section(design):
    """A real area section for ``design``, off the board (pcbnew is stubbed,
    so the layer list is the two-layer fallback: F_Cu, B_Cu)."""
    return area.AreaSection(_Page(design), wx.BoxSizer())


@contextlib.contextmanager
def _multilayer():
    """A patch section on a four-layer board, where the ground pick has
    somewhere to go. The stackup stays faked for the whole block: the picker
    re-reads the board every time the feed pick moves."""
    with _stackup(["F_Cu", "In1_Cu", "In2_Cu", "B_Cu"]):
        yield _section(PATCH)


def _needs_a_plane():
    return [d for d in registry.DESIGNS if d.needs_ground_plane]


# --------------------------------------------------------------------------- #
# Who gets one
# --------------------------------------------------------------------------- #
def test_only_a_design_that_radiates_against_a_plane_gets_the_picker():
    assert [d.key for d in _needs_a_plane()] == ["patch"]
    for design in registry.DESIGNS:
        section = _section(design)
        wanted = design.needs_ground_plane
        assert (section.ground_layer is not None) is wanted, design.key
        # A design with no plane answers "no plane" rather than a layer name
        # nobody picked: the checks read that as "ask the other questions".
        assert bool(section.ground_layer_name()) is wanted, design.key


def test_the_pick_defaults_to_the_bottom_copper():
    # The plane on the two-layer board a patch is nearly always drawn on. It is
    # a default for a pick, not for a missing input -- the picker shows it.
    section = _section(PATCH)
    assert section.ground_layer_name() == "B_Cu"


def test_the_pick_follows_the_user():
    with _multilayer() as section:
        section.ground_layer.SetStringSelection("In2_Cu")
        assert section.ground_layer_name() == "In2_Cu"


# --------------------------------------------------------------------------- #
# The feed layer is not on offer
# --------------------------------------------------------------------------- #
def test_the_feed_layer_is_left_out_of_the_list():
    # One layer can't be both the antenna and its reference: the layer the feed
    # is on is not a plane the user may pick.
    section = _section(PATCH)
    assert section.feed_layer_name() == "F_Cu"
    assert section.ground_layer.GetStrings() == ["B_Cu"]


def test_moving_the_feed_layer_rebuilds_the_list():
    section = _section(PATCH)
    section.feed_layer.SetStringSelection("B_Cu")
    section.feed_layer.fire("EVT_CHOICE")
    assert section.ground_layer.GetStrings() == ["F_Cu"]
    assert section.ground_layer_name() == "F_Cu"


def test_a_pick_the_feed_layer_takes_moves_off_it():
    # The user picks an inner plane, then feeds the antenna on it: the pick
    # cannot stand, so it falls back to the bottom copper rather than name a
    # layer the list no longer offers.
    with _multilayer() as section:
        section.ground_layer.SetStringSelection("In1_Cu")
        section.feed_layer.SetStringSelection("In1_Cu")
        section.feed_layer.fire("EVT_CHOICE")
        assert section.ground_layer.GetStrings() == ["F_Cu", "In2_Cu", "B_Cu"]
        assert section.ground_layer_name() == "B_Cu"


def test_a_surviving_pick_is_kept_when_the_list_is_rebuilt():
    with _multilayer() as section:
        section.ground_layer.SetStringSelection("In2_Cu")
        section.feed_layer.SetStringSelection("In1_Cu")
        section.feed_layer.fire("EVT_CHOICE")
        assert section.ground_layer_name() == "In2_Cu"


# --------------------------------------------------------------------------- #
# The nets that copper joins
# --------------------------------------------------------------------------- #
@contextlib.contextmanager
def _nets(*names):
    """Pretend the open board has these nets, for the Net pickers to offer."""
    original = board_mod.board_net_names
    board_mod.board_net_names = lambda: list(names)
    try:
        yield
    finally:
        board_mod.board_net_names = original


@contextlib.contextmanager
def _inner_plane():
    """A patch whose plane is on an inner layer -- where the placement puts a
    filled zone, and so the one case where its net is asked for."""
    with _multilayer() as section:
        section.ground_layer.SetStringSelection("In2_Cu")
        section.ground_layer.fire("EVT_CHOICE")
        yield section


def test_a_net_is_offered_but_never_guessed():
    # Every net on the board, behind the "no net" entry a fresh picker sits on:
    # which net a piece of copper belongs to is not something to infer from a
    # name, so unpicked means unpicked and the placement says so.
    with _nets("GND", "ANT_FEED"), _inner_plane() as section:
        choice = section.ground_net.choice
        assert choice.GetStrings() == [area.NO_NET, "GND", "ANT_FEED"]
        assert section.ground_net_name() == ""
        choice.SetStringSelection("GND")
        assert section.ground_net_name() == "GND"


def test_only_a_design_with_a_plane_is_asked_for_a_ground_net():
    for design in registry.DESIGNS:
        section = _section(design)
        wanted = design.needs_ground_plane
        assert (section.ground_net is not None) is wanted, design.key
        assert section.ground_net_name() == "", design.key  # nothing picked yet


def test_neither_row_asks_for_a_net_where_its_copper_is_a_pad():
    """One rule, and both rows follow it. On a face the placement puts down a
    pad -- the feed pad carrying the antenna, a pad the size of the area
    carrying the plane -- and a pad's net is the board's to give, so there is
    nothing here to ask. Between the faces KiCad draws no pad at all, the
    copper is filled zones, and the question is the user's to answer."""
    with _nets("GND", "ANT_FEED"), _multilayer() as section:
        rows = (
            (section.feed_net, section.feed_layer, "In1_Cu"),
            (section.ground_net, section.ground_layer, "In2_Cu"),
        )
        for pick, layer, inner in rows:
            # As placed, both layers are faces: no net row on either.
            assert (pick.label.shown, pick.choice.shown) == (False, False)
            pick.choice.SetStringSelection("GND")
            assert pick.name() == ""  # a left-over pick is not an answer
            layer.SetStringSelection(inner)
            layer.fire("EVT_CHOICE")
            assert (pick.label.shown, pick.choice.shown) == (True, True)
            assert pick.name() == "GND"

    # ...and moving back onto a face takes the question away again.
    with _nets("GND"), _inner_plane() as section:
        section.ground_layer.SetStringSelection("B_Cu")
        section.ground_layer.fire("EVT_CHOICE")
        assert section.ground_net.choice.shown is False
        assert section.ground_net_name() == ""


def test_a_net_made_since_the_page_was_built_turns_up_in_the_pickers():
    # Nets are made in the schematic and the editor while the wizard is open,
    # so the lists are read again whenever the page comes back to the board --
    # keeping a pick the board still has.
    with _nets("GND"), _inner_plane() as section:
        section.ground_net.choice.SetStringSelection("GND")
    with _nets("GND", "ANT_FEED"):
        section.refresh_nets()
        offered = section.ground_net.choice.GetStrings()
        assert offered == [area.NO_NET, "GND", "ANT_FEED"]
        assert section.ground_net_name() == "GND"
    with _nets("VCC"):  # the board it was picked on is not this one
        section.refresh_nets()
        assert section.ground_net_name() == ""


# --------------------------------------------------------------------------- #
# Saving it
# --------------------------------------------------------------------------- #
def test_the_pick_is_saved_and_restored_beside_the_feed_picks():
    section = _section(PATCH)
    section.feed_layer.SetStringSelection("B_Cu")  # frees the top copper
    section.feed_layer.fire("EVT_CHOICE")
    data = section.snapshot()
    assert data["ground_layer"] == "F_Cu"
    # The shared picks are still the base's own, untouched by the addition.
    shared = marker.FeedMarkerSection.snapshot(section)
    assert {key: data[key] for key in shared} == shared

    restored = _section(PATCH)
    restored.restore(data)
    assert restored.ground_layer_name() == "F_Cu"


def test_a_design_without_the_picker_ignores_a_saved_pick():
    # One shared form serves every designer page, so the patch's key reaches
    # the monopole's section too -- and must go nowhere near it.
    section = _section(registry.by_key("lmonopole"))
    section.restore({"ground_layer": "F_Cu"})
    assert "ground_layer" not in section.snapshot()
    assert section.ground_layer_name() == ""


class _Scan:
    """The other section the page's settings hooks touch: its rows are their
    own tests' business (test_scan_section.py), so this one just records --
    but its key namespace is the real one, since that is what the page saves
    the Ground pick under."""

    def __init__(self, design):
        self.design = design
        self.restored = None

    def settings_key(self, *parts):
        return ".".join(("scan", self.design.key) + parts)

    def snapshot(self):
        return {self.settings_key("count"): "5"}

    def restore(self, data):
        self.restored = data


def _settings(section):
    """A stand-in for the designer page, carrying the two sections its settings
    hooks read. The hooks themselves are the real ones, called unbound: the
    page is a panel tree of no use here, and what is under test is which
    sections it hands the settings file."""
    page = type("_SettingsPage", (), {})()
    page.area, page.scan = section, _Scan(section.page.design)
    return page


def test_the_designer_page_writes_the_pick_to_the_settings_file():
    # The bug this pins down: the pick rides the shared form, but the page that
    # persists the shared form is the simulate view, which has no such picker
    # -- so unless this page claims the key it never reaches the file, and the
    # pick comes back as the default on the next launch. It is claimed in this
    # designer's own namespace, beside its rows.
    with _multilayer() as section:
        section.ground_layer.SetStringSelection("In2_Cu")
        page = _settings(section)
        data = wizard_page.DesignWizardPage.settings_snapshot(page)
        assert data["scan.patch.ground_layer"] == "In2_Cu"
        assert data["scan.patch.count"] == "5"  # and the rows still go too

    # A designer with no plane claims no such key.
    plain = _settings(_section(registry.by_key("lmonopole")))
    written = wizard_page.DesignWizardPage.settings_snapshot(plain)
    assert not [key for key in written if key.endswith("ground_layer")]


def test_the_designer_page_reads_the_pick_back_from_the_file():
    with _multilayer() as section:
        page = _settings(section)
        saved = {"scan.patch.ground_layer": "In2_Cu", "scan.patch.count": "5"}
        wizard_page.DesignWizardPage.settings_restore(page, saved)
        assert section.ground_layer_name() == "In2_Cu"
        assert page.scan.restored == saved


def test_one_designer_s_pick_is_not_another_s():
    # The namespace is the point: a key under scan.patch says nothing to a
    # design that keeps its plane somewhere else.
    with _stackup(["F_Cu", "In1_Cu", "In2_Cu", "B_Cu"]):
        page = _settings(_section(PATCH))
        wizard_page.DesignWizardPage.settings_restore(
            page, {"scan.other.ground_layer": "In2_Cu"}
        )
        assert page.area.ground_layer_name() == "B_Cu"  # its own default


def test_the_nets_are_saved_and_read_back_beside_the_pick():
    # Same story as the layer's, and for the same reason: the net pickers live
    # on this page only, so this page claims their keys or the picks are gone
    # on the next launch. In this designer's namespace, beside the rows.
    with _nets("GND", "ANT_FEED"), _multilayer() as section:
        section.feed_layer.SetStringSelection("In1_Cu")
        section.feed_layer.fire("EVT_CHOICE")
        section.ground_layer.SetStringSelection("In2_Cu")
        section.ground_layer.fire("EVT_CHOICE")
        section.feed_net.choice.SetStringSelection("ANT_FEED")
        section.ground_net.choice.SetStringSelection("GND")

        page = _settings(section)
        data = wizard_page.DesignWizardPage.settings_snapshot(page)
        assert data["scan.patch.feed_net"] == "ANT_FEED"
        assert data["scan.patch.ground_net"] == "GND"

        # The file holds the whole window, so the Feed layer (a form-wide key
        # the simulate page writes) comes back with the designer's own.
        fresh = _settings(_section(PATCH))
        wizard_page.DesignWizardPage.settings_restore(
            fresh, dict(data, feed_layer="In1_Cu")
        )
        assert fresh.area.feed_net_name() == "ANT_FEED"
        assert fresh.area.ground_net_name() == "GND"


def test_the_command_line_reads_the_keys_the_window_writes():
    # The file is the seam between the two frontends, so the keys the page
    # writes are the keys `design place` builds its net picks out of.
    ctx = {"feed_layer": "In1_Cu", "ground_layer": "In2_Cu"}
    saved = {"scan.patch.feed_net": "ANT_FEED", "scan.patch.ground_net": "GND"}
    assert placement.form_nets(PATCH, saved, ctx) == {
        "In1_Cu": "ANT_FEED",
        "In2_Cu": "GND",
    }
    assert placement.form_nets(PATCH, {}, ctx) == {}  # netless, as it always was


def test_an_unpicked_net_is_not_written_to_the_file():
    # Nothing there to remember: a blank line in the file would read as a
    # setting somebody made, and the copper lands netless either way.
    with _nets("GND"), _multilayer() as section:
        data = wizard_page.DesignWizardPage.settings_snapshot(_settings(section))
        assert not [key for key in data if key.endswith("_net")]


def test_a_net_the_board_has_not_got_leaves_the_pick_alone():
    # A file written against another board: the saved name is not invented on
    # this one (the net pickers offer what the board has, and nothing else).
    with _nets("GND"), _inner_plane() as section:
        section.restore({"ground_net": "VCC"})
        assert section.ground_net_name() == ""


def test_a_layer_the_board_has_not_got_leaves_the_pick_alone():
    # A settings file written against another board (or hand-edited): the pick
    # keeps the layer this board actually has rather than one nobody can see.
    section = _section(PATCH)
    section.restore({"ground_layer": "In3_Cu"})
    assert section.ground_layer_name() == "B_Cu"


if __name__ == "__main__":
    run_module_tests(globals())
