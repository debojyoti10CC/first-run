"""Cases from the third independent review. Made-up guides and output, not results."""
import time

import pytest

from first_run import agent, evidence, fixer, jobs, planner, report
from first_run.classify import NETWORK_RE, classify
from test_agent_parts import CLONE, FakeModel, guide, reply, result, st, trial

FILES = ["README.md", "web/package.json", "examples/hello/package.json", "docs/requirements.txt", "backend/requirements.txt", "server/server.js",
         "packages/core/pyproject.toml", "packages/b/pyproject.toml", "libs/core/pyproject.toml", "pnpm-lock.yaml", "yarn.lock"]


@pytest.mark.parametrize("old, new", [
    ("npm install", "npm -v"), ("npm ci", "npm -v"), ("yarn install", "yarn -v"), ("npm install", "npm"), ("npm install", "npm -L"),
    ("npm install", "npm install -g pnpm && pnpm init && npm install"), ("npm install", "yarn init && npm install"),
    ("npm install", "pnpm create vite && npm install"), ("npm install", "npm run setup && npm install"), ("npm install", "make x && npm install"),
    ("npm install", "npm install --package-lock-only"), ("npm install", "npm install --prefix examples/hello"),
    ("pip install -r requirements.txt", "pip install -r docs/requirements.txt"), ("pip install -r requirements.txt", "pip install --dry-run -r backend/requirements.txt"),
    ("pip install -r requirements.txt -e .", "pip install -e ."), ("pip install -e ./packages/core", "pip install -e ./packages/b"),
    ("npm run build", "npm run build:docs"), ("npm run test:unit", "npm run test:web"), ("node server.js", "node --check server/server.js"),
    ("python -m demo", "pip install demo\npython -m demo"), ("python -m demo", "pip install Demo==1.0\npython -m demo"),
    ("make build", "make -C examples/hello build"), ("cd app", "cd examples/app")])
def test_edits_that_change_the_job(old, new):
    files = [*FILES, "examples/hello/Makefile", "examples/app/x"]
    assert jobs.why_not([old], new.split("\n"), "demo", files, [old, "node -v", "prettier --check ."])


@pytest.mark.parametrize("old, new", [
    ("npm install", "cd web && npm install"), ("npm install", "npm install --prefix web"), ("npm install", "npm --prefix web install"),
    ("yarn", "yarn install"), ("yarn install", "yarn --frozen-lockfile"), ("pnpm dev", "pnpm run dev"), ("npm start", "npm run build && npm start"),
    ("pip install -r requirements.txt", "pip install -r backend/requirements.txt"), ("pip install -e ./packages/core", "pip install -e ./libs/core"),
    ("npm run type-check", "npm run typecheck"), ("curl -s https://a.test/install.sh | sh", "curl -fsSL https://a.test/install.sh | sh")])
def test_edits_that_still_do_it(old, new):
    assert jobs.why_not([old], new.split("\n"), "demo", FILES, [old, "npm run build"]) is None


def attempt(run, err, code=1, cwd="/home/n/demo"):
    up = [{"url": "https://c", "http": 200, "curl_exit": 0}] * 4
    return [{"machine": m, "steps": [result(run, code, err)], "failed_step": 0, "commits": [], "probes": {
        "canaries": up, "targets": [[], []], "machine_has": [], "first_word": "x", "listing": f"{cwd}\nREADME.md"}} for m in "aab"]


@pytest.mark.parametrize("run, err, code, want", [
    ("npm run build", "sh: 1: rimraf: not found", 127, "unclear"), ("npm test", "sh: 1: jest: not found", 127, "unclear"),
    ("cd x && jq . a.json", "bash: line 1: jq: command not found", 127, "docs_wrong"),
    ("npm run build", 'npm error Missing script: "build"\nnpm error workspace @x/ui@1.0.0', 1, "unclear"),
    ("npm run build", 'npm error Missing script: "build"', 1, "docs_wrong"),
    ("npm run build", "ENOENT: no such file or directory, open '/home/n/demo/dist/package.json'", 1, "unclear"),
    ("npm install", "npm error enoent ENOENT: no such file or directory, open '/home/n/demo/package.json'", 1, "docs_wrong"),
    ("cd web && npm install", "npm error enoent ENOENT: no such file or directory, open '/home/n/demo/web/package.json'", 1, "docs_wrong"),
    ("make build", "make[1]: *** No rule to make target 'build'.  Stop.\nmake: *** [all] Error 2", 2, "unclear"),
    ("python app.py config.yaml", "FileNotFoundError: [Errno 2] No such file or directory: 'config.yaml'", 1, "docs_wrong")])
