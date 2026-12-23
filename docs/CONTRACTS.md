# Contracts between the parts

Three builders work at once. These shapes are fixed. If one must change, report it, don't change it alone.

## Trust line
- **Trusted side** (this PC): model key, Future AGI keys, `gh`. Reads guides as text. Never runs a project's command.
- **Untrusted side** (throwaway GitHub-hosted runner): runs the commands in containers. No secrets, `permissions: {}`.
- Only JSON crosses the line. The plan goes in, evidence comes out. Everything coming back is untrusted data.
- A model never decides pass or fail, never decides the verdict, and never sees a key.

## Flow
1. `planner`: guide text -> Plan. Code rejects any step whose `run` is not verbatim in the guide.
2. `executor`: Plan -> Evidence, through the `follow` workflow.
3. `classify.classify(attempts, stated_prereqs)` -> Verdict. Pure code. Exists already.
4. On `docs_wrong`: `fixer` proposes the smallest edit to the guide as text (find, replace, reason). Code checks it.
5. The edited guide goes through `planner` checks again and runs from a clean machine. A fix is `proven` only if
   the broken step's replacement passes on both machine types, and no earlier step broke.
6. Failed fixes go into memory so the next try differs. At most 3 fixes, with limits on model calls and run time.
7. The report shows the evidence. A human approves, and only then is an issue draft written to a local file.
   Nothing is ever sent to another project.

## Plan (JSON)
{"repo": "owner/name", "guide": "README.md", "sha": "40 hex", "stated_prereqs": ["git"],
 "steps": [{"run": "...", "source_line": 12, "timeout": 420, "serves": "http://localhost:8000", "answers": ["..."]}]}
`timeout`, `serves`, `answers` are optional. `source_line` is the 1-based line in the guide.
Placeholders a reader must fill in (`<your name>`) are listed in `filled`: {"<name>": "demo"}.
A step not in the guide, such as the implied `git clone`, has `"implied": true` and may only be a clone of `repo` or a `cd` into it.

## Evidence (JSON)
{"run_id": "...", "repo": "...", "stated_prereqs": [...], "attempts": [Attempt, ...]}
Attempt: {"machine": "a|b", "steps": [StepResult], "failed_step": int|null, "probes": Probes|null, "commits": ["sha"]}
StepResult: {"run", "exit_code": int|null, "timed_out": bool, "seconds": float, "stdout", "stderr", "pipe_codes": [int]}
Probes: {"canaries": [Probe], "targets": [[Probe],[Probe]], "machine_has": [str], "first_word": str, "listing": str}
Probe: {"url", "http": int, "curl_exit": int}
Added by the sandbox builder: StepResult `notes` and `http_status`, Probe `source` ("guide" or "output"),
Attempt `prereqs_not_installed`. Attempts come in the order a, a, b, c. c is the barest machine and may be absent.
Real examples: `spike/results/run-1/*.json`.

## Verdict
{"verdict": "ok|docs_wrong|sandbox_difference|network|unclear", "step": int|null, "why": str}

## Report, `runs/<id>/report.json`, read by the web view
{"id", "repo", "sha", "guide", "started", "finished", "model", "verdict": Verdict, "plan": Plan,
 "rounds": [{"plan": Plan, "evidence": Evidence, "verdict": Verdict, "fix": Fix|null}],
 "fix": Fix|null, "proven": bool, "approval": null|{"by", "at", "decision": "approved|rejected"}, "claims": [Claim],
 "usage": {"model_calls": int, "input_tokens": int, "output_tokens": int}}
Fix: {"file", "find", "replace", "reason"}
Claim: {"text", "evidence": {"round": int, "attempt": int, "step": int, "quote": "verbatim from stdout or stderr"}}
Code drops any claim whose quote is not in the cited output, or whose exit code does not match.

## Who owns which files
| Builder | Files |
|---|---|
| 1 agent | `src/first_run/{agent,planner,fixer,evidence,memory,executor,llm,report,cli,classify}.py`, `tests/test_agent_*.py`, `tests/test_classify.py` |
| 2 evals | `src/first_run/tracing.py`, `evals/**`, `tests/test_evals_*.py` |
| 3 sandbox and web | `src/first_run/runner.py`, `sandbox/**`, `.github/workflows/{follow,tests}.yml`, `web/**`, `tests/test_runner.py`, `tests/test_sandbox_*.py`, `tests/test_web_*.py` |
| integrator | everything else, git, pushing, cloud runs |

`tracing.py` offers `setup()` (does nothing without FI keys), and `span(name, kind, **attributes)` as a context manager
with `.set(key, value)`. Kinds: AGENT, CHAIN, TOOL, LLM, GUARDRAIL, EVALUATOR.
The `follow` workflow is a `workflow_dispatch` with inputs `run_id` (letters, digits, dashes) and `plan_b64`,
and uploads an artifact named `evidence-<run_id>` holding `evidence.json`.

## Fields added while building
- Plan: `skipped`, a list of `{"line", "why"}` for commands left out on purpose. `run` may hold several lines.
- Report: `tried` (each fix with `result`: refused, failed, unclear or worked), `ignored_text` (text in the guide that
  talks to an AI), `notes`.
- Claim evidence: `exit_code`. Fix: optional `source`, where a new address was found.
- `rounds[i].fix` is the fix tested in that round. It is null for the first round.
