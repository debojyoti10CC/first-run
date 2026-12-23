"""The plan check, and rules the workflow files must keep. Synthetic input, nothing is run."""
import base64
import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from first_run import runner

ROOT = Path(__file__).parents[1]
PLAN = {"repo": "owner/name", "guide": ".github/CONTRIBUTING.md", "sha": "a" * 40, "stated_prereqs": ["git", "Python 3.11+"],
        "steps": [{"run": "git clone https://github.com/owner/name", "implied": True},
                  {"run": "npm start", "source_line": 12, "timeout": 420, "serves": "http://localhost:8000/", "answers": ["me"]}]}


def b64(x):
    return base64.b64encode((x if isinstance(x, str) else json.dumps(x)).encode()).decode()


def test_a_good_plan_passes():
    assert runner.decode_plan(b64(PLAN)) == PLAN


@pytest.mark.parametrize("path, value", [
    (["extra"], 1), (["repo"], "owner/name; id"), (["repo"], "owner"), (["sha"], "A" * 40), (["guide"], "../x"),
    (["guide"], "/etc/passwd"), (["stated_prereqs"], "git"), (["stated_prereqs"], ["a\nb"]), (["steps"], []),
    (["steps"], [{"run": "x"}] * 41), (["steps", 0, "run"], ""), (["steps", 0, "run"], "a\0b"), (["steps", 0, "run"], ["x"]),
    (["steps", 0, "run"], "x" * 4001), (["steps", 0, "env"], {}), (["steps", 1, "timeout"], 901), (["steps", 1, "timeout"], True),
    (["steps", 1, "timeout"], "5"), (["steps", 1, "serves"], "http://example.com/"), (["steps", 1, "serves"], "http://localhost.evil.com/"),
    (["steps", 1, "serves"], "http://localhost:80@evil.com/"), (["steps", 1, "serves"], "file:///etc/passwd"),
    (["steps", 1, "answers"], ["a\nb"]), (["steps", 1, "implied"], 1), (["filled"], {"<x>": 1}),
])
def test_a_bad_plan_is_refused(path, value):
    plan = copy.deepcopy(PLAN)
    at = plan
    for k in path[:-1]:
        at = at[k]
    at[path[-1]] = value
    with pytest.raises(ValueError):
        runner.decode_plan(b64(plan))


@pytest.mark.parametrize("raw", ["", "%%%", b64("not json"), b64("[]"), b64("[" * 20000), "A" * 60001])
def test_bad_encoding_is_refused(raw):
    with pytest.raises(ValueError):
        runner.decode_plan(raw)


@pytest.mark.parametrize("run_id", ["", "a b", "a/b", "$(id)", "-x", "a\n", "x" * 81, None])
def test_bad_run_id_is_refused(run_id):
    with pytest.raises(ValueError):
        runner.check_run_id(run_id)


def test_check_mode_writes_the_plan_and_only_known_packages(tmp_path):
    plan = {**PLAN, "stated_prereqs": ["git", "Node.js 20+", "docker", "$(reboot)"]}
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "RUN_ID": "demo-1", "PLAN_B64": b64(plan)}
    cmd = [sys.executable, "-m", "first_run.runner", "--check", str(tmp_path / "p"), str(tmp_path / "k")]
    assert subprocess.run(cmd, env=env).returncode == 0
    assert (tmp_path / "k").read_text() == "git nodejs npm"
    assert runner.prereq_packages(plan["stated_prereqs"])[1] == ["docker", "$(reboot)"]
    env["PLAN_B64"] = b64({**plan, "##[error]x": 1})
    p = subprocess.run(cmd, env=env, capture_output=True, text=True)
    assert p.returncode != 0 and "Plan refused" in p.stderr and "##[" not in p.stderr


@pytest.mark.parametrize("name", ["follow", "tests"])
def test_workflow_rules(name):
    text = (ROOT / f".github/workflows/{name}.yml").read_text(encoding="utf-8")
    assert re.search(r"^permissions: \{\}$", text, re.M)
    assert not re.search(r"\{\{[^}]*(secrets|token)", text) and text.count("permissions:") == 1
    for use in re.findall(r"uses: (\S+)", text):
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", use)
    assert text.count("runs-on:") == text.count("timeout-minutes:")
    # Inputs reach the shell only through env.
    yaml = pytest.importorskip("yaml")
    for job in yaml.safe_load(text)["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", "")
