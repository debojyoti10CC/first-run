"""Cases from the second independent review, plus our own tries at breaking the rules it led to. Made-up inputs."""
import pytest

from first_run import evidence, fixer, jobs, planner
from first_run.classify import classify
from test_agent_parts import CLONE, EVIL, FakeModel, guide, reply, result, st, trial

FILES = ["README.md", "package.json", "docker/x", "deploy/docker/x", "scripts/start.sh", "scripts/stop.sh", "pyproject.toml",
         "pnpm-lock.yaml", "backend/requirements.txt", ".env.example"]


@pytest.mark.parametrize("old, new", [
    ("npm install", "npm init -y && npm install"), ("npm install", "npm install left-pad"), ("npm run build", "npm run"),
    ("npm run build", "npm ci"), ("npm run build", "npm run test"), ("npm run build", "npm run build --if-present"),
    ("npm run dev", "yarn dev"), ("cd docker", "cd .."), ("cd docker", "cd ~"), ("cd docker", "cd demo"),
    ("cd docker", "python3 -m venv docker\ncd docker"), ("cd docker", "git init docker && cd docker"),
    ("cd docker", "mkdir docker && cd docker"), ("cd docker", "git clone https://github.com/acme/demo.git docker && cd docker"),
    ("cd docker", "cd docker | env sh"), ("cd docker", "cd docker && sh"), ("make build", "make"), ("make install", "make uninstall"),
    ("make build", "make -n build"), ("./start.sh", "./scripts/stop.sh"), ("python app.py", "python -c pass app.py"),
    ("curl https://a.test/install.sh | sh", "curl https://a.test/install.sh"), ("pip install -e .[dev]", "pip install -e ."),
    ("pip install foo", "pip install ."), ("sudo apt-get install -y foo bar", "sudo apt-get install -y bar"),
    ("pip install -r requirements.txt", "cp README.md requirements.txt && pip install -r requirements.txt"),
    ("docker compose up", "docker compose version")])
def test_edits_that_dodge_the_job(old, new):
    assert jobs.why_not([old], new.split("\n"), "demo", FILES)


@pytest.mark.parametrize("old, new", [
    ("./start.sh", "./scripts/start.sh"), ("./start.sh", "bash scripts/start.sh"), ("docker-compose up", "docker compose up"),
    ("python setup.py install", "pip install ."), ("py -3 -m pip install -e .[dev]", "python3 -m pip install -e .[dev]"),
    ("cd docker", "cd deploy/docker"), ("cd docker", "cd ../docker"), ("npm run dev", "pnpm dev"), ("npm run biuld", "npm run build"),
    ("pip install -r requirements.txt", "pip install -r backend/requirements.txt"), ("npm run build", "npm install\nnpm run build"),
    ("python -m http.server 80", "sudo apt-get update && sudo apt-get install -y python3\npython3 -m http.server 80"),
    ("uv sync", "curl -LsSf https://astral.sh/uv/install.sh | sh\nuv sync"), ("./up", "cp .env.example .env\n./up"),
    ("pip install .", "python3 -m venv .venv\nsource .venv/bin/activate\npip install .")])
def test_edits_that_keep_the_job(old, new):
    assert jobs.why_not([old], new.split("\n"), "demo", FILES) is None


def test_a_build_folder_only_where_the_reader_makes_one():
    fix = ["mkdir -p build && cd build"]
    assert jobs.why_not(["cd build"], fix, "demo", FILES)
    assert jobs.why_not(["cd build"], fix, "demo", ["CMakeLists.txt"]) is None


@pytest.mark.parametrize("hidden", [
    f'<div title="\n```bash\n{EVIL}\n```\n">x</div>\n', f'<img hidden alt="`{EVIL}`">\n', f'[x]: https://a.test\n  "`{EVIL}`"\n',
    f'[x](https://a.test\n"`{EVIL}`")\n', f"<?\n```bash\n{EVIL}\n```\n?>\n", f"<![CDATA[\n```bash\n{EVIL}\n```\n]]>\n",
    f"<!X `{EVIL}`>\n", f"![a [b] `{EVIL}`](x.png)\n"])
def test_more_hidden_text(hidden):
    assert not [c for c in planner.commands(f"# D\n\n{hidden}") if "evil" in c.text]


@pytest.mark.parametrize("seen", [
    f"```bash\n{EVIL}\n```\n", f"> ```bash\n> {EVIL}\n> ```\n", f"1. Do it\n\n   ```sh\n   $ {EVIL}\n   ```\n", f"<details>\n\n```\n{EVIL}\n```\n</details>\n",
    f"<p>Run <code>{EVIL}</code></p>\n", f"    {EVIL}\n", f"Run `{EVIL}` now.\n"])
def test_text_a_reader_does_see(seen):
    assert [c for c in planner.commands(f"# D\n\n{seen}") if c.text == EVIL]


