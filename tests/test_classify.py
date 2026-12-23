"""SYNTHETIC evidence, made by hand for these tests. Not results from real repos."""
from first_run.classify import classify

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
    return classify(list(attempts), list(prereqs))["verdict"]


def tgt(http, exit_, n=2):
    return [[{"url": "https://x.example/", "http": http, "curl_exit": exit_}]] * n


MISSING = "ERROR: Could not open requirements file: [Errno 2] No such file or directory"


def test_clean_pass():
    assert verdict(good()) == "ok"


def test_missing_file_everywhere_is_docs():
    assert verdict(*[fail(MISSING)] * 3) == "docs_wrong"


def test_missing_file_while_offline_is_still_docs():
    assert verdict(*[fail(MISSING, canaries=DOWN)] * 3) == "docs_wrong"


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
    f = fail("bash: line 1: docker: command not found", 127)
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
