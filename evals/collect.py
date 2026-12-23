"""Fetch the candidate list described in PROCEDURE.md. Read-only, anonymous, cached."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
CACHE = HERE / "cache"
COMMON = "pushed:>=2026-11-23 archived:false fork:false is:public"
BUCKETS = {
    "py-small": "language:Python stars:20..199",
    "py-mid": "language:Python stars:200..1999",
    "py-large": "language:Python stars:>=2000",
    "js-small": "language:JavaScript stars:20..199",
    "ts-mid": "language:TypeScript stars:200..1999",
    "js-large": "language:JavaScript stars:>=2000",
}
HEADING = re.compile(r"install|set ?up|getting started|quick ?start|development|usage|running|run locally|build", re.I)
COMMAND = re.compile(r"\b(pip3?|pipx|uv|uvx|poetry|conda|npm|npx|pnpm|yarn|bun|make|python3?|node|git clone|curl|wget|cargo|go|apt|brew)\b", re.I)


def get(url: str, name: str) -> str | None:
    path = CACHE / name
    if path.exists():
        return path.read_text(encoding="utf-8")
    req = urllib.request.Request(url, headers={"User-Agent": "docs-eval-set"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")
    return text


def setup_blocks(readme: str) -> bool:
    """Is there a setup heading with a command under it, or under one of its subheadings?"""
    level = 0  # level of the setup heading we are under, 0 for none
    fence = False
    for line in readme.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        head = None if fence else re.match(r"(#{1,6})\s|<h(\d)", line)
        if head:
            n = len(head[1]) if head[1] else int(head[2])
            if not level or n <= level:
                level = n if HEADING.search(line) else 0
        elif level and (fence or line.startswith("    ")) and COMMAND.search(line):
            return True
    return False


def main() -> None:
    rows = []
    for bucket, q in BUCKETS.items():
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
            {"q": f"{q} {COMMON}", "sort": "updated", "order": "desc", "per_page": 30})
        fresh = not (CACHE / "search" / f"{bucket}.json").exists()
        data = json.loads(get(url, f"search/{bucket}.json"))
        if fresh:
            time.sleep(7)
        for rank, r in enumerate(data["items"], 1):
            rows.append({"bucket": bucket, "rank": rank, "repo": r["full_name"], "stars": r["stargazers_count"],
                         "branch": r["default_branch"], "about": (r["description"] or "")[:160]})
    for r in rows:
        name = r["repo"].replace("/", "__")
        text = get(f"https://raw.githubusercontent.com/{r['repo']}/{r['branch']}/README.md", f"readme/{name}.md")
        if text is None:
            r["auto"] = "1: no README.md in the root"
        elif sum(ord(c) > 0x2E7F for c in text) > len(text) * 0.05:
            r["auto"] = "1: not mostly English"
        elif not setup_blocks(text):
            r["auto"] = "2: no setup heading with an install or build command"
        else:
            r["auto"] = "pass"
    (HERE / "candidates.json").write_text(json.dumps(
        {"fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "common": COMMON, "queries": BUCKETS,
         "sort": "updated desc, 30 per bucket", "candidates": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in rows:
        print(r["bucket"], r["rank"], r["repo"], r["stars"], "|", r["auto"], "|", r["about"][:80])


if __name__ == "__main__":
    main()
