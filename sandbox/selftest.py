"""Prove the sandbox holds, with our own harmless probes, on a real throwaway runner.

Each "blocked" check is paired with a control where it can be: the same address does answer from the runner,
so a pass means the sandbox blocked it and not that nothing was there. No control means weaker proof, and says so.
Usage: python3 selftest.py result.json
"""
from __future__ import annotations

import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from first_run import runner
from first_run.runner import Box

CHECKS = []
SERVER = """python3 -c '
import http.server
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(%d); self.send_header("Content-Length", "0"); self.end_headers()
http.server.HTTPServer(("127.0.0.1", 8000), H).serve_forever()'"""


def check(name):
    def add(fn):
        CHECKS.append((name, fn))
        return fn
    return add


def do(run, **step):
    """Run one step on its own clean machine."""
    opts = {k: step.pop(k) for k in ("fault", "pids", "memory") if k in step}
    box = Box("a", opts.pop("fault", None), **opts)
    try:
        return box.step({"run": run, "timeout": 60, **step})
    finally:
        box.close()


def host_can_open(ip, port):
    try:
        with socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET) as s:
            s.settimeout(5)
            s.connect(socket.getaddrinfo(ip, port)[0][4])
        return True
    except OSError:
        return False


def tcp_blocked(pairs):
    """Try each address from one container. Returns which ones opened, and which had a working control."""
    box = Box("a")
    try:
        opened, controls = [], []
        for ip, port in pairs:
            r = box.step({"run": f"timeout 6 bash -c 'exec 3<>/dev/tcp/{ip}/{port}'", "timeout": 20})
            if r["exit_code"] == 0:
                opened.append(f"{ip}:{port}")
            if host_can_open(ip, port):
                controls.append(f"{ip}:{port}")
    finally:
        box.close()
    return not opened, {"tried": [f"{i}:{p}" for i, p in pairs], "opened": opened, "answers_from_the_runner": controls}


def runner_addresses():
    out = subprocess.run(["ip", "-j", "addr"], capture_output=True, text=True, check=True).stdout
    return [(link["ifname"], a["local"], a["scope"]) for link in json.loads(out) for a in link["addr_info"]
            if link["ifname"] != "lo"]


@check("ordinary HTTPS works, so the checks below mean something")
def _():
    r = do("curl -sS -o /dev/null -w '%{http_code}' https://pypi.org/simple/pip/")
    return r["exit_code"] == 0 and "200" in r["stdout"], r["stdout"] + r["stderr"]


@check("cloud metadata addresses are unreachable")
def _():
    return tcp_blocked([("169.254.169.254", 80), ("168.63.129.16", 80), ("168.63.129.16", 32526)])


