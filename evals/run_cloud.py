"""Send the hand-made plans to the cloud runner, four at a time, and save the raw evidence.

Usage: python evals/run_cloud.py NAME [case ...]. A case that already has evidence is not run again.
A broken run is written to errors.json and stays missing. It never counts as a pass.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "src"))
from first_run.executor import GitHubRunner  # noqa: E402

name, only = sys.argv[1], sys.argv[2:]
out = HERE / "results" / name / "evidence"
out.mkdir(parents=True, exist_ok=True)
runner = GitHubRunner(HERE.parent / "runs", wait_seconds=4 * 3600)
errors = {}


def go(f: Path) -> None:
    case, target = f.stem, out / f.name
    if target.exists():
        return
    plan = {"filled": {}, **json.loads(f.read_text(encoding="utf-8"))}
    t0 = time.time()
    try:
        ev = runner.run(plan, f"{name}-{case}"[:60])
        target.write_text(json.dumps(ev, indent=1), encoding="utf-8", newline="\n")
        print(f"{case}: {[(a['machine'], a['failed_step']) for a in ev['attempts']]} {time.time() - t0:.0f}s", flush=True)
    except Exception as e:
        errors[case] = f"{type(e).__name__}: {e}"
        print(f"{case}: BROKEN {errors[case]}", flush=True)


files = [f for f in sorted((HERE / "plans").glob("*.json")) if not only or f.stem in only]
with ThreadPoolExecutor(4) as pool:
    list(pool.map(go, files))
(out.parent / "errors.json").write_text(json.dumps(errors, indent=1), encoding="utf-8", newline="\n")
