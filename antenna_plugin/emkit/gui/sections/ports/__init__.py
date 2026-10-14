"""The Ports box: how many ports a run has, a marker for each, and which of
them it drives.

Two things stacked, in the order the questions come:

    a slider          how many ports the run has (the PortSet's bounds)
    a row per port    the button that puts its marker on the board, its copper
                      layer, and whether it is driven

It is its own package rather than another module of ``gui/sections/`` because
it is a list of widgets' worth of state, not one: the port rows are built and
read back as a list. The state they are a view onto is ``emkit.portset``,
which holds no wx -- the count and the drive are two keys of the saved form,
and the form is what a headless run reads.

A flow with more to say about its ports subclasses both: si's S-parameter box
adds the matrix of S_ij and the differential pairs (``make_ports``,
``build_extras``, ``build_notes``, ``sync_extras`` and ``PortRow.build_extras``
are where). Nothing here knows what those are.

Modules:
    section — PortsSection, the box itself (the feed-marker section under it,
              so the placement flow is the one-marker box's)
    row     — PortRow, one port's controls
"""

from .row import PortRow
from .section import PortsSection

__all__ = ["PortRow", "PortsSection"]
