"""Building the image, and taking it away again.

The one module here that is slow. A build installs KiCad, so it is minutes and
a few hundred megabytes, and both frontends have to be able to show it
happening: the About page streams it into a status line, the command line
streams it to stdout. So the engine's output is handed out line by line as it
arrives -- the same shape ``simulate.run_exe`` uses for a solve, and for the
same reason. A caller staring at a silent terminal cannot tell a slow ``apt``
from a wedged one.

Nothing here interprets those lines. They are the engine's own words, and the
one thing this module decides is whether the build succeeded, which is its
exit status.

**The context is staged and then thrown away** (``image.stage_context``): a
copy of the package and the solver builds, in a temporary directory that is
removed whether the build worked or not. It is a few megabytes and it is what
lets the Dockerfile name fixed paths.

``remove`` is what makes Rebuild a rebuild: without it the engine is free to
answer from its layer cache, which is exactly what somebody rebuilding a
suspect image does not want.

**A project's own recipe is the same build with two things changed**: a ``-f``
pointing at the file beside the board, and a tag of that project's own
(``sim.container.recipe``). Same staged context, same build arguments, same
streaming -- which is the whole reason the copy the plugin writes can be a
verbatim copy of the shipped recipe.
"""

import shutil
import subprocess
import tempfile

from .... import product
from .. import hostos
from . import cmd, enginepath, image, recipe


def _stream(argv, on_line=None):
    """Run *argv*, handing each output line to *on_line*. Answers the exit
    status, or None when the engine could not be started at all."""
    try:
        proc = subprocess.Popen(
            # The engine where it is, not where PATH says (enginepath): a build
            # is started from the same window a probe is. The environment
            # matters as much as the path here -- a build is the command that
            # runs the credential helper and the buildx plugin, and both are
            # looked up on the PATH we hand it.
            enginepath.resolved(argv),
            env=enginepath.environ(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            **hostos.launch_kwargs(),
        )
    except OSError as exc:
        if on_line:
            on_line(str(exc))
        return None
    with proc:
        for line in proc.stdout:
            line = line.rstrip()
            if line and on_line:
                on_line(line)
    return proc.returncode


def build(on_line=None, engine="docker", version=None, project=None):
    """Build an image. Answers whether it worked.

    With no *project* this is the install's own image, tagged twice: the
    release's tag, which is what an install asks for, and ``latest``, which is
    what a person typing ``docker run`` by hand reaches for.

    With one, it is that project's: the recipe beside its board, the same
    staged context, and a tag of its own. ``latest`` is not moved -- it names
    the image this install builds for itself, and a board's private image is
    not that.
    """
    context = tempfile.mkdtemp(prefix="emkit-image-")
    try:
        image.stage_context(context)
        return _stream(build_argv(context, engine, version, project), on_line) == 0
    finally:
        shutil.rmtree(context, ignore_errors=True)


def build_argv(context, engine="docker", version=None, project=None):
    """The whole build command for *context*, project image or not.

    Its own function because it is the one part of a build that can be asserted
    without an engine: what ``-f`` it is given, what it is tagged, and what it
    records about itself.
    """
    base = image.tag(version)
    # The product's own name reaches the Dockerfile as a build argument: it is
    # what the command-line shortcut inside the image is called, and a
    # Dockerfile that spelled it would be one file per product.
    args = [
        "--build-arg",
        f"PRODUCT={product.NAME_KEY}",
        "--build-arg",
        f"VERSION={base.split(':')[-1]}",
    ]
    if project is None:
        argv = cmd.build_argv(
            base, context, labels=image.labels(version), engine=engine
        )
        args += ["-t", image.latest()]
    else:
        found = recipe.find(project)
        if found is None:
            raise FileNotFoundError(f"{recipe.path(project)} is not there")
        argv = cmd.build_argv(
            image.project_tag(project),
            context,
            dockerfile=found,
            labels=image.project_labels(recipe.digest(found), version),
            engine=engine,
        )
        # What a small recipe builds on: `ARG BASE / FROM ${BASE}`. Passed by
        # us so that the file names no version and stays right across upgrades.
        args += ["--build-arg", f"BASE={base}"]
    return argv[:-1] + args + [argv[-1]]


def plan(status, project, force=False):
    """Which images have to be built for *project*, in order: a list whose
    entries are a project folder, or None for the install's own.

    *status* is the last probe's answer (None when there has not been one).
    Two entries when the project has a recipe and the image it is built *from*
    is not ready -- "build the image this board runs in" is one job, and its
    second half cannot start without the first. A state about the project's
    own image (``recipe`` set on it) says the base is ready already.

    Nothing when everything is ready, unless *force* -- a press of Build or
    Rebuild, which always builds what this board runs in.
    """
    if status is not None and status.ready and not force:
        return []
    steps = []
    if status is None or (status.recipe is None and not status.ready):
        steps.append(None)
    if recipe.find(project) is not None:
        steps.append(project)
    return steps or ([None] if force else [])


def remove(engine="docker", version=None, on_line=None, project=None):
    """Delete an image -- this release's, or *project*'s. Answers whether one
    was there to delete.

    A missing image is not a failure: "make sure it is gone" is what the
    caller meant, and it is.
    """
    tag = image.project_tag(project) if project else image.tag(version)
    return _stream(cmd.remove_argv(tag, engine), on_line) == 0
