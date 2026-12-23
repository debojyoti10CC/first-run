"""Score saved runs. Never runs a project's commands and never makes up a missing result.

    python evals/run_evals.py NAME --evidence DIR [--evidence DIR] [--reports runs] [--fi]

--evidence  runs of the hand-made plans, as <case>.json, <case>/evidence.json or evidence-<case>/evidence.json
--reports   the agent's own runs, any folder with report.json files in it
--fi        also ask Future AGI's hosted evals (needs FI_API_KEY and FI_SECRET_KEY, uses credits)
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "src")]

import score  # noqa: E402
from first_run import tracing  # noqa: E402
from first_run.classify import classify  # noqa: E402
from first_run.llm import load_env  # noqa: E402

GROUPS = ("natural", "fresh", "spike-natural", "spike-injected")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def cases() -> dict[str, dict]:
    out = {}
    for cid, t in read(HERE / "truth.json").items():
        out[cid] = {"group": t.get("set", "natural"), "answer": t, "plan": read(HERE / "plans" / f"{cid}.json")}
    spike = ROOT / "spike"
    for cid, t in read(spike / "truth.json").items():
        plan = read(spike / "cases" / f"{cid}.json")["plan"]
        # Fixed before the spike run. PROGRESS.md records that every one of its logs was then read by hand.
        out[cid] = {"group": "spike-natural" if t["natural"] else "spike-injected", "answer": {**t, "checked": True},
                    "plan": read(spike / "plans" / f"{plan}.json")}
    return out


def find_evidence(cid: str, case: dict, folders: list[Path]) -> tuple[dict | None, str | None]:
    """The evidence, or why there is none."""
    for folder in folders:
        for path in (folder / f"{cid}.json", folder / cid / "evidence.json", folder / f"evidence-{cid}" / "evidence.json"):
            if not path.is_file():
                continue
            try:
                ev = read(path)
                ran = [s["run"] for s in ev["attempts"][0]["steps"]]
                if ran != [s["run"] for s in case["plan"]["steps"]][:len(ran)]:
                    return None, "the evidence is from a different plan"
                classify(ev["attempts"], ev["stated_prereqs"])
                return ev, None
            except (ValueError, KeyError, IndexError, TypeError) as e:
                return None, f"the evidence can't be read ({type(e).__name__})"
    return None, "no evidence file"


def find_reports(folder: Path | None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for path in sorted(folder.rglob("report.json")) if folder else []:
        r = read(path)
        out.setdefault(r["repo"].lower(), []).append(r)
    for found in out.values():
        found.sort(key=lambda r: r["finished"] or "")
    return out


def pick_report(case: dict, reports: dict) -> tuple[dict | None, str | None]:
    found = reports.get(case["plan"]["repo"].lower(), [])
    if not found:
        return None, "no report"
    same = [r for r in found if r["sha"] == case["plan"]["sha"]]
    if not same:
        return None, "only reports for another commit"
    return same[-1], f"{len(same)} reports, the latest is used" if len(same) > 1 else None


def version_of(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def shown(p: Path) -> str:
    """Relative to the project, so results never carry a folder name from someone's PC."""
    p = p.resolve()
    return p.relative_to(ROOT).as_posix() if p.is_relative_to(ROOT) else p.name


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout.strip()


def evaluate(evidence: list[Path], reports_dir: Path | None, machines: dict) -> tuple[dict, list[dict], list[dict]]:
    reports = find_reports(reports_dir)
    rows, used, plans = [], [], []
    for cid, case in cases().items():
        want = score.expected(case["answer"], machines)
        ev, no_ev = find_evidence(cid, case, evidence)
        report, note = pick_report(case, reports) if case["group"] != "spike-injected" else (None, "the agent never runs injected faults")
        row = {"case": cid, "group": case["group"], "repo": case["plan"]["repo"], "want": want, "evidence_problem": no_ev,
               "hand_plan": classify(ev["attempts"], ev["stated_prereqs"]) if ev else None,
               "baseline": score.baseline(ev) if ev else None, "agent": report and report["verdict"], "report_note": note}
        if report:
            used.append(report)
            if report["plan"]:
                guide = HERE / "cache" / "pins" / cid / "README.md"
                row["plan"] = score.plan_scores(report["plan"], case["plan"], guide.read_text(encoding="utf-8") if guide.is_file() else None)
                plans.append(row["plan"])
        rows.append(row)
    result = {"by_group": {}, "plans": score.plan_totals(plans), "claims": score.claim_scores(used)}
    for g in GROUPS:
        mine = [r for r in rows if r["group"] == g]
        result["by_group"][g] = {who: score.verdict_scores([{"want": r["want"], "got": r[who]} for r in mine])
                                 for who in ("hand_plan", "baseline", "agent")}
    return result, rows, used


