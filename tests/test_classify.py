"""SYNTHETIC evidence, made by hand for these tests. Not results from real repos."""
import json
from pathlib import Path

import pytest

from first_run.classify import classify

ROOT = Path(__file__).parents[1]
TRUTH = json.loads((ROOT / "spike/truth.json").read_text(encoding="utf-8"))

UP = [{"url": u, "http": 200, "curl_exit": 0} for u in "abcd"]
DOWN = [{"url": u, "http": 0, "curl_exit": 6} for u in "abcd"]


def fail(err="", code=1, run="x", pipe=None, machine="a", canaries=UP, targets=None, has=(), at=0, timed_out=False):
    ok = {"run": "true", "exit_code": 0, "pipe_codes": [0], "stdout": "", "stderr": "", "timed_out": False}
    bad = {"run": run, "exit_code": code, "pipe_codes": pipe or [code], "stdout": "", "stderr": err, "timed_out": timed_out}
    return {"machine": machine, "steps": [ok] * at + [bad], "failed_step": at,
            "probes": {"canaries": canaries, "targets": targets or [[], []], "machine_has": list(has)}}


def good():
    return {"machine": "b", "steps": [], "failed_step": None, "probes": None}


def verdict(*attempts, prereqs=()):
    """Machine a twice, then b, then the bare c, like the real runner."""
    attempts = [dict(a, machine=m) for a, m in zip(attempts, "aabc")]
    return classify(list(attempts), list(prereqs))["verdict"]


def tgt(http, exit_, n=2):
    return [[{"url": "https://x.example", "http": http, "curl_exit": exit_}]] * n


MISSING = "ERROR: Could not open requirements file: [Errno 2] No such file or directory: 'requirements.txt'"
PIP = "pip install -r requirements.txt"


def test_clean_pass():
    assert verdict(good()) == "ok"


def test_missing_file_everywhere_is_docs():
    assert verdict(*[fail(MISSING, run=PIP)] * 3) == "docs_wrong"


def test_missing_file_while_offline_is_still_docs():
    assert verdict(*[fail(MISSING, run=PIP, canaries=DOWN)] * 3) == "docs_wrong"


def test_missing_file_on_one_machine_is_not_docs():
    assert verdict(fail(MISSING), fail(MISSING), good()) == "sandbox_difference"


def test_offline():
    assert verdict(*[fail("Could not resolve host: github.com", canaries=DOWN)] * 3) == "network"


def test_blip_that_heals():
    assert verdict(fail("Could not resolve host: github.com"), good(), good()) == "network"


def test_unknown_failure_that_heals_is_unclear():
    assert verdict(fail("boom"), good(), good()) == "unclear"


def test_dead_link_hidden_by_pipe():
    f = fail("curl: (60) SSL certificate problem", 0, "curl -sSL https://x.example | sh", [60, 0], targets=tgt(0, 60))
    assert verdict(f, f, f) == "docs_wrong"


def test_404_page_fed_to_shell():
    f = fail("sh: 1: Syntax error: newline unexpected", 2, "curl -s https://x.example | sh", [0, 2], targets=tgt(404, 0))
    assert verdict(f, f, f) == "docs_wrong"


def test_one_silent_host_is_not_called_docs():
    f = fail("Read timed out. host='x.example'", targets=tgt(0, 28))
    assert verdict(f, f, f) == "network"


def test_flapping_404_is_not_called_docs():
    t = [tgt(404, 0)[0], tgt(200, 0)[0]]
    f = fail("curl: (22) The requested URL returned error: 404", 22, targets=t)
    assert verdict(f, f, f) != "docs_wrong"


def test_stated_tool_missing_is_ours_and_unstated_is_docs():
    f = fail("bash: line 1: docker: command not found", 127, "docker compose up")
    assert verdict(f, f, f, prereqs=["docker"]) == "sandbox_difference"
    assert verdict(f, f, f) == "docs_wrong"


def test_no_display():
    f = fail("_tkinter.TclError: no display name and no $DISPLAY environment variable")
    assert verdict(f, f, f) == "sandbox_difference"


def test_out_of_memory():
    f = fail("Killed", 137, has=["oom_killed"])
    assert verdict(f, f, f) == "sandbox_difference"


def test_failing_project_test_is_unclear_not_docs():
    f = fail("AssertionError: 3 != 4")
    assert verdict(f, f, f) == "unclear"


def test_too_few_attempts_never_blames_docs():
    assert verdict(fail(MISSING)) == "unclear"


def test_different_failures_are_unclear():
    assert verdict(fail(MISSING), fail("boom"), fail(MISSING)) == "unclear"


NO_MAKE = "bash: line 1: make: command not found"


def test_tool_missing_on_two_kinds_of_machine_is_docs():
    f = fail(NO_MAKE, 127, "sudo make build")
    assert verdict(f, f, good(), f) == "docs_wrong"
    f = fail(NO_MAKE, 127, "npm run build")
    assert verdict(f, f, good(), f) == "unclear"


