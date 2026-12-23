# Progress

Read this first if a session stopped early.

## Now (23 Dec 2026)
**Milestone 1, the risk test, has run once on 5 real repos.** Waiting for the user's go-ahead before building the rest.

| Set | Cases | Right | Missed docs bugs | False alarms | Unclear |
|---|---|---|---|---|---|
| Real repos, untouched | 5 | 5 | 0 | 0 | 0 |
| Same repos, faults we caused | 7 | 7 | 0 | 0 | 0 |

- Run: https://github.com/debojyoti10CC/first-run/actions/runs/51248046529 at commit 20c55b0. Raw evidence: `spike/results/run-1`. Re-score: `python spike/score.py spike/results/run-1`.
- Checked by hand: every failing log, and all 13 steps of the passing guide (its own 1806 tests ran and passed).
- Classifier and expected answers were not changed after the run.
- This is a small, easy set. It shows the method works, not how accurate it is. See the limits below.

### Weak spots found while reading the logs
1. A server that answers with an error page (HTTP 500) counts as running. Must fix.
2. A tool the guide forgot to mention, present on only one of our machines, is called `sandbox_difference`. That is a missed docs bug by design. Needs a third, barer machine.
3. A command that succeeds but does the wrong thing is not noticed.
4. Broken project code comes out as `unclear`. Correct, but may be common on unseen repos.
5. No natural network failure was seen. All four network cases were ours.
6. Only one working guide, so the false alarm rate is barely tested.

## Done
| What | How it was checked |
|---|---|
| Contest page and guide re-read | Matches the brief. Page FAQ says Future AGI use is required |
| Docs Runner README read, no code copied | Its "docs or environment" label is model output, by its own README. Ours is decided by experiment |
| 5 real repos picked, answers locked in `spike/truth.json` before any run | Read against live files and commit hashes |
| `src/first_run/runner.py`: follows a plan in a container and saves evidence | Shell wrapper tested here, Docker part by run 1 |
| `src/first_run/classify.py`: verdict from evidence, no model | 17 tests on synthetic evidence, labelled as such |
| `.github/workflows/spike.yml`, `sandbox/` | Run 1, all jobs finished. Firewall blocking itself not tested yet |

22 tests pass.

## How causes are separated
1. Fail once, then repeat from clean on the same machine, then on a different machine.
2. Right after a failure, check known-good sites and the exact address that failed, twice.
3. Record every stage of a pipe. `curl bad | sh` exits 0.
4. `docs_wrong` needs all three runs to agree. The default is `unclear`.

## Limits of the risk test
- Only 5 repos. 7 of the 12 cases are faults we inject on those same repos, scored separately.
- The same person wrote the rules and picked the cases, so expect worse on unseen repos.
- Steps were copied from the guides by hand. Reading a guide with a model is not tested.
- Two of the five were found through open issues about broken docs, and a third through an issue about its install link.

## Decisions
- GitHub's Actions terms allow testing our own project, not serving the public ("serverless application"). So the public page replays recorded runs. No "paste any repo" button for strangers.
- Untrusted jobs get no secrets and a token with no permissions. The model key will never be on that machine.
- `CLAUDE.md` and `IDEAS.md` stay out of the public repo.

## Notes for this PC
- `gh` is signed in as debojyoti10CC. Use it only for the first-run repo. Pushes use a key that works for this repo only.
- Windows App Control blocks virtualenv Python. Use system Python: `PYTHONPATH=".deps;src" python -m pytest -q`
- Docker is installed but not running. Not needed.

## Next
1. The user decides whether to go on.
2. Then the four subagents: agent, evals, sandbox and web view, reviewer.
