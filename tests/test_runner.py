"""Runs only our own harmless shell lines on this machine. Never another project's commands."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from first_run import runner

ROOT = Path(__file__).parents[1]
GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
BASH = str(GIT_BASH) if GIT_BASH.exists() else shutil.which("bash")


class LocalBox(runner.Box):
    """The real step logic with a local shell in place of `docker exec`, for our own lines only."""

    def __init__(self, home):
        self.name, self.id, self.machine, self.fault = "test", "test", "a", None
        self.cwd, self.state, self.live, self.at_start = home.as_posix(), "", [], set()
        self.status, self.closed = [], False

    def exec_argv(self, script, args=()):
        return [BASH, "-c", script, "first-run", *args]

    def processes(self):
        return {}

    def running(self):
        return True

    def http_status(self, url):
        return self.status.pop(0) if len(self.status) > 1 else self.status[0]

    def close(self):
        self.closed = True
        for p in self.live:
            p.kill()


@pytest.fixture
def box(tmp_path):
    b = LocalBox(tmp_path)
    yield b
    b.close()


def go(box, run, **more):
    return box.step({"run": run, "timeout": 20, **more})


def test_state_carries_between_steps(box):
    go(box, "mkdir -p 'sub dir'")
    go(box, "cd 'sub dir'")
    go(box, "export COLOUR='sea green'; PLAIN=$'two\\nlines'; LIST=(a 'b c'); greet() { echo \"hi $1\"; }")
    r = go(box, 'basename "$PWD"; echo "$COLOUR"; echo "$PLAIN"; echo "${LIST[1]}"; greet you')
    assert r["exit_code"] == 0, r
    assert r["stdout"].split("\n")[:6] == ["sub dir", "sea green", "two", "lines", "b c", "hi you"]
    assert "notes" not in r


def test_exit_code_and_hidden_pipe_failure(box):
    assert go(box, "(exit 7)")["exit_code"] == 7
    r = go(box, "(exit 60) | cat")
    assert (r["exit_code"], r["pipe_codes"]) == (0, [60, 0])
    assert runner.failed(r)


def test_output_is_kept_exactly_and_errors_still_read_like_bash(box):
    assert go(box, "printf 'no newline'")["stdout"] == "no newline"
    r = go(box, "no-such-tool-xyz")
    assert r["exit_code"] == 127 and "no-such-tool-xyz: command not found" in r["stderr"]
    assert go(box, "if then")["exit_code"] == 2
    assert go(box, "cat <<X\nhello\nX\n# a comment")["stdout"] == "hello\n"


def test_sigpipe_is_not_a_failure():
    assert not runner.failed({"exit_code": 0, "pipe_codes": [141, 0]})


def test_a_step_that_closes_the_shell_is_flagged(box):
    r = go(box, "exit 0")
    assert r["exit_code"] == 0 and r["notes"] == ["no_end_record"]
    assert go(box, "exit 5")["exit_code"] == 5


def test_a_fake_end_record_does_not_count(box):
    r = go(box, r"printf '\nfr-x\0000\0/\0\0fr-x\n'; false")
    assert r["exit_code"] == 1 and runner.failed(r)
    # Even with the real marker, ours comes last and wins, and the extra one is flagged.
    r = go(box, r'''printf '\n%s\0000\0/\0\0%s\n' "$__mark" "$__mark"; (exit 9) | cat''')
    assert r["pipe_codes"] == [9, 0] and "extra_end_record" in r["notes"]


def test_endless_output_is_stopped_and_cut(box, monkeypatch):
    monkeypatch.setattr(runner, "OUTPUT_LIMIT", 3_000_000)
    r = go(box, "yes first-run")
    assert r["exit_code"] is None and not r["timed_out"] and "output_limit" in r["notes"]
    assert len(r["stdout"]) < runner.KEEP + 100 and "[... cut ...]" in r["stdout"]


def test_state_survives_a_very_long_output(box):
    go(box, "export KEPT=yes; head -c 2000000 /dev/zero | tr '\\0' x; echo; echo the end")
    assert go(box, "echo $KEPT")["stdout"] == "yes\n"


def test_time_limit_and_low_disk(box, monkeypatch):
    r = go(box, "sleep 30", timeout=1)
    assert r["timed_out"] and r["exit_code"] is None and r["seconds"] < 10
    monkeypatch.setattr(runner, "disk_low", lambda: True)
    r = go(box, "sleep 30")
    assert r["notes"] == ["disk_limit"] and not r["timed_out"] and box.closed


def test_server_must_answer_without_a_server_error(box, monkeypatch):
    monkeypatch.setattr(runner, "SERVER_WAIT", 12)  # long enough for a slow laptop to start bash
    url = "http://localhost:8000"
    box.status = [0, 0, 503, 200]  # not up, not up, warming up, ready
    r = go(box, "sleep 20", serves=url)
    assert r["http_status"] == 200 and r["exit_code"] == 0 and not runner.failed(r)
    assert r["stdout"].startswith(f"answered {url} with HTTP 200\n")
    box.status = [0, 500]
    r = go(box, "sleep 20", serves=url)
    assert r["http_status"] == 500 and r["exit_code"] is None and not r["timed_out"] and runner.failed(r)
    box.status = [0]
    r = go(box, "sleep 20", serves=url)
    assert r["http_status"] == 0 and r["timed_out"] and runner.failed(r)
    r = go(box, "true", serves=url)  # ended fine but nothing ever answered
    assert r["exit_code"] == 0 and runner.failed(r)
    r = go(box, "(exit 4)", serves=url)
    assert r["exit_code"] == 4 and runner.failed(r)


def test_an_address_that_already_answered_is_flagged(box):
    box.status = [200]
    assert "answered_before_start" in go(box, "sleep 5", serves="http://localhost:8000")["notes"]


def test_probe_targets_skip_local_and_say_where_they_came_from():
    step = {"run": "curl http://localhost:8000 http://10.0.0.1/ https://a.example/x.", "stdout": "",
            "stderr": "Could not resolve host: b.example"}
    assert runner.probe_targets(step) == [{"url": "https://a.example/x", "source": "guide"},
                                          {"url": "https://b.example/", "source": "output"}]


def fake_attempts(monkeypatch, outcome):
    def attempt(plan, machine, number, fault, deadline):
        return {"machine": machine, "failed_step": outcome[number - 1], "steps": []}
    monkeypatch.setattr(runner, "attempt", attempt)


@pytest.mark.parametrize("outcome, full, machines", [
    ([None, None, None, None], True, "aabc"),  # passes everywhere
    ([None, None, 3, None], True, "aabc"),     # a and b disagree
    ([3, 3, None, None], True, "aabc"),
    ([3, 3, 3, None], True, "aab"),            # same failure on both, c adds nothing
    ([3, None, None, None], True, "aab"),      # flaky
    ([None, None, None, None], False, "a"),    # the risk test is unchanged
    ([3, 3, None, None], False, "aab"),
])
def test_attempt_order(monkeypatch, outcome, full, machines):
    fake_attempts(monkeypatch, outcome)
    got = runner.investigate({"steps": [], "stated_prereqs": ["Docker"]}, full=full)
    assert "".join(a["machine"] for a in got) == machines
    if len(got) == 4:
        assert got[3]["prereqs_not_installed"] == ["Docker"]


def test_nothing_starts_once_the_time_is_gone(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "Box", lambda machine, fault, **k: LocalBox(tmp_path))
    monkeypatch.setattr(runner, "probes", lambda *a: None)
    rec = runner.attempt({"steps": [{"run": "echo hi"}]}, "a", 1, None, time.time())
    s = rec["steps"][0]
    assert rec["failed_step"] == 0 and s["exit_code"] is None and s["notes"][0].startswith("not_started")


def test_refuses_to_run_on_a_personal_machine():
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT")}
    env["PYTHONPATH"] = str(ROOT / "src")
    for args in (["-m", "first_run.runner", "x", "y"], ["-m", "first_run.runner", "--plan", "--run-id", "r", "x", "y"],
                 [str(ROOT / "sandbox/selftest.py"), "x"]):
        p = subprocess.run([sys.executable, *args], env=env, capture_output=True, text=True)
        assert p.returncode != 0 and "Refusing to run" in p.stderr


def test_docker_never_gets_our_environment(monkeypatch):
    monkeypatch.setenv("ACTIONS_RUNTIME_TOKEN", "x")
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    assert set(runner.docker_env()) <= {"PATH", "HOME", "SYSTEMROOT"}


def test_every_case_has_a_plan_and_a_locked_answer():
    truth = json.loads((ROOT / "spike/truth.json").read_text(encoding="utf-8"))
    cases = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in (ROOT / "spike/cases").glob("*.json")}
    assert set(truth) == set(cases)
    for c in cases.values():
        assert (ROOT / f"spike/plans/{c['plan']}.json").exists()
        assert "verdict" not in c