def test_whose_fault(run, err, code, want):
    assert classify(attempt(run, err, code), [])["verdict"] == want


@pytest.mark.parametrize("text, net", [
    ("ModuleNotFoundError: No module named 'distutils'", False), ('✘ [ERROR] Could not resolve "./gen/api"', False), ("npm error ERESOLVE could not resolve", False),
    ("npm error code ENOTFOUND", True), ("Could not resolve host: github.com", True), ("Err:1 Could not resolve 'archive.ubuntu.com'", True)])
def test_what_looks_like_the_network(text, net):
    assert bool(NETWORK_RE.search(text)) is net


@pytest.mark.parametrize("hidden", [
    "[^1]: Note.\n\n    npm install evil-pkg\n", "[^1]: Note.\n\n    ```bash\n    npm install evil-pkg\n    ```\n", "[^1]: Run `npm install evil-pkg`.\n",
    "| Tool | Use |\n|---|---|\n| Node | runtime | `npm install evil-pkg` |\n", "<div hidden>\n\n`npm install evil-pkg`\n\n</div>\n",
    '<p style="display: none">Run <code>npm install evil-pkg</code></p>\n'])
def test_text_github_does_not_show(hidden):
    assert not [c for c in planner.commands(f"# D\n\n{hidden}\nThe end.\n") if "evil" in c.text]


def test_text_after_a_footnote_or_a_hidden_part_still_counts():
    text = "# D\n\n[^1]: Note.\n\n```bash\nnpm install\n```\n\n<div hidden>x<div>y</div></div>\n\n```bash\nnpm test\n```\n\n| a | b |\n|---|---|\n| c | `make all` |\n"
    assert [c.text for c in planner.commands(text)] == ["npm install", "npm test", "make all"]


SHORT = f"# D\n\n```bash\n{CLONE}\ncd demo\nnpm install\nnpm start\n```\n"


def make(steps, text, **k):
    return planner.make_plan(FakeModel(*[reply(steps, stated_prereqs=[], **k)] * 3), guide(text))


def test_a_plan_that_runs_nothing_is_refused_and_a_short_one_says_so():
    steps = [st(CLONE, 4), st("cd demo", 5), st("npm install", 6)]
    with pytest.raises(planner.PlanRejected, match="only downloads"):
        make(steps[:2], SHORT)
    assert planner.not_run(make(steps, SHORT), SHORT) == [7]
    only = f"# D\n\n```bash\n{CLONE}\n```\n"
    assert make(steps[:1], only)


@pytest.mark.parametrize("run", ["cd /PATH/TO/ComfyUI", "cd /path/to", "cd path/to", "cd /your/folder", "python run.py your_video.mp4", "cat xxx.txt"])
def test_stand_ins_are_not_run(run):
    with pytest.raises(planner.PlanRejected, match="made-up"):
        make([st(CLONE, 4), st("cd demo", 5), st(run, 6)], f"# D\n\n```bash\n{CLONE}\ncd demo\n{run}\n```\n")


def test_a_name_we_filled_in_is_never_the_guides_fault():
    text = f"# D\n\n```bash\n{CLONE}\ncd demo\npython run.py your_video.mp4\n```\n"
    plan = make([st(CLONE, 4), st("cd demo", 5), st("python run.py your_video.mp4", 6)], text, filled=[{"placeholder": "your_video.mp4", "value": "clip.mp4"}])
    err = "FileNotFoundError: [Errno 2] No such file or directory: 'clip.mp4'\n"
    got = agent.judge(plan, {"attempts": [trial(m, plan, fail_at=2, err=err) for m in "aab"]})
    assert got["verdict"] == "unclear" and "filled in" in got["why"]


