"""Installing, uninstalling and the KiCad add-on, end to end (plan step 4.1).

Every other e2e test installs through ``tools/install.py`` into a sandbox
HOME and so tests that install; these test the edges of it:

- uninstall takes the plugin out of KiCad's folder, and a reinstall over it
  runs again;
- the PCM package, unpacked the way KiCad's Plugin and Content Manager
  unpacks it (``plugins/`` under the identifier with its dots made
  underscores -- a package name that is not the plugin's own), runs its
  command line and reads a board;
- the shortcut answers from any working folder.
"""

import json
import pathlib
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import flows  # noqa: E402
from bare_package import PRODUCT, ROOT, run_module_tests  # noqa: E402
from sandbox import KICAD_PYTHON, Failed, Sandbox  # noqa: E402

FLOW, _STATE = flows.RUNNABLE


def _kept(fn):
    flow = flows.FLOWS[FLOW]
    sb = Sandbox.make(f"install-{FLOW}", flow.board)
    try:
        fn(sb)
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


def _installer(sb, verb):
    done = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "install.py"),
            verb,
            "--plugin-dir",
            str(sb.plugin_dir),
        ],
        env=sb.env(),
        capture_output=True,
        text=True,
    )
    if done.returncode:
        raise Failed(f"{verb}: {done.stdout}{done.stderr}")


def test_uninstall_takes_it_out_and_a_reinstall_runs_again():
    def check(sb):
        package = sb.plugin_dir / PRODUCT.PACKAGE
        assert package.is_dir()
        _installer(sb, "uninstall")
        assert not package.exists(), "uninstall left the package"
        _installer(sb, "install")
        assert sb.cli("versions")["versions"]

    _kept(check)


def test_the_shortcut_answers_from_any_folder():
    def check(sb):
        done = subprocess.run(
            [str(sb._find_shim()), "--json", "versions"],
            env=sb.env(),
            cwd=tempfile.gettempdir(),
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stderr
        assert json.loads(done.stdout)["versions"]

    _kept(check)


def test_the_kicad_add_on_runs_under_the_name_kicad_gives_it():
    def check(sb):
        out = pathlib.Path(tempfile.mkdtemp(prefix="pcm_"))
        done = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools" / "make_package.py"),
                "--out-dir",
                str(out),
            ],
            capture_output=True,
            text=True,
        )
        if done.returncode:
            raise Failed(f"make_package: {done.stdout[-1500:]}{done.stderr[-1500:]}")
        (archive,) = [p for p in out.glob("*.zip") if p.name != "resources.zip"]
        name = PRODUCT.PCM_ID.replace(".", "_")
        target = sb.home / ".local/share/kicad/9.0/3rdparty/plugins" / name
        with zipfile.ZipFile(archive) as opened:
            for member in opened.namelist():
                if member.startswith("plugins/") and not member.endswith("/"):
                    path = target / member[len("plugins/") :]
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(opened.read(member))
                    mode = opened.getinfo(member).external_attr >> 16
                    if mode:
                        path.chmod(mode & 0o777)
        launcher = target / "emkit" / "run_agent.py"
        for argv in (["versions"], ["preflight", "--board", str(sb.board)]):
            ran = subprocess.run(
                [KICAD_PYTHON, str(launcher), "--json", *argv],
                env=sb.env(),
                capture_output=True,
                text=True,
            )
            assert ran.returncode in (0, 1), ran.stderr[-1500:]
            json.loads(ran.stdout)  # the plugin's own answer, whatever it is
            assert "Traceback" not in ran.stderr, ran.stderr[-1500:]

    _kept(check)


if __name__ == "__main__":
    run_module_tests(globals())
