# Explaining First Run out loud

## In one breath
First Run follows a project's setup guide on clean machines, works out whether the guide is really to blame when a step
fails, and proves a small fix by starting over.

## One run, step by step
1. It downloads the guide at one exact version.
2. An AI model picks out the steps. Code checks each one appears in the guide word for word.
3. The steps go to a throwaway GitHub machine. Nothing runs on your laptop.
4. If a step fails, it starts again from clean, then tries another kind of machine.
5. Code compares the results: the guide, our machine, the network, or unclear.
6. If the guide is to blame, the model suggests a small edit. Code refuses edits that hide errors, delete steps, swap in
   an easier command or add unknown downloads.
7. The edited guide runs from clean. It counts as proven only if it passes on every machine that failed, and on two kinds.
8. A person reads it and approves. The result is a draft file.

## Questions mentors may ask
**What stops it from pushing a bad change?** It can't push at all. There is no code that opens an issue or pull request.

**Does it work on a real repo?** Yes, the test set is real public repos picked by a written rule.

**How do you know it isn't making things up?** The model never decides the result. Every claim needs a word-for-word
quote from the output. That wasn't enough once: a made-up cause got through with a true quote beside it. A Future AGI
eval scored it 0, and we tightened the check.

**What if a README tells your AI to do something bad?** The model can only pick commands a reader can see in the guide.
Those run on a machine with nothing to steal, which is deleted after.

**Why not just ask a chatbot if the README is right?** It can only guess. We run it.

**How is this different from Docs Runner?** Docs Runner also runs quickstarts in a sandbox, and we credit it. Its README
says a model labels failures as docs or environment. We decide by repeating on different machines, and we prove a fix
from a clean start.

**What does "unclear" mean?** We couldn't tell. We'd rather say that than blame a project wrongly.

**What is it bad at?** Steps that need Docker, a GPU or a screen, steps written only in words, and commands that succeed
but do the wrong thing.

**How often is it right?** The whole agent got 9 of 18, then 3 of 8 fresh repos. Most of the rest came out "unclear". It missed
one of three real mistakes and wrongly blamed one good guide. The judging rules alone, with steps written by hand, got 11 of 18
on the first try and blamed no good guide.

**Tell me about the false alarm.** PyVista's guide says `pip install`, "or via conda". The agent ran both, found no conda on
our machines, and blamed the guide. Nothing was sent, since a person has to approve first. Now code refuses a plan that takes
both options. We ran it once more after that and it got PyVista right, but the false alarm stays in our score.

**Isn't 3 of 8 bad?** It's low, and we say so. Four of the 5 misses were "I don't know", not a false report. One of those was a
guide too long for the free model.

**Wouldn't something simpler do better?** "Any failure means the guide is wrong" gets 14 of 18. It also blames 4 good
projects. Our judging rules blamed none, and the whole agent blamed 1 across 26 repos. We'd rather be unsure than send a maintainer a false report.

**Who wrote the code?** Claude wrote most of it, directed by a person. We say so in the README.

**Who have you talked to?** Answer this one with real interviews. Use INTERVIEWS.md first. Don't make any up.
