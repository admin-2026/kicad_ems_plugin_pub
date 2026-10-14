"""The board net that copper the plugin puts down joins (emkit/kicad/nets.py).

Two callers, one rule: the placed antenna footprint's zones and feed pad
(design/footprints._assign_nets) and the wizard's drawn preview
(gui/sections/scan._net_preview) are both handed the user's pick per copper
layer and both end up on it through the two functions checked here. So this
file is about the pick reaching copper -- which item gets handed over is each
caller's own business, and each has its own tests for that.

The items are stand-ins with the three methods the real ones share (a pad, a
zone and -- since KiCad 7 made a copper PCB_SHAPE a connected item -- a filled
polygon graphic all answer to these), because what is under test is the
matching, not pcbnew.

    python3 tests/test_nets.py
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

nets = load("emkit.kicad.nets")
simulate = load("emkit.sim.simulate")

# The stackup every case here runs against: a four-layer board.
COPPER = [("F_Cu", 0), ("In1_Cu", 4), ("In2_Cu", 6), ("B_Cu", 2)]


class _Net:
    """A board net: the object a picked name resolves to."""

    def __init__(self, name):
        self.name = name


class _Board:
    """Just what a net pick is resolved against: the board's nets by name."""

    def __init__(self, *names):
        self.nets = {name: _Net(name) for name in names}

    def FindNet(self, name):
        return self.nets.get(name)


class _Item:
    """A piece of copper on one layer -- pad, zone or filled polygon alike."""

    def __init__(self, layer_id):
        self.layer_id = layer_id
        self.net = None

    def IsOnLayer(self, layer_id):
        return self.layer_id == layer_id

    def SetNet(self, net):
        self.net = net

    def SetNetCode(self, code):
        assert code == 0, code  # the only code this module sets by number
        self.net = None

    @property
    def net_name(self):
        return self.net.name if self.net else ""


def _stackup(copper=COPPER):
    """Answer the board's copper layers without a board (simulate reads a real
    one). Returns the original, for the caller to put back."""
    original = simulate.copper_layers
    simulate.copper_layers = lambda board: list(copper)
    return original


def _by_layer(board, picks, copper=COPPER):
    original = _stackup(copper)
    try:
        return nets.by_layer(board, picks)
    finally:
        simulate.copper_layers = original


# --------------------------------------------------------------------------- #
# Resolving the pick
# --------------------------------------------------------------------------- #
def test_a_pick_resolves_to_the_layer_and_the_net_it_names():
    board = _Board("GND", "ANT_FEED")
    found = _by_layer(board, {"In1_Cu": "ANT_FEED", "B_Cu": "GND"})
    named = {layer: net.name for layer, net in found.items()}
    assert named == {4: "ANT_FEED", 2: "GND"}


def test_nothing_picked_resolves_to_nothing():
    assert _by_layer(_Board("GND"), {}) == {}


def test_a_net_the_board_has_not_got_is_refused_not_skipped():
    # Silently dropping it would put the copper down netless while the wizard
    # said otherwise -- the pick exists precisely so that doesn't happen.
    try:
        _by_layer(_Board("GND"), {"In1_Cu": "VSS"})
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "VSS" in str(exc)


def test_a_layer_the_board_has_not_got_is_refused_too():
    try:
        _by_layer(_Board("GND"), {"In5_Cu": "GND"})
        assert False, "expected RuntimeError"
    except RuntimeError as exc:
        assert "In5_Cu" in str(exc)


# --------------------------------------------------------------------------- #
# Putting copper on it
# --------------------------------------------------------------------------- #
def test_every_item_joins_the_net_of_the_layer_it_is_on():
    board = _Board("GND", "ANT_FEED")
    found = _by_layer(board, {"In1_Cu": "ANT_FEED", "In2_Cu": "GND"})
    items = [_Item(4), _Item(4), _Item(6), _Item(0)]
    nets.apply(items, found)
    assert [item.net_name for item in items] == ["ANT_FEED", "ANT_FEED", "GND", ""]


def test_an_item_on_a_layer_nobody_picked_for_is_put_back_on_no_net():
    """The clearing half, which is what makes this safe to call on a *redrawn*
    thing: the wizard's preview reuses its shapes, so one that has just moved
    off a layer with a net -- the candidate spilling out of the area and onto
    the marker's User layer -- must not keep the net it had there."""
    board = _Board("ANT_FEED")
    item = _Item(4)
    nets.apply([item], _by_layer(board, {"In1_Cu": "ANT_FEED"}))
    assert item.net_name == "ANT_FEED"
    item.layer_id = 101  # a User layer: not copper, nothing picked for it
    nets.apply([item], _by_layer(board, {"In1_Cu": "ANT_FEED"}))
    assert item.net_name == ""
    # ...and so is one whose layer keeps its pick after the pick is dropped.
    item.layer_id = 4
    nets.apply([item], _by_layer(board, {}))
    assert item.net_name == ""


if __name__ == "__main__":
    run_module_tests(globals())
