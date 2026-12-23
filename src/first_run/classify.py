"""Decide what a failure means, from recorded evidence only. No model is involved.

Verdicts: ok, docs_wrong, sandbox_difference, network, unclear.
The default is unclear. docs_wrong needs a repeat on the same machine and a failure on a different one,
or a command that is missing on the bare machine and that the guide never mentions.
Machines are compared by name, so there can be any number of kinds.
"""
from __future__ import annotations

import re
import shlex

NETWORK_RE = re.compile(
    r"could not resolve (?:host|hostname|proxy|address|'[\w-]+(?:\.[\w-]+)+')|temporary failure in name resolution|name or service not known|"
    r"network is unreachable|connection (timed out|refused|reset)|failed to connect|"
    r"max retries exceeded|newconnectionerror|read timed out|connecttimeout|empty reply|"
    r"getaddrinfo|EAI_AGAIN|(?-i:\bENOTFOUND\b)|ETIMEDOUT|ECONNRESET|temporary failure resolving|"
    r"curl: \((5|6|7|22|28|35|52|56|60)\)|unable to access 'http", re.I)
LOCAL_FILE_RE = re.compile(
    r"no such file or directory|could not open requirements file|missing script|"
    r"can't open file|cannot find module|enoent.*package\.json|no rule to make target|"
    r"does not appear to be a python project|command \"?[\w:.-]+\"? not found|no module named", re.I)
NOT_FOUND_RE = re.compile(r"([\w.+-]+): (?:command )?not found", re.I)
BASE_TOOLS = {"sudo", "apt", "apt-get", "brew", "dnf", "yum", "pacman", "systemctl", "snap", "choco", "winget"}
# `npm install` in a guide already tells the reader which language tools the project uses.
PACKAGE_MANAGERS = {"npm", "npx", "pip", "pip3", "cargo", "go", "conda", "mamba", "micromamba"}
CAPABILITIES = {
    "docker_socket": re.compile(r"docker daemon|docker\.sock|docker api at", re.I),
    "display": re.compile(r"no display|cannot open display|no available video device|couldn't connect to display|\$DISPLAY", re.I),
    "gpu": re.compile(r"no nvidia|nvidia driver|cuda.*(not available|no device)|lib(?:cuda|nvidia)[\w.-]*\.so", re.I),
    "systemd": re.compile(r"not been booted with systemd|failed to connect to bus|systemctl\b.*(?:ENOENT|not found|failed)", re.I),
    "kvm": re.compile(r"/dev/kvm", re.I),
}
# Stock Ubuntu and Debian refuse `pip install` outside a virtual environment. Other Pythons allow it.
PIP_REFUSED_RE = re.compile(r"externally[- ]managed[- ]environment|See PEP 668", re.I)
NO_MEMORY_RE = re.compile(r"heap out of memory|reached heap limit|cannot allocate memory|killed signal terminated|MemoryError", re.I)
BUSY_RE = re.compile(r"too many requests|rate limit(?:ed| exceeded)|\b(?:HTTP|error|code|status)\W{0,3}(?:E?429|E?50[234])\b", re.I)
# What the output says is missing. The guide is only to blame when its own command names that thing.
MISSING_FILES = [re.compile(p, re.I) for p in (
    r"no such file or directory:? (?:open |stat |scandir )?'([^']+)'", r"no such file or directory, \w+ '([^']+)'",
    r"\bcd: ([^\n]+?): no such file or directory", r"([^\s:'\"]+)'?: (?:cannot open: )?no such file or directory",
    r"can't open file '([^']+)'", r"cannot find module '([^']*/[^']*)'")]
MISSING_TARGETS = [re.compile(p, re.I) for p in (
    r"missing script:? \"?([\w:.-]+)", r"command \"([\w:.-]+)\" not found", r"no rule to make target [`']([^']+)'")]
TASKS = re.compile(r"(?:make|just|task|rake|(?:npm|yarn|pnpm|bun)(?!\s+(?:install|i|ci|add)\b))\b")
LOGIN_RE = re.compile(r"could not read (?:username|password)|authentication (?:failed|required)|permission denied|\b40[13]\b|unauthori[sz]ed|forbidden", re.I)
INDEX_RE = r"(?:^|\s)(?:-i|-f|--(?:extra-)?index-url|--index|--registry|--find-links|--repo)[ =]+[\"']?"
LOCAL_ADDRESS_RE = re.compile(r"localhost|127\.0\.0\.1|0\.0\.0\.0|\[?::1\]?", re.I)
STOPPED = {"disk_limit": "The machine ran out of disk.", "output_limit": "The step printed more than we allow.",
           "machine_died": "The machine died during the step."}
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
    if any(NETWORK_RE.search(x) and not LOCAL_ADDRESS_RE.search(x) for x in t.splitlines()) or piped:
        return ("network_text",)
    if LOCAL_FILE_RE.search(t):
        return ("file_missing",)
    return ("other", s["exit_code"])


