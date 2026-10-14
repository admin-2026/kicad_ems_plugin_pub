"""Which of these geometries goes on the board?

The question every designer's placement box asks, and the tables it asks with.
A pass -- a scan, a sweep -- measures a span of one knob and leaves a handful
of candidates behind; the form on the page describes one more, the one the user
is looking at, which nothing has measured. Placing is choosing between them, so
the choice is one dialog: a table per group, one selection across all of them,
the best pre-selected, and the same columns down the lot.

What a *product* brings is the cells (its own knobs, its own readings, its own
verdicts where it has any) and the prose above each table. What is here is the
part that is the same wherever the question is asked: the columns, the single
selection two wx list controls cannot manage by themselves, double-click to
take a row, and that a group with nothing in it says so in a sentence instead
of showing an empty table -- an empty table explains nothing.

``choose`` is the flow around it: build, ask, destroy, and hand back what was
picked. Whether a lone row is worth asking about at all stays with the caller
-- that is a question about what its rows *mean*, not about how many there are.
"""

from typing import NamedTuple

import wx


class Column(NamedTuple):
    """One column of the shared table: its heading and its width in px."""

    label: str
    width: int = 70


class Row(NamedTuple):
    """One placeable row: the ``cells`` under the columns, the ``payload`` the
    caller gets back when it is picked, and the text ``colour`` a product marks
    a poor candidate with (None for the default)."""

    cells: tuple
    payload: object
    colour: object = None


class Candidate(NamedTuple):
    """One placeable row of a product's chooser, from either of its tables.

    ``row`` is result-shaped (``values`` plus whatever was measured): a pass's
    row as its engine wrote it, or -- for what the form describes right now --
    the values and nothing else, which is exactly what "not simulated" looks
    like (every reading shown but not judged). ``ctx`` is the frame it is
    solved and placed in, and is not shared: a measured candidate belongs to
    the spec its pass ran under, the current rows to the form as it stands.

    ``simulated`` is only what the status line may claim afterwards, and
    ``saved`` -- when the pass behind the row finished -- is set only for a row
    read back off disk, which is a thing to *say* rather than a difference in
    what gets placed."""

    row: dict
    ctx: dict
    simulated: bool
    saved: str = ""

    @property
    def values(self):
        """The geometry knobs to solve and place."""
        return self.row["values"]


def cell(value, suffix=""):
    """A geometry cell: numbers as ``%g``, a missing one as an em dash."""
    if value is None:
        return "—"
    return f"{value:g}{suffix}" if isinstance(value, float) else f"{value}{suffix}"


class Table(NamedTuple):
    """One group of rows: the line of prose above it, the rows themselves, and
    -- for a group that has none -- the sentence said in the table's place.
    ``grow`` gives it the spare height when the dialog is resized, which is for
    the group with rows to spare."""

    prose: str
    rows: tuple = ()
    empty: str = ""
    height: int = 240
    grow: bool = False


class ChooserDialog(wx.Dialog):
    """The tables, one selection, and the row that was picked (``choice``,
    after ``ShowModal() == wx.ID_OK``)."""

    def __init__(self, parent, title, intro, columns, tables, selected=None):
        super().__init__(
            parent, title=title, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER
        )
        self.choice = None
        self._columns = columns
        self._tables = []  # (ListCtrl, [Row]) -- the selection lives here
        outer = wx.BoxSizer(wx.VERTICAL)
        self._prose(outer, intro)
        for table in tables:
            self._prose(outer, table.prose)
            if table.rows:
                self._table(outer, table)
            else:
                self._prose(outer, table.empty)
        self._preselect(selected)

        btns = self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
        self.FindWindow(wx.ID_OK).SetLabel("Place selected")
        outer.Add(btns, 0, wx.EXPAND | wx.ALL, 10)
        self.SetSizerAndFit(outer)
        self.Bind(wx.EVT_BUTTON, self._on_ok, id=wx.ID_OK)

    def _preselect(self, selected):
        """Open on the row the caller suggested -- the pass' own winner -- or
        on the first row there is. A dialog that opens with nothing selected
        has an OK button that does nothing."""
        for lst, rows in self._tables:
            for index, row in enumerate(rows):
                if row.payload is selected:
                    lst.Select(index)
                    lst.Focus(index)
                    return
        if self._tables:
            self._tables[0][0].Select(0)
            self._tables[0][0].Focus(0)

    def _prose(self, outer, text):
        """A line of explanation between the tables."""
        if text:
            outer.Add(wx.StaticText(self, label=text), 0, wx.ALL, 10)

    def _table(self, outer, table):
        """One group's list control: the shared columns, its rows, and the
        bindings that keep a single selection across every table here."""
        lst = wx.ListCtrl(
            self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, size=(880, table.height)
        )
        for i, column in enumerate(self._columns):
            lst.InsertColumn(i, column.label, width=column.width)
        for index, row in enumerate(table.rows):
            lst.InsertItem(index, row.cells[0])
            for col, text in enumerate(row.cells[1:], start=1):
                lst.SetItem(index, col, text)
            if row.colour is not None:
                lst.SetItemTextColour(index, row.colour)
        lst.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._on_activate)
        lst.Bind(wx.EVT_LIST_ITEM_SELECTED, self._on_select)
        self._tables.append((lst, list(table.rows)))
        outer.Add(lst, 1 if table.grow else 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        return lst

    def _on_select(self, event):
        """A row was selected: clear every other table's selection, so the
        tables behave as one (wx keeps a selection per control, which would
        otherwise leave two rows looking equally chosen)."""
        picked = event.GetEventObject()
        for lst, _rows in self._tables:
            index = -1 if lst is picked else lst.GetFirstSelected()
            if index >= 0:  # LC_SINGLE_SEL: at most one per table
                lst.Select(index, 0)
        event.Skip()

    def _selected(self):
        """The one selected row's payload across every table, or None."""
        for lst, rows in self._tables:
            index = lst.GetFirstSelected()
            if index >= 0:
                return rows[index].payload
        return None

    def _on_ok(self, event):
        self.choice = self._selected()
        event.Skip()

    def _on_activate(self, event):
        """A double-click places that row, wherever it lives."""
        for lst, rows in self._tables:
            if lst is event.GetEventObject():
                self.choice = rows[event.GetIndex()].payload
        self.EndModal(wx.ID_OK)


def choose(parent, title, intro, columns, tables, selected=None):
    """Ask, and return the payload of the row the user picked -- or None, for
    a dialog they closed and for nothing to ask about.

    Whether a lone row is worth asking about is the *caller's*: the antenna
    wizard places a single scanned candidate without a click but never places
    an unsimulated one unasked, which is a rule about what those rows mean and
    not about how many there are."""
    if not any(table.rows for table in tables):
        return None
    dlg = ChooserDialog(parent, title, intro, columns, tables, selected)
    try:
        return dlg.choice if dlg.ShowModal() == wx.ID_OK else None
    finally:
        dlg.Destroy()
