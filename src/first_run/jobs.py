"""Does an edited step still do the job of the step it replaces?

A list of bad edits never ends, so this is a list of good ones. Each command that was replaced needs a
counterpart that does the same job. Anything extra must be a known kind of setup command. The rest is refused,
which means some good fixes are refused too. We would rather miss a fix than call a useless one proven.
"""
from __future__ import annotations

import re
import shlex
from difflib import SequenceMatcher

PROGRAM = {"python3": "python", "py": "python", "pip3": "pip", "nodejs": "node", "pushd": "cd", ".": "source"}
NODE = {"npm", "yarn", "pnpm", "bun"}
LOCKS = {"yarn": {"yarn.lock"}, "pnpm": {"pnpm-lock.yaml"}, "bun": {"bun.lock", "bun.lockb"}, "npm": {"package-lock.json", "package.json"}}
INSTALL = {"install", "i", "ci", "add", "sync"}
SYSTEM = {"apt-get", "apt"}
INSTALLERS = NODE | SYSTEM | {"pip", "pipx", "uv", "poetry", "pipenv", "bundle", "cargo", "go", "composer", "gem", "conda"}
MANIFEST = re.compile(r"(?:requirements[\w.-]*|constraints[\w.-]*)\.(?:txt|in)$|(?:pyproject\.toml|setup\.py|environment\.ya?ml)$")
VALUED = {"--prefix", "-C", "--directory", "--cwd", "--workspace", "-w", "--filter", "--branch", "-b", "--depth", "-c"}
RUNNERS = {"make", "just", "task", "rake"}
BUILD_FOLDERS = {"build", "_build"}
OPERATORS = {"&&", "||", "|", ";", "&", "\n"}


def split(run: str) -> list[list[str]]:
    """The commands inside one step, as words. Quotes and folders are kept as the shell would read them."""
    out: list[list[str]] = []
    for text in run.replace("\\\n", " ").split("\n"):
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split, lex.commenters = True, "#"
        words: list[str] = []
        try:
            tokens = list(lex)
        except ValueError:
            tokens = text.split()
        for w in [*tokens, "\n"]:
            if w in OPERATORS:
                if words:
                    out.append(words)
                words = []
            else:
                words.append(w)
    return out


def tidy(words: list[str]) -> list[str]:
    """One spelling for commands that mean the same thing."""
    while words and (words[0] == "sudo" or re.match(r"[A-Za-z_]\w*=", words[0])):
        words = words[1:]
    if not words:
        return []
    head, rest = PROGRAM.get(words[0], words[0]), words[1:]
    if words[0] == "py" and rest and re.fullmatch(r"-\d(?:\.\d+)?", rest[0]):
        rest = rest[1:]
    if head == "python" and rest[:1] == ["-m"] and len(rest) > 1:
        head, rest = PROGRAM.get(rest[1], rest[1]), rest[2:]
    if head == "python" and rest[:2] == ["setup.py", "install"]:
        return ["pip", "install", "."]
    if head == "docker-compose":
        return ["docker", "compose", *rest]
    if head in ("bash", "sh") and rest and not rest[0].startswith("-"):
        return ["script", *rest]
    if head.startswith("./") or ("/" in head and head.endswith(".sh")):
        return ["script", head, *rest]
    if head in NODE:
        if rest[:1] == ["run"]:
            return [head, *rest]
        if not rest or rest[0] in INSTALL or rest[0].startswith("-"):
            return [head, "install", *(rest[1:] if rest and rest[0] in INSTALL else rest)]
        if head != "npm" or rest[0] in ("start", "test"):
            return [head, "run", *rest]
    return [head, *rest]


def _operands(words: list[str]) -> list[str]:
    out, skip = [], False
    for w in words:
        if skip:
            skip = False
        elif w in VALUED:
            skip = True
        elif not w.startswith("-"):
            out.append(w)
    return out


def _flags(words: list[str]) -> set[str]:
    return {w for w in words if w.startswith("-")}


def _base(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1]


def _like(a: str, b: str) -> bool:
    """A rename or a typo. `install` and `uninstall` look alike and are opposites."""
    a, b = a.lower(), b.lower()
    if any(x in (p + y for p in ("un", "de", "dis", "no", "no-")) for x, y in ((a, b), (b, a))):
        return False
    return a == b or SequenceMatcher(None, a, b).ratio() >= 0.75


def _folders(files: list[str]) -> set[str]:
    return {"/".join(f.split("/")[:i]) for f in files for i in range(1, f.count("/") + 1)}


def _in_repo(path: str, name: str, known: set[str]) -> bool:
    path = re.sub(r"^(?:\.{1,2}/)+", "", path).rstrip("/")
    if path.lower().startswith(name.lower() + "/"):
        path = path[len(name) + 1:]
    return bool(path) and any(k == path or k.endswith("/" + path) for k in known)


def _same_operand(a: str, b: str, name: str, files: list[str]) -> bool:
    if a == b:
        return True
    if "://" in a and "://" in b:  # where it may point is checked elsewhere. Here it must fetch the same kind of thing.
        return _like(_base(a), _base(b)) or ("install" in a and "install" in b)
    return _in_repo(b, name, set(files)) and _like(_base(a), _base(b))


