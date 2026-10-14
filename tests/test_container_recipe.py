"""A project's own Dockerfile: the copy, the tag, the build, the states.

The feature is that a KiCad project folder holding ``<product>.Dockerfile``
gets an image of its own, and that the file being there is the whole of the
opt-in. What is worth holding onto:

* **a copy is verbatim, and refuses to overwrite.** The recipe it copies does
  ``COPY package /opt/plugin``, so a copy that lost a line would be a file that
  looks right and does not build -- and one that could overwrite would be able
  to lose an afternoon's editing to a mis-click.
* **two projects are two images.** The tag carries the folder's name *and* a
  hash of its path, because two boards in two folders both called ``patch`` are
  not one image however alike they look.
* **an edited recipe is a state.** There is no version to compare on a file the
  user edits, so the build records its hash and the probe reads it back; the
  sentence that comes out has a fix on it like every other.
* **the project image is asked about last.** It is built from the install's, so
  a machine with neither reports the one that has to come first.

No Docker anywhere here: the engine is a stand-in answering per tag, which is
the only way the states worth testing (an image built from a file that has
since changed) are reproducible at all.

    python3 tests/test_container_recipe.py   (or pytest)
"""

import json
import pathlib
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from bare_package import load, run_module_tests  # noqa: E402

build = load("emkit.sim.container.build")
image = load("emkit.sim.container.image")
probe = load("emkit.sim.container.probe")
recipe = load("emkit.sim.container.recipe")
launch = load("emkit.sim.launch")
versions = load("emkit.versions")
product = load("product")

ARCH = "amd64"


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
class Engine:
    """A stand-in ``docker`` that knows which images exist, per tag."""

    def __init__(self, images=None, arch=ARCH):
        self.images = dict(images or {})
        self.arch = arch
        self.asked = []

    def __call__(self, argv, timeout=None):
        self.asked.append(argv)
        if argv[1] == "version":
            return 0, self.arch, ""
        if argv[1:3] == ["image", "inspect"]:
            tag = argv[3]
            if tag not in self.images:
                return 1, "", f"Error: No such image: {tag}"
            return 0, json.dumps(self.images[tag]), ""
        raise AssertionError(f"unexpected command: {argv}")


def _status(engine, **kwargs):
    """Ask ``probe.status`` with *engine* standing in for the real thing."""
    saved = probe._run
    probe._run = engine
    try:
        return probe.status(**kwargs)
    finally:
        probe._run = saved


def _folder(name="patch"):
    """A throwaway project folder. Removed by the test that made it."""
    return str(pathlib.Path(tempfile.mkdtemp(prefix="emkit-project-")) / name)


def _with_recipe(name="patch"):
    """...with this install's recipe copied into it, as the button does."""
    project = _folder(name)
    recipe.copy(project)
    return project


def _drop(project):
    shutil.rmtree(pathlib.Path(project).parent, ignore_errors=True)


def _base_labels():
    return {
        image.VERSION_LABEL: versions.plugin_version(),
        image.KICAD_LABEL: image.KICAD_VERSION,
    }


def _project_labels(project):
    return {
        image.VERSION_LABEL: versions.plugin_version(),
        image.RECIPE_LABEL: recipe.digest(recipe.path(project)),
    }


# --------------------------------------------------------------------------- #
# the file
# --------------------------------------------------------------------------- #
def test_the_recipe_is_named_after_the_product():
    # Not `Dockerfile`: a project may have one of its own that is nothing to do
    # with this, and two of these plugins can be used on one board.
    assert recipe.filename() == f"{product.NAME_KEY}.Dockerfile"


def test_a_copy_is_the_whole_shipped_recipe():
    project = _with_recipe()
    try:
        written = pathlib.Path(recipe.path(project)).read_text(encoding="utf-8")
        shipped = pathlib.Path(image.dockerfile()).read_text(encoding="utf-8")
        assert shipped in written, "the copy is not verbatim"
        # ...and it says what the build context holds, which is the one thing
        # about it a reader cannot work out from the file itself.
        assert "package/" in written and "binaries/" in written
        assert "ARG BASE" in written  # the small-overlay escape
    finally:
        _drop(project)


