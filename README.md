# First Run

You find a project you like. You follow the setup guide. Step 4 fails. Is it you, your laptop, or the guide?

First Run answers that. It follows a project's setup guide exactly as written on a clean machine, stops at the first step that breaks, and works out whose fault it is. If the guide is wrong, it suggests the smallest edit, then starts again from a clean machine to prove the edit works. A person approves before anything gets written up, and nothing is ever sent to another project.

Built for Future AGI Hacks, track 02, Engineering at enterprise scale.

## Why you can believe it

- **Code decides, not the model.** The model reads the guide and suggests fixes. Whether a step passed, and why it failed, comes from recorded evidence.
- **It repeats before it blames.** A failing step runs again on the same kind of machine, then on a different one. Right after a failure it also checks well-known sites and the exact address that failed.
- **It can't invent commands.** Every command must appear word for word in the guide, or code throws the plan out.
- **Every claim carries its proof:** the command, its exit code and a word-for-word quote. Code drops claims that don't match.
- **It says "unclear" when it is unclear.** That is the default.

## Results so far

| Test | Cases | Right | Missed docs mistakes | False alarms |
|---|---|---|---|---|
| First 5 real repos | 5 | 5 | 0 | 0 |
| Same repos, faults we caused | 7 | 7 | 0 | 0 |
| 18 repos picked by a fixed rule, first try | 18 | 11 | 1 of 3 | 0 |

The first two rows are small and easy. We picked those repos ourselves, and three came from bug reports. The third row is the one to trust: repos and expected answers were fixed before any run. Six of its seven misses were "unclear" where a firmer answer was right. The missed mistake ran out of memory on our machine. We then changed two rules, and the same 18 score 16, but that isn't a fair test because we had read the logs. Claude checked these logs, no person has yet. How it was picked: [evals/PROCEDURE.md](evals/PROCEDURE.md). Results: [evals/results/test-1](evals/results/test-1). Raw evidence: [spike/results/run-1](spike/results/run-1).

The sandbox passes 20 of 20 break-out checks on a real runner: [results](docs/evidence/sandbox-selftest-1.json).

These rows test the judging rules on plans written by hand. **Not measured yet:** the whole agent, writing its own plans, over the full test set.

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
   pip install -e ".[dev]"
   ```
   On Windows PowerShell the second line is `.venv\Scripts\Activate.ps1`.
3. Copy `.env.example` to `.env`. Fill in one model provider, and your Future AGI keys if you want traces. Set `FIRST_RUN_REPO` to your fork.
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