def _parts(run: str) -> list[list[str]]:
    out = []
    for part in re.split(r"\n|&&|\|\|?|;", run):
        try:
            out.append(shlex.split(part))
        except ValueError:
            out.append(part.split())
    return [p for p in out if p]


def _names_path(word: str, path: str) -> bool:
    """`server.js` in the guide is `/home/x/demo/server.js` in an error, and isn't one inside node_modules."""
    word, path = (re.sub(r"^(?:\./)+", "", x).rstrip("/") for x in (word.removeprefix("~/"), path))
    if not word or any(d in path and d not in word for d in ("node_modules/", "site-packages/")):
        return False
    return path == word or (path.startswith("/") and path.endswith("/" + word))


def _runs(run: str, tool: str) -> bool:
    """Is this program started by the guide's own command, and not by a script behind it?"""
    for words in _parts(re.sub(r"\$\(|`", "\n", run)):
        while words and (words[0] in ("sudo", "env", "time", "exec", "npx", "command") or re.match(r"\w+=", words[0]) or words[0].startswith("-")):
            words = words[1:]
        if words and words[0] == tool:
            return True
    return False


def _own_folder(path: str, run: str, cwd: str) -> bool:
    """Is this package.json the one the step itself reads? One in dist/ or a sub-package is the project's business."""
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    if not folder or not cwd or folder == cwd:
        return True
    moves = [w[-1] for w in _parts(run) if w[0] == "cd" and len(w) > 1] + re.findall(r"(?:--prefix|--cwd|--dir|-C)[ =](\S+)", run)
    return any(folder.endswith("/" + m.strip("./")) for m in moves if m.strip("./"))


def _guide_names_it(step: dict, cwd: str = "") -> bool:
    """Does the guide's own command name the thing that is missing? A file some script wanted is another matter."""
    text, run = _text(step), step["run"]
    if re.search(r"npm (?:error|err!) (?:workspace|in workspace)", text, re.I) and not re.search(r"\s(?:-w|--workspace)\b", run):
        return False
    text = "\n".join(x for x in text.splitlines() if not re.match(r"make\[\d+\]:", x))  # a make that make started
    wanted = re.findall(r"open '([^']*package\.json)'", text) or re.findall(r"enoent.*?([^\s']*package\.json)", text, re.I)
    if wanted and all("node_modules/" not in w and _own_folder(w, run, cwd) for w in wanted) and re.search(r"\b(?:npm|npx|yarn|pnpm|bun)\b", run):
        return True
    if re.search(r"does not appear to be a python project", text, re.I) and re.search(r"\bpip3? install\b", run):
        return True
    module = re.search(r"no module named ['\"]?([\w-]+)", text, re.I)
    if module and re.search(rf"\bpython[\d.]* -m {re.escape(module[1])}\b", run) and module[1] not in ("pip", "venv", "ensurepip"):
        return True
    targets = {m for rx in MISSING_TARGETS for m in rx.findall(text)}
    files = {m for rx in MISSING_FILES for m in rx.findall(text)}
    for words in _parts(run):
        # `make build` names a target called build, which is not a file called build.
        if TASKS.match(words[1] if words[0] == "sudo" and len(words) > 1 else words[0] + " " + " ".join(words[1:2])):
            if targets & set(words[1:]):
                return True
            continue
        names = [w.split("=", 1)[-1] if w.startswith("--") else re.sub(r"^-r(?=.)", "", w) for w in words]
        if any(_names_path(n, f) for n in names for f in files):
            return True
    return False


def _canaries_up(p: dict) -> int:
    return sum(c["curl_exit"] == 0 and c["http"] < 500 for c in p["canaries"])


