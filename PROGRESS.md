# Progress

Read this first if a session stopped early.

## Now (23 Dec 2026)
**Milestone 1, the risk test, is written but NOT run on any real repo yet. There are no accuracy numbers.**
The repo is debojyoti10CC/first-run, chosen by the user on 23 Dec 2026.
The rest of the build waits until she has seen the numbers.

## Done
| What | How it was checked |
|---|---|
| Contest page and guide re-read | Matches the brief. Page FAQ says Future AGI use is required |
| Docs Runner README read, no code copied | Its "docs or environment" label is model output, by its own README. Ours is decided by experiment |
| 5 real repos picked, answers locked in `spike/truth.json` before any run | Read against live files and commit hashes |
| `src/first_run/runner.py`: follows a plan in a container and saves evidence | Shell wrapper tested here. The Docker part is untested |
| `src/first_run/classify.py`: verdict from evidence, no model | 17 tests on synthetic evidence, labelled as such |
| `.github/workflows/spike.yml`, `sandbox/` | Workflow parses, firewall script passes a syntax check. Never run |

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
1. Create the repo, push, let the spike run, read every log by hand, publish the numbers.
2. Sylvia decides whether to go on.
3. Then the four subagents: agent, evals, sandbox and web view, reviewer.
