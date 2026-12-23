# Progress

## Milestone 4 (23 Dec 2026): whole agent measured, third review fixed
| What | How it was checked |
|---|---|
| Whole agent, first pass over the 18: 9 right, 0 false alarms, 1 of 3 mistakes missed | `evals/score_agent.py evals/results/agent-first-pass` |
| Whole agent, 8 fresh repos, code frozen at 79956d4: 3 right, 5 unclear | `evals/results/agent-fresh` |
| **First false alarm:** PyVista, blamed for its "or conda" option. Its frozen run had lost its connection, so the tables count this re-run: 3 right, 1 false alarm, 4 unclear | `evals/results/agent-after-review-3`. Cause fixed, with tests |
| RL-ADN's one-line fix proven again on the stricter code. ludwig's network misread is gone, still unclear | Same folder |
| vdo.ninja came out unclear when the model forgot to mark a server. Code now spots servers by port. Live re-run: right verdict and step again. Its first fix failed on the bare machine, then the model's daily limit ended the run before a second try | `evals/results/agent-after-review-3/vdo.ninja-2.json` |
| vdo.ninja again, current code: second fix proven from clean on machines a, b and c | Run 20261223-162515-64d8, `vdo.ninja-3.json` in the same folder |
| PyVista again, current code: right this time (ok). The plan took pip only and skipped the conda option | Run 20261223-163439-6ef0, `pyvista-2.json`. One run, after the fix, so the score tables still count the false alarm |
| 10 re-runs on the same frozen code: 1 right (memorix), diffusers lost to a brief GitHub 404 | `evals/results/agent-rerun` |
| Third review: 2 critical, 8 important findings | Fixed, with tests from its attacks. Saved runs re-judged: no verdict changed |
| Clean Windows install by the README | The reviewer did it: 394 passed, 3 skipped |
| Dropped downloads and brief GitHub lookup failures are retried | Tests |
| 494 tests pass on this PC | 471, plus 23 for the runner |

### Not proven yet
- That the PyVista false alarm can't come back in another form. It has one live re-run and tests behind it.
- No fourth review has checked the fixes to the third one.
- No person has checked the expected answers or the logs.
- Nobody has been interviewed.

### Next
1. For the user: register by 31 Dec 11:59 PM IST, entrant names, licence, replace the keys pasted in chat, interviews, video.
2. The user names a Cloudflare subdomain, or we skip the public page. 3. Submit by 7 Jan 11:59 PM IST.

## Milestone 3 (23 Dec 2026): fresh repos, first proven fix, first review
| What | How it was checked |
|---|---|
| 8 fresh repos, rules and answers fixed first: 5 right, 0 false alarms, 3 unclear | Claude read the logs, no person yet |
| First 18, first try: 11 right, 0 false alarms, 1 of 3 mistakes missed | Same |
| Simple check on the same sets: 14 of 18 with 4 false alarms, 7 of 8 with 1 | Recomputed from the same evidence |
| Whole agent on vdo.ninja: fix proven on machines a, b and c | Run 20261223-080459-7ea2, report committed |
| Future AGI evals caught an invented cause, then the check was fixed | evals/results/agent-vdo-ninja-before and -after |
| First review: 3 critical, 8 important findings | Fixed, with tests from its attacks |
| Second review: 2 critical, 6 important findings | Fixed, with tests. Allowed edits are now a short list instead of a list of bad ones |
| Sandbox self-test with the 8 GB limit: 20 of 20 | GitHub run 51285190867 |

### Not proven yet
- The whole agent across the test set.
- A third review, of the fixes to the second one.
- No person has checked the expected answers.

### Next
1. Whole agent over more repos. 2. Third review.
4. For the user: register by 31 Dec 11:59 PM IST, entrant names, licence, Cloudflare subdomain, interviews, video.

## Milestone 2 (23 Dec 2026): first real model run
Climate-Shield: right verdict, and it refused to invent a fix. Tracing and hosted evals switched on.

## Milestone 1 (23 Dec 2026): risk test
**Milestone 1, the risk test, has run once on 5 real repos.** The rest was built after that.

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
