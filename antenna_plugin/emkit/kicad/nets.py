"""The board net that copper the plugin puts on the board joins.

Two things the plugin draws in copper have a net to answer for, and both answer
it the same way -- from the user's pick per copper layer (the wizard's Net
pickers, gui/sections/area.py):

    the placed footprint     its zones and its feed pad (design/footprints.py)
    the drawn preview        the sketch's filled polygons (markers/preview.py)

so the two lines that are the same for both live here: turn ``{copper suffix:
net name}`` into ``{layer id: net}`` against the open board (``by_layer``), and
put every item on the net of the layer it is on (``apply``) -- ``assign`` being
the two of them with the unpicked rows dropped, which is what a caller wants.
What differs --
which items are handed over -- stays with the caller, because that is where the
knowledge is: a footprint's zones and its feed pad, but never an inverted-F's
short pin.

Anything on a copper layer takes a net: a pad, a zone, and -- since KiCad 7
made a copper ``PCB_SHAPE`` a ``BOARD_CONNECTED_ITEM`` -- a filled polygon
graphic too, which is what lets the sketch be drawn on the net it is being
sketched onto.
"""


def by_layer(board, nets):
    """``{layer id: net}`` for a ``{copper suffix: net name}`` pick, resolved
    against the open ``board``.

    Raises when the board has no such net, or no such copper layer enabled: a
    pick that can't be honoured is copper that would quietly come out on the
    wrong net (or on none), which is exactly the thing the pick was for.
    """
    from ..sim import simulate

    if not nets:  # nothing picked: nothing to resolve, and no board to ask
        return {}
    ids = dict(simulate.copper_layers(board))
    found = {}
    for suffix, name in nets.items():
        net = board.FindNet(name)
        if net is None:
            raise RuntimeError(f"the board has no net named {name}")
        if suffix not in ids:
            raise RuntimeError(f"copper layer {suffix} is not enabled on this board")
        found[ids[suffix]] = net
    return found


def assign(board, items, picks):
    """Put ``items`` on the nets ``picks`` names -- ``{copper suffix: net
    name}`` straight off the pickers, with the layers nobody picked for (and
    the rows that ask nothing, which answer "") dropped.

    The one call every caller makes: a placed footprint's zones and pads, a
    drawn sketch's polygons. An empty pick is still applied, because ``apply``
    also *clears*: a sketch is redrawn item by item, and a shape whose layer
    moved out from under it must not keep the net it had there."""
    wanted = {layer: net for layer, net in picks.items() if layer and net}
    apply(items, by_layer(board, wanted))


def apply(items, nets_by_layer):
    """Put every item of ``items`` on the net picked for the copper layer it is
    on (``by_layer``), and on **no** net where nothing was picked for it.

    The clearing half matters for anything redrawn rather than placed once: the
    wizard's preview reuses its shapes across redraws, so a shape that has just
    moved off a layer with a net -- the candidate spilling out of the area and
    onto the marker's User layer -- must not keep the net it had there.

    ``IsOnLayer`` rather than ``GetLayer``: an SMD pad drawn only on In1.Cu
    still answers F.Cu when asked which layer it is on.
    """
    for item in items:
        for layer_id, net in nets_by_layer.items():
            if item.IsOnLayer(layer_id):
                item.SetNet(net)
                break
        else:
            item.SetNetCode(0)
