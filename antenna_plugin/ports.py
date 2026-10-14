"""How many ports an antenna run has, and which of them it drives.

Deliberately headless -- stdlib only -- for the reason si's ``ports.py`` gives:
the window's Ports box is a view onto this, and a headless run rebuilds it
from the same two keys of the saved form (``port_set``).

One port is the antenna this plugin has always simulated, and still the
default: a form that says nothing about ports is that run, byte for byte. More
ports make a MIMO antenna or an array -- one solve per driven port, each with
every other port terminated in ``port_resistance`` -- and every port is driven
unless the form says otherwise, because an array's ports are its elements.
"""

from .emkit import portset

# The ceiling: an array of up to 64 elements (an 8x8 panel). Run time is one
# solve per driven port, so a big array is that many single-element runs; the
# solver sets no limit of its own. tools/icons/markers.py draws one
# marker_port_<n>.png per port up to here.
MAX_PORTS = 64


class AntennaPorts(portset.PortSet):
    MIN_PORTS = 1
    MAX_PORTS = MAX_PORTS
    DEFAULT_PORTS = 1
    DEFAULT_DRIVEN = portset.ALL

    def snapshot(self):
        """The two keys, the drive over the ports the count reaches only --
        blank while every one of them is driven, what a blank one reads back
        as, rather than up to 64 numbers."""
        data = super().snapshot()
        counted = set(range(1, self.count + 1))
        driven = self.drive & counted
        data[portset.DRIVEN_KEY] = (
            "" if driven == counted else portset.unparse_driven(driven)
        )
        return data

    def restore(self, data):
        """A port past the count is not in the file, so it takes the default
        back: driven, like any port the count is raised to."""
        super().restore(data)
        if str(data.get(portset.DRIVEN_KEY) or "").strip():
            self.drive |= set(range(self.count + 1, self.MAX_PORTS + 1))


def port_set(params):
    """The run's ports, rebuilt from its parameters (or a form): a key that is
    absent or blank is the default -- one port, every port driven."""
    ports = AntennaPorts()
    ports.restore(
        {
            key: params[key]
            for key in (portset.COUNT_KEY, portset.DRIVEN_KEY)
            if str(params.get(key) or "").strip()
        }
    )
    return ports
