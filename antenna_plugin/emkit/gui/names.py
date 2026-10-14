"""Every form control carries its settings key as its wx name.

So ``wx.FindWindowByName(key, shell)`` finds the field the settings file's
``key:`` line sets -- the vocabulary a GUI scenario drives the window in
(docs/e2e-tests.md, decision 3), and the one a person reading the settings
file already has.

Done once, after a page is built, rather than at each of the many places a
control is made: a section keeps the control for a key under an attribute
spelled as the key (``self.freq``, ``self.mur``) or in a dict keyed by it
(``self.adv["cell_mm"]``, ``self.picks["wave_field"]``,
``self.fields["eps"]`` under a ``materials.<row>.`` prefix), and those are
what is walked. A key whose value several controls make together (a matrix
of ticks) names none of them.
"""

def _is_control(value):
    """A wx window (asked by what it can do, so a stand-in counts too)."""
    return callable(getattr(value, "SetName", None)) and callable(
        getattr(value, "GetParent", None)
    )


def name_controls(page):
    """Name the controls of ``page`` after the keys of its settings form;
    ``{key: [control, ...]}`` for every control of it that carries a key's
    name now (those named where they were built included)."""
    # The page's own keys and the shared form's (a designer page saves none
    # of the latter itself -- the primary page does -- but shows them).
    keys = set(page.settings_snapshot()) | set(page.shared_snapshot())
    for section in _sections(page):
        for key, control in _candidates(section, keys):
            control.SetName(key)
    return named(page, keys)


def named(page, keys):
    """``{key: [control, ...]}`` for the controls reachable from ``page``'s
    sections whose wx name is one of ``keys``."""
    found, seen = {}, {id(page)}  # a page is a window itself: walk its parts
    queue = [(value, 1) for value in vars(page).values()]
    # Breadth first: the shortest way to a control is the one walked, so a
    # long way round through a helper that also holds it cannot cut it off.
    while queue:
        value, depth = queue.pop(0)
        if id(value) in seen or depth > 6:
            continue
        seen.add(id(value))
        if _is_control(value):
            if value.GetName() in keys:
                found.setdefault(value.GetName(), []).append(value)
            continue
        if isinstance(value, dict):
            items = value.values()
        elif isinstance(value, (list, tuple)):
            items = value
        elif hasattr(value, "__dict__") and not isinstance(value, type):
            items = vars(value).values()
        else:
            continue
        queue += [(item, depth + 1) for item in items]
    return found


def _sections(page):
    """The page itself and every object it holds that holds controls."""
    seen, out = set(), [page]
    for value in vars(page).values():
        if hasattr(value, "__dict__") and not _is_control(value):
            if id(value) not in seen:
                seen.add(id(value))
                out.append(value)
    return out


def _candidates(section, keys):
    prefix = getattr(section, "prefix", "")  # a material row: materials.<row>
    for attr, value in vars(section).items():
        key = attr.lstrip("_")
        if _is_control(value) and key in keys:
            yield key, value
        elif isinstance(value, dict):
            for name, control in value.items():
                if not _is_control(control):
                    continue
                for spelled in (name, f"adv.{name}", f"{prefix}.{name}"):
                    if spelled in keys:
                        yield spelled, control
                        break