def test_the_agent_clis_are_there_to_uncomment_in_both_recipes():
    packages = ("@anthropic-ai/claude-code", "@openai/codex", "opencode-ai")
    project = _with_recipe()
    try:
        written = pathlib.Path(recipe.path(project)).read_text(encoding="utf-8")
        shipped = pathlib.Path(image.dockerfile()).read_text(encoding="utf-8")
        for text in (shipped, written):
            for package in packages:
                assert f"\n# RUN npm install -g {package}\n" in text, package
                assert f"\nRUN npm install -g {package}" not in text, package
    finally:
        _drop(project)


def test_a_copy_never_silently_overwrites():
    project = _with_recipe()
    try:
        pathlib.Path(recipe.path(project)).write_text("# mine\n", encoding="utf-8")
        try:
            recipe.copy(project)
        except FileExistsError:
            pass
        else:
            raise AssertionError("a second copy overwrote the first")
        assert pathlib.Path(recipe.path(project)).read_text() == "# mine\n"
        recipe.copy(project, force=True)  # ...but asked outright, it does
        assert "FROM" in pathlib.Path(recipe.path(project)).read_text()
    finally:
        _drop(project)


def test_a_folder_with_no_recipe_has_none():
    project = _folder()
    try:
        assert recipe.find(project) is None
        assert recipe.find(None) is None  # no project at all is the same answer
    finally:
        _drop(project)


def test_an_edit_changes_the_digest():
    project = _with_recipe()
    try:
        before = recipe.digest(recipe.path(project))
        with open(recipe.path(project), "a", encoding="utf-8") as handle:
            handle.write("RUN echo hello\n")
        assert recipe.digest(recipe.path(project)) != before
    finally:
        _drop(project)


# --------------------------------------------------------------------------- #
# what the image is called
# --------------------------------------------------------------------------- #
def test_two_projects_of_the_same_name_are_two_images():
    one, two = _with_recipe("patch"), _with_recipe("patch")
    try:
        assert image.project_tag(one) != image.project_tag(two)
        # ...and both still say which board they are, in words.
        for tag in (image.project_tag(one), image.project_tag(two)):
            assert tag.startswith(f"{image.project_name()}:patch-")
    finally:
        _drop(one)
        _drop(two)


def test_the_tag_is_one_docker_will_take():
    project = _folder("Wüst Board (rev 2)")
    try:
        name, _, tag = image.project_tag(project).partition(":")
        assert re.fullmatch(r"[a-z0-9][a-z0-9._/-]*", name), name
        assert re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9._-]{0,127}", tag), tag
    finally:
        _drop(project)


def test_a_project_image_leaves_the_kicad_label_to_its_recipe():
    # Stating it on the build would override whatever the file says, and that
    # label exists precisely to be read back and believed.
    labels = dict(image.project_labels("abc123"))
    assert image.KICAD_LABEL not in labels
    assert labels[image.RECIPE_LABEL] == "abc123"
    assert labels[image.VERSION_LABEL] == versions.plugin_version()


# --------------------------------------------------------------------------- #
# the build
# --------------------------------------------------------------------------- #
def test_a_project_build_names_the_file_and_the_image():
    project = _with_recipe()
    try:
        argv = build.build_argv("/context", project=project)
        assert argv[-1] == "/context"  # the staged context, not the project
        assert argv[argv.index("-f") + 1] == recipe.path(project)
        assert image.project_tag(project) in argv
        assert f"BASE={image.tag()}" in argv
        assert f"{image.RECIPE_LABEL}={recipe.digest(recipe.path(project))}" in argv
        # `latest` is the install's own image and is not moved by a board's.
        assert image.latest() not in argv
    finally:
        _drop(project)


