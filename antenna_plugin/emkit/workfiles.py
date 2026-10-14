"""What this flow calls its files in the board's ``simulation`` folder.

One board, one ``simulation`` folder, and every plugin built out of this core
writes into it -- a user may have both installed and open the same board in
both windows. So nothing in there may be a name the two share: the form one
window saves is not the other's, the config one solver is reading must not be
rewritten under it, and ``plot_gerbers`` *empties* the directory it plots into.

The names are not listed per product. Each manifest declares one prefix
(``product.WORK_PREFIX``) and the base names live here, so a flow's whole
namespace is one string and anything added to this folder later is isolated the
day it is added rather than the day somebody remembers this rule. The antenna
flow shipped first and owns the unprefixed names -- its prefix is ``""``, which
is why nothing here may be *conditional* on the prefix being empty.

Each name is resolved against a folder by the module that owns that folder
(``sim.simulate`` for everything a run touches, ``settings`` for the form);
this module is only the vocabulary, so it imports nothing but the manifest and
can be read by anything.

Not here: the ``simulation`` folder itself (one per board, shared on purpose --
it is the container), the dumps (named by the solver, ``product.DUMPS``) and
the run locks in ``running/`` (deliberately one namespace, so either window can
say something else is already solving). See docs/plugin-isolation.md.
"""

from .. import product


def named(name):
    """``name`` with this flow's prefix on it -- what to call a *new* file or
    folder in the board's simulation folder. Use it rather than adding a
    manifest field: the prefix is already this product's own."""
    return f"{product.WORK_PREFIX}{name}"


# The form both frontends read a run out of (``settings``).
SETTINGS = named("settings.yaml")

# What a run writes before the solver starts: the runner's config, and the
# directory the gerbers it points at are plotted into. The control file the
# solver polls is named after the config (``sim.runcontrol.control_path``), so
# it follows these without a name of its own.
CONFIG = named("pcb.yaml")
GERBERS = named("gerbers")

# What it leaves behind: one folder per run under RESULTS (its dumps, its job
# record, its log), the designers' passes under WIZARD, and this install's copy
# of the viewer pages that draw them -- each package ships its own report page,
# so one shared copy is whichever flow opened a result last leaving the other
# with no page at all.
RESULTS = named("results")
WIZARD = named("wizard")
VIEWER = named("viewer")

# Every name above, for a caller that wants to say what this flow's half of the
# folder is -- and for the test that holds each one to the prefix
# (tests/test_isolation.py).
EVERY = (SETTINGS, CONFIG, GERBERS, RESULTS, WIZARD, VIEWER)
