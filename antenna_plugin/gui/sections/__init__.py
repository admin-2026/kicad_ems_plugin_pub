"""This plugin's own form sections: the ones that know what an antenna is.

They are built on the core's ``emkit.gui.sections.base.Section`` like every
other section, and appear beside the shared ones (Advanced, Speed, the feed
marker, the pre-flight banner, the log) on the pages that compose both.

Modules:
    pattern_freq — PatternFreqSection, the application / frequency target form
    results      — ScanResultsSection, the scan's combined views (a run's own
                   grid / report box is the core's)
    area         — AreaSection, a wizard's antenna-area + feed marker
    area_banner  — AreaBanner, the wizard's advisory area-marker banner
    scan         — ScanSection, a wizard's parameter scan: one row per
                   parameter of the page's design, whatever the topology
    footprint    — FootprintSection, a wizard's footprint placer
    beam         — BeamSection, the Simulate page's Phased-array beam box: what
                   an array's ports do together (hidden at one port)
    ports        — AntennaPortsSection, the Simulate page's Feed marker box,
                   which unfolds into the Ports box from a second port

RunSection is the core's (``emkit.gui.sections.run``): its target, feed port
and scoring are this flow's through ``runjob`` and the form's
``current_application``, with nothing left to fill in here.
"""

from ...emkit.gui.sections.run import RunSection
from .area import AreaSection
from .area_banner import AreaBanner
from .beam import BeamSection
from .footprint import FootprintSection
from .pattern_freq import PatternFreqSection
from .ports import AntennaPortsSection
from .results import ScanResultsSection
from .scan import ScanSection

__all__ = [
    "AreaBanner",
    "AntennaPortsSection",
    "AreaSection",
    "BeamSection",
    "FootprintSection",
    "PatternFreqSection",
    "RunSection",
    "ScanResultsSection",
    "ScanSection",
]
