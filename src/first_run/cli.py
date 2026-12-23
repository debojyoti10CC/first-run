"""python -m first_run check owner/repo | show ID | approve ID | reject ID"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import evidence, report
from .agent import Limits, check
from .executor import RUNNER_REPO, GitHubRunner
from .llm import Model, ModelError, load_env
from .planner import PATH_RE, REPO_RE

RUNS = Path("runs")


def _setup_tracing() -> None:
    try:
        from . import tracing
    except ImportError:
        return
    env = load_env()
    for name in ("FI_API_KEY", "FI_SECRET_KEY"):
        if env.get(name):
            os.environ[name] = env[name]
    tracing.setup()


def _supported(r: dict) -> str | None:
    """Look at the saved evidence again before a person puts their name to it."""
    if r["verdict"]["verdict"] != "docs_wrong" or not r["rounds"]:
        return "Only a run that found a mistake in the guide can be approved."
    if evidence.keep_true(r["claims"], r["rounds"])[1]:
        return "The claims in this report no longer match its evidence."
    return None


def decide(run_id: str, decision: str, ask=input, runs: Path = RUNS, terminal: bool | None = None) -> int:
    if terminal is None:
        terminal = sys.stdin.isatty() and sys.stdout.isatty()
    if not terminal:
        print("A person has to do this in a terminal.")
        return 2
    r = report.load(run_id, runs)
    if r["approval"]:
        print(f"This run was already {r['approval']['decision']}.")
        return 1
    if decision == "approved":
        if problem := _supported(r):
            print(problem)
            return 1
        print(report.as_text(r))
        print("\nApproving only writes a draft to a file on this PC. Nothing is sent.")
        if ask(f"Type the repo name to approve ({r['repo']}): ").strip() != r["repo"]:
            print("That does not match. Nothing was approved.")
            return 1
    name = ask("Your name: ").strip()
    if not name:
        print("A name is needed. Nothing was saved.")
        return 1
    r["approval"] = {"by": name[:80], "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "decision": decision}
    if decision == "approved":
        draft = report.folder(runs, run_id) / "issue-draft.md"
        draft.write_text(report.issue_draft(r), encoding="utf-8")
        print(f"Draft written to {draft}. Read the project's contribution and AI rules before you use it.")
    report.save(r, runs)
    print(f"Marked as {decision}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(prog="first_run", description="Follow a project's setup guide like a newcomer.")
    sub = ap.add_subparsers(dest="do", required=True)
    c = sub.add_parser("check", help="follow a guide on clean machines")
    c.add_argument("repo", help="owner/repo")
    c.add_argument("--guide", help="path of the guide in the repo, such as CONTRIBUTING.md")
    c.add_argument("--max-model-calls", type=int, default=12)
    c.add_argument("--max-cloud-runs", type=int, default=Limits.cloud_runs)
    for name in ("show", "approve", "reject"):
        sub.add_parser(name).add_argument("id")
    a = ap.parse_args(argv)
    try:
        if a.do == "check":
            if not REPO_RE.fullmatch(a.repo) or (a.guide and not PATH_RE.fullmatch(a.guide)):
                ap.error("expected owner/repo, and a plain path for --guide")
            home = load_env().get("FIRST_RUN_REPO") or RUNNER_REPO
            if not REPO_RE.fullmatch(home):
                ap.error("FIRST_RUN_REPO should look like your-name/first-run")
            model = Model.from_env(max_calls=a.max_model_calls)
            _setup_tracing()
            r = check(a.repo, a.guide, model, GitHubRunner(RUNS, home), limits=Limits(cloud_runs=a.max_cloud_runs),
                      runs_dir=RUNS, say=lambda t: print(t, flush=True))
            print("\n" + report.as_text(r))
            print(f"\nSaved in {report.folder(RUNS, r['id'])}")
        elif a.do == "show":
            print(report.as_text(report.load(a.id, RUNS)))
        else:
            return decide(a.id, "approved" if a.do == "approve" else "rejected")
    except (ModelError, ValueError) as e:
        print(e, file=sys.stderr)
        return 2
    except FileNotFoundError:
        print("No run with that id.", file=sys.stderr)
        return 2
    return 0
