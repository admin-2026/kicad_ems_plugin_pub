"""BeamSection: the Simulate page's Phased-array beam box -- what an array's
ports do together.

The headless half is ``beams.py`` (the five keys, read and written); this is
the box that fills them in. It follows the Ports box through its
``listeners`` and has three states, from one ``_sync_state``:

    one port              hidden: there is nothing to combine
    fewer than two driven greyed, with the reason (a MIMO run measuring
                          isolation lands here, and needs no beam)
    two or more driven    live; a receiving port's cells greyed

It writes its keys only while live. Hidden or greyed it writes none -- a
control the user cannot change never decides a run -- and keeps its values,
so Add a port after folding brings the last beam back.

A page's own box, like Excitation and Animation: a designer's scan is one
port and never shows it. Greyed through ``widgets.enable``, never
``Enable(False)`` (a disabled control eats the wheel on macOS).
"""

import wx

from ... import beams
from ...emkit import settingsdoc
from ...emkit.gui import icons
from ...emkit.gui.sections.base import Section
from ...emkit.gui.theme import PAD, ROW, TEXT_MARGIN
from ...emkit.gui.widgets import enable, muted, no_scroll, set_tip
from ...ports import MAX_PORTS

MODE_LABELS = (
    (beams.NONE, "Off"),
    (beams.STEER, "Steer"),
    (beams.WEIGHTS, "Fixed weights"),
)
# The box's title alone does not say it is the array's: this does, always.
INTRO = (
    "Combine the driven ports into one beam, as a phased array does. "
    "It costs no extra solve."
)
# What the picked mode does, beside its picture (assets/icons/beam_<mode>.png,
# drawn by tools/icons/antenna/beam.py).
MODE_TEXT = {
    beams.NONE: "Off: no beam. Each driven port is solved on its own, and the "
    "run reports the coupling between the ports (the S matrix) and each "
    "element's own pattern — all a MIMO antenna needs.",
    beams.STEER: "Steer: say where the beam should point, and the ports are "
    "phased to put it there. Tick Scan θ or Scan φ (or both) for one beam "
    "per angle across a range; a scan costs no more solves than one beam.",
    beams.WEIGHTS: "Fixed weights: type the amplitude and phase each port is "
    "driven at — what a real feed network (a splitter and fixed delay "
    "lines) applies. The beam goes wherever those weights put it.",
}
# What the port cells under the picked mode are for; Off has none.
CELLS_TEXT = {
    beams.STEER: "Amplitude per port, optional: 1 on every port drives them "
    "equally; lower the outer ports (e.g. 0.5) for weaker side lobes at the "
    "cost of a wider beam. The phases follow from θ and φ.",
    beams.WEIGHTS: "Each port's amplitude (relative, 1 = full) and phase in "
    "degrees. Equal phases point the beam broadside; an equal step from one "
    "port to the next (0, -90, -180 ...) tilts it. A port with Drive "
    "unticked is greyed and left on its resistor.",
}
# What θ and φ are measured from, above their rows (and drawn: beam_steer.png).
AXIS_TEXT = "z is the board's normal, pointing out of the F.Cu side."
PICTURE = 144  # the mode's drawing, px
REASON = "A beam needs two driven ports; tick Drive on another."
ANGLE_W = 56
CELL_W = 52
# Port cells per line of the grid: past this it wraps, so 64 ports stay as
# wide as eight.
PER_LINE = 8


