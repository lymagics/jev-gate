import os
import subprocess
import sys
from pathlib import Path

import pytest

from scratch import Scratch

pytestmark = [
    pytest.mark.deep,
    pytest.mark.skipif(sys.platform == "win32", reason="Linux action uses Bash"),
]


@pytest.fixture
def pull_request(tmp_path):
    with Scratch("fork") as source:
        base = source.write(
            {
                "rules.yml": """model: jev-1.13.0
paths: {include: ["*.py"]}
gates:
  - {id: g, scope: file, state: [text], ask: "Is it empty?", fail_above: 0.5}
  - {id: c, scope: commit, state: [subject], ask: "Is it clear?", fail_above: 0.5}
""",
            }
        ).commit("base")
        head = source.write(
            {"rules.yml": "invalid", "a.py": "raise Exception('never execute')\n"}
        ).commit("subject\x1e\x1ftext")
        source.git("update-ref", "refs/pull/1/head", head)
        # Substitute only the model connection and inspect the action's arguments.
        shim = tmp_path / "python"
        shim.write_text("""#!/bin/bash
set -eu
test "$1 $2 $3" = "-I -m jev_gate"
test -z "${GH_TOKEN+x}"
shift 3
exec "$TEST_PYTHON" -I - "$@" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "tests"))
from fakes import FakeConnection, FakeLog, FakeModel
from jev_gate.application import Application
root = Path(sys.argv[sys.argv.index("--root") + 1])
assert (root / "objects").is_dir() and not (root / "a.py").exists()
log = FakeLog()
model = FakeModel({"g": 0.9, "c": 0.9})
code = Application(sys.argv[1:], FakeConnection(model), log).code()
print(log.lines[-1])
sys.exit(code)
PY
""")
        shim.chmod(0o700)
        yield {
            **os.environ,
            "TEST_PYTHON": sys.executable,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "GH_TOKEN": "dummy",
            "GITHUB_EVENT_NAME": "pull_request_target",
            "GITHUB_SERVER_URL": source.path,
            "GITHUB_REPOSITORY": "",
            "BASE": base,
            "HEAD_SHA": head,
            "PR_NUMBER": "1",
            "CONFIG": "rules.yml",
            "JOBS": "1",
        }


def run(env):
    return subprocess.run(
        ["bash", "pull-request.sh"],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )


def test_judges_fork_blobs_and_commits_with_base_rules(pull_request):
    result = run(pull_request)
    assert result.returncode == 1, result.stderr
    assert "2 violation(s)" in result.stdout, result.stderr


def test_rejects_a_moved_head(pull_request):
    result = run({**pull_request, "HEAD_SHA": pull_request["BASE"]})
    assert result.returncode == 2
    assert "changed since this event" in result.stderr
