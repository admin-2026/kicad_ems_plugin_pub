"""A project's kept shell: one container per project folder, made once and
come back to.

A solve's container is gone the moment it ends (``cmd.run_argv``'s ``--rm``).
This one is the opposite on purpose -- a person (or the agent CLI they put in
the project's recipe) working inside the workbench, with KiCad, the plugin and
its command line on PATH and the project mounted at ``/work``. What they
install in it by hand is still there next time, so it is kept, and named after
the project so that "next time" finds it:

    no container yet       docker run -it --name <name> ... bash
    there, stopped         docker start -ai <name>
    there, running         docker exec -it <name> bash

A kept container is pinned to the image it was made from. Once that image is
rebuilt (an edited recipe, a plugin upgrade) the old container would quietly
run the old one, so :func:`attach_argv` refuses it instead -- *fresh* replaces
it, and only the container's own layer is lost: ``/work`` is the project
folder on the host.
"""

import subprocess

from .... import product
from . import cmd, enginepath, image, probe, recipe, runtime


def name(project):
    """``antenna-shell-<folder>-<hash>`` -- the one kept container of *project*."""
    return f"{product.NAME_KEY}-shell-{image.project_slug(project)}"


def tag(project):
    """The image a shell of *project* runs: its own recipe's, else the install's."""
    return image.project_tag(project) if recipe.find(project) else image.tag()


def existing(project, engine="docker"):
    """``(running, image_id)`` of *project*'s kept container, or None."""
    code, out, _err = probe._run(cmd.container_inspect_argv(name(project), engine))
    if code != 0 or not out:
        return None
    running, _, made_from = out.partition(" ")
    return running == "true", made_from


def attach_argv(project, fresh=False, engine="docker", system=None):
    """The command that puts this terminal in *project*'s shell."""
    container = name(project)
    wanted = tag(project)
    found = existing(project, engine)
    if found is not None:
        running, made_from = found
        _code, current, _err = probe._run(cmd.image_id_argv(wanted, engine))
        if made_from == current and not fresh:
            if running:
                return cmd.shell_argv(container, engine)
            return cmd.start_argv(container, engine)
        if not fresh:
            raise RuntimeError(
                f"{container} was made from an older image than {wanted}. "
                "Pass --fresh to replace it: what was installed in it by hand "
                "goes, /work (this project folder) stays."
            )
        probe._run(cmd.remove_container_argv(container, engine))
    user = None if runtime.is_desktop(system) else runtime.user_argument()
    return cmd.workbench_argv(wanted, container, project, user=user, engine=engine)


def enter(argv):
    """Run *argv* attached to this terminal; answer its exit status."""
    return subprocess.call(enginepath.resolved(argv), env=enginepath.environ())
