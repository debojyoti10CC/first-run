"""Future AGI's hosted evals on what the agent wrote. Each call goes to their servers, needs FI keys and uses AI credits.

Package: ai-evaluation 1.0.2, the one the participant guide names. Future AGI retired it on 12 Dec 2026 in favour of
agent-learning-kit. It posts to sdk/api/v1/new-eval/, the same address their current docs use.
We call Evaluator with the template's name, not evaluate(). For prompt_injection, evaluate() in this version
renames `input` to `output`, and the current docs say the template needs `input`.
"""
from __future__ import annotations

import json

from score import cited_step, rate

MODEL = "turing_flash"
CONTEXT = 6000


def items(reports: list[dict]) -> list[dict]:
    """One item per claim, and one for the reason given for a fix. Context is only what was recorded."""
    out = []
    for r in reports:
        for n, claim in enumerate(r["claims"]):
            step = cited_step(claim, r)
            if step:
                out.append({"report": r["id"], "what": f"claim {n}", "output": claim["text"],
                            "context": _show(r, claim["evidence"], step)})
        for n, rnd in enumerate(r["rounds"]):
            v = rnd["verdict"]
            # A round's fix is what it tested, so the failure it answers is in the round before.
            if n and rnd.get("fix"):
                v, before = r["rounds"][0]["verdict"], r["rounds"][0]["evidence"]
                at = {"attempt": 0, "step": v["step"]}
                if v["step"] is None:
                    continue
                out.append({"report": r["id"], "what": f"reason for fix {n}", "output": rnd["fix"]["reason"],
                            "context": _show(r, at, before["attempts"][0]["steps"][v["step"]], before["attempts"][0]["probes"])
                            + f"\nGuide text before: {rnd['fix']['find']}\nGuide text after: {rnd['fix']['replace']}"})
    return out


def _show(report: dict, at: dict, step: dict, probes: dict | None = None) -> str:
    machine = report["rounds"][at.get("round", 0)]["evidence"]["attempts"][at["attempt"]]["machine"]
    text = (f"Machine: {machine}\nStep number: {at['step'] + 1}\nCommand: {step['run']}\nExit code: {step['exit_code']}\n"
            f"Timed out: {step['timed_out']}\nstdout:\n{step['stdout'][-CONTEXT:]}\nstderr:\n{step['stderr'][-CONTEXT:]}")
    return text + (f"\nFiles there:\n{probes.get('listing', '')}" if probes else "")


def client(raw: list, keys: dict):
    from fi.evals.evaluator import Evaluator

    class Recording(Evaluator):
        """Keeps each response exactly as it came back. The library itself drops most of it and hides errors."""
        def request(self, config, response_handler=None):
            sent = {k: config.json.get(k) for k in ("eval_name", "model", "inputs")}
            try:
                response = super().request(config=config)
            except Exception as e:
                raw.append({"sent": sent, "status": None, "error": f"{type(e).__name__}: {e}"})
                raise
            raw.append({"sent": sent, "status": response.status_code, "body": response.text})
            return response_handler.parse(response=response) if response_handler else response

    return Recording(fi_api_key=keys["FI_API_KEY"], fi_secret_key=keys["FI_SECRET_KEY"], fi_base_url=keys.get("FI_BASE_URL"))


def value(output) -> float | None:
    """Pass/fail or a number, as 0 to 1. Anything else is no answer."""
    if isinstance(output, dict):
        output = output.get("score", output.get("value"))
    if isinstance(output, list) and len(output) == 1:
        output = output[0]
    if isinstance(output, (bool, int, float)):
        return float(output) if 0 <= output <= 1 else None
    return {"passed": 1.0, "pass": 1.0, "failed": 0.0, "fail": 0.0}.get(str(output).strip().lower())


def run(reports: list[dict], guides: dict[str, str], keys: dict, limit: int, span) -> tuple[dict, list]:
    raw: list = []
    ask = client(raw, keys)
    todo = [(m, i, {"output": i["output"], "context": i["context"]}) for i in items(reports) for m in ("groundedness", "context_adherence")]
    todo += [("prompt_injection", {"report": name, "what": "the guide the agent read"}, {"input": text[:8000]})
             for name, text in guides.items()]
    rows = []
    for metric, item, inputs in todo[:limit]:
        with span(metric, "EVALUATOR", input=inputs) as s:
            result = ask.evaluate(eval_templates=metric, inputs=inputs, model_name=MODEL)
            first = result.eval_results[0] if result.eval_results else None
            got = value(first.output) if first else None
            rows.append({"metric": metric, "report": item["report"], "what": item["what"], "value": got,
                         "reason": first.reason if first else None})
            s.set("output", rows[-1])
    summary = {"model": MODEL, "asked": len(rows), "not_asked_over_limit": len(todo) - len(rows), "metrics": {}}
    for m in dict.fromkeys(r["metric"] for r in rows):
        values = [r["value"] for r in rows if r["metric"] == m]
        answered = [v for v in values if v is not None]
        summary["metrics"][m] = {"asked": len(values), "no_answer": len(values) - len(answered),
                                 "mean": rate(sum(answered), len(answered)), "fully_passed": sum(v == 1 for v in answered)}
    return summary | {"rows": rows}, raw


def as_lines(raw: list, scrub) -> str:
    return "".join(json.dumps({k: scrub(json.dumps(v, ensure_ascii=False)) if k == "sent" else scrub(v) for k, v in r.items()},
                              ensure_ascii=False) + "\n" for r in raw)