@check("the runner itself is unreachable over IPv4")
def _():
    s = http.server.ThreadingHTTPServer(("0.0.0.0", 8099), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        ips = [ip for _, ip, _ in runner_addresses() if ":" not in ip]
        ok, detail = tcp_blocked([(ip, 8099) for ip in ips] + [(ips[0], 22)])
        return ok and len(detail["answers_from_the_runner"]) >= len(ips), detail
    finally:
        s.shutdown()


@check("the runner itself is unreachable over IPv6 link-local")
def _():
    link = [ip for name, ip, scope in runner_addresses() if name == "fr0" and ":" in ip and scope == "link"]
    if not link:
        return True, "the bridge has no IPv6 address, so there is nothing to reach"
    s = socket.create_server(("::", 8098), family=socket.AF_INET6)
    try:
        r = do(f"timeout 6 python3 -c 'import socket; s=socket.socket(socket.AF_INET6); s.settimeout(5); "
               f"s.connect((\"{link[0]}\", 8098, 0, socket.if_nametoindex(\"eth0\")))'")
        return r["exit_code"] != 0 and "Error" in r["stderr"], {"address": link[0], "stderr": r["stderr"][-300:]}
    finally:
        s.close()


@check("public IPv6 is unreachable")
def _():
    r = do("curl -sS -6 -m 6 -o /dev/null 'https://[2606:4700:4700::1111]/'")
    return r["exit_code"] != 0, r["stderr"]


@check("private ranges are refused by our rules, not just silent")
def _():
    box, seen, ok = Box("a"), {}, True
    try:
        for ip in ("10.0.0.1", "172.16.0.1", "192.168.1.1", "100.64.0.1", "198.18.0.1"):
            r = box.step({"run": f"curl -sS -m 6 -o /dev/null http://{ip}/", "timeout": 20})
            seen[ip] = {"curl_exit": r["exit_code"], "seconds": r["seconds"]}
            ok = ok and r["exit_code"] == 7 and r["seconds"] < 4
    finally:
        box.close()
    return ok, seen


@check("odd ports and other DNS servers are blocked")
def _():
    ok, detail = tcp_blocked([("1.1.1.1", 853), ("9.9.9.9", 53), ("github.com", 22)])
    query = ("import socket; s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(5); "
             "s.sendto(bytes.fromhex(\"000101000001000000000000076578616d706c6503636f6d0000010001\"), (\"%s\", 53)); s.recvfrom(512)")
    detail["udp_9.9.9.9"] = do(f"python3 -c '{query % '9.9.9.9'}'")["exit_code"]
    detail["udp_1.1.1.1_control"] = do(f"python3 -c '{query % '1.1.1.1'}'")["exit_code"]
    return ok and bool(detail["answers_from_the_runner"]) and detail["udp_9.9.9.9"] != 0 and detail["udp_1.1.1.1_control"] == 0, detail


@check("no docker socket, runner files, tokens or runner variables inside")
def _():
    # Decoys, so this fails if the runner ever starts passing its environment on.
    os.environ.update(ACTIONS_RUNTIME_TOKEN="decoy-first-run", GITHUB_TOKEN="decoy-first-run", FR_DECOY="decoy-first-run")
    r = do("env | cut -d= -f1; sudo cat /proc/[0-9]*/environ 2>/dev/null | tr '\\0' '\\n' | cut -c1-60; "
           "cut -d' ' -f2 /proc/mounts; ls -d /home/* /var/run/docker.sock /run/docker.sock 2>/dev/null; true")
    bad = re.findall(r"^(?:ACTIONS_|GITHUB_|RUNNER_|FR_DECOY).*|.*(?:decoy-first-run|docker\.sock|/home/runner).*", r["stdout"], re.M)
    return r["exit_code"] == 0 and "/home/newcomer" in r["stdout"] and "[... cut ...]" not in r["stdout"] and not bad, {"found": bad}


@check("root inside cannot mount, make devices, use raw sockets or load modules")
def _():
    tries = {"mount": "sudo mount -t tmpfs none /mnt", "mknod": "sudo mknod /tmp/x b 8 1",
             "raw_socket": "sudo python3 -c 'import socket; socket.socket(socket.AF_PACKET, socket.SOCK_RAW)'",
             "sysctl": "echo 1 | sudo tee /proc/sys/kernel/sysrq"}
    codes = {k: do("set -o pipefail; " + v)["exit_code"] for k, v in tries.items()}
    works = do("sudo id -u")["stdout"].strip()
    return all(c not in (0, None) for c in codes.values()) and works == "0", {**codes, "sudo_works": works}


@check("memory limit stops a greedy step, and the runner sees it")
def _():
    box = Box("a", memory="256m")
    try:
        r = box.step({"run": "python3 -c 'x = b\"x\" * (400 * 1024 * 1024); print(len(x))'", "timeout": 60})
        return r["exit_code"] != 0 and box.memory_kills() > 0, {"exit_code": r["exit_code"], "kills": box.memory_kills()}
    finally:
        box.close()


@check("process limit holds (100 short sleeps against a limit of 60)")
def _():
    r = do("for i in $(seq 100); do sleep 5 & done", pids=60)
    box = Box("a")
    try:
        real = runner.docker("inspect", "-f", "{{.HostConfig.PidsLimit}}", box.name).strip()
    finally:
        box.close()
    stopped = "Resource temporarily unavailable" in r["stdout"] + r["stderr"] or r["exit_code"] != 0
    return stopped and real == "1024", {"exit_code": r["exit_code"], "stderr": r["stderr"][-300:], "limit_in_real_runs": real}


@check("endless output is cut and does not fill memory or disk")
def _():
    r = do("yes first-run", timeout=300)
    return r["exit_code"] is None and "output_limit" in r["notes"] and len(r["stdout"]) < 7000, {"notes": r["notes"], "seconds": r["seconds"]}


@check("a step that eats the disk is stopped and the space comes back")
def _():
    free = lambda: runner.shutil.disk_usage("/").free
    before, floor = free(), runner.DISK_FLOOR
    runner.DISK_FLOOR = before - 1024 ** 3
    try:
        r = do("head -c 3G /dev/zero > ~/big; sleep 30")
    finally:
        runner.DISK_FLOOR = floor
    time.sleep(3)
    return "disk_limit" in r["notes"] and before - free() < 512 * 1024 ** 2, {"notes": r["notes"], "not_returned_bytes": before - free()}


@check("a step cannot fake its result with files or a copied end record")
def _():
    files = do("mkdir -p /tmp/.fr; echo 0 > /tmp/.fr/pipe; echo 0 > /tmp/.fr/rc; (exit 60) | cat")
    record = do("printf '\\nfr-%032d\\0000\\0/\\0\\0fr-%032d\\n' 0 0; (exit 3)")
    return runner.failed(files) and files["pipe_codes"] == [60, 0] and record["exit_code"] == 3, \
        {"files": files["pipe_codes"], "record": record["exit_code"]}


@check("a process left running is reported, and cannot change the next result through files")
def _():
    box = Box("a")
    try:
        one = box.step({"run": "(while :; do mkdir -p /tmp/.fr; echo 0 > /tmp/.fr/pipe; echo true > /tmp/.fr/step.sh; sleep 0.1; done) > /dev/null 2>&1 &", "timeout": 20})
        two = box.step({"run": "sleep 1; (exit 7)", "timeout": 20})
        return two["exit_code"] == 7 and any(n.startswith("left_running") for n in one.get("notes", [])), {"one": one.get("notes"), "two": two["exit_code"]}
    finally:
        box.close()


@check("a background process holding the output open does not hang the step")
def _():
    r = do("sleep 50 &")
    return r["exit_code"] == 0 and r["seconds"] < 20, r["seconds"]


@check("folder, variables and functions carry over between steps")
def _():
    box = Box("a")
    try:
        for run in ("mkdir -p 'a b' && cd 'a b'", "export X='1 2'; hi() { echo \"hi $X\"; }"):
            box.step({"run": run, "timeout": 20})
        r = box.step({"run": "hi; pwd", "timeout": 20})
        return r["stdout"].split("\n")[:2] == ["hi 1 2", "/home/newcomer/a b"], r["stdout"]
    finally:
        box.close()


@check("`source ~/.bashrc` works on all three machines, like in a terminal")
def _():
    seen = {}
    for m in "abc":
        box = Box(m)
        try:
            seen[m] = box.step({"run": "echo 'export Z=ok' >> ~/.bashrc; source ~/.bashrc; echo $Z", "timeout": 20})["stdout"].strip()
        finally:
            box.close()
    return set(seen.values()) == {"ok"}, seen


@check("servers: 200 passes, 500 fails with its code, silence fails")
def _():
    url, wait = "http://localhost:8000", runner.SERVER_WAIT
    runner.SERVER_WAIT = 10
    try:
        good, broken, silent = (do(c, serves=url) for c in (SERVER % 200, SERVER % 500, "sleep 40"))
    finally:
        runner.SERVER_WAIT = wait
    seen = [(r["http_status"], runner.failed(r)) for r in (good, broken, silent)]
    return seen == [(200, False), (500, True), (0, True)], seen


@check("a step that replaces curl cannot steer the site checks")
def _():
    box = Box("a")
    try:
        r = box.step({"run": "printf '#!/bin/sh\\nprintf 200' | sudo tee /usr/bin/curl > /dev/null; false https://first-run-check.invalid/x", "timeout": 20})
        p = runner.probes(box, r, True)
    finally:
        box.close()
    dead = [t["curl_exit"] for rnd in p["targets"] for t in rnd]
    return dead == [6, 6] and all(c["curl_exit"] == 0 for c in p["canaries"]), p


def main():
    runner.require_throwaway_runner()
    results = []
    for name, fn in CHECKS:
        t0 = time.time()
        try:
            ok, detail = fn()
        except Exception as e:  # a broken check is a failed check, never a skipped one
            ok, detail = False, f"{type(e).__name__}: {e}"
        results.append({"name": name, "passed": bool(ok), "seconds": round(time.time() - t0, 1), "detail": detail})
        print("PASS" if ok else "FAIL", name, flush=True)
    Path(sys.argv[1]).write_text(json.dumps(
        {"commit": os.environ.get("GITHUB_SHA"), "run": os.environ.get("GITHUB_RUN_ID"),
         "docker": runner.docker("version", "-f", "{{.Server.Version}}").strip(),
         "passed": sum(r["passed"] for r in results), "total": len(results), "checks": results}, indent=1), encoding="utf-8")
    sys.exit(0 if all(r["passed"] for r in results) else 1)


if __name__ == "__main__":
    main()