def _pair_up(old: list[str], new: list[str], same) -> bool:
    """Each old item has its own counterpart in new."""
    left = list(new)
    for o in old:
        hit = next((n for n in left if n == o), None) or next((n for n in left if same(o, n)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def same_job(old: list[str], new: list[str], name: str, files: list[str]) -> bool:
    o, n = tidy(old), tidy(new)
    if not o or not n:
        return False
    if o == n:
        return True
    if o[0] == "cd":
        if n[0] != "cd" or len(n) != 2 or len(o) < 2:
            return False
        a, b = o[1], n[1]
        return _like(_base(a), _base(b)) and (_in_repo(b, name, _folders(files)) or b.strip("./").lower() == name.lower())
    if o[0] in NODE and n[0] in NODE:
        if o[0] != n[0] and not LOCKS[n[0]] & {_base(f) for f in files}:
            return False
    elif o[0] != n[0]:
        return False
    if o[0] in INSTALLERS and len(o) > 1 and o[1] in INSTALL:
        if len(n) < 2 or n[1] not in INSTALL or ("-g" in n) != ("-g" in o) or _flags(n) & {"-h", "-V", "--download-only", "--no-deps"} - _flags(o):
            return False
        project = lambda w: re.match(r"\.(?:/|\[|$)", w) or MANIFEST.search(w)  # noqa: E731
        want, got = _operands(o[2:]), _operands(n[2:])
        if any(MANIFEST.search(w) and not _in_repo(w, name, set(files)) for w in got if w not in want):
            return False
        if not want or all(map(project, want)):
            extras = {x for w in want for m in re.findall(r"\[([^\]]+)", w) for x in m.split(",")}
            return all(map(project, got)) and bool(got) == bool(want) and all(re.search(rf"[\[,]{re.escape(x)}[\],]", " ".join(got)) for x in extras)
        return _pair_up(want, got, lambda x, y: not project(y) and _like(x, y))
    if o[0] in NODE and o[1:2] == ["run"]:
        a, b = _operands(o[2:]), _operands(n[2:])
        return (n[1:2] == ["run"] and _flags(n) <= _flags(o) | {"--prefix", "-C"} and len(a) == len(b) > 0
                and (a[0] == b[0] or _like(a[0], b[0]) or b[0].startswith(a[0] + ":")) and a[1:] == b[1:])
    if o[0] in RUNNERS:
        a, b = _operands(o[1:]), _operands(n[1:])
        return _flags(n) <= _flags(o) | {"-C", "-f"} and len(a) == len(b) and all(map(_like, a, b))
    # Anything else: same program, and every argument has a counterpart. Nothing dropped, nothing added.
    a, b = _operands(o[1:]), _operands(n[1:])
    return (len(a) == len(b) and not (_flags(n) - _flags(o)) & {"-h", "-V", "-v", "-n", "-q", "-t", "-I", "-c", "-e"}
            and _pair_up(a, b, lambda x, y: _same_operand(x, y, name, files)))


def supports(words: list[str], before: list[str] | None, name: str, files: list[str]) -> bool:
    """Extra commands a fix may add: things that install, fetch or switch on. Never things that make up what was missing."""
    w = tidy(words)
    if not w:
        return False
    head, rest, plain = w[0], w[1:], _operands(w[1:])
    if head in SYSTEM:
        return plain == ["update"] or (plain[:1] == ["install"] and len(plain) > 1)
    if head in INSTALLERS and rest[:1] and rest[0] in INSTALL:
        return True
    if head in ("curl", "wget"):
        return any("://" in p for p in plain)
    if head in ("sh", "bash"):  # only as the end of `curl address | sh`
        return bool(before) and tidy(before)[:1] in (["curl"], ["wget"]) and not plain
    if head == "cd":
        return len(rest) == 1 and (rest[0] in ("..", "../..", name) or _in_repo(rest[0], name, _folders(files)))
    if head in ("venv", "virtualenv"):
        return len(plain) == 1 and bool(re.fullmatch(r"\.?v?env\d*", plain[0]))
    if head == "source":
        return len(rest) == 1 and bool(re.search(r"(?:/bin/activate|/\.cargo/env|/\.bashrc|/nvm\.sh)$", rest[0]))
    if head == "corepack":
        return rest[:1] == ["enable"]
    if head == "nvm":
        return rest[:1] in (["install"], ["use"])
    if head == "git":
        return rest[:2] in (["submodule", "update"], ["submodule", "init"], ["lfs", "install"], ["lfs", "pull"]) or (rest[:1] == ["clone"] and len(plain) == 2)
    if head == "export":
        return len(rest) == 1 and rest[0].startswith("PATH=") and "$PATH" in rest[0]
    if head == "chmod":
        return rest[:1] == ["+x"] and len(rest) == 2 and _in_repo(rest[1], name, set(files))
    if head == "cp":  # `cp .env.example .env`, where the example is really there
        return (len(rest) == 2 and _in_repo(rest[0], name, set(files)) and bool(re.search(r"example|sample|template|\.dist|default", _base(rest[0]), re.I))
                and _base(rest[1]) in _base(rest[0]))
    if head == "mkdir":  # CMake and Meson projects are built in a folder the reader makes
        return bool(plain) and set(plain) <= BUILD_FOLDERS and bool({"CMakeLists.txt", "meson.build"} & set(files))
    if head in NODE and rest[:1] == ["run"]:
        return len(plain) == 2 and not _flags(rest)
    if head in RUNNERS:
        return len(plain) == 1 and not _flags(rest)
    return False


def why_not(removed: list[str], added: list[str], name: str, files: list[str]) -> str | None:
    """None when every replaced command still has its counterpart, in order, and everything else is a known kind of setup."""
    todo = [p for r in removed for p in split(r)]
    for run in added:
        before = None
        for part in split(run):
            if todo and same_job(todo[0], part, name, files):
                todo.pop(0)
            elif not supports(part, before, name, files):
                return f"We can't tell what {' '.join(part)[:80]!r} has to do with the step that failed."
            before = part
    if todo:
        return f"The edited guide no longer does what {' '.join(todo[0])[:80]!r} was for."
    return None


def only_moves(run: str) -> bool:
    """`cd x` working shows that a folder exists, and not that it is the right one."""
    return all(tidy(p)[:1] == ["cd"] for p in split(run))
