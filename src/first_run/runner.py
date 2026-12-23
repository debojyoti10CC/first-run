"""Follow a plan on a throwaway container and write down what happened.

This only runs commands inside Docker, and refuses to start outside a disposable CI runner.
It records evidence. It never decides what a failure means; classify.py does that.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

NET = "fr-net"
KEEP = 6000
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

# Sourced, so `cd` and `source venv/bin/activate` carry over to the next step.
WRAPPER = r"""
__d="${FR_DIR:-/tmp/.fr}"
mkdir -p "$__d"
[ -f "$__d/env" ] && . "$__d/env"
cd "$(cat "$__d/cwd" 2>/dev/null || echo "$HOME")"
. "$__d/step.sh"
export -p > "$__d/env"
pwd > "$__d/cwd"
echo "${__ps[*]}" > "$__d/pipe"
exit "$__rc"
"""


def step_script(run: str) -> str:
    return run.rstrip("\n") + '\n__rc=$? __ps=("${PIPESTATUS[@]}")\n'


def with_terminal(run: str, answers: list[str]) -> str:
    """Run a command on a real pseudo-terminal and type the answers slowly, like a person."""
    typed = "; ".join(f"sleep 3; echo {shlex.quote(a)}" for a in answers)
    return f"({typed}; sleep 3) | script -qec {shlex.quote(run)} /dev/null"


def tail(b: bytes) -> str:
    s = b.decode("utf-8", "replace")
    return s if len(s) <= KEEP else s[:1500] + "\n[... cut ...]\n" + s[-(KEEP - 1500):]


class Box:
    def __init__(self, machine: str, fault: dict | None):
        self.name = "fr-" + uuid.uuid4().hex[:10]
        mem = "4g"
        extra: list[str] = []
        if fault and fault["type"] == "memory":
            mem = f"{fault['mb']}m"
        if fault and fault["type"] == "blackhole":
            extra += ["--add-host", f"{fault['host']}:192.0.2.1"]
        subprocess.run(
            ["docker", "run", "-d", "--name", self.name, "--network", NET, "--dns", "1.1.1.1",
             "--memory", mem, "--memory-swap", mem, "--cpus", "2", "--pids-limit", "1024",
             *extra, f"fr-{machine}", "sleep", "infinity"],
            check=True, stdout=subprocess.DEVNULL)

    def sh(self, script: str, timeout: int, shell: str = "bash") -> dict:
        t0 = time.time()
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            timed_out = False
            try:
                rc = subprocess.run(["docker", "exec", self.name, shell, "-c", script],
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                    timeout=timeout).returncode
            except subprocess.TimeoutExpired:
                rc, timed_out = None, True
            out.seek(0), err.seek(0)
            return {"exit_code": rc, "timed_out": timed_out, "seconds": round(time.time() - t0, 1),
                    "stdout": tail(out.read()), "stderr": tail(err.read())}

    def network(self, on: bool) -> None:
        subprocess.run(["docker", "network", "connect" if on else "disconnect", NET, self.name], check=True)

    def step(self, step: dict) -> dict:
        run = step["run"]
        if step.get("answers"):
            run = with_terminal(run, step["answers"])
        if step.get("serves"):
            url = shlex.quote(step["serves"])
            # A server never exits. It passes if it answers over HTTP while still alive.
            run = (f"({run}) > /tmp/.fr/server.log 2>&1 & __pid=$!\n"
                   f"for i in $(seq 45); do sleep 1; "
                   f"curl -s -o /dev/null {url} && echo \"answered {step['serves']}\" && break; "
                   f"kill -0 $__pid 2>/dev/null || {{ cat /tmp/.fr/server.log; wait $__pid; exit $?; }}; "
                   f"[ $i = 45 ] && {{ cat /tmp/.fr/server.log; exit 124; }}; done; true")
        subprocess.run(["docker", "exec", "-i", self.name, "bash", "-c",
                        "mkdir -p /tmp/.fr && rm -f /tmp/.fr/pipe && cat > /tmp/.fr/step.sh"],
                       input=step_script(run).encode(), check=True)
        r = self.sh(WRAPPER, step.get("timeout", 420))
        pipe = self.sh("cat /tmp/.fr/pipe 2>/dev/null", 20)["stdout"].split()
        r["pipe_codes"] = [int(x) for x in pipe if x.isdigit()] if r["exit_code"] is not None else []
        if step.get("answers"):
            r["pipe_codes"] = r["pipe_codes"][-1:]  # the first stage is our own typing
        r["run"] = step["run"]
        return r

    def probe_url(self, url: str) -> dict:
        r = self.sh("curl -sL -o /dev/null --connect-timeout 8 -m 15 "
                    f"-w '%{{http_code}} %{{exitcode}}' {shlex.quote(url)}", 25)
        parts = (r["stdout"].split() + ["0", "-1"])[:2]
        return {"url": url, "http": int(parts[0]), "curl_exit": int(parts[1])}

    def probes(self, failed: dict) -> dict:
        text = failed["stdout"] + "\n" + failed["stderr"]
        urls = [u.rstrip(".,;:") for u in URL_RE.findall(failed["run"])]
        for rx in HOST_RES:
            urls += [f"https://{h}/" for h in rx.findall(text)]
        targets = [u for u in dict.fromkeys(urls) if u not in CANARIES][:4]
        rounds = []
        for i in range(2):
            if i:
                time.sleep(8)
            rounds.append([self.probe_url(u) for u in targets])
        first_word = next((w for w in failed["run"].split()
                           if "=" not in w and w != "sudo"), "")
        machine = self.sh(
            "test -S /var/run/docker.sock && echo docker_socket; "
            "test -n \"$DISPLAY$WAYLAND_DISPLAY\" && echo display; "
            "test -e /dev/kvm && echo kvm; test -e /dev/nvidiactl && echo gpu; "
            "test -d /run/systemd/system && echo systemd; "
            f"command -v {shlex.quote(first_word)} >/dev/null 2>&1 && echo first_word_found; "
            "grep -h '^oom_kill ' /sys/fs/cgroup/memory.events | grep -qv ' 0$' && echo oom_killed; "
            "true", 20)["stdout"].split()
        listing = self.sh("cd \"$(cat /tmp/.fr/cwd)\" && pwd && ls -a | head -60", 20)["stdout"]
        return {"canaries": [self.probe_url(u) for u in CANARIES], "targets": rounds,
                "machine_has": machine, "first_word": first_word, "listing": listing}

    def close(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], stdout=subprocess.DEVNULL)


def failed(r: dict) -> bool:
    if r["exit_code"] != 0:
        return True
    # `curl bad-url | sh` exits 0. 141 is SIGPIPE, which `yes | cmd` causes normally.
    return any(c not in (0, 141) for c in r["pipe_codes"][:-1])


def attempt(plan: dict, machine: str, number: int, fault: dict | None) -> dict:
    active = fault if fault and number in fault.get("attempts", [1, 2, 3]) else None
    box = Box(machine, active)
    rec: dict = {"machine": machine, "steps": [], "failed_step": None, "probes": None}
    try:
        cut = active is not None and active["type"] == "disconnect"
        for i, step in enumerate(plan["steps"]):
            if cut and i == active["before_step"]:
                box.network(False)
            r = box.step(step)
            rec["steps"].append(r)
            print(f"  [{machine}{number}] step {i} exit={r['exit_code']} pipe={r['pipe_codes']} "
                  f"{r['seconds']}s  {step['run'][:70]!r}", flush=True)
            if failed(r):
                rec["failed_step"] = i
                if cut and active.get("restore_before_probe"):
                    box.network(True)
                rec["probes"] = box.probes(r)
                break
        rec["commits"] = box.sh(
            "find ~ -maxdepth 4 -name .git -type d 2>/dev/null | head -5 | "
            "while read g; do git -C \"$g/..\" rev-parse HEAD; done", 30)["stdout"].split()
    finally:
        box.close()
    return rec


def investigate(plan: dict, fault: dict | None = None) -> list[dict]:
    first = attempt(plan, "a", 1, fault)
    if first["failed_step"] is None:
        return [first]
    # Same machine again from clean, then a different machine.
    return [first, attempt(plan, "a", 2, fault), attempt(plan, "b", 3, fault)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("out")
    a = ap.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("Refusing to run: other projects' commands only run on a throwaway GitHub-hosted runner.")
    case = json.loads(Path(a.case).read_text(encoding="utf-8"))
    plan = json.loads((Path(a.case).parents[1] / "plans" / f"{case['plan']}.json").read_text(encoding="utf-8"))
    attempts = investigate(plan, case.get("fault"))
    # The evidence file does not mention injected faults, so the classifier cannot peek.
    Path(a.out).write_text(json.dumps(
        {"case": case["id"], "repo": plan["repo"], "stated_prereqs": plan["stated_prereqs"],
         "attempts": attempts}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
