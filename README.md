# First Run

You find a project you like. You follow the setup guide. Step 4 fails. Is it you, your laptop, or the guide?

First Run answers that. It follows a project's setup guide exactly as written on a clean machine, stops at the first step that breaks, and works out whose fault it is. If the guide is wrong, it suggests the smallest edit, then starts again from a clean machine to prove the edit works. A person approves before anything gets written up, and nothing is ever sent to another project.

Built for Future AGI Hacks, track 02, Engineering at enterprise scale.

## Why you can believe it

- **Code decides, not the model.** The model reads the guide and suggests fixes. Whether a step passed, and why it failed, comes from recorded evidence.
- **It repeats before it blames.** A failing step runs again on the same kind of machine, then on a different one. Right after a failure it also checks well-known sites and the exact address that failed. One exception: a command missing only on our barest machine is seen once.
- **It can't invent commands.** Every command must appear word for word in the part of the guide a reader can see, or code throws the plan out.
- **Every claim carries its proof:** the command, its exit code and a word-for-word quote. Code drops a claim that uses words the step never showed.
- **It says "unclear" when it is unclear.** That is the default.

"Proven" has a narrow meaning here: every command that was changed keeps its job, any extra command is an ordinary setup step, and it ran from a clean start on every machine that failed before, and on at least two kinds. It doesn't mean the maintainers would choose that edit.

## Results so far

Guides picked by a written rule, with expected answers published before any run. "Simple check" means "any step that fails means the guide is wrong".

| Test | Who | Right | Good guides wrongly blamed | Docs mistakes missed |
|---|---|---|---|---|
| 18 real repos, first try | First Run | 11 | **0** | 1 of 3 |
| | Simple check | 14 | 4 | 0 of 3 |
| 8 fresh repos, after we changed two rules | First Run | 5 | **0** | none in this set |
| | Simple check | 7 | 1 | none in this set |

**The simple check is right more often. These rules didn't blame any project that didn't deserve it.** They pay for that by saying "unclear" a lot: 9 of its 10 misses. We think that's the right trade before you tell a maintainer their docs are broken.

- These rows test the judging rules on step lists written by hand. The whole agent does worse, see below.
- With only 3 docs mistakes in the set, the miss rate is a rough guess.
- Claude read the logs behind these answers. No person has checked them yet.
- An easier warm-up came first: 5 repos and 7 faults we caused, all 12 right.

**The whole agent, reading each guide by itself:**

| Test | Right | Good guides wrongly blamed | Docs mistakes missed | Said unclear |
|---|---|---|---|---|
| 18 real repos, first pass | 9 | **0** | 1 of 3 | 9 |
| 8 fresh repos | 3 | **1** | none in this set | 4 |

**The one false alarm:** PyVista's guide says `pip install`, "or via conda". The agent ran both, found no conda on our machines and blamed the guide. That was wrong. Its first run had died on our own internet, so this comes from a re-run on [slightly newer code](evals/results/agent-after-review-3). Now code refuses a plan that takes both options, and a [later run](evals/results/agent-after-review-3/pyvista-2.json) got it right. We still count the false alarm. A person would still have had to approve a draft, and nothing was sent.

It also gives up on about half the repos. The main reasons: a guide too long for the free model, a plan that didn't match the guide word for word, our machines, and our own bugs. One of the 9 is generous: on diffusers it only cloned the repo. And two of the 18, vdo.ninja and RL-ADN, had failed earlier runs that led to bug fixes, so those two aren't first tries. Re-running 10 of the 18 after more fixes turned only one more right. Reports: [first pass](evals/results/agent-first-pass), [fresh 8](evals/results/agent-fresh), [re-runs](evals/results/agent-rerun).

**One full run, start to finish:** on vdo.ninja the agent found that the guide uses `python` without saying to install it, tried one fix that still failed on the barest machine, then found one that ran from clean on all three kinds. [Report and scores](evals/results/agent-vdo-ninja-after).

**What Future AGI's evals caught:** in an earlier run the model blamed an option the output never mentioned, and our own check let it through. Future AGI scored that claim 0. We fixed the check. [Before](evals/results/agent-vdo-ninja-before), [after](evals/results/agent-vdo-ninja-after).

More: [how repos were picked](evals/PROCEDURE.md), [first 18](evals/results/test-1), [fresh 8](evals/results/fresh-1), [sandbox self-test, 20 of 20](docs/evidence/sandbox-selftest-1.json), [paper](docs/PAPER.md).

## Set it up

You need Python 3.11 or newer, [GitHub CLI](https://cli.github.com) and a GitHub account.

1. Fork this repo, turn on Actions in your fork, then clone the fork.
   ```bash
   git clone https://github.com/YOUR-NAME/first-run.git
   cd first-run
   ```
2. Install it.
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e ".[dev,fi]"
   ```
   On Windows PowerShell, use `python -m venv .venv` and `.venv\Scripts\Activate.ps1` for the first two. `fi` adds Future AGI tracing. Leave it out if you don't want it. To score reports with Future AGI's evals, also install `.[evals]` on Linux or macOS. Its dependencies don't install cleanly on Windows.
3. Copy `.env.example` to `.env`. Fill in one model provider, and your Future AGI keys if you want traces, or run `python -m first_run.keys` to paste them at a hidden prompt. Set `FIRST_RUN_REPO` to your fork.
   ```bash
   cp .env.example .env
   ```
4. Sign in to GitHub, so First Run can start jobs in your fork.
   ```bash
   gh auth login
   ```
5. Check it works. This needs no keys.
   ```bash
   python -m pytest -q
   ```

## Use it

```bash
python -m first_run check owner/repo
python -m first_run show RUN_ID
python -m first_run approve RUN_ID
```

`check` runs the guide on throwaway GitHub machines. `approve` asks a person to type the repo name, then writes a draft issue to a file on your computer. Read the project's contribution and AI rules before you use it.

## Safety

Guides are untrusted. Their commands only run in containers on a throwaway GitHub-hosted runner, with no secrets, a token with no permissions, and web access only. The runner refuses to start anywhere else. Your keys never leave your computer except to the services they belong to. More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

GitHub's terms let you test your own project on Actions, not serve the public from it. So the web page replays saved runs and has no "try any repo" box.

## What it can't do

- Notice a command that succeeds but does the wrong thing.
- Test guides that need Docker, a GPU, a screen, macOS or Windows.
- Follow steps written only in words, like "create a file with this in it".
- Judge taste. A fix can work and still not be what the maintainers want.

## Credit

- [Docs Runner](https://github.com/Driedsandwich/docs-runner) already runs quickstarts in a sandbox. No code was copied. By its own README, its docs-or-environment label comes from a model. Ours comes from repeated runs on different machines, and we restart from clean to prove a fix.
- [Future AGI](https://futureagi.com) for tracing and evals.
- Claude (Anthropic's Claude Code) wrote most of the code, tests and docs, directed by a person.
