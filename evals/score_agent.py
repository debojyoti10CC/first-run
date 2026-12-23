"""Score saved whole-agent reports against truth.json. No key, no model, no network.

    python evals/score_agent.py evals/results/agent-first-pass
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import score

HERE = Path(__file__).parent


def rows(folder: Path) -> list[dict]:
    truth = json.loads((HERE / "truth.json").read_text(encoding="utf-8"))
    machines = json.loads((HERE / "machines.json").read_text(encoding="utf-8"))
    by_repo = {v["repo"].lower(): (k, v) for k, v in truth.items() if isinstance(v, dict) and "repo" in v}
    out = []
    for path in sorted(folder.glob("*.json")):
        r = json.loads(path.read_text(encoding="utf-8"))
        case, answer = by_repo[r["repo"].lower()]
        steps = [s for s in (r["plan"] or {"steps": []})["steps"] if not s.get("implied")]
        out.append({"case": case, "want": score.expected(answer, machines), "got": r["verdict"], "run": r["id"],
                    "guide_steps": len(steps), "proven": r["proven"]})
    return out


def main(folder: str) -> None:
    found = rows(Path(folder))
    for r in found:
        right = r["want"]["verdict"] == r["got"]["verdict"]
        hollow = right and r["got"]["verdict"] == "ok" and not r["guide_steps"]
        print(f"{'right' if right else 'WRONG'}  {r['case']:27} expected {r['want']['verdict']:19} got {r['got']['verdict']:19}"
              f"{'fix proven ' if r['proven'] else ''}{'hollow: ran nothing from the guide' if hollow else ''}")
    print(json.dumps(score.verdict_scores(found), indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
