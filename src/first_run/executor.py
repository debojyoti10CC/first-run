"""Send a plan to a throwaway GitHub runner and bring the evidence back.

The commands in the plan are data on this PC. The only program started here is `gh`.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .evidence import MAX_BYTES, check_evidence

RUNNER_REPO = "debojyoti10CC/first-run"
WORKFLOW = "follow.yml"
LANES = ("1", "2", "3", "4")
LANE_EXPIRES = 75 * 60  # the job itself is stopped after 60 minutes
LOOKUP_TRIES = 5
MAX_PLAN = 60_000  # GitHub allows 65,535 characters for all inputs together.


class RunFailed(Exception):
    """The run itself broke, so it says nothing about the guide."""


def _gh(*args: str, timeout: int = 60) -> str:
    env = {k: v for k, v in os.environ.items() if not re.search(r"_(?:API|SECRET)_KEY$", k)}
    try:
        p = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=timeout, env=env)
    except FileNotFoundError:
        raise RunFailed("gh is not installed.") from None
    except subprocess.TimeoutExpired:
        raise RunFailed("GitHub did not answer in time.") from None
    if p.returncode:
        raise RunFailed(f"gh {args[0]} {args[1]} failed: {p.stderr.strip()[:300]}")
    return p.stdout


class GitHubRunner:
    def __init__(self, runs_dir: Path = Path("runs"), repo: str = RUNNER_REPO, wait_seconds: int = 3600, poll: int = 15):
        self.runs_dir, self.repo, self.wait_seconds, self.poll = Path(runs_dir), repo, wait_seconds, poll

    def run(self, plan: dict, run_id: str, seconds_left: float | None = None) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,60}", run_id):
            raise RunFailed("Bad run id.")
        sent = {k: plan[k] for k in ("repo", "guide", "sha", "stated_prereqs", "filled")}
        # An implied step has no line in the guide, so it is sent without one.
        sent["steps"] = [{k: v for k, v in s.items() if k != "source_line" or v} for s in plan["steps"]]
        packed = base64.b64encode(json.dumps(sent).encode()).decode()
        if len(packed) > MAX_PLAN:
            raise RunFailed("The plan is too large to send.")
        deadline = time.monotonic() + min(self.wait_seconds, seconds_left or self.wait_seconds)
        lane = self._claim_lane(run_id, deadline)
        sending = True
        try:
            started = _gh("workflow", "run", WORKFLOW, "-R", self.repo, "-f", f"run_id={run_id}",
                          "-f", f"plan_b64={packed}", "-f", f"lane={lane.stem}")
            sending = False
            number = self._find(started, run_id, deadline)
            done = self._wait(number, deadline)
        except RunFailed:
            if sending:
                lane.unlink(missing_ok=True)
            raise  # otherwise the job may still be running, so the lane stays taken until it expires
        lane.unlink(missing_ok=True)
        if done != "success":
            raise RunFailed(f"The GitHub run ended as {done}.")
        return check_evidence(self._download(number, run_id), plan, run_id)

    def _claim_lane(self, run_id: str, deadline: float) -> Path:
        """GitHub does not say which lane a run is in, so checks on this PC keep track with one small file per lane."""
        folder = self.runs_dir / "lanes"
        folder.mkdir(parents=True, exist_ok=True)
        while time.monotonic() < deadline:
            for name in LANES:
                f = folder / f"{name}.lane"
                try:
                    if time.time() - f.stat().st_mtime > LANE_EXPIRES:
                        f.unlink(missing_ok=True)
                except OSError:
                    pass
                try:
                    with f.open("x", encoding="utf-8") as h:
                        h.write(run_id)
                    return f
                except OSError:
                    continue
            time.sleep(self.poll)
        raise RunFailed("No free lane on GitHub before the time limit.")

    def _find(self, started: str, run_id: str, deadline: float) -> str:
        if m := re.search(rf"github\.com/{re.escape(self.repo)}/actions/runs/(\d+)", started):
            return m.group(1)
        while time.monotonic() < deadline:
            rows = json.loads(_gh("run", "list", "-R", self.repo, "--workflow", WORKFLOW, "--limit", "20",
                                  "--json", "databaseId,displayTitle"))
            for row in rows:
                if run_id in row["displayTitle"].split():
                    return str(row["databaseId"])
            time.sleep(self.poll)
        raise RunFailed("The run did not show up on GitHub.")

    def _wait(self, number: str, deadline: float) -> str:
        misses = 0
        while time.monotonic() < deadline:
            try:
                state = json.loads(_gh("run", "view", number, "-R", self.repo, "--json", "status,conclusion"))
            except RunFailed:  # GitHub sometimes answers 404 for a run it has only just started
                misses += 1
                if misses == LOOKUP_TRIES:
                    raise
                time.sleep(self.poll)
                continue
            misses = 0
            if state["status"] == "completed":
                return state["conclusion"]
            time.sleep(self.poll)
        raise RunFailed(f"GitHub run {number} took longer than our time limit. It may still be running.")

    def _download(self, number: str, run_id: str) -> bytes:
        name = f"evidence-{run_id}"
        listed = json.loads(_gh("api", f"repos/{self.repo}/actions/runs/{number}/artifacts"))
        sizes = [a["size_in_bytes"] for a in listed["artifacts"] if a["name"] == name]
        if len(sizes) != 1 or sizes[0] > MAX_BYTES:
            raise RunFailed("The evidence is missing or too large.")
        with tempfile.TemporaryDirectory() as tmp:
            _gh("run", "download", number, "-R", self.repo, "-n", name, "-D", tmp, timeout=180)
            f = Path(tmp) / "evidence.json"
            if f.is_symlink() or not f.is_file() or f.stat().st_size > MAX_BYTES:
                raise RunFailed("The evidence file is missing or too large.")
            folder = self.runs_dir / run_id
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, folder / "evidence.json")
            return f.read_bytes()
