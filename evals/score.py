"""Scoring by plain code. No key, no model, no network."""
from __future__ import annotations

import re
from collections import Counter


def version(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", text))


def expected(answer: dict, machines: dict) -> dict:
    """The answer to score against. A person's answer wins. Otherwise it is the answer about the guide,
    unless our machines lack something the guide asks for, in which case the run says more about them."""
    if answer.get("confirmed"):
        return {"verdict": answer["confirmed"]["verdict"], "step": answer["confirmed"]["step"], "confirmed": True}
    out = {"verdict": answer["verdict"], "step": answer["step"], "confirmed": bool(answer.get("checked"))}
    unmet = [n for n in answer.get("needs", [])
             if (version(machines["node"]) < version(n["min"]) if n["tool"] == "node" else n["tool"] in machines["lacks"])]
    if not unmet:
        return out
    steps = [n["step"] for n in unmet if n["step"] is not None]
    at = min(steps) if steps else None
    if out["verdict"] == "docs_wrong" and out["step"] is not None and (at is None or out["step"] <= at):
        return out
    return {"verdict": "sandbox_difference", "step": at, "confirmed": False}


def baseline(evidence: dict) -> dict | None:
    """The simple rule to beat: any non-zero exit means the guide is wrong. It sees one run and exit codes only.
    None means it can't be scored: our runner stopped for another reason, so the later steps were never run."""
    first = evidence["attempts"][0]
    for i, s in enumerate(first["steps"]):
        if s["exit_code"] != 0:
            return {"verdict": "docs_wrong", "step": i}
    return {"verdict": "ok", "step": None} if first["failed_step"] is None else None


def rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def verdict_scores(rows: list[dict]) -> dict:
    """rows: {"want": {...}, "got": {...} or None}. A missing result is counted as missing and nothing else."""
    c = Counter({k: 0 for k in ("cases", "missing", "scored", "answers_confirmed", "right_verdict", "docs_bugs",
                                "missed_docs_bugs", "step_known", "right_step", "not_docs_bugs", "false_alarms", "said_unclear")})
    for r in rows:
        c["cases"] += 1
        want, got = r["want"], r["got"]
        if got is None:
            c["missing"] += 1
            continue
        c["scored"] += 1
        c["answers_confirmed"] += want["confirmed"]
        c["right_verdict"] += got["verdict"] == want["verdict"]
        c["said_unclear"] += got["verdict"] == "unclear"
        if want["verdict"] == "docs_wrong":
            c["docs_bugs"] += 1
            c["missed_docs_bugs"] += got["verdict"] != "docs_wrong"
        else:
            c["not_docs_bugs"] += 1
            c["false_alarms"] += got["verdict"] == "docs_wrong"
        if want["step"] is not None:
            c["step_known"] += 1
            c["right_step"] += got["step"] == want["step"]
    return {"counts": dict(c), "rates": {
        "accuracy": rate(c["right_verdict"], c["scored"]),
        "missed_docs_bugs": rate(c["missed_docs_bugs"], c["docs_bugs"]),
        "false_alarms": rate(c["false_alarms"], c["not_docs_bugs"]),
        "unclear": rate(c["said_unclear"], c["scored"]),
        "right_step": rate(c["right_step"], c["step_known"])}}


def tidy(run: str) -> str:
    run = re.sub(r"^\$\s+", "", run.strip())
    return " ".join(re.sub(r"\s+#\s.*$", "", run, flags=re.M).split())


def longest_common(a: list[str], b: list[str]) -> int:
    best = [0] * (len(b) + 1)
    for x in a:
        row = [0]
        for j, y in enumerate(b):
            row.append(best[j] + 1 if x == y else max(best[j + 1], row[j]))
        best = row
    return best[-1]


def plan_scores(model_plan: dict, hand_plan: dict, guide: str | None) -> dict:
    """Missed: in the hand-made plan only. Extra: in the model's plan only. Invented: extra, and not in the guide at all."""
    got = [tidy(s["run"]) for s in model_plan["steps"]]
    want = [tidy(s["run"]) for s in hand_plan["steps"]]
    both = Counter(got) & Counter(want)
    matched = sum(both.values())
    extra = list((Counter(got) - Counter(want)).elements())
    implied = {tidy(s["run"]) for s in model_plan["steps"] if s.get("implied")}
    invented = None
    if guide is not None:
        flat = " ".join(guide.split())
        invented = [x for x in extra if x not in flat and x not in implied]
    return {"model_steps": len(got), "hand_steps": len(want), "matched": matched, "in_order": longest_common(got, want),
            "missed": list((Counter(want) - Counter(got)).elements()), "extra": extra, "invented": invented}


def plan_totals(rows: list[dict]) -> dict:
    t = {k: sum(r[k] for r in rows) for k in ("model_steps", "hand_steps", "matched", "in_order")}
    t |= {"plans": len(rows), "missed": sum(len(r["missed"]) for r in rows), "extra": sum(len(r["extra"]) for r in rows),
          "invented": sum(len(r["invented"]) for r in rows if r["invented"] is not None),
          "plans_without_guide_text": sum(r["invented"] is None for r in rows)}
    return {"counts": t, "rates": {"precision": rate(t["matched"], t["model_steps"]), "recall": rate(t["matched"], t["hand_steps"]),
                                   "order": rate(t["in_order"], t["matched"])}}


def cited_step(claim: dict, report: dict) -> dict | None:
    e = claim["evidence"]
    if min(e["round"], e["attempt"], e["step"]) < 0:
        return None
    try:
        return report["rounds"][e["round"]]["evidence"]["attempts"][e["attempt"]]["steps"][e["step"]]
    except (IndexError, KeyError, TypeError):
        return None


def claim_scores(reports: list[dict]) -> dict:
    """Checked again here from the saved report, without using the agent's own checker."""
    total, bad = 0, []
    for r in reports:
        for claim in r["claims"]:
            total += 1
            step, quote = cited_step(claim, r), claim["evidence"]["quote"]
            code = claim["evidence"].get("exit_code", step and step["exit_code"])
            if not step or not quote.strip() or (quote not in step["stdout"] and quote not in step["stderr"]) or code != step["exit_code"]:
                bad.append({"report": r["id"], "claim": claim["text"]})
    return {"counts": {"reports": len(reports), "claims": total, "quote_found": total - len(bad)},
            "rates": {"quote_found": rate(total - len(bad), total)}, "bad": bad}
