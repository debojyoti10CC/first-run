"""Follow a plan on a throwaway container and write down what happened.

This only runs commands inside Docker, and refuses to start outside a disposable CI runner.
It records evidence. It never decides what a failure means; classify.py does that.

What this file can vouch for, and what it can't:
- Seen from outside the container: exit code, time limit, output size, HTTP status of a server, memory
  kills, processes left running. Site checks run in a second, untouched container.
- Reported by the container itself: the text it printed, codes inside a pipe, folder, variables, listing,
  commits. A step can lie about these, but only about itself. Treat them as untrusted text.
- Processes left behind by a step can meddle with later steps. We can't prevent that without breaking real
  guides that start a database in the background, so we record them in `notes`.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

NET = "fr-net"
KEEP = 6000                      # characters of output kept per stream
RING = 512 * 1024                # bytes held in memory while a step runs
OUTPUT_LIMIT = 200 * 1024 ** 2   # a step that prints more than this is stopped
DISK_FLOOR = 2 * 1024 ** 3       # stop the step when the runner has less free disk than this
TOTAL_SECONDS = 48 * 60          # for all attempts together, below the job's own time limit
SERVER_WAIT = 120
DNS = ["1.1.1.1", "8.8.8.8"]     # the firewall allows these two and no others
CANARIES = [
    "https://pypi.org/simple/pip/",
    "https://github.com/robots.txt",
    "https://registry.npmjs.org/npm/latest",
    "https://deb.debian.org/debian/README",
]
URL_RE = re.compile(r"https?://[^\s'\"<>|)\\]+")
HOST_RES = [
    re.compile(r"host='([A-Za-z0-9.-]+)'"),
    re.compile(r"[Cc]ould not resolve(?: host)?:? '?([A-Za-z0-9.-]+\.[a-z]{2,})"),
    re.compile(r"[Ff]ailed to connect to ([A-Za-z0-9.-]+\.[a-z]{2,})"),
    re.compile(r"getaddrinfo \w+ ([A-Za-z0-9.-]+\.[a-z]{2,})"),
]
LOCAL_URL_RE = re.compile(r"https?://(?:[^/@]*@)?(?:localhost|127\.|0\.0\.0\.0|\[|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)")
MACHINE_FACTS = {"docker_socket", "display", "kvm", "gpu", "systemd"}

# Everything arrives on stdin and leaves on stdout. No files in the container for a step to tamper with.
# The step runs in this same shell, so `cd`, `source` and shell functions carry over like in a terminal.
WRAPPER = r"""
IFS= read -r -d '' __mark; IFS= read -r -d '' __cwd; IFS= read -r -d '' __state; IFS= read -r -d '' __run
exec < /dev/null
eval "$__state" 2>/dev/null
cd -- "${__cwd:-$HOME}"
unset __state __cwd
__save() {
  local IFS=$' \t\n' __n __d
  for __n in $(compgen -v); do
    case $__n in __*|_|BASH*|IFS|FUNCNAME|GROUPS|DIRSTACK|PIPESTATUS|COMP_*|EPOCH*|RANDOM|SRANDOM|SECONDS|LINENO|HISTCMD|OPTIND) continue;; esac
    __d=$(declare -p "$__n" 2>/dev/null) || continue
    [[ $__d =~ ^declare\ -[a-zA-Z]*r ]] || builtin printf '%s\n' "$__d"
  done
  for __n in $(compgen -A function); do [ "$__n" = __save ] || declare -f "$__n"; done
}
__rc= __ps=()
eval "$__run"
__e=$?
__rc=${__rc:-$__e}
builtin printf '\n%s\0%s\0%s\0%s\0%s\n' "$__mark" "${__ps[*]}" "$PWD" "$(__save)" "$__mark"
builtin exit "$__rc"
"""


def step_script(run: str) -> str:
    return run.rstrip("\n") + '\n__rc=$? __ps=("${PIPESTATUS[@]}")\n'


def with_terminal(run: str, answers: list[str]) -> str:
    """Run a command on a real pseudo-terminal and type the answers slowly, like a person."""
    typed = "; ".join(f"sleep 3; echo {shlex.quote(a)}" for a in answers)
    return f"({typed}; sleep 3) | script -qec {shlex.quote(run)} /dev/null"


def clip(b: bytes) -> str:
    s = b.decode("utf-8", "replace")
    return s if len(s) <= KEEP else s[:1500] + "\n[... cut ...]\n" + s[-(KEEP - 1500):]


def split_trailer(out: bytes, mark: str) -> tuple[bytes, dict | None, int]:
    """Take our end-of-step record out of the output. The last one counts, since ours is written last."""
    m = re.escape(mark.encode())
    found = list(re.finditer(rb"\n" + m + rb"\0([^\0]*)\0([^\0]*)\0([^\0]*)\0" + m + rb"\n", out))
    if not found:
        return out, None, 0
    last = found[-1]
    pipe, cwd, state = (g.decode("utf-8", "replace") for g in last.groups())
    codes = [int(x) for x in pipe.split()[:50] if re.fullmatch(r"[0-9]{1,3}", x)]
    return out[:last.start()] + out[last.end():], {"pipe": codes, "cwd": cwd, "state": state}, len(found)


def disk_low() -> bool:
    if shutil.disk_usage("/").free < DISK_FLOOR:
        return True
    return hasattr(os, "statvfs") and 0 < os.statvfs("/").f_files and os.statvfs("/").f_favail < 20000


def docker(*args: str, timeout: int = 120, check: bool = False) -> str:
    """Host-side docker call. Our own environment is not passed on."""
    p = subprocess.run(["docker", *args], env=docker_env(), stdin=subprocess.DEVNULL, timeout=timeout,
                       check=check, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout


def docker_env() -> dict:
    return {k: os.environ[k] for k in ("PATH", "HOME", "SYSTEMROOT") if k in os.environ}


class Capture(threading.Thread):
    """Reads a stream as it comes and keeps only the start and the end."""

    def __init__(self, pipe):
        super().__init__(daemon=True)
        self.pipe, self.head, self.ring, self.total = pipe, b"", bytearray(), 0
        self.lock = threading.Lock()
        self.start()

    def run(self) -> None:
        while chunk := self.pipe.read1(65536):
            with self.lock:
                self.head += chunk[:max(0, KEEP * 4 - len(self.head))]
                self.ring += chunk
                del self.ring[:-RING]
                self.total += len(chunk)

    def data(self) -> bytes:
        with self.lock:
            if self.total <= len(self.ring):
                return bytes(self.ring)
            return self.head + b"\n[... cut ...]\n" + bytes(self.ring)


class Box:
    """One clean machine. No mounts, no docker socket, none of our environment."""

    def __init__(self, machine: str, fault: dict | None = None, pids: int = 1024, memory: str = "8g"):
        self.name = "fr-" + uuid.uuid4().hex[:10]
        self.machine, self.fault = machine, fault
        self.cwd = self.state = ""
        self.live: list[subprocess.Popen] = []
        extra: list[str] = []
        if fault and fault["type"] == "memory":
            memory = f"{fault['mb']}m"
        if fault and fault["type"] == "blackhole":
            extra += ["--add-host", f"{fault['host']}:192.0.2.1"]
        for d in DNS:
            extra += ["--dns", d]
        self.id = docker(
            "run", "-d", "--init", "--name", self.name, "--network", NET, "--memory", memory, "--memory-swap", memory,
            "--cpus", "2", "--pids-limit", str(pids), "--cap-drop", "NET_RAW", "--cap-drop", "MKNOD",
            "--ulimit", "core=0", "--ulimit", f"fsize={6 * 1024 ** 3}",
            # Writes to PID 1's output would otherwise pile up in a log file on the runner's disk.
            "--log-driver", "none", *extra, f"fr-{machine}", "sleep", "infinity", check=True).strip()
        self.at_start = set(self.processes())

    def exec_argv(self, script: str, args: tuple = ()) -> list[str]:
        return ["docker", "exec", "-i", "-e", "SHELL=/bin/bash", "-e", "USER=newcomer", self.name,
                "/bin/bash", "-c", script, "first-run", *args]

    def execute(self, argv: list[str], timeout: float, feed: bytes = b"", serves: str | None = None) -> dict:
        t0 = time.time()
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=docker_env())
        out, err = Capture(p.stdout), Capture(p.stderr)

        def write():
            try:
                p.stdin.write(feed)
                p.stdin.close()
            except OSError:
                pass
        threading.Thread(target=write, daemon=True).start()

        stop, status, next_check, serving = None, 0, 0.0, False
        while True:
            done = p.poll() is not None
            now = time.time() - t0
            if serves and now >= next_check:
                status = self.http_status(serves) or status
                next_check = now + 1
                # An error page may just mean it is still starting, so keep asking until the time is up.
                if 200 <= status < 500:
                    serving = True
                    break
            if done and not (serves and p.returncode == 0):
                break
            if out.total + err.total > OUTPUT_LIMIT:
                stop = "output_limit"
            elif disk_low():
                stop = "disk_limit"
            elif time.time() - t0 > timeout:
                stop = "time_limit"
            if stop:
                break
            time.sleep(0.1)
        if serving and p.poll() is None:
            self.live.append(p)
        else:
            if p.poll() is None:
                p.kill()
            p.wait()
            out.join(3), err.join(3)
        code = p.returncode if done else (0 if serving else None)
        return {"exit_code": code, "stop": stop, "status": status, "serving": serving,
                "seconds": round(time.time() - t0, 1), "out": out.data(), "err": err.data()}

    def ask(self, script: str, *args: str, timeout: int = 20, feed: str = "") -> str:
        """A question to the container itself. The answer is untrusted text."""
        return clip(self.execute(self.exec_argv(script, args), timeout, feed.encode("utf-8", "replace"))["out"])

    def http_status(self, url: str) -> int:
        """Ask with the runner's own curl from inside the container's network, so the container can't fake it."""
        try:
            pid = docker("inspect", "-f", "{{.State.Pid}}", self.name, timeout=20).strip()
            if not pid.isdigit() or pid == "0":
                return 0
            p = subprocess.run(
                ["sudo", "-n", "nsenter", "-t", pid, "-n", "setpriv", "--reuid=65534", "--regid=65534", "--clear-groups",
                 "curl", "-q", "-g", "-s", "-k", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", url],
                env=docker_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
            return int(p.stdout) if re.fullmatch(r"\d{3}", p.stdout) else 0
        except subprocess.TimeoutExpired:
            return 0

    def processes(self) -> dict[str, str]:
        """Process ids and names as the runner sees them."""
        rows = [line.split(None, 1) for line in docker("top", self.name, "-eo", "pid,comm").splitlines()[1:]]
        return {r[0]: re.sub(r"[^\w.+-]", "?", r[1])[:20] for r in rows if len(r) == 2}

    def running(self) -> bool:
        return docker("inspect", "-f", "{{.State.Running}}", self.name).strip() == "true"

    def memory_kills(self) -> int:
        for f in (f"system.slice/docker-{self.id}.scope", f"docker/{self.id}"):
            try:
                text = Path("/sys/fs/cgroup", f, "memory.events").read_text()
                return int(re.search(r"^oom_kill (\d+)", text, re.M).group(1))
            except (OSError, AttributeError):
                continue
        return 0

    def network(self, on: bool) -> None:
        docker("network", "connect" if on else "disconnect", NET, self.name, check=True)

    def step(self, step: dict, seconds: float | None = None) -> dict:
        run, serves = step["run"], step.get("serves")
        notes: list[str] = []
        if step.get("answers"):
            run = with_terminal(run, step["answers"])
        if serves and self.http_status(serves):
            notes.append("answered_before_start")
        limit = min(step.get("timeout", 420), seconds or 10 ** 9)
        if serves:
            limit = min(limit, SERVER_WAIT)
        mark = "fr-" + uuid.uuid4().hex
        feed = "\0".join([mark, self.cwd, self.state, step_script(run), ""]).encode("utf-8", "replace")
        r = self.execute(self.exec_argv(WRAPPER), limit, feed, serves)
        out, end, count = split_trailer(r["out"], mark)
        if r["stop"]:
            notes.append(r["stop"])
        if r["stop"] == "disk_limit":
            self.close()  # frees the space right away
        elif not self.running():
            notes.append("machine_died")
            r["exit_code"] = None
        else:
            left = sorted({n for pid, n in self.processes().items() if pid not in self.at_start})
            notes += [f"left_running: {n}" for n in left[:10]]
        if end:
            self.cwd, self.state = end["cwd"], end["state"]
            if count > 1:
                notes.append("extra_end_record")
        elif r["exit_code"] is not None and not r["serving"]:
            notes.append("no_end_record")  # the step closed the shell itself, e.g. `exit` or `exec`
        pipe = end["pipe"] if end and r["exit_code"] is not None else []
        if step.get("answers"):
            pipe = pipe[-1:]  # the first stage is our own typing
        text = clip(out)
        rec = {"run": step["run"], "exit_code": r["exit_code"], "timed_out": r["stop"] == "time_limit",
               "seconds": r["seconds"], "stdout": text, "stderr": clip(r["err"]), "pipe_codes": pipe}
        if serves:
            rec["http_status"] = r["status"]
            if r["status"]:
                rec["stdout"] = f"answered {serves} with HTTP {r['status']}\n" + text
                rec["timed_out"] = False
        if notes:
            rec["notes"] = notes
        return rec

    def close(self) -> None:
        for p in self.live:
            p.kill()
        self.live = []
        try:
            docker("rm", "-f", "-v", self.name)
        except subprocess.TimeoutExpired:
            docker("rm", "-f", "-v", self.name)


def probe_targets(step: dict) -> list[dict]:
    """Addresses worth checking. `guide` ones come from the command, `output` ones from what it printed."""
    text = step["stdout"] + "\n" + step["stderr"]
    urls = []
    for m in URL_RE.finditer(step["run"]):
        u = m.group().rstrip(".,;:")
        if step["run"][:m.start()].endswith("git+"):  # pip's `git+https://host/repo.git@branch#egg=x`
            u = re.sub(r"(?:@[^/]*)?(?:#.*)?$", "", u)
        urls.append((u, "guide"))
    for rx in HOST_RES:
        urls += [(f"https://{h}/", "output") for h in rx.findall(text)]
    seen: dict[str, str] = {}
    for u, source in urls:
        if len(u) <= 500 and u not in CANARIES and not LOCAL_URL_RE.match(u):
            seen.setdefault(u, source)
    return [{"url": u, "source": s} for u, s in list(seen.items())[:4]]


def probe_url(box: Box, url: str) -> dict:
    argv = ["docker", "exec", box.name, "curl", "-q", "-g", "-sL", "--proto", "=http,https", "-o", "/dev/null",
            "--connect-timeout", "8", "-m", "15", "-w", "%{http_code}", "--url", url]
    r = box.execute(argv, 25)
    code = r["out"].decode("ascii", "replace").strip()
    return {"url": url, "http": int(code) if re.fullmatch(r"\d{3}", code) else 0,
            "curl_exit": -1 if r["exit_code"] is None else r["exit_code"]}


def probes(box: Box, step: dict, online: bool) -> dict:
    first_word = next((w for w in step["run"].split() if "=" not in w and w != "sudo"), "")
    machine, listing = [], ""
    if box.memory_kills():
        machine.append("oom_killed")
    if box.running():
        found = box.ask('IFS= read -r -d "" s; eval "$s" 2>/dev/null; command -v -- "$1" >/dev/null 2>&1 && echo yes',
                        first_word, feed=box.state + "\0")
        if found.strip() == "yes":
            machine.append("first_word_found")
        listing = box.ask('cd -- "${1:-$HOME}" && pwd && ls -a | head -60', box.cwd)
        docker("pause", box.name)
    # The step may have replaced curl or edited hosts, so ask from an untouched copy of the same machine.
    clean = Box(box.machine, box.fault, memory="512m")
    try:
        if not online:
            clean.network(False)
        facts = clean.ask(
            "test -S /var/run/docker.sock && echo docker_socket; "
            "test -n \"$DISPLAY$WAYLAND_DISPLAY\" && echo display; "
            "test -e /dev/kvm && echo kvm; test -e /dev/nvidiactl && echo gpu; "
            "test -d /run/systemd/system && echo systemd; true").split()
        targets = probe_targets(step)
        rounds = []
        for i in range(2):
            if i and targets:
                time.sleep(8)
            rounds.append([{**probe_url(clean, t["url"]), "source": t["source"]} for t in targets])
        canaries = [probe_url(clean, u) for u in CANARIES]
    finally:
        clean.close()
    return {"canaries": canaries, "targets": rounds, "machine_has": machine + [f for f in facts if f in MACHINE_FACTS],
            "first_word": first_word, "listing": listing}


def failed(r: dict) -> bool:
    if r["exit_code"] != 0:
        return True
    if "http_status" in r and not 200 <= r["http_status"] < 500:
        return True
    # `curl bad-url | sh` exits 0. 141 is SIGPIPE, which `yes | cmd` causes normally.
    return any(c not in (0, 141) for c in r["pipe_codes"][:-1])


def attempt(plan: dict, machine: str, number: int, fault: dict | None, deadline: float) -> dict:
    active = fault if fault and number in fault.get("attempts", [1, 2, 3]) else None
    box = Box(machine, active)
    rec: dict = {"machine": machine, "steps": [], "failed_step": None, "probes": None, "commits": []}
    cut = active is not None and active["type"] == "disconnect"
    online = True
    try:
        for i, step in enumerate(plan["steps"]):
            if cut and i == active["before_step"]:
                box.network(False)
                online = False
            left = deadline - time.time()
            if left < 5:
                r = {"run": step["run"], "exit_code": None, "timed_out": True, "seconds": 0.0, "stdout": "",
                     "stderr": "", "pipe_codes": [], "notes": ["not_started: out of time for the whole run"]}
            else:
                r = box.step(step, left)
            rec["steps"].append(r)
            # Never print guide text here. The CI log treats some strings as commands.
            print(f"  [{machine}{number}] step {i} exit={r['exit_code']} pipe={r['pipe_codes']} {r['seconds']}s", flush=True)
            if failed(r):
                rec["failed_step"] = i
                break
        if box.running():
            found = box.ask("find ~ -maxdepth 4 -name .git -type d 2>/dev/null | head -5 | "
                            "while read -r g; do git -C \"$g/..\" rev-parse HEAD; done", timeout=30)
            rec["commits"] = re.findall(r"^[0-9a-f]{40}$", found, re.M)[:5]
        if rec["failed_step"] is not None:
            if cut and active.get("restore_before_probe"):
                box.network(True)
                online = True
            rec["probes"] = probes(box, rec["steps"][-1], online)
    finally:
        box.close()
    return rec


def wants_bare_machine(attempts: list[dict]) -> bool:
    """Worth a try on the bare machine when the guide passes everywhere, or when a and b disagree."""
    a1, a2, b = (x["failed_step"] for x in attempts[:3])
    return a1 == a2 and (b is None or a1 != b)


def investigate(plan: dict, fault: dict | None = None, full: bool = False) -> list[dict]:
    """attempts[0] and [1] are always machine a, [2] is always b, [3] is always the bare machine c.

    full=False is the risk test's behaviour: stop after one pass, and never use c.
    """
    deadline = time.time() + TOTAL_SECONDS
    done = [attempt(plan, "a", 1, fault, deadline)]
    if done[0]["failed_step"] is None and not full:
        return done
    for machine in ("a", "b"):
        if deadline - time.time() < 30:
            return done
        done.append(attempt(plan, machine, len(done) + 1, fault, deadline))
    if full and wants_bare_machine(done) and deadline - time.time() > 30:
        bare = attempt(plan, "c", 4, fault, deadline)
        missing = prereq_packages(plan["stated_prereqs"])[1]
        if missing:
            bare["prereqs_not_installed"] = missing
        done.append(bare)
    return done


# What a stated prerequisite means as Ubuntu packages. A plus marks a tool already in the image, current version.
# Names not listed here are reported, never guessed.
PACKAGES = {
    "git": "git", "curl": "curl", "wget": "wget", "sudo": "sudo", "unzip": "unzip", "make": "make", "cmake": "cmake",
    "gcc": "build-essential", "g++": "build-essential", "build-essential": "build-essential", "jq": "jq",
    "python": "python3 python3-pip python3-venv python-is-python3", "python3": "python3 python3-pip python3-venv",
    "pip": "python3-pip", "pip3": "python3-pip", "venv": "python3-venv", "pipx": "pipx",
    "node": "+node", "nodejs": "+node", "node.js": "+node", "npm": "+node",
    "go": "golang-go", "golang": "golang-go", "rust": "+rust build-essential", "cargo": "+rust build-essential", "rustc": "+rust build-essential",
    "java": "default-jdk-headless", "jdk": "default-jdk-headless", "maven": "maven", "ruby": "ruby-full",
    "php": "php-cli", "composer": "composer", "uv": "+uv", "corepack": "+node", "rustup": "+rust build-essential", "sqlite": "sqlite3", "sqlite3": "sqlite3", "ffmpeg": "ffmpeg",
}


def prereq_packages(stated: list[str]) -> tuple[list[str], list[str]]:
    packages, unknown = set(), []
    for name in stated:
        # "Python 3.11+" and "node >= 20" name the tool first. The version is not honoured.
        key = re.split(r"\s|[<>=~^@(]", name.strip().lower())[0]
        if key in PACKAGES:
            packages.update(PACKAGES[key].split())
        else:
            unknown.append(name)
    return sorted(packages), unknown


def _need(ok: object, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _text(v: object, name: str, most: int, pattern: str | None = None) -> None:
    _need(isinstance(v, str) and 0 < len(v) <= most and "\0" not in v, f"{name}: must be text of 1 to {most} characters")
    _need(pattern is None or re.fullmatch(pattern, v), f"{name}: not an allowed value")


def _whole(v: object, name: str, low: int, high: int) -> None:
    _need(type(v) is int and low <= v <= high, f"{name}: must be a whole number from {low} to {high}")


def _filled(v: object) -> None:
    _need(isinstance(v, dict) and len(v) <= 20, "filled: must be an object with at most 20 entries")
    for k, x in v.items():
        _text(k, "filled name", 100)
        _text(x, "filled value", 200)


def check_run_id(run_id: object) -> str:
    _text(run_id, "run_id", 80, r"[A-Za-z0-9][A-Za-z0-9-]*")
    return run_id


def check_plan(plan: object) -> dict:
    """Refuse anything that does not look exactly like a Plan. Runs before any command does."""
    _need(isinstance(plan, dict), "plan: must be an object")
    # Messages never repeat what the plan said, because they end up in a CI log.
    _need(set(plan) <= {"repo", "guide", "sha", "stated_prereqs", "steps", "filled"}, "plan: unknown key")
    _text(plan.get("repo"), "repo", 140, r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9._-]+")
    _text(plan.get("sha"), "sha", 40, r"[0-9a-f]{40}")
    _text(plan.get("guide"), "guide", 200, r"[\w.][\w ./+-]*")
    _need(".." not in plan["guide"].split("/"), "guide: must stay inside the repo")
    if "filled" in plan:
        _filled(plan["filled"])
    prereqs = plan.get("stated_prereqs")
    _need(isinstance(prereqs, list) and len(prereqs) <= 30, "stated_prereqs: must be a list of at most 30")
    for p in prereqs:
        _text(p, "stated_prereqs", 100, r"[^\x00-\x1f\x7f]+")
    steps = plan.get("steps")
    _need(isinstance(steps, list) and 1 <= len(steps) <= 40, "steps: must be a list of 1 to 40")
    for i, s in enumerate(steps):
        at = f"step {i}"
        _need(isinstance(s, dict), f"{at}: must be an object")
        _need(set(s) <= {"run", "source_line", "timeout", "serves", "answers", "implied", "filled"}, f"{at}: unknown key")
        _text(s.get("run"), f"{at} run", 4000)
        if s.get("source_line") is not None:
            _whole(s["source_line"], f"{at} source_line", 1, 100000)
        if "timeout" in s:
            _whole(s["timeout"], f"{at} timeout", 1, 900)
        if s.get("serves") is not None:
            _text(s["serves"], f"{at} serves", 200,
                  r"https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(:[0-9]{1,5})?(/[!-~]*)?")
        if "answers" in s:
            _need(isinstance(s["answers"], list) and len(s["answers"]) <= 10, f"{at} answers: must be a list of at most 10")
            for a in s["answers"]:
                _need(isinstance(a, str) and len(a) <= 200 and a.isprintable(), f"{at} answers: short printable text only")
        if "implied" in s:
            _need(type(s["implied"]) is bool, f"{at} implied: must be true or false")
        if "filled" in s:
            _filled(s["filled"])
    return plan


def decode_plan(b64: str) -> dict:
    _need(0 < len(b64) <= 60000, "plan_b64: missing or too large")
    try:
        return check_plan(json.loads(base64.b64decode(b64, validate=True).decode("utf-8")))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("plan_b64: not base64 of a JSON plan") from None


def require_throwaway_runner() -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("Refusing to run: other projects' commands only run on a throwaway GitHub-hosted runner.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("case", help="a spike case, or a checked plan with --plan")
    ap.add_argument("out", help="where to write the result")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="CASE is a plan file; needs --run-id")
    mode.add_argument("--check", action="store_true", help="only check RUN_ID and PLAN_B64 from the environment; "
                      "writes the plan to CASE and the packages for machine c to OUT")
    ap.add_argument("--run-id")
    a = ap.parse_args()
    if a.check:
        try:
            check_run_id(os.environ.get("RUN_ID"))
            plan = decode_plan(os.environ.get("PLAN_B64", ""))
        except ValueError as e:
            sys.exit("Plan refused. " + ascii(str(e)))
        Path(a.case).write_text(json.dumps(plan), encoding="utf-8")
        Path(a.out).write_text(" ".join(prereq_packages(plan["stated_prereqs"])[0]), encoding="utf-8")
        return
    require_throwaway_runner()
    if a.plan:
        plan = check_plan(json.loads(Path(a.case).read_text(encoding="utf-8")))
        head, attempts = {"run_id": check_run_id(a.run_id)}, investigate(plan, full=True)
    else:
        case = json.loads(Path(a.case).read_text(encoding="utf-8"))
        plan = json.loads((Path(a.case).parents[1] / "plans" / f"{case['plan']}.json").read_text(encoding="utf-8"))
        # The evidence file does not mention injected faults, so the classifier cannot peek.
        head, attempts = {"case": case["id"]}, investigate(plan, case.get("fault"))
    Path(a.out).write_text(json.dumps({**head, "repo": plan["repo"], "stated_prereqs": plan["stated_prereqs"],
                                       "attempts": attempts}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
