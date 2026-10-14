"""pcbnew API shims shared across modules.

KiCad 7 moved point types from wxPoint to VECTOR2I; every module that builds
a pcbnew point goes through ``vec2`` so the version fallback lives in one
place. pcbnew is imported lazily, keeping the callers' pure helpers
unit-testable off KiCad.
"""

# How far from the origin a board coordinate can be: KiCad's internal units
# are int32 nanometres, so ±2147.48 mm, rounded in to a figure a message can
# quote. Past it pcbnew answers with a SWIG type error, not a sentence.
REACH_MM = 2000
_REACH_IU = REACH_MM * 1_000_000


def vec2(x_iu=0, y_iu=0):
    """A pcbnew point in internal units: VECTOR2I on KiCad 7+, wxPoint on 6.

    Every point the plugin writes is made here, so this is where a coordinate
    no board can hold -- not finite, or past :data:`REACH_MM` -- is refused,
    in millimetres, before pcbnew sees it."""
    import math

    import pcbnew

    for v in (x_iu, y_iu):
        if not math.isfinite(v) or abs(v) > _REACH_IU:
            raise ValueError(
                f"({x_iu / 1e6:g}, {y_iu / 1e6:g}) mm is off any board KiCad "
                f"can draw — a position is within ±{REACH_MM} mm of the origin"
            )

    if hasattr(pcbnew, "VECTOR2I"):
        return pcbnew.VECTOR2I(int(x_iu), int(y_iu))
    return pcbnew.wxPoint(int(x_iu), int(y_iu))
