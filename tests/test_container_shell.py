"""Bare ``docker``: which images get built, and which command gets you in.

* **plan builds only what is not ready** -- and both halves, base first, when
  a project recipe's base is missing; a press of Build (``force``) always
  builds what the board runs in.
* **a kept container is gone back into, never made twice** -- run once, then
  ``start -ai`` when stopped and ``exec`` when running; one made from an image
  that has since been rebuilt is refused unless ``fresh``.

No Docker here: the engine is a stand-in answering per command.

    python3 tests/test_container_shell.py   (or pytest)
"""

import pathlib
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

build = load("emkit.sim.container.build")
image = load("emkit.sim.container.image")
probe = load("emkit.sim.container.probe")
recipe = load("emkit.sim.container.recipe")
shell = load("emkit.sim.container.shell")


def _project(with_recipe=False):
    project = str(pathlib.Path(tempfile.mkdtemp(prefix="emkit-shell-")) / "patch")
    if with_recipe:
        recipe.copy(project)
    return project


def _drop(project):
    shutil.rmtree(pathlib.Path(project).parent, ignore_errors=True)


def _status(state, project=None):
    if project is None:
        return probe.Status(state)
    return probe.Status(state, tag=image.project_tag(project), recipe="x")


# --------------------------------------------------------------------------- #
# plan
# --------------------------------------------------------------------------- #
def test_plan_builds_nothing_when_ready_unless_forced():
    project = _project()
    try:
        assert build.plan(_status(probe.READY), project) == []
        assert build.plan(_status(probe.READY), project, force=True) == [None]
        assert build.plan(_status(probe.NO_IMAGE), project) == [None]
    finally:
        _drop(project)


def test_plan_builds_the_base_before_a_project_recipe_that_needs_it():
    project = _project(with_recipe=True)
    try:
        assert build.plan(_status(probe.NO_IMAGE), project) == [None, project]
        missing = _status(probe.NO_PROJECT_IMAGE, project)
        assert build.plan(missing, project) == [project]
        ready = _status(probe.READY, project)
        assert build.plan(ready, project) == []
        assert build.plan(ready, project, force=True) == [project]
        assert build.plan(None, project, force=True) == [None, project]
    finally:
        _drop(project)


# --------------------------------------------------------------------------- #
# attach
# --------------------------------------------------------------------------- #
class Engine:
    """A stand-in ``docker`` with at most one kept container."""

    def __init__(self, container=None, image_id="sha:new"):
        self.container = container  # "true sha:..." / "false sha:..." / None
        self.image_id = image_id
        self.asked = []

    def __call__(self, argv, timeout=None):
        self.asked.append(argv)
        if argv[1:3] == ["container", "inspect"]:
            return (0, self.container, "") if self.container else (1, "", "none")
        if argv[1:3] == ["image", "inspect"]:
            return 0, self.image_id, ""
        if argv[1] == "rm":
            return 0, "", ""
        raise AssertionError(f"unexpected command: {argv}")


def _attach(engine, project, **kwargs):
    saved = probe._run
    probe._run = engine
    try:
        return shell.attach_argv(project, system="linux", **kwargs)
    finally:
        probe._run = saved


def test_no_container_yet_is_a_kept_run_of_bash_over_the_project():
    project = _project()
    try:
        argv = _attach(Engine(), project)
        assert argv[:3] == ["docker", "run", "-it"] and "--rm" not in argv
        assert "--network" not in argv  # an agent CLI needs to reach its model
        assert argv[argv.index("--name") + 1] == shell.name(project)
        assert f"{project}:/work" in argv
        assert argv[-2:] == [image.tag(), "bash"]
    finally:
        _drop(project)


def test_a_project_recipe_means_the_projects_own_image():
    project = _project(with_recipe=True)
    try:
        assert _attach(Engine(), project)[-2] == image.project_tag(project)
    finally:
        _drop(project)


def test_a_kept_container_is_gone_back_into():
    project = _project()
    try:
        stopped = _attach(Engine("false sha:new"), project)
        assert stopped == ["docker", "start", "-ai", shell.name(project)]
        running = _attach(Engine("true sha:new"), project)
        assert running == ["docker", "exec", "-it", shell.name(project), "bash"]
    finally:
        _drop(project)


def test_a_container_older_than_its_image_is_refused_unless_fresh():
    project = _project()
    try:
        try:
            _attach(Engine("false sha:old"), project)
        except RuntimeError as exc:
            assert "--fresh" in str(exc)
        else:
            raise AssertionError("an outdated container was reused")
        engine = Engine("false sha:old")
        argv = _attach(engine, project, fresh=True)
        assert ["docker", "rm", "-f", shell.name(project)] in engine.asked
        assert argv[:2] == ["docker", "run"]
    finally:
        _drop(project)


# --------------------------------------------------------------------------- #
# the bare verb
# --------------------------------------------------------------------------- #
def test_no_docker_is_said_before_the_board_or_the_terminal_is_looked_at():
    docker = load("emkit.agent.verbs.docker")
    saved = probe._run
    probe._run = lambda argv, timeout=None: (None, "", "no docker command")
    try:
        try:  # a board that is not one, and no terminal (stdin under a runner)
            docker._shell(board="/no/such/board.kicad_pcb")
        except RuntimeError as exc:
            assert "Docker" in str(exc) and "board" not in str(exc), exc
        else:
            raise AssertionError("ran on with no docker")
    finally:
        probe._run = saved


if __name__ == "__main__":
    run_module_tests(globals())
