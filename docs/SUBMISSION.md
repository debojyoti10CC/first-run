# Submission text

**Project:** First Run
**Track:** 02, Engineering at enterprise scale
**Repo:** https://github.com/debojyoti10CC/first-run
**Stack:** Python, GitHub Actions, Docker, Groq (gpt-oss-120b, others supported), Future AGI tracing and evals

**Problem.** You find an open source project, follow the setup guide, and it breaks. You can't tell if it's you or the
guide, so you leave. The maintainer never hears about it.

**What it does.** First Run follows a guide like a newcomer, on clean machines. It stops at the first broken step, works
out whether the guide is really to blame, suggests the smallest edit, and starts over from clean to prove it. A person
approves before a draft is written, and it never contacts the project.

**How it avoids making things up.** The model never decides the result. It can only pick commands a reader can see in the
guide, and code compares repeated runs on different machines to decide the cause. Each claim needs the command, its exit
code and an exact quote, and code drops claims that use words the step never showed. If the evidence doesn't settle it, the
answer is "unclear". We tested it on 26 real repos. The whole agent got 12 right, wrongly blamed one good guide,
and nearly every other answer was "unclear". We fixed the cause of that false alarm. It also missed one of three real mistakes. With steps written by hand, the judging rules alone got 16 and blamed no good guide. Calling every
failure a docs mistake gets 21 right, but wrongly blames 5 good projects.

**What Future AGI caught.** The model blamed an option the output never mentioned, and our check let it through. The
groundedness and context adherence evals scored it 0. We tightened the check and ran it again.

**AI use.** Claude wrote most of the code, tests and docs, directed by a person.

## Still needed
- [ ] Video link
- [x] Trace screenshot: docs/evidence/trace-vdo-ninja.jpg
- [x] Eval that scored 0: docs/evidence/eval-scored-0.jpg
- [ ] Team names
- [ ] What real people told us (INTERVIEWS.md)
