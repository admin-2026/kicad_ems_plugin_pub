"""Section 2: the parameter scan — one row per knob of whichever design the
page carries.

Every geometry parameter the design declares (``design.params``: an L-shaped
monopole's length / width / stem, an inverted-F's length / width / height /
tap) gets a row of radio button + illustration + min / slider / max / value.
The radio picks the ONE parameter the scan sweeps: its min/max bound the sweep
and its slider previews a candidate inside them, and its value box is
read-only, being the slider's readout. The other rows grey out their min/max
and slider — a range means nothing to a parameter nobody sweeps — but their
value box stays typeable: that number is the fixed value every candidate
shares, so a fixed parameter is set by typing it rather than by selecting the
row to free its slider. Moving the active slider draws the candidate at that
value straight onto the board, on the copper layer the main dialog's Feed
layer pick names (also the layer the scan splices candidates into), so the
swept shape is visible on the board before anything is simulated. It is drawn
as its own footprint beside the area marker (markers/preview.py) rather than
inside it, so the sketch and the area it was solved in are two items the user
selects and deletes separately. A design that radiates against a ground plane
(``needs_ground_plane`` — the patch) sketches that plane with it, as the area's
own rectangle on the Ground layer picked in section 1: an antenna that is half
plane is previewed as both halves, and the rectangle drawn is the one a pass
splices onto that layer (wizard_scan.ground_polys), so the preview and the
simulation are the same antenna. The preview is real copper, so the scan strips
it before plotting gerbers (and redraws it after) — what is simulated is the
spliced plane merged with the user's own pour, never the sketch — and placing
the final footprint clears it.

A row's label *is* the picture of its own knob (``Param.icon``, drawn by
tools/icons/designs/): the design's antenna with the ends of *that* parameter's
range ghosted around it and the swept quantity dimensioned. Words can name a
parameter, but only the drawing can point at the copper it moves — so the
drawing is the whole of the row's answer to "which one is this?", and the name
that used to sit beside it is gone from the row. The name is a hover away (the
picture's tooltip and the radio's), and nothing spells out in prose what
sweeping the knob does, because the drawing already has. The picture fades with
the rest of the row when the row isn't the swept one, and clicking it selects
the row, the way its radio does. Only a knob a design ships no artwork for
falls back to wearing its name — a row has to say which one it is, one way or
the other.

A candidate that no longer fits the area is still drawn — **on the marker's own
User layer instead of on copper** (design.fit solves it in a rectangle grown
until it does hold, area_marker.marker_layer says where to put it). So the
antenna never silently vanishes off the board: it hangs out of the rectangle,
in the marker's colour, showing exactly how much too big it is and which way
to drag the area slider. Only copper the design fits inside the area is drawn
as copper, so nothing that couldn't be fabricated is ever shown as metal, and
nothing that isn't metal is ever spliced. The status line here names the layer
it went on and why, in full contrast rather than muted grey.

That is the *previewed* candidate. The **sweep's** candidates that don't fit
are skipped by the pass rather than simulated (wizard_scan.Plan), which is
invisible on the board — a sweep of five that runs three looks exactly like a
sweep of three. So ``plan_problems`` hands the area banner one warning saying
how many went and why, and unlike the overlap check it does not wait for a
pass to be started: the point of it is to be read before the scan is paid for.
It follows the rows, so the bounds, the swept row and the candidate count all
re-check it as they change.

Nothing here is topology-specific: the rows, their seeds (``design.params``'
Seed, in quarter waves so they follow the target frequency), the preview and
the spec are all built from the design object the page was constructed with. A
new design needs no edit in this file.

The rows outlive the window: bounds hand-tuned to one board's area are worth
keeping, so ``snapshot`` / ``restore`` put them in the project's settings file
under keys namespaced by design (emkit.settings, the same per-section contract
the simulate view's sections use). They do not outlive the *area*, though —
placing a new area marker calls ``reset_params`` and the rows go back to the
design's seeds.

The target frequency comes from the wizard's own Pattern-frequency section (a
second view onto the shared model the simulate view uses, so a later
verification run matches); the feed layer is borrowed from the simulate view.
Both reach the scan through host.WizardHost. How long each candidate is solved
for, and whether the solver finds its own ground/source, are this section's own
knobs (sections.passknobs, built beside the buttons that spend them and reaching
the candidates through the shared run params); they ride the same model, so the
verification run matches there too. The scan spec adds the area section's
decoded marker and feed gap (AreaSection.spec()).
The life cycle -- the two buttons, the gauge, the worker thread, the cancel
that keeps the candidates already finished, the last scan read back off disk
-- is the core's ``CandidatePass``, shared with the si designer's sweep.
wizard_scan.run_scan does the work on its daemon thread; each candidate is scored
from its pcb_data.json dump, and the finished scan writes the scan_report /
scan_grid manifests (scan_views.py) naming every candidate's pcb_<kind>.js dump,
into a stamped folder of its own under the design's
(simulate.scan_dir + passfolder.new_pass), so an earlier scan is kept.

Two buttons start that loop, and both take the same path (``_start(grid_only)``
-> ``_plan`` on the main thread -> ``_worker``): Start scan simulates every
candidate and scores it, while Generate grids meshes them all and solves none
-- the scan-wide twin of the simulate view's Generate grid, for checking the
meshes a sweep produces before paying for it. A grid pass writes only the
combined grid view and leaves the last scan's results (and the footprint
section's pick) alone, since it measures nothing. Either pass splices copper
into the feed layer, so either one hands the wizard's advisory overlap check
the copper it judges (``spliced_copper``) — before one is started that check
has nothing to say.

Showing the views belongs to the Results section below this one
(sections.results.ScanResultsSection): this section only says "a fresh set
landed" (``page.results.show_all``) and knows nothing about viewer windows. The
best result feeds section 3's footprint — and so, through
``current_candidate``, do the rows themselves: the shape being previewed is
offered as a row of that section's chooser, beside the scanned candidates, so
it can be placed without any pass having been run.

The results outlive the window as the views do: a finished scan writes its rows
and the spec they were measured under into the same folder
(design.scan_store), and ``load_saved`` reads them back when a wizard opens on
a board that was scanned in an earlier session. So closing the plugin no longer
costs a sweep -- the candidates are still there to place, and only what the
wizard *says* about them changes (``saved``).
"""

from .rows import COUNT_DEFAULT, COUNT_RANGE  # noqa: F401
from .section import ScanSection  # noqa: F401
