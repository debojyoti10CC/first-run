"""Decide what a failure means, from recorded evidence only. No model is involved.

Verdicts: ok, docs_wrong, sandbox_difference, network, unclear.
The default is unclear. docs_wrong needs a repeat on two different machines.
"""
from __future__ import annotations

import re

NETWORK_RE = re.compile(
    r"could not resolve|temporary failure in name resolution|name or service not known|"
    r"network is unreachable|connection (timed out|refused|reset)|failed to connect|"
    r"max retries exceeded|newconnectionerror|read timed out|connecttimeout|empty reply|"
    r"getaddrinfo|EAI_AGAIN|ENOTFOUND|ETIMEDOUT|ECONNRESET|temporary failure resolving|"
    r"curl: \((5|6|7|22|28|35|52|56|60)\)|unable to access 'http", re.I)
LOCAL_FILE_RE = re.compile(
    r"no such file or directory|could not open requirements file|missing script|"
    r"can't open file|cannot find module|enoent.*package\.json|no rule to make target|"
    r"does not appear to be a python project", re.I)
NOT_FOUND_RE = re.compile(r"([\w.+-]+): (?:command )?not found", re.I)
BASE_TOOLS = {"sudo", "apt", "apt-get", "brew", "dnf", "yum", "pacman", "systemctl", "snap", "choco", "winget"}
CAPABILITIES = {
    "docker_socket": re.compile(r"docker daemon|docker\.sock|docker api at", re.I),
    "display": re.compile(r"no display|cannot open display|no available video device|couldn't connect to display|\$DISPLAY", re.I),
    "gpu": re.compile(r"no nvidia|nvidia driver|cuda.*(not available|no device)", re.I),
    "systemd": re.compile(r"not been booted with systemd|failed to connect to bus", re.I),
    "kvm": re.compile(r"/dev/kvm", re.I),
}
CURL_NET = {5, 6, 7, 22, 28, 35, 52, 56, 60}


def _text(step: dict) -> str:
    return step["stdout"] + "\n" + step["stderr"]


def _kind(a: dict) -> tuple:
    """What sort of failure the output shows, plus the detail that must match across machines."""
    s = a["steps"][a["failed_step"]]
    t = _text(s)
    if s["timed_out"]:
        return ("timeout",)
    m = NOT_FOUND_RE.search(t)
    if m and (s["exit_code"] == 127 or 127 in s["pipe_codes"]):
        return ("command_missing", m.group(1))
    piped = any(c in CURL_NET for c in s["pipe_codes"][:-1]) and "curl" in s["run"]
    if NETWORK_RE.search(t) or piped:
        return ("network_text",)
    if LOCAL_FILE_RE.search(t):
        return ("file_missing",)
    return ("other", s["exit_code"])


def _canaries_up(p: dict) -> int:
    return sum(c["curl_exit"] == 0 and c["http"] < 500 for c in p["canaries"])


def _target_state(p: dict) -> str:
    """dead: the address itself is wrong. unreachable: could be an outage. alive / none."""
    states = []
    for rnd in p["targets"]:
        for t in rnd:
            if t["curl_exit"] in (6, 60) or t["http"] in (404, 410):
                states.append("dead")
            elif t["curl_exit"] != 0 or t["http"] >= 500:
                states.append("unreachable")
            else:
                states.append("alive")
    if not states:
        return "none"
    # A mixed answer between the two rounds is not proof of a dead link.
    n = len(p["targets"][0])
    if any(all(states[r * n + i] == "dead" for r in range(len(p["targets"]))) for i in range(n)):
        return "dead"
    return "unreachable" if "unreachable" in states or "dead" in states else "alive"


def classify(attempts: list[dict], stated_prereqs: list[str]) -> dict:
    first = attempts[0]
    if first["failed_step"] is None:
        return {"verdict": "ok", "step": None, "why": "Every step passed on a clean machine."}
    step = first["failed_step"]

    def say(verdict: str, why: str) -> dict:
        return {"verdict": verdict, "step": step, "why": why}

    if len(attempts) < 3:
        return say("unclear", "Not enough attempts to separate the causes.")
    retry, other = attempts[1], attempts[2]
    kind, probes = _kind(first), first["probes"]

    def got_past(a: dict) -> bool:
        return a["failed_step"] is None or a["failed_step"] > step

    # 1. Limits we set ourselves.
    if any(a["probes"] and "oom_killed" in a["probes"]["machine_has"] for a in attempts):
        return say("sandbox_difference", "The machine ran out of the memory we gave it.")
    if "no space left on device" in _text(first["steps"][step]).lower():
        return say("sandbox_difference", "The machine ran out of disk.")
    if kind[0] == "timeout":
        return say("unclear", "The step hit our time limit, so we don't know if it would have finished.")

    # 2. Same machine, same command, clean restart: did it just work the second time?
    if got_past(retry):
        if kind[0] == "network_text":
            return say("network", "Failed with a network error, then passed from a clean restart.")
        return say("unclear", "Failed once and passed once on identical machines.")
    if retry["failed_step"] != step or _kind(retry) != kind:
        return say("unclear", "The two identical runs failed in different ways.")

    # 3. Things a container never has. Needs the error text and a check that it is absent.
    for cap, rx in CAPABILITIES.items():
        if rx.search(_text(first["steps"][step])) and cap not in probes["machine_has"]:
            return say("sandbox_difference", f"Needs {cap}, which our sandbox does not have.")

    # 4. A missing command: did the guide tell the reader to have it?
    if kind[0] == "command_missing":
        tool = kind[1]
        if tool in BASE_TOOLS or tool in stated_prereqs:
            return say("sandbox_difference", f"The guide expects {tool} to be there already. Our machine lacks it.")
        if got_past(other):
            return say("sandbox_difference", f"{tool} exists on one clean machine and not the other.")
        return say("docs_wrong", f"The guide uses {tool} without saying to install it.")

    # 5. Network trouble, or a wrong address?
    if kind[0] == "network_text":
        if _canaries_up(probes) <= len(probes["canaries"]) // 2:
            return say("network", "Well-known sites were unreachable from the same machine at that moment.")
        if got_past(other):
            return say("network", "The other machine got through.")
        states = {_target_state(a["probes"]) for a in attempts if a["failed_step"] == step}
        if states == {"dead"}:
            return say("docs_wrong", "The address in the guide is dead on every try while other sites work.")
        if "unreachable" in states:
            return say("network", "One needed site did not answer. That could be an outage.")
        return say("unclear", "Network-looking error, but every address we checked was fine.")

    # 6. The same local error on two different machines.
    if got_past(other):
        return say("sandbox_difference", "Passed on the second machine, so it depends on the setup.")
    if kind[0] == "file_missing" and other["failed_step"] == step and _kind(other) == kind:
        return say("docs_wrong", "The guide points at something that is not in the repo, on two machines.")
    if all(a["failed_step"] == step and _target_state(a["probes"]) == "dead" for a in attempts):
        # `curl dead-link | sh` without -f feeds a 404 page to the shell, so no network text appears.
        return say("docs_wrong", "The address in the guide is dead on every try while other sites work.")
    return say("unclear", "It fails, but the evidence does not show the guide is to blame.")
