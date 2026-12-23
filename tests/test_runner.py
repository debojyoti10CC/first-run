"""Runs only our own harmless shell lines on this machine. Never another project's commands."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from first_run import runner

ROOT = Path(__file__).parents[1]
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
BASH = str(GIT_BASH) if GIT_BASH.exists() else shutil.which("bash")


@pytest.fixture
def do(tmp_path):
    d = tmp_path.as_posix()

    def go(run):
        (tmp_path / "step.sh").write_bytes(runner.step_script(run).encode())
        p = subprocess.run([BASH, "-c", runner.WRAPPER], capture_output=True, text=True,
                           env={**os.environ, "FR_DIR": d})
        pipe = [int(x) for x in (tmp_path / "pipe").read_text().split()]
        return p.returncode, pipe, p.stdout.strip()
    return go


def test_state_carries_between_steps(do, tmp_path):
    do(f"cd '{tmp_path.as_posix()}' && mkdir -p sub")
    do("cd sub")
    do("export COLOUR='sea green'")
    rc, _, out = do('basename "$PWD"; echo "$COLOUR"')
    assert rc == 0 and out.split("\n") == ["sub", "sea green"]


def test_exit_code_and_hidden_pipe_failure(do):
    assert do("(exit 7)")[0] == 7
    rc, pipe, _ = do("(exit 60) | cat")
    assert (rc, pipe) == (0, [60, 0])
    assert runner.failed({"exit_code": rc, "pipe_codes": pipe})


def test_sigpipe_is_not_a_failure():
    assert not runner.failed({"exit_code": 0, "pipe_codes": [141, 0]})


def test_refuses_to_run_on_a_personal_machine():
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT")}
    env["PYTHONPATH"] = str(ROOT / "src")
    p = subprocess.run([sys.executable, "-m", "first_run.runner", "x", "y"], env=env, capture_output=True, text=True)
    assert p.returncode != 0 and "Refusing to run" in p.stderr


def test_every_case_has_a_plan_and_a_locked_answer():
    truth = json.loads((ROOT / "spike/truth.json").read_text(encoding="utf-8"))
    cases = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in (ROOT / "spike/cases").glob("*.json")}
    assert set(truth) == set(cases)
    for c in cases.values():
        assert (ROOT / f"spike/plans/{c['plan']}.json").exists()
        assert "verdict" not in c
