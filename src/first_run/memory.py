"""What was tried in this run and what really happened, so a failed fix is not tried twice."""
from __future__ import annotations


def _key(fix: dict) -> tuple:
    return " ".join(fix["find"].split()), " ".join(fix["replace"].split())


class Memory:
    def __init__(self):
        self.tried: list[dict] = []

    def add(self, fix: dict, result: str, detail: str, guide_after: str = "") -> None:
        """result: refused (our checks said no), failed (it ran and did not work), unclear (the test ran out of time) or worked."""
        self.tried.append({"fix": {k: fix[k] for k in ("find", "replace", "reason")}, "result": result,
                           "detail": detail[:600], "_after": guide_after})

    def seen(self, fix: dict, guide_after: str = "") -> bool:
        # Two different find/replace pairs can still produce the same guide.
        return any(_key(t["fix"]) == _key(fix) or (guide_after and t["_after"] == guide_after) for t in self.tried)

    def public(self) -> list[dict]:
        return [{k: v for k, v in t.items() if not k.startswith("_")} for t in self.tried]

    def for_prompt(self) -> list[dict]:
        return [{"find": t["fix"]["find"], "replace": t["fix"]["replace"], "result": t["result"],
                 "detail": t["detail"]} for t in self.tried]
