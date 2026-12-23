"""Found by live runs on 23 Dec 2026: a guide blamed for its "or" option, and a server nobody marked as one. Synthetic text."""
import pytest

from first_run import agent, planner

from first_run.classify import PACKAGE_MANAGERS

TEXT = """# demo

```bash
pip install demo
```

Or via conda-forge:

```bash
conda install -c conda-forge demo
```
"""


def plan(*steps):
    return {"repo": "acme/demo", "guide": "README.md", "sha": "0" * 40, "stated_prereqs": [], "filled": {}, "skipped": [],
            "steps": [{"run": r, "source_line": n} for r, n in steps]}


def test_a_plan_may_not_take_both_ways():
    both = planner.check_plan(plan(("pip install demo", 4), ("conda install -c conda-forge demo", 10)), TEXT)
    assert any("in another way" in b for b in both)
    assert not planner.check_plan(plan(("pip install demo", 4)), TEXT)


@pytest.mark.parametrize("a, b, same", [
    ("npm install --save-dev webpack webpack-cli", "yarn add --dev webpack webpack-cli", True),
    ("npm install -g x", "pnpm add -g x", True),
    ("pip install demo[all]", "uv pip install 'demo>=1'", True),
    ("npm install @acme/x@latest", "bun add @acme/x", True),
    ("pip install stripe", "npm install stripe", False),      # two languages, both may be needed
    ("pip install demo", "pip3 install demo", False),         # the same installer
    ("pip install a", "conda install b", False),
    ("npm install", "yarn install", False),
    ("pip install -r requirements.txt", "conda install -c x y", False),
])
def test_same_install(a, b, same):
    assert planner.same_install(a, b) is planner.same_install(b, a) is same


@pytest.mark.parametrize("why, verdict", [("The guide uses pnpm without saying to install it. It is missing on 2 kinds of clean machine.", "unclear"),
                                          ("The address in the guide is dead on every try while other sites work.", "docs_wrong")])
def test_a_missing_tool_is_not_blamed_when_there_is_another_way(monkeypatch, why, verdict):
    monkeypatch.setattr(agent, "classify", lambda *a: {"verdict": "docs_wrong", "step": 0, "why": why})
    text = "```\npnpm add demo\n```\nor\n```\nnpm install demo\n```\n"
    assert agent.judge(plan(("pnpm add demo", 2)), {"attempts": []}, text)["verdict"] == verdict
    assert agent.judge(plan(("pnpm add demo", 2)), {"attempts": []}, "```\npnpm add demo\n```\n")["verdict"] == "docs_wrong"


def test_conda_is_a_package_manager():
    assert "conda" in PACKAGE_MANAGERS


@pytest.mark.parametrize("run, url", [
    ("python -m http.server 8080 --bind 127.0.0.1", "http://localhost:8080"),
    ("curl localhost:8080", None),
    ("npm run build", None),
    ("python -m http.server 9000", None),
])
def test_a_server_is_known_by_its_port(run, url):
    assert planner._port_it_serves(run, "Open `http://localhost:8080/`:\n") == url