def _target_state(a: dict) -> str:
    """dead: an address the guide itself gives is wrong. unreachable: could be an outage. alive / none.

    An address that only shows up in the output is never called dead, since the guide did not send anyone there.
    """
    p, run = a["probes"], a["steps"][a["failed_step"]]["run"]
    states = []
    # `git+https://host/repo.git@main` is not a web address. Early recordings probed it as one.
    rounds = [[t for t in rnd if not re.search(r"git\+" + re.escape(t["url"]), run) or not re.search(r"@[^/]*$|#", t["url"])]
              for rnd in p["targets"]]
    for rnd in rounds:
        for t in rnd:
            # The first recorded runs have no source.
            ours = t["source"] == "guide" if t.get("source") else t["url"] in run
            # A package index may answer 404 at its root and still work.
            ours = ours and not re.search(INDEX_RE + re.escape(t["url"]), run)
            if ours and (t["curl_exit"] in (6, 60) or t["http"] in (404, 410)):
                states.append("dead")
            elif t["curl_exit"] != 0 or t["http"] >= 500:
                states.append("unreachable")
            else:
                states.append("alive")
    if not states:
        return "none"
    # A mixed answer between the two rounds is not proof of a dead link.
    n = len(rounds[0])
    if any(all(states[r * n + i] == "dead" for r in range(len(rounds))) for i in range(n)):
        return "dead"
    return "unreachable" if "unreachable" in states or "dead" in states else "alive"


def _missing_tool(attempts: list[dict], tool: str, step: int, stated_prereqs: list[str]) -> tuple[str, str]:
    """A command that is not there. Did the guide tell the reader to have it, and which machines lack it?"""
    if tool in BASE_TOOLS | PACKAGE_MANAGERS or tool in stated_prereqs:
        return "sandbox_difference", f"The guide expects {tool} to be there already. Our machine lacks it."
    if not any(_runs(a["steps"][step]["run"], tool) for a in attempts if a["failed_step"] == step):
        return "unclear", f"Something behind this step needs {tool}, which our machines lack. The guide's own command doesn't name it."
    lack = sorted({a["machine"] for a in attempts if a["failed_step"] == step and _kind(a) == ("command_missing", tool)})
    have = sorted({a["machine"] for a in attempts} - set(lack))
    if len(lack) >= 2:
        return "docs_wrong", f"The guide uses {tool} without saying to install it. It is missing on {len(lack)} kinds of clean machine."
    if have:
        return "unclear", (f"The guide never mentions {tool}. Machine {lack[0]} lacks it and machine {', '.join(have)} got past this step, "
                           "so this may be a gap in the guide or a bare machine.")
    return "unclear", f"{tool} is missing, but only one kind of machine was tried."


def _one_odd_machine(attempts: list[dict], bad: dict, stated_prereqs: list[str]) -> dict:
    """The guide passed every time on two kinds of machine. One attempt on a third kind did not."""
    step, kind, m = bad["failed_step"], _kind(bad), bad["machine"]
    notes = bad["steps"][step].get("notes", [])
    ours = (kind[0] in ("timeout", "network_text") or any(n.split(":")[0] in {*STOPPED, "not_started"} for n in notes)
            or "oom_killed" in bad["probes"]["machine_has"]
            or PIP_REFUSED_RE.search(_text(bad["steps"][step]))
            or (kind[0] == "command_missing" and (kind[1] in BASE_TOOLS | PACKAGE_MANAGERS or kind[1] in stated_prereqs))
            or any(rx.search(_text(bad["steps"][step])) and c not in bad["probes"]["machine_has"] for c, rx in CAPABILITIES.items()))
    if ours:
        return {"verdict": "ok", "step": None, "why": f"Every step passed on two kinds of clean machine. Machine {m} "
                                                      f"stopped at step {step + 1} for a reason of its own."}
    if kind[0] == "command_missing" and bad is attempts[-1] and _runs(bad["steps"][step]["run"], kind[1]):
        # The barest machine goes last. It holds what the guide asks for and little else.
        return {"verdict": "docs_wrong", "step": step, "why": f"The guide uses {kind[1]} without saying to install it. "
                                                              f"Our other machines had it already. Bare machine {m} did not."}
    return {"verdict": "unclear", "step": step, "why": f"It passed on two kinds of machine and failed once on machine {m}."}


