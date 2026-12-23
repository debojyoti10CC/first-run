# How First Run is put together

```mermaid
flowchart LR
  subgraph PC[Your computer, holds the keys]
    G[Guide at a fixed commit] --> P[Planner: model suggests steps]
    P --> C1{Code: word for word in the guide?}
    J[Judge: code only] -->|docs_wrong| F[Fixer: model suggests smallest edit]
    F --> C2{Code: small, safe, supported?}
    M[(Memory of tried fixes)] --- F
    J --> R[Report: claims checked against evidence]
    R --> H{Person approves}
    H --> D[Draft file, never sent]
  end
  subgraph GH[Throwaway GitHub runner, no secrets]
    A[Machine A twice] --> B[Machine B] --> C[Bare machine C]
  end
  C1 -->|plan| A
  C2 -->|edited guide's plan, from clean| A
  C -->|evidence as JSON| J
```

## The three machines
| | What it is | Why |
|---|---|---|
| A | Ubuntu 24.04, current Node, uv, Rust, system Python 3.12 | A developer's box. Runs twice, to catch flukes |
| B | Debian 12, Python 3.13, Node 22 | If only A fails, the guide isn't to blame |
| C | Ubuntu with only git, curl, sudo and what the guide says to have | Catches tools the guide forgot to mention |

A allows `pip install` outside a virtual environment, which stock Ubuntu refuses, because Python on macOS, Windows and python.org allows it. C keeps Ubuntu's rule.

## How a failure is judged
1. Did we run out of memory, disk or time? Ours, or unclear.
2. Did it pass from a clean restart? Network, if the error said so. Otherwise unclear.
3. Does it need Docker, a screen, a GPU or systemd? Our sandbox.
4. Is a command missing? Unclear if something inside the project's own script wanted it. Ours if the guide told you to have it. The guide's if it never mentions it and two kinds of machine, or the bare one, lack it. `npm`, `pip`, `conda`, `cargo` and `go` don't count, since using them already says what you need. Unclear if the guide shows another way to install the same thing.
5. Is it a network error? If well-known sites are down too, network. If they are up and the guide's own address is dead every time, the guide.
6. Is a file missing on every machine? The guide, but only if its own command names that exact file, the guide didn't ask the reader to write it, and memory, rate limits and outages are ruled out.
7. Did it fail on a name we filled in, like a placeholder? Unclear.
8. Anything else is unclear.

The rules are in `src/first_run/classify.py` and `judge` in `src/first_run/agent.py`. No model is called there.

A plan that installs the same thing two ways is refused before anything runs.

## What stops a bad change
- A fix can only edit the guide: one place, at most 4 lines and 300 characters.
- New download hosts and commands need support from the evidence or the repo.
- Every command it changes must keep its job: same script, target, package or folder, at the right name or path. Extra commands must be on a short list, such as installing a tool. Anything else is refused, so some good fixes are refused too. See `src/first_run/jobs.py`.
- New options must be on a short list too. `npm -v` can't stand in for `npm install`.
- Every command shown in the edit must be one we ran, wherever it appears in the text.
- If the fix only changes folder, or installs somewhere else, the next step has to pass as well.
- The edited guide goes through the same checks, then runs from clean. Only code can mark it proven.
- Failed fixes are remembered, so the agent doesn't repeat them. It gets at most 3 tries.
- A person approves in a terminal. The result is a local file. No code here can open an issue or pull request.

## What can still go wrong
- A step can lie by exiting 0. We flag leftover processes but can't stop every trick inside the container.
- Containers can send data out over HTTPS. There is nothing secret in them to send.
- Containers share the runner's kernel. The whole machine is thrown away after each job.
- Base images are pinned by tag, not digest.
