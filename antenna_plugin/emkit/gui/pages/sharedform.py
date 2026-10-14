"""SharedFormPage: the base of every page that is a view onto the shared form.

A plugin's run page and each of its designers build their own band section,
Speed slider, Advanced pane and pass knobs, but those are views onto one
datastore (gui.model.FormModel): the shell reads the outgoing page into it and
writes it onto the incoming one. This is that sync, once, for every product --
which sections go into the model, which come back out, and what has to be
re-derived afterwards so the form agrees with itself.

Subclass contract (on top of base.BookPage's):
  * build sections named ``form`` (the band), ``speed`` (SpeedSection),
    ``cell_size`` (CellSizeSection) and ``advanced`` (AdvancedSection), and
    call ``cell_size.attach()`` once every section exists;
  * override ``pass_knobs`` to return the knobs its solver section built;
  * extend ``shared_sections`` with any other section the pages share, and
    ``rederive_form`` with whatever else follows the restored fields.

What a page shows alone -- a designer's rows, a run page's own picks -- stays
out of ``shared_sections`` and goes in its ``settings_snapshot`` instead. A key
in the model that one page sets and another never shows would be written back
over that page's own edit the next time the shell syncs it.
"""

from .base import BookPage


class SharedFormPage(BookPage):
    @property
    def pass_knobs(self):
        """The knobs of the pass (sections.passknobs.PassKnobs) this page's
        solver section built."""
        raise NotImplementedError

    def shared_sections(self):
        """The sections whose fields ride the model, in restore order."""
        return [self.form, self.advanced, self.pass_knobs]

    def shared_snapshot(self):
        data = {}
        for section in self.shared_sections():
            data.update(section.snapshot())
        return data

    def shared_restore(self, data):
        """Set the shared fields, then re-derive the UI they feed -- no edit
        events fire, so nothing else would."""
        for section in self.shared_sections():
            section.restore(data)
        self.rederive_form()

    def rederive_form(self):
        """Bring what the restored fields feed back in step, the way the edit
        handlers would: the speed slider's caption, the Cell size slider and
        the pass knobs' own fields."""
        self.speed.on_override()
        self.cell_size.refresh()
        self.pass_knobs.sync()