def classify(attempts: list[dict], stated_prereqs: list[str]) -> dict:
    # A tool the guide does ask for, but that we could not put on the bare machine, is our gap.
    stated_prereqs = [*stated_prereqs, *(t for a in attempts for t in a.get("prereqs_not_installed", []))]
    failing = [a for a in attempts if a["failed_step"] is not None]
    if not failing:
        return {"verdict": "ok", "step": None, "why": "Every step passed on a clean machine."}
    first = failing[0]
    step = first["failed_step"]

    def say(verdict: str, why: str) -> dict:
        return {"verdict": verdict, "step": step, "why": why}

    same = [a for a in attempts if a is not first and a["machine"] == first["machine"]]
    others = [a for a in attempts if a["machine"] != first["machine"]]
    kind, probes = _kind(first), first["probes"]
    if len(failing) == 1 and not same and len({a["machine"] for a in others}) >= 2:
        return _one_odd_machine(attempts, first, stated_prereqs)
    if not others or (not same and kind[0] != "command_missing"):
        return say("unclear", "Not enough attempts to separate the causes.")

    def got_past(a: dict) -> bool:
        return a["failed_step"] is None or a["failed_step"] > step

    # 1. Limits we set ourselves.
    if any(a["probes"] and "oom_killed" in a["probes"]["machine_has"] for a in attempts):
        return say("sandbox_difference", "The machine ran out of the memory we gave it.")
    if hit := next((n for n in first["steps"][step].get("notes", []) if n in STOPPED), None):
        return say("sandbox_difference" if hit == "disk_limit" else "unclear", STOPPED[hit])
    if "no space left on device" in _text(first["steps"][step]).lower():
        return say("sandbox_difference", "The machine ran out of disk.")
    if kind[0] == "timeout":
        return say("unclear", "The step hit our time limit, so we don't know if it would have finished.")

    # 2. Same machine, same command, clean restart: did it just work the second time?
    if any(map(got_past, same)):
        if kind[0] == "network_text":
            return say("network", "Failed with a network error, then passed from a clean restart.")
        return say("unclear", "Failed once and passed once on identical machines.")
    if any(a["failed_step"] != step or _kind(a) != kind for a in same):
        return say("unclear", "The two identical runs failed in different ways.")

    # 3. Things a container never has. Needs the error text and a check that it is absent.
    for cap, rx in CAPABILITIES.items():
        if rx.search(_text(first["steps"][step])) and cap not in probes["machine_has"]:
            return say("sandbox_difference", f"Needs {cap}, which our sandbox does not have.")

    # 4. A missing command: did the guide tell the reader to have it?
    if kind[0] == "command_missing":
        return say(*_missing_tool(attempts, kind[1], step, stated_prereqs))

    # 5. Network trouble, or a wrong address?
    if kind[0] == "network_text":
        if _canaries_up(probes) <= len(probes["canaries"]) // 2:
            return say("network", "Well-known sites were unreachable from the same machine at that moment.")
        if any(map(got_past, others)):
            return say("network", "Another machine got through.")
        states = {_target_state(a) for a in attempts if a["failed_step"] == step}
        if states == {"dead"} and LOGIN_RE.search(_text(first["steps"][step])):
            return say("unclear", "The address in the guide doesn't open without signing in. It may be private, or gone.")
        if states == {"dead"}:
            return say("docs_wrong", "The address in the guide is dead on every try while other sites work.")
        if "unreachable" in states:
            return say("network", "One needed site did not answer. That could be an outage.")
        return say("unclear", "Network-looking error, but every address we checked was fine.")

    # 6. The same local error on two different machines, once other causes are out of the way.
    if any(map(got_past, others)):
        return say("sandbox_difference", "Passed on another kind of machine, so it depends on the setup.")
    here = [a for a in attempts if a["failed_step"] == step]
    if any(NO_MEMORY_RE.search(_text(a["steps"][step])) for a in here):
        return say("sandbox_difference", "The output says it ran out of memory.")
    if any(BUSY_RE.search(_text(a["steps"][step])) for a in here):
        return say("network", "A site it needed was busy or refused to answer.")
    named = all(_guide_names_it(a["steps"][step], a["probes"].get("listing", "").split("\n")[0].strip()) for a in here)
    # `cd services` fails the same way with or without a network. A command with an address in it may not.
    local = kind[0] == "file_missing" and named and not re.search(r"https?://", here[0]["steps"][step]["run"])
    if not local and any(_canaries_up(a["probes"]) <= len(a["probes"]["canaries"]) // 2 for a in here):
        return say("network", "Well-known sites were unreachable at that moment, so we can't judge the guide.")
    if not local and any(_target_state(a) == "unreachable" for a in here):
        return say("network", "One needed site did not answer. That could be an outage.")
    if kind[0] == "file_missing" and all(a["failed_step"] == step and _kind(a) == kind for a in others):
        if not named:
            return say("unclear", "A file is missing on every machine, but the guide's command doesn't name it. It could be a bug in the project.")
        return say("docs_wrong", "The guide points at something that is not there, on every machine we tried.")
    if all(a["failed_step"] == step and _target_state(a) == "dead" for a in attempts):
        if any(LOGIN_RE.search(_text(a["steps"][step])) for a in here):
            return say("unclear", "The address in the guide doesn't open without signing in. It may be private, or gone.")
        # `curl dead-link | sh` without -f feeds a 404 page to the shell, so no network text appears.
        return say("docs_wrong", "The address in the guide is dead on every try while other sites work.")
    return say("unclear", "It fails, but the evidence does not show the guide is to blame.")
