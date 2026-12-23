"""The loop: read the guide, follow it, judge the evidence, try the smallest fix from clean, remember, report."""
from __future__ import annotations

import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import evidence as ev
from . import fixer, planner, report
from .classify import classify
from .executor import RunFailed
from .llm import ModelError, OutOfCalls, span
from .memory import Memory


@dataclass(frozen=True)
class Limits:
    fixes: int = 3           # suggestions, whether or not our checks let them run
    cloud_runs: int = 4      # the guide as written, plus one for each fix
    wall_seconds: int = 7200


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _unclear(why: str) -> dict:
    return {"verdict": "unclear", "step": None, "why": why}


def judge(plan: dict, evidence: dict, guide: str = "") -> dict:
    """The classifier's verdict, held back when the run did not test what we read."""
    verdict = classify(evidence["attempts"], plan["stated_prereqs"])
    runs = [s["run"] for s in plan["steps"]]
    own_clone = any(re.search(rf"git clone\b.*[/:]{re.escape(plan['repo'])}(?:\.git)?(?:\s|$)", r, re.I) for r in runs)
    moves = any(re.search(r"\bgit (?:checkout|switch|pull|reset)\b|--branch|\s-b\s", r) for r in runs)
    commits = {c for a in evidence["attempts"] for c in a["commits"]}
    if own_clone and commits and not moves and plan["sha"] not in commits:
        return dict(_unclear("The project changed between reading the guide and running it."), step=verdict["step"])
    if verdict["verdict"] == "docs_wrong":
        line = plan["steps"][verdict["step"]]["source_line"]
        # A stand-in we typed ourselves, such as a file name, is not the guide's mistake.
        ours = [v for v in plan["filled"].values() if v.lower() != plan["repo"].split("/")[0].lower()]
        if verdict["why"].startswith("The guide points at") and any(v in runs[verdict["step"]] for v in ours):
            return dict(verdict, verdict="unclear", why="It failed on a name we filled in for the reader, so the guide may be fine.")
        if verdict["why"].startswith("The guide points at") and (made := planner.reader_writes(guide, runs[verdict["step"]], line)):
            return dict(verdict, verdict="unclear", why=f"It needs {made}, which the guide seems to leave to the reader to write. We can't do that.")
        if " without saying to install it" in verdict["why"] and (way := planner.another_way(guide, runs[verdict["step"]])):
            return dict(verdict, verdict="unclear", why=f"The guide shows another way to do this step, `{way[:80]}`, so a missing tool here isn't a mistake.")
        if any(k["line"] < line and k["why"] in ("optional", "not_setup") and k.get("moves") for k in plan["skipped"]):
            return dict(verdict, verdict="unclear",
                        why="It failed, but our plan left out an earlier command that changes folder or fetches files.")
    return verdict


def _mark_moves(plan: dict, text: str) -> None:
    movers = {c.line for c in planner.commands(text) if re.match(r"(?:cd|git clone|source|\.|export)\s", c.text)}
    for k in plan["skipped"]:
        k["moves"] = k["line"] in movers