class AngleScan:
    """One steer angle's scan line, under its row: the tick, the start (the
    angle typed in the row, said back with its number so it is never read as
    0), the end and the step. θ and φ each have one."""

    def __init__(self, section, sizer, symbol, field, tip_key):
        pane = section.scroll
        self.symbol, self.field = symbol, field
        line = wx.BoxSizer(wx.HORIZONTAL)
        self.tick = no_scroll(
            wx.CheckBox(pane, label=f"Scan {symbol}: one beam per angle,")
        )
        self.tick.Bind(wx.EVT_CHECKBOX, lambda event: section._sync_state())
        set_tip(self.tick, settingsdoc.tip(tip_key))
        line.Add(self.tick, 0, wx.ALIGN_CENTER_VERTICAL)
        self._from = section._label(line, "", left=ROW)
        self.to = section._field(ANGLE_W, tip_key)
        line.Add(self.to, 0, wx.LEFT, ROW)
        steps = section._label(line, "° in steps of", left=ROW)
        self.step = section._field(ANGLE_W, tip_key)
        line.Add(self.step, 0, wx.LEFT, ROW)
        self.parts = [self._from, self.to, steps, self.step]
        self.parts.append(section._label(line, "°", left=ROW))
        for ctrl in (field, self.to, self.step):
            ctrl.Bind(wx.EVT_TEXT, section._typed)
        sizer.Add(line, 0, wx.TOP, ROW)

    def controls(self):
        return [self.tick, self.to, self.step]

    def sync(self, shown):
        """The parts after the line's sizer's own Show: a window shown inside a
        hidden sizer shows, so they would stand alone under Off."""
        start = self.field.GetValue().strip()
        self._from.SetLabel(
            f"from {start}° to" if start else f"from {self.symbol} (above) to"
        )
        for ctrl in self.parts:
            ctrl.Show(shown and self.tick.GetValue())

    def text(self):
        """The key's text: the angle, or ``from:step:to`` while ticked."""
        start = self.field.GetValue().strip()
        if not self.tick.GetValue():
            return start
        return f"{start}:{self.step.GetValue().strip()}:{self.to.GetValue().strip()}"

    def restore(self, text):
        parts = str(text).split(":")
        self.tick.SetValue(len(parts) == 3)
        self.field.ChangeValue(parts[0])
        if len(parts) == 3:
            self.step.ChangeValue(parts[1])
            self.to.ChangeValue(parts[2])


