# First Run: telling a broken guide from a broken machine

## Problem
When a setup step fails, a newcomer can't tell if the guide, their machine or the network is to blame. A tool that reports
every failure as a docs mistake would send maintainers false reports.

## Method
A model turns the guide into steps. Code accepts only commands a reader can see in the guide. The steps run on throwaway
GitHub machines: twice on machine A, once on B, and once on a bare machine C when A and B don't already agree on a
failure. Code then compares the runs, probes well-known sites and the failing address, and returns one of five verdicts.
The default is "unclear". If the guide is at fault, a model suggests an edit of at most four lines. Code checks that the
edit is small, supported by evidence and still does the failing step's job, then the edited guide runs from clean.

## Test sets
18 public repos were picked by a written rule from GitHub search, across six groups by language and stars. Expected
answers were written by reading the repos and published before any run: 14 work, 3 have a docs mistake, 1 is unclear.
After reading those logs we changed two rules, so 8 more repos were taken from the same locked lists. All 8 were expected
to work. The baseline calls the guide wrong whenever any step fails.

## Results
| Set | Method | Right | False alarms | Missed mistakes | Said unclear |
|---|---|---|---|---|---|
| 18, rules fixed before the run | First Run | 11 | 0 | 1 of 3 | 7 |
| | Baseline | 14 | 4 | 0 of 3 | never |
| 8 fresh, rules fixed before the run | First Run | 5 | 0 | none in set | 3 |
| | Baseline | 7 | 1 | none in set | never |

One of the 7 "unclear" answers in the first set was the expected one. On the first 18, the changed rules score 16. That is
not a fair test, since the changes came from those logs.

**Misses.** Four were stock Ubuntu refusing `pip install` outside a virtual environment. Others needed systemd, a real
terminal, more memory, a newer Node, or a different start folder. One package failed to build on two of three machines.

**Whole agent.** Here the model reads the guide too, using a free model (gpt-oss-120b on Groq).

| Set | Right | False alarms | Missed mistakes | Said unclear |
|---|---|---|---|---|
| 18, first pass | 9 | 0 | 1 of 3 | 9 |
| 8 fresh | 3 | 1 | none in set | 4 |

- One right answer in the first pass is hollow: on diffusers the agent only cloned the repo.
- vdo.ninja and RL-ADN had failed in earlier runs that led to fixes, and vdo.ninja's report comes from slightly older code.
  So the 18 are not all first tries on one version.
- On the fresh 8, we had already read the logs from the rules test, but the agent had never run on them.
- The false alarm is PyVista. Its guide offers pip "or" conda. The agent ran both and blamed the guide for not mentioning
  conda. The first run on frozen code died on our own connection, so we count the re-run, which used slightly newer code.
  The other 7 ran on code frozen beforehand. Plans that take both options are now refused.
  One later run on the fixed code got PyVista right. The table keeps the false alarm.
- One fresh "unclear" wasn't about judging: the guide was too long for the model.
- We re-ran 10 of the 18 after fixing bugs from the first pass. One changed to right. One more was lost to a brief GitHub
  error, now retried.
- The same guide can get a different plan each time. On a later run of vdo.ninja the model forgot to mark a step as a
  server, and the verdict went from a proven fix to "unclear". Code now works that out from the port in the guide.
  The latest run proved a fix on all three machines again, on its second try.

**Two runs in detail.** On Climate-Shield it found a missing file and suggested no fix, since nothing in the
repo supported one. On vdo.ninja its first run marked a working fix as failed, because of our bug, and then published a
made-up cause. Future AGI's groundedness and context adherence evals both scored that claim 0. After fixes, a second run
proved an edit on all three machines.

| vdo.ninja run | Groundedness | Context adherence |
|---|---|---|
| Before | 0.67 (9 items) | 0.83 (9 items) |
| After | 0.83 (6 items) | 1.00 (6 items) |

One run each on one repo. This shows the evals found a bug. It doesn't measure a trend.

## Independent review
A separate Claude agent that had not seen the build attacked the code three times. The first time it got empty fixes such as
`pip -V` marked proven, got the guide blamed for memory, GPU and rate-limit failures, and hid commands in link titles and
image text. We refused those cases one by one. The second time it got through again with `npm init -y && npm install`, which
makes up the missing file. So we stopped listing bad edits and listed good ones: a changed command must keep its job, and an
extra command must be a known kind of setup. Hidden text is now found by rendering the page. The third time it swapped
`npm install` for `npm -v`, made up the missing file with `pnpm init`, and got the guide blamed for a bug inside a project's
own script. Options are now a short allowed list too, and a missing file or tool counts against the guide only if the
guide's own command asked for it. All these cases are tests. No fourth review has checked the last fixes.

The rules table comes from the rules as they stood before any review. The current rules score 16 of 18 and 5 of 8,
the same as the rules just before the reviews.

## Limits
- 3 docs mistakes is too few to estimate how many we miss.
- Claude wrote the expected answers and read the logs. No person has checked them.
- Step lists in the rules table were written by hand, so planning mistakes only show in the whole-agent table.
- The list of allowed edits is short on purpose, so some good fixes are refused.
- We can't see a command that succeeds but does the wrong thing, or test guides needing Docker, a GPU or a screen.

## Related work
Docs Runner also runs quickstarts in a sandbox. By its README, a model labels each failure as docs or environment. We use
repeated runs on different machines, and test the fix from a clean start. No code was copied.

Claude (Anthropic) wrote most of the code, tests and this text, directed by a person.