def table(result: dict) -> str:
    def cell(part: int, whole: int) -> str:
        return f"{part} of {whole}" if whole else "none to score"

    who_is = {"hand_plan": "First Run rules, hand-made plan", "baseline": "Baseline, any non-zero exit", "agent": "Whole agent, its own plan"}
    out = ["| Group | What | Cases | Missing | Right verdict | Missed docs bugs | False alarms | Said unclear | Right step | Logs checked by Claude, not a person |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for g, by in result["by_group"].items():
        for who, s in by.items():
            if who == "agent" and g == "spike-injected":
                continue
            c = s["counts"]
            out.append(f"| {g} | {who_is[who]} | {c['cases']} | {c['missing']} | {cell(c['right_verdict'], c['scored'])} | "
                       f"{cell(c['missed_docs_bugs'], c['docs_bugs'])} | {cell(c['false_alarms'], c['not_docs_bugs'])} | "
                       f"{cell(c['said_unclear'], c['scored'])} | {cell(c['right_step'], c['step_known'])} | {cell(c['answers_confirmed'], c['scored'])} |")
    p, q = result["plans"]["counts"], result["claims"]["counts"]
    out += ["", f"Agent's plans against hand-made plans: {p['plans']} compared. Steps matched {cell(p['matched'], p['model_steps'])} it wrote "
                f"and {cell(p['matched'], p['hand_steps'])} expected. In order {cell(p['in_order'], p['matched'])}. "
                f"Not in the guide at all: {p['invented']}. Plans we could not check for that: {p['plans_without_guide_text']}.",
            "", f"Claims whose quote is in the recorded output: {cell(q['quote_found'], q['claims'])}, from {q['reports']} reports."]
    return "\n".join(out)


def main(argv: list[str] | None = None, results: Path = HERE / "results") -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name")
    ap.add_argument("--evidence", type=Path, action="append", default=[])
    ap.add_argument("--reports", type=Path)
    ap.add_argument("--fi", action="store_true")
    ap.add_argument("--limit", type=int, default=60, help="most hosted evals to ask for")
    a = ap.parse_args(argv)
    for folder in [*a.evidence, *([a.reports] if a.reports else [])]:
        if not folder.is_dir():
            ap.error(f"no such folder: {folder}")
    out = results / a.name
    if out.exists():
        ap.error(f"{out} exists already. Results are never overwritten, pick another name.")
    machines = read(HERE / "machines.json")
    result, rows, used = evaluate(a.evidence, a.reports, machines)
    raw, keys = [], load_env()
    if not a.fi:
        result["future_agi"] = {"skipped": "not asked for. Add --fi."}
    elif not (keys.get("FI_API_KEY") and keys.get("FI_SECRET_KEY")):
        result["future_agi"] = {"skipped": "FI_API_KEY and FI_SECRET_KEY are not set. No score was made."}
    elif not used:
        result["future_agi"] = {"skipped": "there are no agent reports to evaluate."}
    else:
        import os

        import fi_evals
        os.environ.update({k: keys[k] for k in ("FI_API_KEY", "FI_SECRET_KEY")})
        tracing.setup()
        ids = {r["repo"]: r["case"] for r in rows if r["agent"]}
        guides = {repo: p.read_text(encoding="utf-8") for repo, cid in ids.items()
                  if (p := HERE / "cache" / "pins" / cid / "README.md").is_file()}
        result["future_agi"], raw = fi_evals.run(used, guides, keys, a.limit, tracing.span)
        tracing.flush()
    about = {"name": a.name, "date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": git("rev-parse", "HEAD"),
             "uncommitted_changes": bool(git("status", "--porcelain")), "python": platform.python_version(),
             "packages": {n: version_of(n) for n in ("ai-evaluation", "fi-instrumentation-otel", "futureagi")},
             "settings": {"evidence": [shown(p) for p in a.evidence], "reports": a.reports and shown(a.reports),
                          "fi": a.fi, "limit": a.limit, "machines": machines},
             "agent_models": sorted({r["model"] for r in used if r.get("model")})}
    out.mkdir(parents=True)
    dump = lambda x: json.dumps(x, indent=1, ensure_ascii=False)  # noqa: E731
    (out / "summary.json").write_text(dump({"about": about, "result": result}), encoding="utf-8")
    (out / "cases.json").write_text(dump(rows), encoding="utf-8")
    skipped = result["future_agi"].get("skipped")
    text = (f"# {a.name}\n\n{about['date']}, commit {about['commit'][:10]}{' plus uncommitted changes' if about['uncommitted_changes'] else ''}\n\n"
            f"{table(result)}\n\nFuture AGI evals: {'skipped, ' + skipped if skipped else 'see summary.json and raw_fi.jsonl'}\n")
    (out / "summary.md").write_text(text, encoding="utf-8")
    if raw:
        (out / "raw_fi.jsonl").write_text(fi_evals.as_lines(raw, tracing.scrub), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
