"""The base cell: the two knobs that bound it, and the solver dumps that say
what a cell costs and which one a lattice was built at.

``cell_mm`` is the cell a run is meshed at (blank = Auto: the solver derives it
from the band and the driven copper); ``cell_max_mm`` is a ceiling on it --
never a target, so it can only ever refine.

    knobs -- the two fields as data, plus the two rules that make a pair of
             them valid (the solver refuses the rest at config load)
    scan  -- the ``--cell-scan`` table read back: stops and captions
    used  -- the grid dump's ``"mesh"`` series: the cell a lattice was built at

All pure stdlib. The window draws them in gui.sections.cellslider (the Cell
size slider under Speed / optimization) and Advanced > Mesh; the command line prints
them in ``results cells``.
"""
