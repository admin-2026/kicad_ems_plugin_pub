"""The port markers, read off a board: which marker is which port.

Deliberately headless -- pcbnew and the marker decoder, no wx. Both frontends
need this: the wx Ports box draws it, and the command line's detached run
worker reads exactly the same markers with no window anywhere (each product's
``runjob.apply_ports``). Every flow with numbered port markers reads them
here, so a board means the same ports to all of them.
"""

from . import feed_marker

# Where a marker with no number written on it sorts: after every numbered one,
# in the positional order that was the only rule before the numbers existed.
UNNUMBERED = float("inf")


def ordered_markers(board):
    """Every placed port marker as a ``(footprint, decoded marker)`` pair, in
    port order -- the order the runner's own ``feed_ports:`` list is in, so
    whatever a report indexes by port is indexed the way the board reads.

    A marker's port is the number written on it (``feed_marker.marker_port``),
    which is what makes that port the marker's own: port 3's button marks port
    3 whatever else is on the board, and dragging that marker about in the
    editor takes port 3 with it.

    A marker carrying no number -- one placed before they existed, or pasted by
    hand -- falls in behind the numbered ones in the old positional order:
    leftmost, then lowest, in gerber mm. With nothing numbered at all that *is*
    the old order, so an older board reads exactly as it did until the window
    writes the numbers onto it (``PortsSection._number_markers``).

    The footprint comes back with its feed because the window has to draw on
    it: what is written under a marker's stem is this number.
    """

    def order(pair):
        fp, marker = pair
        port = feed_marker.marker_port(fp) or UNNUMBERED
        return (port, marker["x_mm"], marker["y_mm"])

    placed = feed_marker.marker_footprints(board)
    return sorted(((fp, feed_marker.decode_marker(fp)) for fp in placed), key=order)


def read_ports(board):
    """Every placed port marker as a feed dict, in port order (see
    ordered_markers), carrying the number written on it as ``n`` (0 for a
    marker with none). Returns fewer than a run wants when the board has fewer;
    refusing to run on that -- or on numbers that do not say which port is
    which (``numbering_refusal``) -- is the config writer's, one message for
    every caller.
    """
    return [
        dict(feed_marker.feed_dict(marker), n=feed_marker.marker_port(fp))
        for fp, marker in ordered_markers(board)
    ]


def apply_ports(board, params, count, note, warn=None):
    """Resolve the placed port markers into the run's ``params["ports"]``.

    Each marker's base centre and the direction its triangle points, in port
    order (``read_ports``). The runner infers each trace under its point and
    severs a one-cell gap on the grid, so no marker gerber and no clearance
    rect is passed. ``count`` is how many ports the run has: the first that
    many markers are its ports.

    Markers the user rotated off a grid axis may additionally set
    ``rotation_deg`` -- but only when every port the run has shares one axis
    (pointing the same way or straight at each other,
    ``markergeom.common_align_rotation_deg``). A board driven on two axes is
    simulated as drawn: there is no one turn that lands all of its ports on
    the grid, and turning it for one would take the others off. So is one
    whose form turned the turn off (``auto_rotate``).

    A board with too few markers is *not* refused here: the config writer
    refuses it, in the same words wherever a run was started from. What
    happens here is that the caller is told, so a log or a transcript says why
    before the refusal arrives.

    ``warn`` takes the notes that are worth a pre-flight warning -- a marker
    left out of the run, too few marked -- and defaults to ``note``: one
    reading of the ports, so what ``run start`` notes and what pre-flight
    warns about cannot disagree.
    """
    from . import markergeom

    warn = warn or note
    ports = read_ports(board)
    params["ports"] = ports
    used = ports[:count]  # the ports this run writes; the rest are not in it
    for n, port in enumerate(used, start=1):
        note(f"port {n} {markergeom.describe_feed(port)}")
    if len(ports) < count:
        warn(f"only {len(ports)} of {count} ports are marked")
    elif len(ports) > count:
        # Said, not refused: fewer ports than markers is also a choice.
        left = [str(port.get("n") or "unnumbered") for port in ports[count:]]
        warn(
            f"marker{'s' if len(left) > 1 else ''} {', '.join(left)} "
            f"{'are' if len(left) > 1 else 'is'} not in this run: port_count "
            f"is {count}"
        )
    rot = markergeom.common_align_rotation_deg(
        [(port["dir_x"], port["dir_y"]) for port in used]
    )
    if rot and not params.get("auto_rotate", True):
        note(f"ports run {rot:g}° off-grid; auto rotation is off, simulating as drawn")
    elif rot:
        params["rotation_deg"] = rot
        note(f"ports run off-grid; simulating the board rotated {rot:g}° to re-align")
    return params


def numbering_refusal(placed):
    """Why the numbers on the markers do not say which port is which, or None.

    Ports are indexed in marker order, and the order is the numbers
    (``ordered_markers``): two markers numbered 3 make one of them port 4 and
    shift every port after it, and markers numbered 1, 2, 5, 6 are reported as
    ports 1..4. Neither is something a run should guess at -- with several
    parts on one board both are ordinary -- so both are refused, naming what
    to renumber. Unnumbered markers still fall in after the numbered ones."""
    numbered = [port for port in placed if port.get("n")]
    seen = {}
    for port in numbered:
        seen.setdefault(port["n"], []).append(port)
    for n, ports in sorted(seen.items()):
        if len(ports) > 1:
            where = " and ".join(_at(port) for port in ports)
            return (
                f"{len(ports)} port markers are numbered {n}, at {where} — "
                "renumber one: edit the marker's reference in KiCad"
            )
    numbers = sorted(seen)
    want = list(range(1, len(numbers) + 1))
    if numbers != want:
        wrong = [n for n in numbers if n not in want]
        free = [n for n in want if n not in numbers]
        return (
            f"the port markers are numbered {', '.join(map(str, numbers))} — "
            f"renumber {_and(wrong)} to {_and(free)}: edit the marker's "
            "reference in KiCad. A run indexes its ports 1..N in that order"
        )
    return None


def _at(port):
    """Where a feed dict (gerber mm) sits, in KiCad's mm."""
    return f"({port['x']:g}, {-port['y']:g}) mm"


def _and(numbers):
    words = [str(n) for n in numbers]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
