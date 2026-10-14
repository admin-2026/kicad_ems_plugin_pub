"""AntennaPortsSection: the Simulate page's Feed marker box, which becomes the
Ports box from a second port.

The core's Ports box (``emkit.gui.sections.ports``) at this flow's bounds
(``ports.AntennaPorts``: up to eight, every port driven), folded at one port
(``FOLD_SINGLE``): a new user sees the one-marker box this page has always
had, plus Add a port. The array controls are a second port away.

Its ``snapshot`` is the shared picks alone -- feed width, Feed layer, Marker
layer -- because that is what it shares with the designers through the form
model, and a designer drives one port. The port keys are the Simulate page's
own, written from two ports (``port_snapshot``,
``pages.simulate.SimulatePage.settings_snapshot``).
"""

from ...emkit.gui.sections.marker import FeedMarkerSection
from ...emkit.gui.sections.ports import PortsSection
from ...ports import AntennaPorts


class AntennaPortsSection(PortsSection):
    FOLD_SINGLE = True
    _ADD_NOTE = "for an array or a MIMO pair"
    _ADD_TIP = (
        "A second port marker, for an array or a MIMO antenna: the box becomes "
        "the Ports box, with a port count, a row per element and which ports "
        "are driven. One solve per driven port. Back to 1 folds it away again "
        "(the markers stay on the board). About ▸ Settings reference ▸ Arrays and MIMO."
    )
    _AIM_HINT = "Point every marker's triangle toward its antenna element."

    def make_ports(self):
        return AntennaPorts()

    def snapshot(self):
        return FeedMarkerSection.snapshot(self)

    def port_snapshot(self):
        """The port keys -- the count, the drive, each port's layer -- or none
        at one port, where the box is the one-marker box and a run is one
        port by default."""
        if self.folded():
            return {}
        data = self.portset.snapshot()
        for row in self.rows:
            data.update(row.snapshot())
        return data
