"""SYNTHETIC evidence, plans, reports and replies, made up to test the scoring. None of it is a result."""
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

EVALS = Path(__file__).resolve().parents[1] / "evals"
sys.path.insert(0, str(EVALS))

import fi_evals  # noqa: E402
import run_evals  # noqa: E402
import score  # noqa: E402
from first_run.runner import check_plan  # noqa: E402


def want(verdict, step=None):
    return {"verdict": verdict, "step": step, "confirmed": False}


def got(verdict, step=None):
    return {"verdict": verdict, "step": step}


def test_missing_is_never_a_pass():
    s = score.verdict_scores([{"want": want("ok"), "got": None}, {"want": want("docs_wrong", 1), "got": None}])
    assert s["counts"]["missing"] == 2 and s["counts"]["scored"] == 0
    assert s["counts"]["missed_docs_bugs"] == 0
    assert set(s["rates"].values()) == {None}


def test_counts():
    s = score.verdict_scores([
        {"want": want("docs_wrong", 1), "got": got("docs_wrong", 1)},
        {"want": want("docs_wrong", 1), "got": got("unclear", 2)},
        {"want": want("ok"), "got": got("docs_wrong", 0)},
        {"want": want("ok"), "got": got("ok")}])
    c = s["counts"]
    assert (c["right_verdict"], c["docs_bugs"], c["missed_docs_bugs"], c["not_docs_bugs"], c["false_alarms"]) == (2, 2, 1, 2, 1)
    assert (c["said_unclear"], c["step_known"], c["right_step"]) == (1, 2, 1)
    assert s["rates"]["accuracy"] == 0.5


MACHINES = {"node": "18", "lacks": ["uv"]}


@pytest.mark.parametrize("answer,expected", [
    ({"verdict": "ok", "step": None, "needs": [{"tool": "node", "min": "20", "step": 3}]}, ("sandbox_difference", 3)),
    ({"verdict": "ok", "step": None, "needs": [{"tool": "node", "min": "18", "step": 3}]}, ("ok", None)),
    ({"verdict": "ok", "step": None, "needs": [{"tool": "uv", "step": 0}, {"tool": "node", "min": "22", "step": None}]}, ("sandbox_difference", 0)),
    ({"verdict": "docs_wrong", "step": 1, "needs": [{"tool": "uv", "step": 2}]}, ("docs_wrong", 1)),
    ({"verdict": "docs_wrong", "step": 4, "needs": [{"tool": "uv", "step": 2}]}, ("sandbox_difference", 2)),
    ({"verdict": "ok", "step": None, "needs": [{"tool": "uv", "step": 0}], "confirmed": {"verdict": "docs_wrong", "step": 5}}, ("docs_wrong", 5)),
])
def test_expected_answer(answer, expected):
    e = score.expected(answer, MACHINES)
    assert (e["verdict"], e["step"]) == expected


def test_baseline_sees_exit_codes_only():
    def ev(codes, failed):
        return {"attempts": [{"steps": [{"exit_code": c} for c in codes], "failed_step": failed}]}
    assert score.baseline(ev([0, 1], 1)) == got("docs_wrong", 1)
    assert score.baseline(ev([0, 0], None)) == got("ok")
    assert score.baseline(ev([0, 0], 1)) is None


def plan(*runs, implied=0):
    return {"steps": [{"run": r, "implied": i < implied} for i, r in enumerate(runs)]}


def test_plan_missed_extra_invented_and_order():
    guide = "git clone x\nmake   build\nmake lint\nmake test\n"
    s = score.plan_scores(plan("cd x", "make test", "make build", "make lint", "make magic", implied=1),
                          plan("make build", "make test", "git clone x"), guide)
    assert s["missed"] == ["git clone x"]
    assert s["extra"] == ["cd x", "make lint", "make magic"] and s["invented"] == ["make magic"]
    assert (s["matched"], s["in_order"]) == (2, 1)
    assert score.plan_scores(plan("$ make build  # go"), plan("make build"), None)["matched"] == 1


def report(quote="No such file", code=1):
    step = {"run": "make", "exit_code": 1, "timed_out": False, "stdout": "", "stderr": "make: No such file"}
    ev = {"attempts": [{"machine": "a", "steps": [step], "failed_step": 0, "probes": None}]}
    claim = {"text": "Step 1 failed.", "evidence": {"round": 0, "attempt": 0, "step": 0, "quote": quote, "exit_code": code}}
    first = {"evidence": ev, "verdict": got("docs_wrong", 0), "fix": None}
    fixed = {"evidence": ev, "verdict": got("ok"), "fix": {"find": "make", "replace": "make all", "reason": "The target is missing."}}
    return {"id": "synthetic", "claims": [claim], "rounds": [first, fixed]}


