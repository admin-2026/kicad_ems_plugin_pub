"""The settings file as a person edits it: the spec, not the parser.

The guide calls it "flat `key: value` YAML", and a caller who believes that
writes what YAML allows: a quoted value, a comment after it, CRLF line ends
from a Windows editor, a BOM. Each must read as the value it obviously is.
What YAML would refuse, or what can only be a mistake -- a key written twice,
a key that is a typo of a real one -- must be refused naming the line, not
quietly resolved (F5, F6, F7 and F29, all fixed in emkit/settings.py and
formparams.refuse_typos).

And the other direction: whatever the window or ``settings init`` writes must
read back as itself (``write(read(x)) == x``), including a value that has a
``#`` or a quote in it.
"""

import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import hostile  # noqa: E402
import wx_stub  # noqa: F401,E402  (a product's runjob may import wx-shaped modules)
from bare_package import load, run_module_tests  # noqa: E402

settings = load("emkit.settings")
formparams = load("emkit.formparams")


def _file(text, encoding="utf-8"):
    path = pathlib.Path(tempfile.mkdtemp(prefix="settings_file_")) / "s.yaml"
    path.write_bytes(text.encode(encoding) if isinstance(text, str) else text)
    return path


def _read(text):
    return settings.read(_file(text))


def _refusal(text):
    """The message reading ``text`` and making a run of it is refused with,
    or ``None``."""
    try:
        formparams.params(dict(hostile.form(), **_read(text)))
    except (RuntimeError, ValueError) as exc:
        return str(exc)
    return None


# --------------------------------------------------------------------------- #
# what an editor leaves behind
# --------------------------------------------------------------------------- #
def test_crlf_line_ends_read_as_the_same_form():
    assert _read("freq: 2.44\r\nimpedance: 50\r\n") == {
        "freq": "2.44",
        "impedance": "50",
    }


def test_a_bom_is_not_part_of_the_first_key():
    assert _read("﻿freq: 2.44\n") == {"freq": "2.44"}


def test_tabs_and_trailing_spaces_are_not_part_of_a_value():
    assert _read("freq:\t2.44 \t\nimpedance:   50   \n") == {
        "freq": "2.44",
        "impedance": "50",
    }


def test_an_empty_value_is_blank_and_a_missing_key_is_absent():
    assert _read("time:\nfreq: 2.44\n") == {"time": "", "freq": "2.44"}


def test_a_value_keeps_its_own_colons():
    assert _read("notes: a: b\n")["notes"] == "a: b"


def test_bytes_that_are_not_utf8_are_refused_naming_the_file():
    path = _file(b"freq: 2.44\nmaterials.sub0.choice: \xff\xfe\n")
    try:
        settings.read(path)
    except RuntimeError as exc:
        assert str(path) in str(exc)
    else:
        raise AssertionError("undecodable bytes were read")


def test_a_megabyte_file_reads():
    text = "".join(f"design.x.k{i}: {i}\n" for i in range(60000))
    assert len(_read(text)) == 60000


# --------------------------------------------------------------------------- #
# what YAML means (F5)
# --------------------------------------------------------------------------- #
def test_a_quoted_value_is_the_value_inside_the_quotes():
    assert _read('freq: "2.44"\n')["freq"] == "2.44"
    assert _read("freq: '2.44'\n")["freq"] == "2.44"


def test_a_comment_after_a_value_is_not_part_of_it():
    assert _read("freq: 2.44  # the target\n")["freq"] == "2.44"
    assert _refusal("freq: 2.44  # GHz\nimpedance: 50 # ohm\n") is None


def test_a_hash_inside_a_word_is_part_of_the_value():
    # YAML starts a comment only at a `#` after whitespace
    assert _read("app: C#\n")["app"] == "C#"


# --------------------------------------------------------------------------- #
# what can only be a mistake (F6, F7)
# --------------------------------------------------------------------------- #
def test_a_key_written_twice_is_refused_naming_both_lines():
    try:
        _read("freq: 2.44\nimpedance: 50\nfreq: 5.8\n")
    except RuntimeError as exc:
        assert "freq" in str(exc) and "1" in str(exc) and "3" in str(exc), exc
    else:
        raise AssertionError("a duplicated key was read")


def test_a_typo_of_a_key_is_refused_with_the_key_it_meant():
    said = _refusal("frq: 2.45\n") or ""
    assert "frq" in said and "freq" in said, said


# --------------------------------------------------------------------------- #
# the other direction: what is written reads back as itself
# --------------------------------------------------------------------------- #
def _roundtrip(data):
    path = _file("")
    settings.write(path, data)
    return settings.read(path)


def test_a_starter_reads_back_as_itself():
    starter = formparams.starter(hostile.LAYERS, 1)
    assert _roundtrip(starter) == starter


def test_a_value_with_a_hash_or_a_quote_reads_back_as_itself():
    data = {"app": "Custom…", "note": "a # b", "q": '"quoted"', "s": "'single'"}
    assert _roundtrip(data) == data


def test_no_key_the_window_saves_reads_as_a_typo():
    """The typo check knows the starter's keys, and the window writes a few
    more of its own; none of those may be mistaken for a near miss."""
    from test_shared_form import _window

    saved = settings.collect(_window().pages())
    formparams.refuse_typos(saved)


if __name__ == "__main__":
    run_module_tests(globals())