def test_tool_missing_on_one_of_two_kinds_is_unclear():
    f = fail(NO_MAKE, 127)
    assert verdict(f, f, good()) == "unclear"


@pytest.mark.parametrize("stated, not_installed, want", [([], [], "docs_wrong"), (["make"], [], "ok"), ([], ["make"], "ok")])
def test_tool_missing_only_on_the_bare_machine(stated, not_installed, want):
    f = dict(fail(NO_MAKE, 127, "make"), prereqs_not_installed=not_installed)
    assert verdict(good(), good(), good(), f, prereqs=stated) == want


def test_other_trouble_on_the_bare_machine_is_not_blamed_on_docs():
    assert verdict(good(), good(), good(), fail(MISSING)) == "unclear"


@pytest.mark.parametrize("source, want", [("guide", "docs_wrong"), ("output", "network")])
def test_only_an_address_from_the_guide_can_be_dead(source, want):
    t = [[{"url": "https://x.example/", "http": 0, "curl_exit": 6, "source": source}]] * 2
    f = fail("Could not resolve host: x.example", 6, "make", targets=t)
    assert verdict(f, f, f) == want


def test_a_404_that_only_the_output_mentions_is_not_blamed_on_docs():
    t = [[{"url": "https://x.example/", "http": 404, "curl_exit": 0, "source": "output"}]] * 2
    f = fail("boom", targets=t)
    assert verdict(f, f, f) == "unclear"


def test_two_runs_on_one_kind_of_machine_never_blame_docs():
    f = fail(MISSING)
    assert classify([f, f, f], [])["verdict"] == "unclear"


def test_a_local_service_that_is_not_running_is_not_the_network():
    f = fail("connection to server at localhost (127.0.0.1), port 5432 failed: Connection refused")
    assert verdict(f, f, f) == "unclear"


def test_limits_we_set_are_never_the_guide():
    f = fail(MISSING)
    f["steps"][0]["notes"] = ["disk_limit"]
    assert verdict(f, f, f) == "sandbox_difference"


@pytest.mark.parametrize("case", sorted(TRUTH))
def test_real_evidence_from_run_1(case):
    """REAL evidence, recorded on GitHub, against answers fixed before the run."""
    ev = json.loads((ROOT / f"spike/results/run-1/{case}.json").read_text(encoding="utf-8"))
    got, want = classify(ev["attempts"], ev["stated_prereqs"]), TRUTH[case]
    assert got["verdict"] == want["verdict"]
    assert want["step"] is None or got["step"] == want["step"]


def test_package_manager_missing_on_the_bare_machine_is_not_a_docs_mistake():
    passed = [dict(good(), machine=m) for m in "aab"]
    for tool, want in (("npm", "ok"), ("pip", "ok"), ("python", "docs_wrong")):
        bare = fail(f"bash: line 1: {tool}: command not found", 127, f"{tool} x", machine="c")
        assert verdict(*passed, bare) == want


def test_pip_refused_only_on_stock_ubuntu_is_not_a_docs_mistake():
    passed = [dict(good(), machine=m) for m in "aab"]
    assert verdict(*passed, fail("error: externally-managed-environment", machine="c")) == "ok"


def test_installer_that_needs_systemd_is_ours():
    err = "systemctl --user daemon-reload failed with 127: spawn systemctl ENOENT"
    assert verdict(fail(err), fail(err), fail(err, machine="b")) == "sandbox_difference"


# From the independent review: each of these used to blame the guide.
DEAD_REF = [[{"url": "https://github.com/o/r.git@main", "http": 404, "curl_exit": 0, "source": "guide"}]] * 2


@pytest.mark.parametrize("run, err, more", [
    ("pip install git+https://github.com/o/r.git@main", "error: command 'gcc' failed", {"targets": DEAD_REF}),
    ("wget -q https://x.example/a.tgz ; tar xf a.tgz", "tar: a.tgz: Cannot open: No such file or directory", {"targets": tgt(503, 0)}),
    ("npm run build", "warn: .env: No such file or directory\nReached heap limit JavaScript heap out of memory", {}),
    ("npm install", "npm error 429 Too Many Requests\nls: cannot access x: No such file or directory", {}),
    ("npm test", "Error: Cannot find module './generated/x'", {}),
    ("./run", "libcuda.so.1: cannot open shared object file: No such file or directory", {}),
    ("make", "make: cc: No such file or directory\nKilled signal terminated program cc1plus", {}),
    ("./setup.sh", "downloaded.bin: No such file or directory", {"canaries": DOWN}),
])
def test_other_causes_are_not_blamed_on_the_guide(run, err, more):
    assert verdict(*[fail(err, run=run, **more)] * 3) != "docs_wrong"


def test_a_package_conflict_is_not_a_network_problem():
    from first_run.classify import NETWORK_RE
    assert not NETWORK_RE.search("npm error ERESOLVE unable to resolve dependency tree\nnpm error Could not resolve dependency:")
    assert NETWORK_RE.search("curl: (6) Could not resolve host: example.test")