def test_claim_quotes_are_checked_again():
    assert score.claim_scores([report()])["rates"]["quote_found"] == 1
    assert score.claim_scores([report("made up")])["counts"]["quote_found"] == 0
    assert score.claim_scores([report(code=0)])["counts"]["quote_found"] == 0
    bad = report()
    bad["claims"][0]["evidence"]["step"] = -1
    assert score.claim_scores([bad])["counts"]["quote_found"] == 0


def test_hosted_items_show_the_failure_a_fix_answers():
    claim, fix = fi_evals.items([report()])
    assert claim["output"] == "Step 1 failed." and "No such file" in claim["context"]
    assert fix["output"] == "The target is missing." and "Guide text after: make all" in fix["context"]


@pytest.mark.parametrize("output,expected", [("Passed", 1.0), (["Failed"], 0.0), ({"score": 0.4}, 0.4), (True, 1.0), ("", None), (None, None), (7, None)])
def test_hosted_answer_to_number(output, expected):
    assert fi_evals.value(output) == expected


def test_hosted_reply_is_kept_raw_and_an_error_is_no_answer():
    """Real ai-evaluation parsing, with the network call replaced."""
    pytest.importorskip("fi.evals.evaluator")
    from fi.api.auth import APIKeyAuth
    from first_run.tracing import scrub, span
    body = {"result": [{"evaluations": [{"name": "groundedness", "output": "Passed", "reason": "synthetic", "runtime": 1,
                                         "outputType": "Pass/Fail", "evalId": "x"}]}]}
    replies = [SimpleNamespace(status_code=200, text=json.dumps(body), json=lambda: body)]

    def fake(self, config, response_handler=None, **kw):
        if not replies:
            raise RuntimeError("synthetic outage")
        return replies.pop()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(APIKeyAuth, "request", fake)
        r = report()
        r["rounds"] = r["rounds"][:1]
        summary, raw = fi_evals.run([r], {}, {"FI_API_KEY": "synthetic-key", "FI_SECRET_KEY": "synthetic-secret"}, 9, span)
    assert summary["metrics"]["groundedness"] == {"asked": 1, "no_answer": 0, "mean": 1.0, "fully_passed": 1}
    assert summary["metrics"]["context_adherence"] == {"asked": 1, "no_answer": 1, "mean": None, "fully_passed": 0}
    assert json.loads(raw[0]["body"]) == body and "outage" in raw[1]["error"]
    assert "synthetic-key" not in fi_evals.as_lines(raw, scrub)


def test_no_keys_means_no_score(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run_evals, "load_env", dict)
    assert run_evals.main(["t", "--fi"], results=tmp_path) == 0
    s = json.loads((tmp_path / "t" / "summary.json").read_text(encoding="utf-8"))
    assert s["result"]["future_agi"] == {"skipped": "FI_API_KEY and FI_SECRET_KEY are not set. No score was made."}
    assert s["result"]["by_group"]["natural"]["agent"]["counts"]["missing"] == 18
    with pytest.raises(SystemExit):
        run_evals.main(["t"], results=tmp_path)


def test_evidence_from_another_plan_is_not_used(tmp_path):
    cid, case = next(iter(run_evals.cases().items()))
    (tmp_path / f"{cid}.json").write_text(json.dumps({"attempts": [{"steps": [{"run": "true"}]}], "stated_prereqs": []}))
    assert run_evals.find_evidence(cid, case, [tmp_path]) == (None, "the evidence is from a different plan")


def test_the_data_set_is_whole():
    """Real files, not synthetic."""
    truth = json.loads((EVALS / "truth.json").read_text(encoding="utf-8"))
    assert {p.stem for p in (EVALS / "plans").glob("*.json")} == set(truth)
    assert sorted(t.get("set", "natural") for t in truth.values()) == ["fresh"] * 8 + ["natural"] * 18
    for cid, t in truth.items():
        p = check_plan(json.loads((EVALS / "plans" / f"{cid}.json").read_text(encoding="utf-8")))
        assert t["repo"] == p["repo"] and t["why"] and t["confidence"] in ("low", "medium", "high")
        assert t["step"] is None or t["step"] < len(p["steps"])
        guide = EVALS / "cache" / "pins" / cid / "README.md"
        for s in p["steps"]:
            if s.get("implied"):
                assert re.match(r"git clone |cd ", s["run"])
            elif guide.is_file():
                assert s["run"] in guide.read_text(encoding="utf-8").splitlines()[s["source_line"] - 1]
