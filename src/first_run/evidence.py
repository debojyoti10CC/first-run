"""Check what came back from the throwaway machine, and check every claim against it.

Evidence is untrusted. Anything with a wrong shape is refused, and nothing here asks a model.
"""
from __future__ import annotations

import json
import re

MAX_BYTES = 3_000_000
MAX_TEXT = 8_000
MAX_ATTEMPTS = 9
MIN_QUOTE = 8


# Words a claim may use freely. Anything else has to be in the command or its output.
PLAIN = set("""a an and are as at be because been but by can cannot could did didn't do does doesn't don't due during each error
errors even every exist existing exists exit exited code codes fail failed failing fails failure file files folder folders directory
command commands executable binary for found from gave give guide had has have here if in indicates install installed installing
into is isn't it its line machine machines means message missing no nor not of on one or output package packages path points
present program project readme referenced refers repo repository required requires returned returning run running runs says
shell shows since so step steps stopped system that the their them then there therefore this to tool tools tried tries trying
unable unavailable up used uses using was wasn't were when where which while with within without absent available clean
calls causing cause wrong incorrect nonexistent contain contains enter into working change changing changed ended ran time b c environment expected following get same script setup status""".split())


GOES_WELL = re.compile(r"\bwithout (?:an? |any )?(?:errors?|fail\w*)|\bno (?:errors?|fail\w*)\b|\b(?:not|n['\u2019]t|never) fail|\bsucce(?:ss|ed)|\bpassed\b|"
                       r"\b(?:exit code|exited with) 0\b|\bnot (?:at fault|to blame|missing|wrong)\b", re.I)


class BadEvidence(ValueError):
    pass


def step_ok(r: dict) -> bool:
    # 141 is SIGPIPE, which `yes | cmd` causes normally.
    status = r.get("http_status")
    if status is not None and not 200 <= status < 500:  # a server that only answers with an error page
        return False
    return r["exit_code"] == 0 and not r["timed_out"] and all(c in (0, 141) for c in r["pipe_codes"][:-1])


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise BadEvidence(f"The evidence is malformed: {what}.")


def _int(v, low=-1, high=2**31) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and low <= v <= high


def _text(v, limit=MAX_TEXT) -> bool:
    if not isinstance(v, str) or len(v) > limit:
        return False
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:  # half a character, which can't be saved
        return False
    return True


def _list(v, limit) -> bool:
    return isinstance(v, list) and len(v) <= limit


def _probe(p) -> dict:
    _need(isinstance(p, dict) and _text(p.get("url"), 2000) and _int(p.get("http")) and _int(p.get("curl_exit")),
          "a probe")
    _need(p.get("source") in (None, "guide", "output"), "a probe's source")
    return {k: p[k] for k in ("url", "http", "curl_exit")} | ({"source": p["source"]} if p.get("source") else {})


def _probes(p) -> dict:
    _need(isinstance(p, dict), "probes")
    _need(_list(p.get("canaries"), 20) and len(p["canaries"]) > 0, "canaries")
    _need(_list(p.get("targets"), 5) and len(p["targets"]) > 0 and all(_list(t, 20) for t in p["targets"])
          and len({len(t) for t in p["targets"]}) == 1, "targets")
    _need(_list(p.get("machine_has"), 50) and all(_text(x, 100) for x in p["machine_has"]), "machine_has")
    _need(_text(p.get("first_word"), 1000) and _text(p.get("listing")), "listing")
    return {"canaries": [_probe(c) for c in p["canaries"]], "targets": [[_probe(c) for c in t] for t in p["targets"]],
            "machine_has": p["machine_has"], "first_word": p["first_word"], "listing": p["listing"]}


