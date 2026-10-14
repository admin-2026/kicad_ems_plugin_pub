"""Unit tests for antenna_plugin.kicad.version (pure, no KiCad).

Loaded through the bare package: the package __init__ imports pcbnew.
"""

from bare_package import load

kicad_version = load("emkit.kicad.version")


def test_parses_plain_version():
    assert kicad_version._parse_major_minor("9.0.0") == (9, 0)


def test_parses_dev_build_suffix():
    assert kicad_version._parse_major_minor("9.0.1-rc1-1519-g0058bb5a24") == (9, 0)


def test_unparseable_returns_none():
    assert kicad_version._parse_major_minor("unknown") is None


def test_no_warning_on_current_and_newer(monkeypatch):
    monkeypatch.setattr(kicad_version, "get_kicad_version", lambda: (9, 0))
    assert kicad_version.kicad_version_warning() is None
    monkeypatch.setattr(kicad_version, "get_kicad_version", lambda: (9, 5))
    assert kicad_version.kicad_version_warning() is None
    monkeypatch.setattr(kicad_version, "get_kicad_version", lambda: (10, 0))
    assert kicad_version.kicad_version_warning() is None


def test_older_version_warns_naming_both_versions(monkeypatch):
    monkeypatch.setattr(kicad_version, "get_kicad_version", lambda: (8, 0))
    warning = kicad_version.kicad_version_warning()
    assert warning is not None
    assert "9.0" in warning and "8.0" in warning


def test_no_warning_when_undetectable(monkeypatch):
    monkeypatch.setattr(kicad_version, "get_kicad_version", lambda: None)
    assert kicad_version.kicad_version_warning() is None


def test_a_python_with_no_pcbnew_is_undetectable_rather_than_an_error():
    """The command line runs on whatever interpreter the caller has, and half
    of its verbs need no board at all. "Which KiCad?" is then unanswerable,
    which is not the same as broken."""
    import builtins

    real = builtins.__import__

    def refuse(name, *rest):
        if name == "pcbnew":
            raise ImportError("no pcbnew here")
        return real(name, *rest)

    builtins.__import__ = refuse
    try:
        assert kicad_version.get_kicad_version() is None
    finally:
        builtins.__import__ = real


# --------------------------------------------------------------------------- #
# ...and where a command line reads it
# --------------------------------------------------------------------------- #
def test_the_versions_verb_carries_the_advisory_the_window_shows(monkeypatch):
    """Two rows next to each other -- "KiCad 7.0.11" and "Written for KiCad 9.0
    or later" -- are a comparison a person makes and a program does not. The
    window says it in a dialog at launch; this is the same sentence for the
    caller who has no window."""
    meta = load("emkit.agent.verbs.meta")
    monkeypatch.setattr(kicad_version, "get_kicad_version", lambda: (7, 0))
    payload = meta.run(None)
    assert "7.0" in payload["kicad_warning"]
    assert payload["kicad_warning"] in "\n".join(meta.lines(payload))


def test_a_supported_host_says_nothing_extra(monkeypatch):
    meta = load("emkit.agent.verbs.meta")
    monkeypatch.setattr(kicad_version, "get_kicad_version", lambda: (9, 0))
    payload = meta.run(None)
    assert payload["kicad_warning"] == ""


def test_a_host_that_answers_oddly_cannot_break_the_smoke_test_verb(monkeypatch):
    """`versions` is the one verb that needs no board, so it is what a caller
    runs first when something is wrong -- and it must not be the thing that
    goes wrong. Every row on it is best-effort and so is this."""
    meta = load("emkit.agent.verbs.meta")

    def explode():
        raise AttributeError("module 'pcbnew' has no attribute 'GetBuildVersion'")

    monkeypatch.setattr(kicad_version, "get_kicad_version", explode)
    assert meta.run(None)["kicad_warning"] == ""
