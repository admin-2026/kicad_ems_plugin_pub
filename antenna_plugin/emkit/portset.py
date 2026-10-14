"""How many ports a run has, and which of them it drives.

Deliberately headless -- stdlib only, no wx and no pcbnew -- because both
frontends read it: the window's Ports box is a view onto one of these, and a
headless run rebuilds one from the same two keys of the saved form.

Every flow with numbered port markers has these two questions and no more in
common: an S-parameter sweep adds its matrix and its pairs on top
(``si.sparams.SMatrix``), an antenna array adds nothing. The bounds are a
flow's own, so they are class attributes a subclass sets, and every method
reads them off the class it is called on.

Which ports are driven is a set kept for every port the ceiling allows, not
only the ones the count reaches, which is what makes the count slider
non-destructive: drop to two ports and back to four and port 4's Drive is as
it was.
"""

from .numbers import finite

# The keys this contributes to the saved form (emkit.settings).
COUNT_KEY = "port_count"
DRIVEN_KEY = "driven_ports"

# DEFAULT_DRIVEN's other spelling: every port the count reaches.
ALL = "all"


def unparse_driven(ports):
    """A set of port numbers as the string a settings file holds, in port
    order: ``"1 3"``."""
    return " ".join(str(n) for n in sorted(ports))


class PortSet:
    """The port count and the driven ports, as one piece of state."""

    MIN_PORTS = 1
    MAX_PORTS = 1
    DEFAULT_PORTS = 1
    # The ports a blank ``driven_ports`` drives: a tuple of port numbers, or
    # ALL for every one.
    DEFAULT_DRIVEN = (1,)

    def __init__(self, count=None, driven=None):
        self.count = self.clamp(self.DEFAULT_PORTS if count is None else count)
        self.drive = self.default_drive() if driven is None else set(driven)

    # --- reading a saved form -------------------------------------------------
    @classmethod
    def clamp(cls, count):
        """``count`` as a port count this flow can drive; anything that is not
        a number at all is the default rather than a refusal (it comes from a
        saved form, and a form is edited by hand)."""
        count = finite(count)
        if count is None:
            return cls.DEFAULT_PORTS
        return min(max(int(count), cls.MIN_PORTS), cls.MAX_PORTS)

    @classmethod
    def default_drive(cls):
        if cls.DEFAULT_DRIVEN == ALL:
            return set(range(1, cls.MAX_PORTS + 1))
        return set(cls.DEFAULT_DRIVEN)

    @classmethod
    def parse_ports(cls, text):
        """A saved port list, ``"1 3"`` or ``"1,3"``, as a set of port
        numbers; junk is dropped, and blank is no port at all."""
        words = str(text or "").replace(",", " ").split()
        return {int(w) for w in words if w.isdigit() and 1 <= int(w) <= cls.MAX_PORTS}

    @classmethod
    def parse_driven(cls, text):
        """The saved drive list back as a set of port numbers; blank is
        ``DEFAULT_DRIVEN``. Junk is dropped rather than raised on -- a list
        that is all junk drives nothing, which the config refuses by name."""
        if not str(text or "").strip():
            return cls.default_drive()
        return cls.parse_ports(text)

    # --- what the run is told -------------------------------------------------
    def drives(self, n):
        """Whether port ``n``'s Drive is ticked."""
        return n in self.drive

    def set_drive(self, n, on):
        """Drive port ``n``, or let it only receive."""
        if on:
            self.drive.add(n)
        else:
            self.drive.discard(n)

    def excited(self, n):
        """Whether port ``n`` is driven in this run: the count reaches it and
        its Drive is ticked. A subclass with more to say (si's matrix) adds
        its own reading here."""
        return n <= self.count and self.drives(n)

    def driven(self):
        """Every driven port, in port order. Empty is a form that asks for no
        solve at all, which the config refuses (the runner would too:
        CFG-047)."""
        return [n for n in range(1, self.count + 1) if self.excited(n)]

    def set_count(self, count):
        """Run ``count`` ports instead; True when that changed anything."""
        count = self.clamp(count)
        if count == self.count:
            return False
        self.count = count
        return True

    # --- the saved form -------------------------------------------------------
    def snapshot(self):
        return {COUNT_KEY: str(self.count), DRIVEN_KEY: unparse_driven(self.drive)}

    def restore(self, data):
        """Set them from a snapshot dict; a key that isn't there leaves its
        part alone, so a settings file written before the key existed opens on
        the default."""
        if COUNT_KEY in data:
            self.count = self.clamp(data[COUNT_KEY])
        if DRIVEN_KEY in data:
            self.drive = self.parse_driven(data[DRIVEN_KEY])
