"""The project's own Dockerfile: the copy that lives beside the board.

A KiCad project folder holding ``<product>.Dockerfile`` gets an image of its
own, built from that file instead of the one inside the install. That is the
whole of the opt-in: there is no tick for it, because the file *is* the tick --
a setting saying "use the recipe in this folder" beside a folder that either
has one or has not would be two places saying one thing.

**The context is still the staged one**, not the project folder
(``image.stage_context``: ``package/``, ``binaries/``, the two licences). That
is what lets the copy be a *verbatim* copy: the shipped recipe does
``COPY package /opt/plugin``, and a copy of it that could not find ``package/``
would be a file that looks right and does not build. The cost is stated in the
header this module writes into the copy -- a ``COPY`` of something else in the
project folder will not find it -- and the escape is the ``BASE`` build
argument, which is the small overlay:

    ARG BASE
    FROM ${BASE}
    RUN ...

``BASE`` names the image this install built, so an overlay stays right across
plugin upgrades (nothing in it spells a version) and builds in seconds instead
of installing KiCad again.

The digest is why this module exists rather than three lines in ``image``: a
file the user edits between builds has no version to compare, so the build
records the recipe's own hash in the image and the probe reads it back. That is
deliberately the opposite of what ``image`` does for the shipped image, where
the release version already answers "is this the current one" -- see the
argument at the head of that module, which still holds for the file nobody
edits.

Pure stdlib: a name, a path, a hash and a copy. No subprocess, nothing about
whether Docker is installed.
"""

import hashlib
import os

from .... import product
from . import image

# What the file is called, after the product: two plugins can both put a recipe
# in one project without fighting over a name, an editor highlights
# `*.Dockerfile`, and a project's own unrelated `Dockerfile` is left alone.
SUFFIX = ".Dockerfile"

# How much of the recipe's hash is recorded in the image. Twelve hex digits is
# a label a person can compare by eye and far more than enough to tell two
# versions of one small file apart -- this is a staleness check, not a defence
# against anybody.
DIGEST_LEN = 12


def filename():
    """``antenna.Dockerfile`` -- what a project's recipe is called."""
    return f"{product.NAME_KEY}{SUFFIX}"


def path(project):
    """Where the recipe would be for the project folder *project*."""
    return os.path.join(str(project), filename())


def find(project):
    """The project's recipe, or None when there is not one.

    Takes None happily: plenty of callers have no project at all (a command
    line pointed at nothing, a window with an unsaved board), and "no project"
    and "no recipe" lead to exactly the same place.
    """
    if not project:
        return None
    candidate = path(project)
    return candidate if os.path.isfile(candidate) else None


def digest(recipe):
    """The recipe's content hash, as recorded in the image built from it."""
    with open(recipe, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:DIGEST_LEN]


def header():
    """The comment the copy carries: what this file is and how it is built.

    Written into the copy rather than left to the documentation because this
    file is read where the documentation is not -- in an editor, months later,
    by somebody who did not copy it.
    """
    name = filename()
    return f"""\
# {name} -- this project's own copy of the workbench recipe.
#
# The plugin builds *this* file rather than the one inside itself whenever it
# is here, and what it builds is this project's own image
# ({image.project_name()}:<folder>-<hash of its path>). Edit it and then press
# "Rebuild image" on the plugin's About page, or run
#
#     {product.NAME_KEY}-agent docker rebuild --board <this board>
#
# The build context is staged by the plugin and is *not* this folder. It holds
# exactly:
#
#     package/                     the plugin, with its core nested inside it
#     binaries/                    the solver builds a Linux container can run
#     LICENSE, LICENSE-solver.txt  the terms those two are used under
#
# so a COPY of anything else in this project folder will not find it.
#
# To add a little to the plugin's image instead of replacing its recipe,
# delete everything below this header and write:
#
#     ARG BASE
#     FROM ${{BASE}}
#     RUN ...
#
# BASE is passed in as the image this install built, so an overlay names no
# version, survives a plugin upgrade, and builds in seconds rather than
# installing KiCad again.
#
# ---------------------------------------------------------------------------

"""


def copy(project, force=False):
    """Copy the shipped recipe into *project*, and answer the path written.

    Refuses an existing file unless *force*: it is the user's, it may have
    hours of work in it, and "copy" is not a word anybody expects to mean
    "overwrite".
    """
    target = path(project)
    if os.path.exists(target) and not force:
        raise FileExistsError(f"{target} is already there")
    os.makedirs(str(project), exist_ok=True)
    with open(image.dockerfile(), encoding="utf-8") as handle:
        shipped = handle.read()
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(header() + shipped)
    return target