def check(repo: str, guide_path: str | None, model, runner, *, limits: Limits = Limits(), runs_dir: Path = Path("runs"),
          fetch=planner.fetch_guide, read=None, say=lambda text: None) -> dict:
    started = time.monotonic()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
    r = {"id": run_id, "repo": repo, "sha": "", "guide": guide_path or "README.md", "started": _now(), "finished": None,
         "model": model.name, "verdict": _unclear("The run did not finish."), "plan": None, "rounds": [], "fix": None,
         "proven": False, "approval": None, "claims": [], "usage": model.usage, "tried": [], "ignored_text": [], "notes": []}
    memory, original = Memory(), ""

    def left() -> float:
        return limits.wall_seconds - (time.monotonic() - started)

    def follow(plan: dict, fix: dict | None) -> dict:
        """One trip to the throwaway machines. Adds a round, and returns it."""
        number = len(r["rounds"])
        if number >= limits.cloud_runs:
            raise RunFailed(f"Reached the limit of {limits.cloud_runs} cloud runs.")
        if left() <= 60:
            raise RunFailed("Reached the time limit for this check.")
        say(f"Round {number + 1}: running {len(plan['steps'])} steps on clean machines")
        with span("follow the guide", "TOOL", round=number, steps=len(plan["steps"]), fixed=bool(fix)) as s:
            evidence = runner.run(plan, f"{run_id}-r{number}", left())
            s.set("attempts", len(evidence["attempts"]))
        with span("judge", "EVALUATOR", round=number) as s:
            verdict = judge(plan, evidence, original)
            s.set("verdict", verdict["verdict"])
            s.set("why", verdict["why"])
        r["rounds"].append({"plan": plan, "evidence": evidence, "verdict": verdict, "fix": fix})
        report.save(r, runs_dir)
        return r["rounds"][-1]

    def fix_it(guide: dict, plan: dict, first: dict) -> None:
        step = first["verdict"]["step"]
        source = read or fixer.reader(guide)
        failed_on = {a["machine"] for a in first["evidence"]["attempts"] if a["failed_step"] == step}
        for n in range(limits.fixes):
            say(f"Looking for a fix, try {n + 1} of {limits.fixes}")
            with span("suggest a fix", "CHAIN", attempt=n, step=step) as s:
                fix, claims = fixer.propose(model, guide, plan, step, first["evidence"], first["verdict"], memory)
                s.set("find", fix["find"])
                s.set("replace", fix["replace"])
            # Later suggestions talk about failed fixes, which these claims can't point at. Only the first is about the guide.
            r["claims"] += [] if n else [{"text": c["text"], "evidence": {"round": 0, **{k: c[k] for k in ("attempt", "step", "quote", "exit_code")}}}
                            for c in claims]
            if not fix["find"]:
                r["notes"].append("The model found no fix that the evidence supports.")
                return
            with span("check the fix", "GUARDRAIL", attempt=n) as s:
                try:
                    text, new_plan, must_pass = fixer.check_fix(fix, guide, plan, step, first["evidence"], source)
                    problem = "It was already tried." if memory.seen(fix, text) else ""
                except fixer.FixRejected as e:
                    text, problem = "", str(e)
                s.set("allowed", not problem)
                s.set("why", problem)
            if problem:
                memory.add(fix, "refused", problem, text)
                continue
            result = follow(new_plan, fix)
            good, why = ev.proof(result["evidence"], must_pass, failed_on)
            now = result["verdict"]
            if good and now["verdict"] == "unclear" and "project changed" in now["why"]:
                good, why = False, now["why"]
            r["fix"], r["proven"] = fix, good
            if good:
                memory.add(fix, "worked", why, text)
                r["notes"].append(why)
                if now["verdict"] != "ok":
                    r["notes"].append(f"With the fix, the guide gets further and then stops at step {(now['step'] or 0) + 1}: "
                                      f"{now['verdict']}. {now['why']}")
                return
            at = next((a for a in result["evidence"]["attempts"] if a["failed_step"] is not None),
                      result["evidence"]["attempts"][0])
            failed = at["steps"][-1]
            if failed["timed_out"] and now["verdict"] == "unclear":
                memory.add(fix, "unclear", "The test of this fix ran out of time.", text)
                r["notes"].append("The test of the fix ran out of time, so we can't say if it works. We stopped there.")
                return
            memory.add(fix, "failed", f"{why} Output: {(failed['stderr'] or failed['stdout'])[-300:]}", text)
            if now["verdict"] == "network":
                r["notes"].append("The network failed while testing the fix, so the test says nothing about it.")

    with span("First Run", "AGENT", repo=repo, guide=r["guide"], session=run_id) as top:
        try:
            say(f"Reading the guide of {repo}")
            with span("read the guide", "TOOL", repo=repo):
                guide = fetch(repo, guide_path)
            r["sha"], r["guide"] = guide["sha"], guide["path"]
            original = guide["text"]
            r["ignored_text"] = planner.text_for_ai(guide["text"])
            with span("plan", "CHAIN", guide=guide["path"], sha=guide["sha"]) as s:
                plan = planner.make_plan(model, guide)
                _mark_moves(plan, guide["text"])
                s.set("steps", [x["run"] for x in plan["steps"]])
            r["plan"] = plan
            first = follow(plan, None)
            r["verdict"] = first["verdict"]
            if first["verdict"]["verdict"] == "ok" and (later := planner.not_run(plan, guide["text"])):
                r["notes"].append(f"We stopped before {len(later)} later command{'s' * (len(later) > 1)} in the guide, from line {later[0]}.")
            if first["verdict"]["verdict"] == "docs_wrong":
                fix_it(guide, plan, first)
        except planner.PlanRejected as e:
            other = [re.search(r"is for (.+), not Linux", p) for p in e.problems]
            r["verdict"] = _unclear(f"The guide's commands are for {other[0].group(1)}. We only test on Linux." if other and all(other)
                                    else "We could not make a plan that matches the guide word for word.")
            r["notes"] += [p[:300] for p in e.problems[:10]]
        except (planner.GuideError, ModelError, RunFailed, ev.BadEvidence) as e:
            # Once the guide has been judged, trouble while testing a fix does not change that.
            if r["rounds"]:
                r["notes"].append(f"Stopped early. {e}")
            else:
                r["verdict"] = _unclear(str(e))
                if isinstance(e, OutOfCalls):
                    r["notes"].append("Ran out of model calls before the guide was tested.")
        for i, rnd in enumerate(r["rounds"][:1]):
            if rnd["verdict"]["verdict"] != "ok":
                r["claims"] = ev.failure_claims(r["rounds"], i) + r["claims"]
        with span("check the claims", "GUARDRAIL") as s:
            r["claims"], dropped = ev.keep_true(r["claims"], r["rounds"])
            r["notes"] += dropped
            s.set("kept", len(r["claims"]))
            s.set("dropped", len(dropped))
        r["tried"] = memory.public()
        r["finished"] = _now()
        top.set("verdict", r["verdict"]["verdict"])
        top.set("proven", r["proven"])
    report.save(r, runs_dir)
    return r
