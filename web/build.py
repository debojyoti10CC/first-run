"""Build the static site from recorded runs. Standard library only.

    python web/build.py 20261224-101500-ab12 [more run ids]

Reads runs/<id>/report.json and writes web/dist. With no ids, the site says that there are no runs yet.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).parent
SITE_FILES = {"index.html", "style.css", "app.js", "icon.svg", "_headers"}
KEYS = ("id", "repo", "sha", "guide", "started", "finished", "model", "verdict", "plan", "rounds", "fix", "proven",
        "approval", "claims", "usage", "tried", "ignored_text", "notes", "test_data")
SUMMARY = ("id", "repo", "guide", "started", "verdict", "proven", "test_data")
VERDICTS = {"ok", "docs_wrong", "sandbox_difference", "network", "unclear"}
MAX_BYTES = 10_000_000
SECRET_RE = re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|sk-[A-Za-z0-9_-]{20,}|AIza[\w-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY"
                       r"|gsk_\w{16,}|hf_[A-Za-z0-9]{20,}|npm_[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16}")


def read_report(runs: Path, run_id: str, test_data: bool = False) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9-]{1,80}", run_id):
        raise ValueError(f"{run_id!r} is not a run id")
    path = runs / run_id / "report.json"
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{run_id}: the report is too large")
    text = path.read_text(encoding="utf-8")
    if SECRET_RE.search(text):
        raise ValueError(f"{run_id}: the report holds something that looks like a key. Look at it before publishing")
    r = json.loads(text)
    if not isinstance(r, dict) or r.get("id") != run_id or not isinstance(r.get("rounds"), list) \
            or not isinstance(r.get("verdict"), dict) or r["verdict"].get("verdict") not in VERDICTS:
        raise ValueError(f"{run_id}: this is not a report")
    if not r.get("finished"):
        raise ValueError(f"{run_id}: the run did not finish")
    if r.get("test_data") and not test_data:
        raise ValueError(f"{run_id}: this is test data and must not be published")
    return {k: r[k] for k in KEYS if k in r}


def build(runs: Path, ids: list[str], out: Path, test_data: bool = False) -> None:
    reports = [read_report(runs, i, test_data) for i in dict.fromkeys(ids)]
    if out.exists():
        # Only ever clear a folder that this script made.
        if any(out.iterdir()) and not (out / "data/index.json").exists():
            raise ValueError(f"{out} is not empty and was not built by this script")
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    for name in SITE_FILES:
        shutil.copyfile(HERE / "site" / name, out / name)
    reports.sort(key=lambda r: str(r.get("started")), reverse=True)
    for r in reports:
        (out / "data" / f"{r['id']}.json").write_text(json.dumps(r), encoding="utf-8")
    (out / "data/index.json").write_text(json.dumps({"runs": [{k: r[k] for k in SUMMARY if k in r} for r in reports]}),
                                         encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--runs", type=Path, default=Path("runs"))
    ap.add_argument("--out", type=Path, default=HERE / "dist")
    ap.add_argument("--test-data", action="store_true", help="allow reports marked as test data, for looking at the design")
    a = ap.parse_args()
    try:
        build(a.runs, a.ids, a.out, a.test_data)
    except (OSError, ValueError) as e:
        sys.exit(f"Not built. {e}")
    print(f"Built {a.out} with {len(set(a.ids))} runs.")


if __name__ == "__main__":
    main()
