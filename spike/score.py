"""Classify saved evidence and compare with the answers fixed before the run."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from first_run.classify import classify  # noqa: E402

here = Path(__file__).parent
truth = json.loads((here / "truth.json").read_text(encoding="utf-8"))
folder = Path(sys.argv[1])
rows = []
for cid, want in truth.items():
    f = folder / f"{cid}.json"
    if not f.exists():
        rows.append((cid, want, None))
        continue
    ev = json.loads(f.read_text(encoding="utf-8"))
    rows.append((cid, want, classify(ev["attempts"], ev["stated_prereqs"])))

print("| Case | Expected | Got | Step (want/got) | Right? | Reason given |\n|---|---|---|---|---|---|")
for cid, want, got in rows:
    if got is None:
        print(f"| {cid} | {want['verdict']} | NO RESULT | | no | |")
        continue
    good = got["verdict"] == want["verdict"] and (want["step"] is None or got["step"] == want["step"])
    print(f"| {cid} | {want['verdict']} | {got['verdict']} | {want['step']}/{got['step']} | "
          f"{'yes' if good else 'NO'} | {got['why']} |")
for name, pick in (("natural", True), ("injected fault", False)):
    c = Counter()
    for _, want, got in rows:
        if want["natural"] is not pick:
            continue
        c["cases"] += 1
        if got is None:
            c["no result"] += 1
            continue
        c["right verdict"] += got["verdict"] == want["verdict"]
        c["missed docs bug"] += want["verdict"] == "docs_wrong" != got["verdict"]
        c["false alarm"] += got["verdict"] == "docs_wrong" != want["verdict"]
        c["said unclear"] += got["verdict"] == "unclear"
    print(f"\n{name}: " + ", ".join(f"{k} {v}" for k, v in c.items()))
