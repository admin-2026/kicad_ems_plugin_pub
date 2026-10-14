"""This product's own verbs on the shared command line.

The core's verb table is about a *run* -- the form it is made of, what would
stop one, the run itself, what it came to (emkit/agent/verbs/). Those are the
same five questions for every plugin built out of this repository, which is
why they live in the core.

Designing an antenna is not one of them. It is this product's own work, it
names this product's own designs, and the core may not know they exist
(emkit/tests/test_agent_layout.py). So the verbs for it are here, and they
reach the surface the way everything product-shaped does: through
``runjob.verbs()``, by fixed module name.

A verb here is the same four names as one there (``NAME`` / ``HELP`` /
``add_arguments`` / ``run`` / ``lines``, see emkit/agent/verbs/__init__.py) and
is held to the same contract by the same test -- the table it joins is the
table that test walks.

The table of them is ``runjob.verbs()``, not a name in here: the core's verb
table reads it while it loads, and a verb module here imports that table's
package -- so this package must load without importing its own verbs, or
importing it first would be a cycle.
"""
