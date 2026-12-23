# How the natural test set is picked

Written 23 Dec 2026, before running any search or opening any candidate. `evals/collect.py` applies it.

## Queries
GitHub's anonymous repository search, one page of 30 each, `sort=updated`, `order=desc`.
Search has no random order, so recency of update is the neutral key. All queries add
`pushed:>=2026-11-23 archived:false fork:false is:public`.

| Bucket | Language | Stars |
|---|---|---|
| py-small | Python | 20 to 199 |
| py-mid | Python | 200 to 1999 |
| py-large | Python | 2000 or more |
| js-small | JavaScript | 20 to 199 |
| ts-mid | TypeScript | 200 to 1999 |
| js-large | JavaScript | 2000 or more |

Three are kept per bucket, so 18 in total. The first response is cached and is the only one used.

## Walk each list in order and keep the first three that pass
Checks, in this order. The first one that fails is the recorded reason.
1. Root README in Markdown, mostly English.
2. The README has a heading with one of: install, setup, set up, getting started, quick start, quickstart,
   development, usage, running, run locally, build. Under those headings there is at least one fenced block
   or indented command that installs or builds the project.
3. Following it needs no paid service, account, API key or token, no GPU, no phone or special device, no display,
   no Docker, and no macOS or Windows.
4. There is a path for a Linux terminal, and it uses the repo itself or its published package.
5. Not a list, course, dataset, mirror or set of notes.
6. At most one repo per owner.
7. Looks safe to run in a throwaway container. No malware, exploit, piracy, or attack tools.

A repo is never dropped because its guide looks wrong, or because of how a later run turns out.
Checks 1 and 2 are done by code. Checks 3 to 7 are read by hand, with the reason written down.

## Which commands become the plan
The first complete Linux path in the guide, in order, from getting the code or package to the first proof that it
works (its test, build, version or help command, or start of a server), if the guide gives one. If the guide offers
alternatives, take the first that needs only tools the guide lists. Commands are copied as written. When the guide
assumes the reader is in the clone but never says to clone, the plan starts with an implied clone and `cd`.

## Expected answers
Written by reading the repo's files at the pinned commit. Reading can't prove a guide works, so every answer keeps
`confirmed: null` until a person has checked the real logs. The expected answer is never edited after a run.
The corrected answer goes into `confirmed`.

## Corrections to the code, made before any candidate was read by hand
The first pass of check 2 forgot subheadings ("Installation" then "PyTorch") and installers run with `curl`.
Both fit the rule as written, so the code was fixed and run again on the same cached pages.

## Readings of the rules, settled while picking
- Check 3 covers the commands up to the first proof that it works. A key needed only for later features is fine.
- A package that must be downloaded by hand in a browser is not a terminal path (check 4).
- When the next command needs files the reader has to type in from the page, the plan stops before it.

`selection.json` has all 180 candidates with the decision and reason. `candidates.json` has the queries and date.

## The guide and the machine are kept apart
`truth.json` says what is true of the guide. `needs` lists what the guide relies on and at which step.
`machines.json` lists what our images lack. If a need is not met, the score expects `sandbox_difference` at that step.
This means an image change edits one file and no answers. `machines.json` was read from the Dockerfiles, not measured.
Because of this, an unmet need can hide a real docs bug at a later step. The hand check should look for that.

## The fresh set, picked 23 Dec 2026 after the first 18 were run
Two rules changed after reading those 18, so eight more repos were needed. They come from the same locked lists: three
more unread READMEs per bucket, in order, and every one that passed was kept. No machine had run them.
Passed over: hyperskills (needs a coding agent), skydex (needs a file you write), VoicEra and Platform (Docker),
langchain-examples and mindroom (keys), KiroCrew (README over our size limit), Posnic and openwhispr (need a display),
career-ops-ui (its main path sets up another project). None of the three in py-mid passed.
All eight are expected to work, so this set can show false alarms and needless "unclear". It can't show missed mistakes.
