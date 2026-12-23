"""Pin the chosen repos to a commit and cache the file list and the guide at that commit. Anonymous, read-only."""
from __future__ import annotations

import json
import re
import sys

from collect import CACHE, get


def slug(repo: str) -> str:
    return repo.split("/")[1].lower().replace(".", "-").replace("_", "-")


def pin(repo: str, branch: str, extra: list[str]) -> dict:
    name = slug(repo)
    # The commits feed is plain github.com, so it does not use up the API limit.
    feed = get(f"https://github.com/{repo}/commits/{branch}.atom", f"pins/{name}.atom")
    sha = re.search(r"Commit/([0-9a-f]{40})", feed)[1]
    tree = json.loads(get(f"https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1", f"pins/{name}.tree.json"))
    for path in ["README.md", *extra]:
        get(f"https://raw.githubusercontent.com/{repo}/{sha}/{path}", f"pins/{name}/{path}")
    return {"sha": sha, "files": len(tree["tree"]), "truncated": tree["truncated"]}


if __name__ == "__main__":
    # pin.py owner/name branch [more files to cache]
    print(sys.argv[1], pin(sys.argv[1], sys.argv[2], sys.argv[3:]))
