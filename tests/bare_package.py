"""Import the plugin's modules in a plain Python (no KiCad, no wx).

The package ``__init__.py`` imports pcbnew, so the tests can't import the
package the normal way. They go through ``tools/install.py``, which already
has to answer the same question at build time and answers it by assembling a
bare package around the real module tree -- every subpackage ``__init__`` is
docstring-only, so relative imports inside it work untouched. Each test module
does::

    from bare_package import load
    geometry = load("design.geometry")

and stays runnable both under pytest and directly
(``python3 tests/test_geometry.py``).

Which tree that is comes from ``install.SOURCE``: the package is the one
directory beside these tests holding a ``product.py``, which is the same
question an install asks and so the same answer. It also means these tests run
where the plugin is *assembled* -- ``build/<product>/`` -- rather than in the
development checkout, where the package does not exist as one directory yet
(see tools/assemble.py).
"""

import functools
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from tools_module import load as _tool  # noqa: E402

_install = _tool("install")

# The checkout these tests run in.
ROOT = _install.PROJECT_ROOT

# The package's source directory, its manifest, and the name its modules are
# imported under here -- which is *not* the plugin's own name, for the same
# reason it isn't at build time.
PKG = _install.SOURCE
CORE = PKG / "emkit"  # the shared core, nested inside the package
PRODUCT = _install.PRODUCT
PACKAGE = _install.BARE_NAME


def load(dotted):
    """A module of the plugin by its path below the package."""
    return _install.load_plugin_module(dotted)


def modules():
    """Every importable module of the plugin, core included: ``{dotted: path}``.

    The tests and the caches are left out, and so is the package's own
    ``__init__`` (dotted ``""``): it is what registers the plugin with pcbnew,
    and loading it is test_action_plugin's job. Two tests sweep the tree --
    test_imports loads each module, test_frontend_seam reads each one's imports
    -- and they must sweep the same one.
    """
    found = {}
    for path in sorted(PKG.rglob("*.py")):
        parts = path.relative_to(PKG).parts
        if "tests" in parts or "__pycache__" in parts:
            continue
        if parts[-1] == "__init__.py":
            dotted = ".".join(parts[:-1])
        else:
            dotted = ".".join(parts)[: -len(".py")]
        if dotted:
            found[dotted] = path
    return found


class Skip(Exception):
    """This test needs something this machine has not got."""


def skip(reason):
    """Stop this test, saying why -- as pytest's own skip when pytest is the
    runner, and as :class:`Skip` under a bare ``python3 tests/x.py``.

    Called from a helper, never from a test body: a test that decides for
    itself whether to run is a test that quietly stops running. One helper
    asks the question once (``kicad_board.py``), so a board test that silently
    *passed* on a machine without KiCad is not a thing that can happen.
    """
    if os.environ.get("EMKIT_E2E_STRICT") and os.environ.get("EMKIT_TIER"):
        # A publish run of a tier that exists to run these (the board tier,
        # the e2e suite): everything it can check must have been checked, so
        # "not here" is a failure rather than a footnote. Plain `make test`
        # skips the board tests on purpose -- they are the other tier's.
        raise AssertionError(f"skipped under EMKIT_E2E_STRICT: {reason}")
    if "pytest" in sys.modules:
        sys.modules["pytest"].skip(reason)
    raise Skip(reason)


class Unexpected(AssertionError):
    """A test marked :func:`expected_failure` passed: its finding is fixed,
    and the mark has to go (with the ledger row's status)."""


def expected_failure(finding):
    """Mark a test as failing on purpose, because of ``finding`` -- a row of
    ``docs/findings.md`` (``"F7"``).

    A test written to the spec that the code does not meet yet lands red but
    marked, so the suite stays green and the finding stays visible. The mark
    is strict both ways: the test must fail while the mark is on it, so a fix
    that forgets to lift the mark fails the suite too. Under pytest it is
    ``xfail(strict=True)``; under the bare runner it reports
    ``xfail <name> — F7``.
    """

    def mark(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            try:
                fn(*args, **kwargs)
            except Skip:
                raise
            except (Exception, SystemExit) as exc:  # noqa: BLE001 -- any failure is the finding
                if "pytest" in sys.modules:
                    sys.modules["pytest"].xfail(f"{finding}: {exc!r}"[:300])
                raise _Expected(f"{finding}: {exc!r}"[:300]) from exc
            raise Unexpected(f"{fn.__name__} passes: {finding} is fixed, lift the mark")

        wrapped.finding = finding
        return wrapped

    return mark


class _Expected(Exception):
    """A marked test failed, as its mark said it would (bare runner only)."""


def run_module_tests(namespace):
    """Run every ``test_*`` in ``namespace`` (a module's globals) -- what each
    test file's ``__main__`` block calls, so they all report the same way.

    A test that raises :class:`Skip` reports ``skip <name> — <reason>`` and
    the run carries on. A skipped test is announced rather than counted as a
    pass, which is the difference between "not checked here" and "checked".
    """
    for name, fn in sorted(namespace.items()):
        if not (name.startswith("test_") and callable(fn)):
            continue
        try:
            fn()
        except Skip as reason:
            print(f"skip {name} — {reason}")
        except _Expected as why:
            print(f"xfail {name} — {why}")
        else:
            print(f"ok {name}")