def _step(r, run: str) -> dict:
    _need(isinstance(r, dict), "a step")
    _need(r.get("run") == run, "a step ran something that is not in the plan")
    _need(r.get("exit_code") is None or _int(r["exit_code"], -255, 2**32), "exit_code")
    _need(isinstance(r.get("timed_out"), bool), "timed_out")
    s = r.get("seconds")
    _need(isinstance(s, (int, float)) and not isinstance(s, bool) and 0 <= s < 1e6, "seconds")
    _need(_text(r.get("stdout")) and _text(r.get("stderr")), "output text")
    _need(_list(r.get("pipe_codes"), 50) and all(_int(c, 0, 255) for c in r["pipe_codes"]), "pipe_codes")
    _need(r.get("http_status") is None or _int(r["http_status"], 0, 999), "http_status")
    _need(_list(r.get("notes", []), 20) and all(_text(n, 200) for n in r.get("notes", [])), "notes")
    return {k: r[k] for k in ("run", "exit_code", "timed_out", "seconds", "stdout", "stderr", "pipe_codes",
                              "http_status", "notes") if k in r}


def _attempt(a, plan: dict) -> dict:
    _need(isinstance(a, dict), "an attempt")
    _need(isinstance(a.get("machine"), str) and re.fullmatch(r"[a-z][a-z0-9-]{0,15}", a["machine"]), "machine")
    _need(_list(a.get("steps"), len(plan["steps"])) and len(a["steps"]) > 0, "steps")
    steps = [_step(r, p["run"]) for r, p in zip(a["steps"], plan["steps"])]
    at = a.get("failed_step")
    if at is None:
        _need(len(steps) == len(plan["steps"]) and all(map(step_ok, steps)), "says it passed but a step did not")
        probes = None
    else:
        _need(_int(at, 0) and at == len(steps) - 1, "failed_step is not the last step")
        _need(all(map(step_ok, steps[:-1])), "an earlier step failed")
        probes = _probes(a.get("probes"))
    commits = a.get("commits", [])
    _need(_list(commits, 10) and all(isinstance(c, str) and re.fullmatch(r"[0-9a-f]{40,64}", c) for c in commits),
          "commits")
    lacking = a.get("prereqs_not_installed", [])
    _need(_list(lacking, 30) and all(_text(x, 100) for x in lacking), "prereqs_not_installed")
    return {"machine": a["machine"], "steps": steps, "failed_step": at, "probes": probes, "commits": commits,
            **({"prereqs_not_installed": lacking} if lacking else {})}


def _no_constant(_):
    raise ValueError


def check_evidence(raw: bytes, plan: dict, run_id: str) -> dict:
    _need(len(raw) <= MAX_BYTES, "it is too large")
    try:
        ev = json.loads(raw.decode("utf-8"), parse_constant=_no_constant)
    except (ValueError, RecursionError):
        raise BadEvidence("The evidence is not valid JSON.") from None
    _need(isinstance(ev, dict), "not an object")
    _need(ev.get("run_id") == run_id and ev.get("repo") == plan["repo"], "it belongs to another run")
    _need(_list(ev.get("attempts"), MAX_ATTEMPTS) and len(ev["attempts"]) > 0, "attempts")
    # stated_prereqs comes from our own plan, never from the machine.
    return {"run_id": run_id, "repo": plan["repo"], "stated_prereqs": plan["stated_prereqs"],
            "attempts": [_attempt(a, plan) for a in ev["attempts"]]}


def proof(evidence: dict, upto: int, failed_on: set[str]) -> tuple[bool, str]:
    """Did every step up to and including `upto` pass from clean, on every machine that failed before,
    and on two kinds of machine at least? One failed attempt is enough to say no for that kind."""
    good, bad = set(), {}
    for a in evidence["attempts"]:
        stale = any(n.startswith("answered_before_start") for s in a["steps"][:upto + 1] for n in s.get("notes", []))
        if not stale and len(a["steps"]) > upto and all(map(step_ok, a["steps"][:upto + 1])) and a["failed_step"] not in range(upto + 1):
            good.add(a["machine"])
        else:
            bad.setdefault(a["machine"], len(a["steps"]))
    good -= set(bad)
    if missing := sorted(failed_on - good):
        m = missing[0]
        return False, f"Step {bad[m]} still failed on machine {m}." if m in bad else f"The fix was never tried on machine {m}."
    if len(good) < 2:
        return False, "It passed on one kind of machine, but proof needs two."
    why = f"Every step up to the fixed one passed from clean on machines {', '.join(sorted(good))}."
    return True, why + "".join(f" Machine {m} stopped at step {n}." for m, n in sorted(bad.items()))


