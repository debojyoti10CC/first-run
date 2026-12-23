"""The report: saved as JSON for the web view, shown as text, and turned into an issue draft after approval."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

ID_RE = re.compile(r"[A-Za-z0-9-]{1,60}")


def folder(runs_dir: Path, run_id: str) -> Path:
    if not ID_RE.fullmatch(run_id):
        raise ValueError("That is not a run id.")
    return Path(runs_dir) / run_id


def save(report: dict, runs_dir: Path) -> Path:
    path = folder(runs_dir, report["id"]) / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return path


def load(run_id: str, runs_dir: Path) -> dict:
    r = json.loads((folder(runs_dir, run_id) / "report.json").read_text(encoding="utf-8"))
    if not isinstance(r, dict) or not {"repo", "verdict", "rounds"} <= r.keys():
        raise ValueError("That report is damaged.")
    return r


def plain(text: str) -> str:
    """Output from another machine can hold terminal control codes. Show it without them."""
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07?", "", text)
    return "".join(ch for ch in text if ch in "\n\t" or ch.isprintable())


def _fence(text: str, lang: str = "") -> str:
    text = plain(text).strip("\n")
    ticks = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    return f"{ticks}{lang}\n{text}\n{ticks}"


def diff(fix: dict) -> str:
    return "\n".join([f"- {x}" for x in fix["find"].split("\n")] + [f"+ {x}" for x in fix["replace"].split("\n")])


def as_text(r: dict) -> str:
    v = r["verdict"]
    out = [f"{r['repo']} at {r['sha'][:10]}, {r['guide']}", f"Run {r['id']}, model {r['model']}", "",
           f"Verdict: {v['verdict']}. {v['why']}"]
    for n, rnd in enumerate(r["rounds"]):
        out += ["", f"Round {n + 1}: " + ("the guide with the fix" if rnd["fix"] else "the guide as written")]
        for a in (rnd["evidence"] or {"attempts": []})["attempts"]:
            out.append(f"  machine {a['machine']}, from clean:")
            for i, s in enumerate(a["steps"]):
                mark = "FAILED" if i == a["failed_step"] else "ok"
                code = "timed out" if s["timed_out"] else f"exit {s['exit_code']}"
                out.append(f"    {i + 1:2} {mark:6} {code:9} {' ; '.join(s['run'].splitlines())[:120]}")
    if r["claims"]:
        out += ["", "What the output shows:"]
        out += [f"  {c['text']}\n      > {c['evidence']['quote'].strip()}" for c in r["claims"]]
    if r["fix"]:
        out += ["", f"Fix ({'proven from a clean machine' if r['proven'] else 'NOT proven'}). The model's reason: {r['fix']['reason']}", diff(r["fix"])]
    if r["ignored_text"]:
        out += ["", "Text in the guide that talks to an AI. It was ignored:"]
        out += [f"  line {t['line']}: {t['quote']}" for t in r["ignored_text"]]
    out += [f"Note: {n}" for n in r["notes"]]
    out += ["", f"Model calls {r['usage']['model_calls']}, tokens {r['usage']['input_tokens']} in, {r['usage']['output_tokens']} out."]
    a = r["approval"]
    out.append(f"{a['decision'].capitalize()} by {a['by']} at {a['at']}." if a else "Nobody has approved this yet.")
    return plain("\n".join(out))


def issue_draft(r: dict) -> str:
    step = r["verdict"]["step"]
    first = r["rounds"][0]
    run = first["plan"]["steps"][step]
    where = f"line {run['source_line']}" if run["source_line"] else "the clone step"
    tries = first["evidence"]["attempts"]
    failed = sum(a["failed_step"] == step for a in tries)
    claim = next((c for c in r["claims"] if c["evidence"]["round"] == 0 and c["evidence"]["step"] == step), None)
    out = ["> **Before you send this:** read the project's contribution guide and its rules on AI-written reports. "
           "Search for an existing issue. Rewrite this in your own words. Nothing has been sent, and this tool can't send it.",
           "", f"# Setup guide: a step in {r['guide']} fails on a clean machine", "",
           f"I followed `{r['guide']}` at commit `{r['sha']}` from the top on clean Linux machines, {len(tries)} times, each until a step failed or the guide ended. "
           f"Step {step + 1} ({where}) failed in {failed} of them:", "", _fence(run["run"], "sh")]
    if claim:
        out += ["", "Output:", "", _fence(claim["evidence"]["quote"])]
    if r["fix"] and r["proven"]:
        kinds = len({a["machine"] for a in r["rounds"][-1]["evidence"]["attempts"]})
        out += ["", f"With this change, the edited step and everything before it ran without errors, from clean, on {kinds} kinds of machine:", "",
                _fence(diff(r["fix"]), "diff")]
        if r["fix"].get("source"):
            out += ["", f"Source for the new address: {plain(r['fix']['source'])}"]
    else:
        out += ["", "I don't have a tested fix."]
    return "\n".join(out + ["", "Found with First Run, an AI-assisted tool. A person read the evidence before sharing it."]) + "\n"