def test_the_installs_own_build_is_what_it_was():
    argv = build.build_argv("/context")
    assert "-f" not in argv
    assert image.tag() in argv and image.latest() in argv
    assert not [word for word in argv if word.startswith("BASE=")]


def test_a_build_of_a_project_with_no_recipe_refuses():
    project = _folder()
    try:
        build.build_argv("/context", project=project)
    except FileNotFoundError as exc:
        assert recipe.filename() in str(exc)
    else:
        raise AssertionError("built a project that has no recipe")
    finally:
        _drop(project)


def test_a_removal_takes_the_projects_image_and_not_the_installs():
    project = _with_recipe()
    removed = []
    saved = build._stream
    build._stream = lambda argv, on_line=None: removed.append(argv) or 0
    try:
        build.remove(project=project)
        assert image.project_tag(project) in removed[0]
        assert image.tag() not in removed[0]
    finally:
        build._stream = saved
        _drop(project)


# --------------------------------------------------------------------------- #
# the states
# --------------------------------------------------------------------------- #
def test_a_project_with_no_recipe_is_the_installs_image():
    project = _folder()
    try:
        engine = Engine({image.tag(): _base_labels()})
        found = _status(engine, project=project, kicad_version=(10, 0))
        assert found.ready and found.image == image.tag()
        assert found.recipe is None
        # ...and nothing was asked about a second image.
        assert len([a for a in engine.asked if a[1:3] == ["image", "inspect"]]) == 1
    finally:
        _drop(project)


def test_an_unbuilt_project_recipe_is_its_own_state():
    project = _with_recipe()
    try:
        found = _status(
            Engine({image.tag(): _base_labels()}),
            project=project,
            kicad_version=(10, 0),
        )
        assert found.state == probe.NO_PROJECT_IMAGE
        assert not found.ready
        assert found.image == image.project_tag(project)
        assert found.recipe == recipe.path(project)
        assert "Build the image" in found.remedy
    finally:
        _drop(project)


def test_an_edited_recipe_says_so_and_says_to_rebuild():
    project = _with_recipe()
    try:
        images = {
            image.tag(): _base_labels(),
            image.project_tag(project): _project_labels(project),
        }
        with open(recipe.path(project), "a", encoding="utf-8") as handle:
            handle.write("RUN echo hello\n")  # ...after it was built
        found = _status(Engine(images), project=project, kicad_version=(10, 0))
        assert found.state == probe.RECIPE_CHANGED
        assert recipe.filename() in found.detail
        assert "Rebuild" in found.remedy
    finally:
        _drop(project)


def test_a_built_project_image_is_the_one_a_run_would_use():
    project = _with_recipe()
    try:
        images = {
            image.tag(): _base_labels(),
            image.project_tag(project): _project_labels(project),
        }
        found = _status(Engine(images), project=project, kicad_version=(10, 0))
        assert found.ready
        assert found.image == image.project_tag(project)
        # ...and that is the tag the launcher hands the engine, which is the
        # whole point of the feature reaching a solve at all.
        assert launch.in_container(found).tag == image.project_tag(project)
    finally:
        _drop(project)


def test_an_upgraded_plugin_leaves_the_project_image_stale_too():
    # Its code is inside it exactly as it is inside the install's image.
    project = _with_recipe()
    try:
        labels = _project_labels(project)
        labels[image.VERSION_LABEL] = "0.0.1"
        images = {image.tag(): _base_labels(), image.project_tag(project): labels}
        found = _status(Engine(images), project=project, kicad_version=(10, 0))
        assert found.state == probe.STALE
        assert found.image == image.project_tag(project)
    finally:
        _drop(project)


def test_the_install_s_image_is_reported_before_the_projects():
    # It is what a project's is built from: told about both at once, a user can
    # only do the first one anyway.
    project = _with_recipe()
    try:
        found = _status(Engine({}), project=project, kicad_version=(10, 0))
        assert found.state == probe.NO_IMAGE
        assert found.image == image.tag()
        assert found.recipe is None
    finally:
        _drop(project)


if __name__ == "__main__":
    run_module_tests(globals())