def claim_problem(claim: dict, rounds: list[dict]) -> str | None:
    e = claim["evidence"]
    if min(e["round"], e["attempt"], e["step"]) < 0:
        return "it points at nothing"
    try:
        step = rounds[e["round"]]["evidence"]["attempts"][e["attempt"]]["steps"][e["step"]]
    except (IndexError, TypeError, KeyError):
        return "it points at a step that never ran"
    quote = e["quote"]
    if len(quote.strip()) < MIN_QUOTE:
        return "the quote is too short to prove anything"
    if quote not in step["stdout"] and quote not in step["stderr"]:
        return "the quote is not in that step's output"
    if e["exit_code"] != step["exit_code"]:
        return "the exit code does not match"
    text = claim["text"]
    if not step_ok(step) and GOES_WELL.search(text):
        return "it says a failed step went well"
    for thing in re.findall(r"\b(?:no|lacks? an?|without an?) (shell|system|network|machine|terminal|environment|script)\b", text.lower()):
        if thing not in (step["stdout"] + step["stderr"]).lower():
            return f"it says there is no {thing}, which the output never mentions"
    names = re.findall(r"`([^`]+)`", text) + re.findall(r"(?<!\w)['\"\u2018\u201c]([^'\"\u2019\u201d\n]+)['\"\u2019\u201d](?!\w)", text)
    for option in re.findall(r"(?<![\w-])--[a-z][\w-]*", text):
        if option not in step["stdout"] and option not in step["stderr"]:
            return f"it blames {option[:60]!r}, which the output never mentions"
    shown = (step["run"] + "\n" + step["stdout"] + "\n" + step["stderr"]).lower() + (" ran out of time" if step.get("timed_out") else "")
    for word in re.findall(r"[^\W_][\w.'\u2019/+-]*", text.lower()):
        word = word.replace("\u2019", "'").strip(".'/+-").removesuffix("'s")
        if word not in PLAIN and not (word.isdigit() and int(word) in (e["step"] + 1, e["exit_code"])) and word not in shown:
            return f"it says {word[:60]!r}, which that step never showed"
    for named in names:
        if named not in step["run"] and named not in step["stdout"] and named not in step["stderr"]:
            return f"it names {named[:60]!r}, which that step never showed"
    return None


def keep_true(claims: list[dict], rounds: list[dict]) -> tuple[list[dict], list[str]]:
    kept, dropped = [], []
    for c in claims:
        why = claim_problem(c, rounds)
        if why:
            dropped.append(f"Dropped a claim because {why}.")
        elif c not in kept:
            kept.append(c)
    return kept, dropped


def failure_claims(rounds: list[dict], number: int) -> list[dict]:
    """Written by code: what failed, on each attempt, with its own last line of output."""
    out = []
    for i, a in enumerate(rounds[number]["evidence"]["attempts"]):
        at = a["failed_step"]
        if at is None:
            continue
        s = a["steps"][at]
        lines = [x for x in (s["stderr"] + "\n" + s["stdout"]).splitlines() if len(x.strip()) >= MIN_QUOTE]
        if lines:
            quote = next((x for x in lines if re.search(r"error|no such|not found|fail|fatal", x, re.I)), lines[-1])
            code = " and ran out of time" if s["timed_out"] else "" if s["exit_code"] is None else f" and ended with exit code {s['exit_code']}"
            out.append({"text": f"On machine {a['machine']}, step {at + 1} failed{code}.",
                        "evidence": {"round": number, "attempt": i, "step": at, "quote": quote[:400],
                                     "exit_code": s["exit_code"]}})
    return out