class BeamSection(Section):
    _TITLE = "Phased-array beam"

    def __init__(self, page, body, ports, step=None):
        super().__init__(page, step)
        self.ports = ports  # the Ports box this follows
        self._body = body
        self._build(body)
        ports.listeners.append(self._sync_state)
        self._sync_state()

    # --- construction ---------------------------------------------------------
    # Each control's tooltip is its row of the settings reference, under the
    # config key it ends up as (beams.lines) -- the row says the settings
    # file's key too.
    def _field(self, width, tip_key=None):
        ctrl = no_scroll(wx.TextCtrl(self.scroll, size=(width, -1)))
        if tip_key:
            set_tip(ctrl, settingsdoc.tip(tip_key))
        return ctrl

    def _label(self, sizer, text, left=PAD):
        label = wx.StaticText(self.scroll, label=text)
        sizer.Add(label, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, left)
        return label

    def _build(self, body):
        pane = self.scroll
        box = self.box(self._TITLE)
        self._box = box

        box.Add(self.wrap_label(pane, INTRO, mute=True), 0, wx.EXPAND)

        modes = wx.BoxSizer(wx.HORIZONTAL)
        self.modes = {}
        for i, (mode, label) in enumerate(MODE_LABELS):
            radio = no_scroll(
                wx.RadioButton(pane, label=label, style=wx.RB_GROUP if i == 0 else 0)
            )
            radio.Bind(wx.EVT_RADIOBUTTON, lambda event, m=mode: self.set_mode(m))
            set_tip(radio, settingsdoc.tip("beams"))
            modes.Add(radio, 0, wx.RIGHT, PAD)
            self.modes[mode] = radio
        self.modes[beams.NONE].SetValue(True)
        box.Add(modes, 0, wx.TOP, ROW)
        # The picked mode, drawn and said: its picture and what it does.
        self._pictures = {
            mode: icons.illustration(f"beam_{mode}.png", PICTURE)
            for mode in beams.MODES
        }
        self._picture = wx.StaticBitmap(pane, bitmap=self._pictures[beams.NONE])
        self._mode_text = self.wrap_label(pane, margin=TEXT_MARGIN + PICTURE + PAD)
        about = wx.BoxSizer(wx.HORIZONTAL)
        about.Add(self._picture, 0)
        about.Add(self._mode_text, 1, wx.LEFT | wx.ALIGN_CENTER_VERTICAL, PAD)
        box.Add(about, 0, wx.EXPAND | wx.TOP, ROW)

        self._reason = self.wrap_label(pane, REASON, mute=True)
        box.Add(self._reason, 0, wx.EXPAND | wx.TOP, ROW)

        # Steer: the direction, one labelled row per angle, then their scans.
        self._steer = wx.BoxSizer(wx.VERTICAL)
        self._steer.Add(muted(wx.StaticText(pane, label=AXIS_TEXT)), 0)
        angles = wx.FlexGridSizer(4, ROW, ROW)
        self.theta = self._angle_row(
            angles,
            "θ",
            "the tilt away from z: 0 points straight out of the F.Cu side, "
            "90 lies along the board",
            "steer_theta_deg",
        )
        self.phi = self._angle_row(
            angles,
            "φ",
            "which way that tilt leans: a rotation about z, measured in the "
            "board plane from PCB +x",
            "steer_phi_deg",
        )
        self._steer.Add(angles, 0, wx.TOP, ROW)
        self.scans = {
            beams.THETA_KEY: AngleScan(
                self, self._steer, "θ", self.theta, "steer_theta_deg"
            ),
            beams.PHI_KEY: AngleScan(self, self._steer, "φ", self.phi, "steer_phi_deg"),
        }
        # How many beams the scans make: both ticked is every θ, φ pair.
        self._count = muted(wx.StaticText(pane, label=""))
        self._steer.Add(self._count, 0, wx.TOP, ROW)
        box.Add(self._steer, 0, wx.TOP, PAD)

        self._cells_text = self.wrap_label(pane, mute=True)
        box.Add(self._cells_text, 0, wx.EXPAND | wx.TOP, PAD)

        # One column per port, PER_LINE to a line: a header, the amplitudes
        # and the phases for each line of ports, shown as the count asks.
        grid = wx.FlexGridSizer(PER_LINE + 1, ROW, PAD)
        self.headers, self.amplitudes, self.phases = [], [], []
        self.lines = []  # (first port, header blank, amplitude label, phase label)
        for first in range(1, MAX_PORTS + 1, PER_LINE):
            ports = range(first, min(first + PER_LINE, MAX_PORTS + 1))
            line = (
                first,
                wx.StaticText(pane, label=""),
                wx.StaticText(pane, label="Amplitude"),
                wx.StaticText(pane, label="Phase (°)"),
            )
            self.lines.append(line)
            headers = [wx.StaticText(pane, label=f"Port {n}") for n in ports]
            amps = [self._field(CELL_W, "ports") for _ in ports]
            phases = [self._field(CELL_W, "ports") for _ in ports]
            for cell in amps:
                cell.ChangeValue("1")  # untapered: the definition, not a guess
            for label, cells in zip(line[1:], (headers, amps, phases)):
                grid.Add(label, 0, wx.ALIGN_CENTER_VERTICAL)
                for cell in cells:
                    grid.Add(cell, 0)
                for _ in range(PER_LINE - len(ports)):  # a short last line
                    grid.AddSpacer(0)
            self.headers += headers
            self.amplitudes += amps
            self.phases += phases
        box.Add(grid, 0, wx.TOP, PAD)

        self.add_to_body(body, box)

    def _angle_row(self, grid, symbol, meaning, tip_key):
        """One angle of the direction: its symbol, its box, the unit and what
        the angle is."""
        grid.Add(wx.StaticText(self.scroll, label=symbol), 0, wx.ALIGN_CENTER_VERTICAL)
        field = self._field(ANGLE_W, tip_key)
        grid.Add(field, 0)
        grid.Add(wx.StaticText(self.scroll, label="°"), 0, wx.ALIGN_CENTER_VERTICAL)
        grid.Add(
            muted(wx.StaticText(self.scroll, label=meaning)),
            0,
            wx.ALIGN_CENTER_VERTICAL,
        )
        return field

    def _typed(self, event):
        """A steer angle typed: the scan lines say it back, the count follows."""
        event.Skip()
        self._sync_scans(self.mode() == beams.STEER)
        self._relayout()

    def _sync_scans(self, steer):
        for scan in self.scans.values():
            scan.sync(steer)
        counts = [beams.angles(scan.text()) for scan in self.scans.values()]
        scanning = any(scan.tick.GetValue() for scan in self.scans.values())
        if None in counts:
            self._count.SetLabel("")
        else:
            total = counts[0] * counts[1]
            pairs = ", one per θ, φ pair" if min(counts) > 1 else ""
            self._count.SetLabel(f"{total} beam{'s' if total != 1 else ''}{pairs}")
        self._count.Show(steer and scanning)

    @staticmethod
    def _all():
        return range(1, MAX_PORTS + 1)

    # --- state ----------------------------------------------------------------
    def mode(self):
        return next(
            (m for m, radio in self.modes.items() if radio.GetValue()), beams.NONE
        )

    def set_mode(self, mode):
        for m, radio in self.modes.items():
            radio.SetValue(m == mode)
        self._sync_state()

    def hidden(self):
        return self.ports.portset.count < 2

    def live(self):
        return not self.hidden() and len(self.ports.portset.driven()) >= 2

    def _controls(self):
        return [
            *self.modes.values(),
            self.theta,
            self.phi,
            *(ctrl for scan in self.scans.values() for ctrl in scan.controls()),
            *self.amplitudes,
            *self.phases,
        ]

    def _sync_state(self):
        """Hidden at one port, greyed with the reason below two driven ports,
        live otherwise -- and within it, the rows the mode uses and the cells
        the count and the drive reach."""
        ports = self.ports.portset
        # Showing a sizer shows everything in it and hiding one hides it all,
        # while showing one window inside a hidden box shows that window: so
        # the box is shown before its insides are sorted, and hidden after.
        hidden = self.hidden()
        if not hidden:
            self._body.Show(self._box, True)
        live, mode = self.live(), self.mode()
        self._reason.Show(not live)
        self._mode_text.SetLabel(MODE_TEXT[mode])
        self._picture.SetBitmap(self._pictures[mode])
        self._cells_text.SetLabel(CELLS_TEXT.get(mode, ""))
        self._cells_text.Show(mode in CELLS_TEXT)
        for ctrl in self._controls():
            enable(ctrl, live)
        steer = mode == beams.STEER
        self._box.Show(self._steer, steer)
        self._sync_scans(steer)
        # The port columns: amplitudes for either beam, phases for fixed
        # weights, over the ports the count reaches.
        beam, weights = mode != beams.NONE, mode == beams.WEIGHTS
        for first, blank, amp_label, phase_label in self.lines:
            reached = first <= ports.count
            blank.Show(beam and reached)
            amp_label.Show(beam and reached)
            phase_label.Show(weights and reached)
        for n, header, amp, phase in zip(
            self._all(), self.headers, self.amplitudes, self.phases
        ):
            reached = n <= ports.count
            header.Show(beam and reached)
            amp.Show(beam and reached)
            phase.Show(weights and reached)
            # A receiving port is written 0 (beams.read), so its cells say
            # nothing a run reads.
            enable(amp, live and ports.excited(n))
            enable(phase, live and ports.excited(n))
        if hidden:
            self._body.Show(self._box, False)
        self._relayout()

    # --- the form -------------------------------------------------------------
    def _cells(self, cells, receiving=None):
        """A row of cells as the key's list, over the ports the count reaches:
        blank as a whole when any reached cell is blank (so the reading names
        the field), and ``receiving`` in place of a receiving port's cell."""
        ports = self.ports.portset
        words = []
        for n, cell in zip(self._all(), cells):
            if n > ports.count:
                break
            if receiving is not None and not ports.excited(n):
                words.append(receiving)
                continue
            words.append(cell.GetValue().strip())
        return "" if not all(words) else " ".join(words)

    def snapshot(self):
        """The five keys -- only while the box is live. Hidden or greyed, the
        run has no beam, and the file says nothing about one."""
        if not self.live():
            return {}
        return {
            beams.MODE_KEY: self.mode(),
            **{key: scan.text() for key, scan in self.scans.items()},
            beams.AMPLITUDE_KEY: self._cells(self.amplitudes, receiving="0"),
            beams.PHASE_KEY: self._cells(self.phases, receiving="0"),
        }

    def restore(self, data):
        """Set the controls from a snapshot; a key that isn't there leaves its
        control alone."""
        if data.get(beams.MODE_KEY) in dict(MODE_LABELS):
            for m, radio in self.modes.items():
                radio.SetValue(m == data[beams.MODE_KEY])
        for key, scan in self.scans.items():
            if key in data:
                scan.restore(data[key])
        for key, cells in (
            (beams.AMPLITUDE_KEY, self.amplitudes),
            (beams.PHASE_KEY, self.phases),
        ):
            for cell, word in zip(cells, str(data.get(key) or "").split()):
                cell.ChangeValue(word)
        self._sync_state()

    def contribute(self, params):
        params.update(self.snapshot())
