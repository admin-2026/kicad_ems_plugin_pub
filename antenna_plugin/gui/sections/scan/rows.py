"""The parameter rows: which knob is swept, its bounds and slider, the fixed
values every candidate shares, their seeds off the target frequency, and the
rows as the settings file keeps them.
"""

from ....design import placement, sizing
from ....emkit.gui import paramrow
from ....emkit.gui.widgets import enable, to_float

# Candidates a sweep may produce: the SpinCtrl's range, its initial value (what
# reset_params puts back) and the clamp a restored count goes through -- the
# settings file is a text file somebody may edit.
#
# One is a sweep too: a lone candidate sits in the middle of the row's range
# (sizing.ladder / sizing.sweep_values), which on the automatic length ladder is
# the lambda/4 estimate itself -- the cheap "simulate this one shape" pass, and
# the auto ladder still refines it from the single resonance it measured.
COUNT_RANGE = (1, 50)


COUNT_DEFAULT = 5


class ScanRows:
    """The parameter rows of ``ScanSection``."""

    def _param_row(self, grid, param, rb_group):
        """A parameter row: the radio (picks it as the swept one), the
        illustration that labels it, min box, preview/value slider, max box,
        and the value box (mm) — the slider's readout while the row is swept,
        and the typed fixed value while it isn't.

        The radio wears no text: the picture beside it is the label, and the
        name is on the tooltip of both — which is where somebody looks up the
        word for a drawing (and the vocabulary the result table then uses). A
        parameter with no artwork gets the words in that same column instead,
        or its row would be a nameless bullet.

        The row is built by the core (emkit.gui.paramrow); what is wired here
        is what each of its controls *does*, which is this flow's own."""
        row = paramrow.ParamRow(
            self.scroll,
            grid,
            param,
            first=rb_group,
            on_pick=self._pick_param,
            on_bound=lambda key: self._on_range_edit(),
            on_value=lambda key: self._on_value_edit(),
            on_slide=lambda key: self.on_preview(),
            sweep_tip=param.label,
            name_tip=param.label,
            box_tip=param.label,
        )
        self._rows[param.key] = row
        self._radio[param.key], self._lo[param.key] = row.radio, row.lo
        self._hi[param.key] = row.hi
        self._sl[param.key], self._val[param.key] = row.slider, row.value

    def _pick_param(self, key, event=True):
        """Make ``key`` the swept parameter — its radio was clicked, or its
        illustration was, which is the same move: the preview follows it either
        way. ``event`` is what says a *person* did it (see _on_scan_param)."""
        for other, radio in self._radio.items():
            radio.SetValue(other == key)
        self._on_scan_param(event)

    # --- scan-parameter selection ---------------------------------------------
    def _swept_param(self):
        return next(p.key for p in self.design.params if self._radio[p.key].GetValue())

    def _on_scan_param(self, event=None):
        """The swept parameter changed: only its row's min/max and slider
        stay live, and its value box goes read-only (the slider writes it); the
        other rows grey those out and take their value box the other way, since
        typing into it is how the fixed value every candidate shares is set.
        The newly swept row starts from the value that box was holding, so
        picking a row doesn't move the candidate under the user. ``event`` is
        None when the rows were set rather than clicked (construction, restore,
        reset_params) -- don't touch a drawn preview then: at construction the
        ranges are still blank, so redrawing would fail and clear it
        (area.refresh redraws it right after), and the other two have no
        preview to move."""
        param = self._swept_param()
        for p in self.design.params:
            active = p.key == param
            # The bounds, the slider and the picture are the row's own
            # (paramrow.ParamRow.enable); the value box is this flow's call,
            # being the slider's readout on the swept row and the typed fixed
            # value on every other.
            self._rows[p.key].enable(active)
            enable(self._val[p.key], not active)
        held = to_float(self._val[param].GetValue(), None)
        if held is not None:
            self._set_value(param, held)  # into the row's range
        self._sync_swept_value()
        if event is not None and not self.refresh_preview():
            self.page.refresh_area_checks()  # a different sweep to warn about
        self._relayout()

    # --- row values -----------------------------------------------------------
    def _range(self, key):
        """The row's min/max bounds (mm). Blank bounds on the resonant length
        fall back to the automatic ladder's λ/4 band around the target
        frequency; anything else unusable raises with guidance."""
        lo = to_float(self._lo[key].GetValue(), None)
        hi = to_float(self._hi[key].GetValue(), None)
        if key == self.design.LENGTH_KEY and lo is None and hi is None:
            f0 = self.page.host.target_freq_ghz()
            if f0 and f0 > 0:
                est = sizing.quarter_wave_mm(f0)
                lo, hi = est * sizing.LADDER_LO, est * sizing.LADDER_HI
        # Whether two boxes hold a range at all is the row's own rule, and the
        # coupler designer's rows follow it too (emkit.gui.paramrow.span).
        pair = paramrow.span(lo, hi)
        if pair is None:
            raise RuntimeError(
                f"set the {self.design.param_label(key).lower()} min/max (mm)"
            )
        return pair

    def _value(self, key):
        """The row's value in mm: the previewed candidate for the swept row
        (its slider position mapped into its min/max), and the number typed in
        the value box for a greyed one -- a fixed parameter has no sweep to be
        a fraction of, so it is simply the value the box says. A blank or
        unusable fixed value is an error rather than a guess: nothing here
        invents a track width."""
        if key != self._swept_param():
            mm = to_float(self._val[key].GetValue(), None)
            if mm is None or mm <= 0:
                raise RuntimeError(
                    f"set the {self.design.param_label(key).lower()} value (mm)"
                )
            return mm
        return round(self._rows[key].value_in(*self._range(key)), 3)

    def _values(self):
        """Every parameter's current value (mm), keyed as the design names
        them -- the geometry a preview solves and the fixed half of a spec."""
        return {p.key: self._value(p.key) for p in self.design.params}

    def _set_value(self, key, mm):
        """Put ``mm`` in the row's value box and position its slider to match
        (clamped into the row's min/max -- the box keeps the exact number, a
        fixed value being free to sit outside a sweep it isn't part of). A row
        without a usable range still gets the box; only its slider is left
        alone."""
        self._val[key].ChangeValue(f"{mm:g}")
        try:
            lo, hi = self._range(key)
        except RuntimeError:
            return
        self._rows[key].point_at(mm, lo, hi)

    def _sync_swept_value(self):
        """Write the swept row's slider position into its value box (a range
        may have changed under it); blank while its range isn't usable. Only
        that row: the fixed rows' boxes are the user's own text, and this runs
        while they are being typed into."""
        key = self._swept_param()
        try:
            self._val[key].ChangeValue(f"{self._value(key):g}")
        except Exception:
            self._val[key].ChangeValue("")

    def _on_range_edit(self):
        """A min/max bound was typed into: the row values, the drawn preview
        and the banner's view of the sweep follow it keystroke by keystroke.
        The bounds are the sweep, so a bound that puts candidates outside the
        area must reach the banner even on a board with no preview drawn --
        which is why the check runs here when the redraw didn't do it."""
        self._sync_swept_value()
        if not self.refresh_preview():
            self.page.refresh_area_checks()

    def _on_value_edit(self):
        """A fixed row's value was typed into: every candidate carries it, so
        the drawn preview and the banner's view of the sweep follow it
        keystroke by keystroke, exactly as a bound does. The box isn't
        rewritten here -- it is what is being typed."""
        if not self.refresh_preview():
            self.page.refresh_area_checks()

    # --- seeding --------------------------------------------------------------
    def _seed_absolute(self):
        """Seed the rows whose Seed is plain mm (the track width). They don't
        depend on the target frequency, so they are filled as the rows are
        built; the frequency-relative ones wait for seed_from_freq."""
        for param in self.design.params:
            if param.seed.relative:
                continue
            lo, hi, value = param.seed.at(0.0)
            self._lo[param.key].ChangeValue(f"{lo:g}")
            self._hi[param.key].ChangeValue(f"{hi:g}")
            self._set_value(param.key, value)

    def seed_from_freq(self):
        """Seed every frequency-relative row from the free-space quarter wave
        for the target frequency (these are quarter-wave antennas, ~30 mm at
        2.45 GHz): the design's own Seed gives each row its min/max and the
        slider position inside them. Leaves any bounds the user already
        typed."""
        f0 = self.page.host.target_freq_ghz()
        if not f0 or f0 <= 0:
            return
        for key, (lo, hi, value) in self.design.seed_values(f0).items():
            if not self.design.param(key).seed.relative:
                continue  # absolute rows are seeded once
            if self._lo[key].GetValue().strip() or self._hi[key].GetValue().strip():
                continue
            self._lo[key].ChangeValue(f"{lo:.1f}")
            self._hi[key].ChangeValue(f"{hi:.1f}")
            # A restored row keeps its saved value: restore ran before the
            # frequency was known, so a row saved with blank bounds gets its
            # band seeded here and would otherwise lose the value with it. Once
            # handed over the saved value is spent -- from here the row is the
            # user's to move, and a later re-seed uses the design's own.
            self._set_value(key, self._restored.pop(key, value))
        self._sync_swept_value()  # ChangeValue fires no EVT_TEXT

    # --- persisted rows (emkit.settings) -----------------------------------
    # The sweep is worth keeping across launches: the bounds and fixed values
    # are hand-tuned to one board's area. Keys are namespaced by design -- every
    # designer page has its own rows and they all share one settings file.
    def settings_key(self, *parts):
        """This design's namespace in the settings file. Public because it is
        this designer's namespace rather than this section's: the page saves
        the Area box's Ground-layer pick in here too (pages/wizard.py), that
        being a setting of the design and not of the board's form."""
        return placement.settings_key(self.design, *parts)

    def snapshot(self):
        """This section's rows as a flat string dict: every parameter's min/max
        bounds and its current value (mm), plus which row is swept and the
        candidate count. Values rather than slider positions -- a position only
        means something against the bounds it is read with, and those may be
        re-seeded before it is restored. A row with nothing usable to read (a
        blank fixed value, a swept row whose range isn't usable yet) has no
        value to save, and stores a blank."""
        data = {
            self.settings_key("param"): self._swept_param(),
            self.settings_key("count"): str(self.count.GetValue()),
        }
        for param in self.design.params:
            data[self.settings_key(param.key, "min")] = self._lo[param.key].GetValue()
            data[self.settings_key(param.key, "max")] = self._hi[param.key].GetValue()
            try:
                data[self.settings_key(param.key)] = f"{self._value(param.key):g}"
            except RuntimeError:
                data[self.settings_key(param.key)] = ""
        return data

    def restore(self, data):
        """Set the rows from a ``snapshot`` dict without firing edit events.
        Keys the file doesn't carry leave their row on its seed, so a file
        written before this design shipped (or by an older version) just
        doesn't move it."""
        for param in self.design.params:
            key = param.key
            for box, part in ((self._lo[key], "min"), (self._hi[key], "max")):
                if self.settings_key(key, part) in data:
                    box.ChangeValue(data[self.settings_key(key, part)])
            value = to_float(data.get(self.settings_key(key), ""), None)
            if value is not None:
                self._restored[key] = value  # survives the frequency seeding
                self._set_value(key, value)
        swept = data.get(self.settings_key("param"))
        if swept in self._radio:
            self._radio[self._swept_param()].SetValue(False)
            self._radio[swept].SetValue(True)
        count = to_float(data.get(self.settings_key("count"), ""), None)
        if count is not None:
            self.count.SetValue(int(min(max(count, COUNT_RANGE[0]), COUNT_RANGE[1])))
        self._on_scan_param()  # grey the fixed rows, retitle the note

    def reset_params(self):
        """Forget the sweep and go back to the design's own seeds: bounds
        cleared (and re-seeded), the resonant length swept again, the candidate
        count back to its default. The area section calls this when a fresh
        marker is placed — the rows describe an area that is gone, and a saved
        sweep tuned for it would be worse than no sweep at all."""
        self._restored.clear()
        for param in self.design.params:
            self._lo[param.key].ChangeValue("")
            self._hi[param.key].ChangeValue("")
        self._seed_absolute()
        self._radio[self._swept_param()].SetValue(False)
        self._radio[self.design.LENGTH_KEY].SetValue(True)
        self.count.SetValue(COUNT_DEFAULT)
        self.seed_from_freq()  # refills the frequency-relative rows
        self._on_scan_param()  # grey the fixed rows, retitle the note