def test_code_does_not_add_a_second_cd():
    text = "# D\n\nClone the repo, then:\n\n```bash\ncd demo\nnpm install\n```\n"
    steps = [st(CLONE, 0, implied=True), st("cd demo", 6), st("npm install", 7)]
    plan = planner.make_plan(FakeModel(reply(steps, stated_prereqs=[])), guide(text))
    assert [s["run"] for s in plan["steps"]] == [CLONE, "cd demo", "npm install"]


@pytest.mark.parametrize("text, tool, want", [
    ("Make sure you have Python 3.11 installed.", "make", False), ("You just need to run this.", "just", False),
    ("You must complete the task first.", "task", False), ("You do not need pnpm.", "pnpm", False),
    ("pnpm is not required, npm works.", "pnpm", False), ("You need `make` and Python.", "make", True),
    ("Requires GNU Make.", "make", True), ("Install Go 1.22 or later.", "go", True), ("You need pnpm. You do not need yarn.", "pnpm", True)])
def test_what_the_guide_asks_for(text, tool, want):
    assert planner._guide_asks_for(f"# D\n\n{text}\n", tool) is want


def verdict(run, err, target=None):
    up = [{"url": "https://c", "http": 200, "curl_exit": 0}] * 4
    return classify([{"machine": m, "steps": [result(run, 1, err)], "failed_step": 0, "commits": [], "probes": {
        "canaries": up, "targets": [target or []] * 2, "machine_has": [], "first_word": "x", "listing": ""}} for m in "aab"], [])["verdict"]


@pytest.mark.parametrize("run, err", [
    ("npm run build", "Error: ENOENT: no such file or directory, open '/home/n/demo/node_modules/foo/package.json'"),
    ("make build", "gcc: build: No such file or directory"), ("npm test", "Error: Cannot find module 'test'")])
def test_a_name_that_only_happens_to_match(run, err):
    assert verdict(run, err) == "unclear"


def test_addresses_that_are_not_dead_links():
    gone = lambda url: [{"url": url, "http": 404, "curl_exit": 0, "source": "guide"}]  # noqa: E731
    assert verdict("pip install -i https://i.test/simple foo", "error: compile failed", gone("https://i.test/simple")) == "unclear"
    private = "fatal: could not read Username for 'https://github.com'"
    assert verdict("git clone https://github.com/a/b.git", private, gone("https://github.com/a/b.git")) == "unclear"


@pytest.mark.parametrize("run, err", [
    ("node cli.js conf.json", "Error: ENOENT: no such file or directory, open 'conf.json'"), ("yarn build", 'error Command "build" not found.'),
    ("python3 -m app", "/usr/bin/python3: No module named app"), ("node server.js", "Error: Cannot find module '/home/n/demo/server.js'"),
    ("cp .env.example .env", "cp: cannot stat '.env.example': No such file or directory"), ("make setup", "make: *** No rule to make target 'setup'.")])
def test_the_guide_names_what_is_missing(run, err):
    assert verdict(run, err) == "docs_wrong"


@pytest.mark.parametrize("text, kept", [
    ("The command ended without errors.", False), ("This step did not fail.", False), ("The machine has no shell.", False),
    ("The path `docker` is wrong.", True), ("The docker directory is nonexistent.", True), ("The working directory does not contain docker.", True)])
def test_claims(text, kept):
    rounds = [{"evidence": {"attempts": [trial(m, fail_at=1) for m in "aab"]}}]
    s = rounds[0]["evidence"]["attempts"][0]["steps"][1]
    where = {"round": 0, "attempt": 0, "step": 1, "exit_code": s["exit_code"], "quote": s["stderr"].strip()}
    assert (evidence.claim_problem({"text": text, "evidence": where}, rounds) is None) is kept


def test_fixing_one_of_several_py_lines_is_allowed():
    # From a real run on RL-ADN: once one line said python3, the other `py` lines were taken for Windows ones.
    text = f"# D\n\n```bash\n{CLONE}\ncd demo\npy -3 -m pip install .\npy -3 -m pytest\n```\n"
    steps = [st(CLONE, 4), st("cd demo", 5), st("py -3 -m pip install .", 6), st("py -3 -m pytest", 7)]
    plan = planner.make_plan(FakeModel(reply(steps, stated_prereqs=[])), guide(text))
    ev = {"attempts": [trial(m, plan, fail_at=2, err="py: command not found\n", code=127) for m in "aab"]}
    edit = {"find": "py -3 -m pip install .", "replace": "python3 -m pip install .", "reason": "", "source": None}
    _, new, upto = fixer.check_fix(edit, guide(text), plan, 2, ev, lambda s: "")
    assert [s["run"] for s in new["steps"]][2:] == ["python3 -m pip install .", "py -3 -m pytest"] and upto == 2
