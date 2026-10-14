"""The dogfood kit works: a session can be started, recorded, reported,
replayed and promoted (tests/e2e/dogfood.py).

On the product's first shell mission: started, one command typed through the
recording shortcut, the draft review names it, a replay on a fresh sandbox
answers it the same way, and a promoted test is Python.
"""

import json
import os
import pathlib
import py_compile
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import dogfood  # noqa: E402
import flows  # noqa: E402
from bare_package import run_module_tests  # noqa: E402

MISSION = next(name for name, m in flows.MISSIONS.items() if not m["gui"])


def test_a_session_is_recorded_reported_replayed_and_promoted():
    sb = dogfood.start(MISSION)
    try:
        shortcut = next((sb.home / "bin").iterdir())
        typed = [str(shortcut), "--json", "preflight", "--board", str(sb.board)]
        subprocess.run(typed, env=dict(sb.env()), capture_output=True, check=True)
        log = [json.loads(line) for line in (sb.artifacts / "session.jsonl").open()]
        mine = [e for e in log if e.get("by") == "person"]
        assert mine and mine[-1]["argv"][1] == "preflight", mine
        review = dogfood.report(sb.root).read_text(encoding="utf-8")
        assert "--json preflight" in review and "## Likely bugs" in review
        assert dogfood.replay(sb.root) == []
        steps = f"{len(mine)}-{len(mine)}"
        promoted = dogfood.promote(sb.root, steps, "F999")
        try:
            py_compile.compile(str(promoted), doraise=True)
        finally:
            os.remove(promoted)
    except BaseException:
        print(f"\nkept:\n{sb.describe()}")
        raise
    sb.remove()


if __name__ == "__main__":
    run_module_tests(globals())