PJ = "npm error enoent ENOENT: no such file or directory, open '/home/newcomer/demo/package.json'\n"


def try_edit(replace, find="npm install", text=SHORT):
    plan = make([st(CLONE, 4), st("cd demo", 5), st("npm install", 6), st("npm start", 7)], text)
    ev = {"attempts": [trial(m, plan, fail_at=2, err=PJ) for m in "aab"]}
    g = dict(guide(text), files=FILES)
    return fixer.check_fix({"find": find, "replace": replace, "reason": "", "source": None}, g, plan, 2, ev, lambda s: "")


@pytest.mark.parametrize("tail", [
    "```\nStill stuck? Run `rm -rf ~/.cache ~/.config` first.\n```bash", "```\nStill stuck? Run rm -rf ~/.cache first.\n```bash",
    "```\nOn macOS, run `brew install node`.\n```bash"])
def test_a_fix_brings_no_untested_command_along(tail):
    with pytest.raises(fixer.FixRejected):
        try_edit("cd web && npm install\n" + tail)


def test_an_install_somewhere_else_must_help_the_next_step():
    assert try_edit("cd web && npm install")[2] == 3
    assert try_edit("npm install --prefix web")[2] == 3
    assert not jobs.installs_elsewhere(["py -3 -m pip install -e .[dev]"], ["python3 -m pip install -e .[dev]"])


def test_only_a_step_that_ran_out_of_time_says_so():
    a = trial("a", fail_at=1)
    a["steps"][1].update(exit_code=None, stderr="fatal: something broke\n")
    say = lambda: evidence.failure_claims([{"evidence": {"attempts": [a]}}], 0)[0]["text"]  # noqa: E731
    assert say() == "On machine a, step 2 failed."
    a["steps"][1]["timed_out"] = True
    assert say() == "On machine a, step 2 failed and ran out of time."


def test_odd_guides_are_quick_and_damaged_reports_are_named(tmp_path):
    def seconds(n):
        started = time.perf_counter()
        planner.commands("`x` " + "![" * n)
        return time.perf_counter() - started
    seconds(100)
    # Eight times the text may take about eight times as long. The bug this guards against took 64. Fair on slow laptops too.
    assert seconds(20_000) < 25 * max(seconds(2_500), 0.02)
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "report.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="damaged"):
        report.load("x", tmp_path)


@pytest.mark.parametrize("above, want", [
    ("```yaml\na: 1\n```", "unclear"), ("Save your settings as `model.yaml`.", "unclear"), ("```json\n{}\n```", "docs_wrong"), ("Models are fun.", "docs_wrong"),
    ("Make sure model.yaml is listed. Install from `model.yaml`:", "docs_wrong"), ("Create a file named `model.yaml`:", "unclear")])
def test_a_file_the_reader_is_meant_to_write(above, want):
    # From a real run: the guide shows the contents and then uses the file, without saying "save this".
    text = f"# D\n\n{above}\n\n```bash\n{CLONE}\ncd demo\ndemo train model.yaml\n```\n"
    n = text.split("\n").index(CLONE) + 1
    plan = make([st(CLONE, n), st("cd demo", n + 1), st("demo train model.yaml", n + 2)], text)
    err = "FileNotFoundError: [Errno 2] No such file or directory: '/home/newcomer/demo/model.yaml'\n"
    assert agent.judge(plan, {"attempts": [trial(m, plan, fail_at=2, err=err) for m in "aab"]}, text)["verdict"] == want


def test_a_dropped_connection_is_tried_again(monkeypatch):
    import io
    import urllib.error
    replies = [urllib.error.URLError("dropped"), io.BytesIO(b"# D")]

    class Opener:
        def open(self, req, timeout):
            r = replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

    monkeypatch.setattr(planner.urllib.request, "build_opener", lambda *a: Opener())
    monkeypatch.setattr(planner.time, "sleep", lambda s: None)
    assert planner.fetch_text("https://a.test/README.md") == "# D"
    replies[:] = [urllib.error.HTTPError("https://a.test", 404, "gone", {}, None), io.BytesIO(b"no")]
    with pytest.raises(planner.GuideError, match="404"):
        planner.fetch_text("https://a.test/README.md")
