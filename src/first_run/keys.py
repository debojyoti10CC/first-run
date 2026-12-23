"""python -m first_run.keys: paste keys at a hidden prompt. They go into .env and nowhere else."""
from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from getpass import getpass
from pathlib import Path

ASK = {"FI_API_KEY": "Future AGI API key", "FI_SECRET_KEY": "Future AGI secret key", "GROQ_API_KEY": "Groq API key"}


def save(path: Path, new: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    for name, value in new.items():
        at = next((i for i, x in enumerate(lines) if x.strip().startswith(name + "=")), None)
        if at is None:
            lines.append(f"{name}={value}")
        else:
            lines[at] = f"{name}={value}"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def groq_says(key: str) -> str:
    ask = urllib.request.Request("https://api.groq.com/openai/v1/models",
                                 headers={"Authorization": f"Bearer {key}", "User-Agent": "first-run"})
    try:
        with urllib.request.urlopen(ask, timeout=20):
            return "Groq accepted the key."
    except urllib.error.HTTPError as e:
        return f"Groq refused the key (HTTP {e.code})."
    except OSError:
        return "Could not reach Groq to check the key."


def main() -> None:
    if not sys.stdin.isatty():
        sys.exit("Run this in a terminal.")
    print("Paste each key and press Enter. Nothing shows while you paste. Press Enter alone to skip one.\n")
    new = {}
    for name, label in ASK.items():
        while value := getpass(f"{label}: ").strip().strip("'\""):
            half = len(value) // 2
            if half >= 16 and value[:half] == value[half:]:
                value = value[:half]  # pasted twice
            if re.fullmatch(r"[\w.-]{16,200}", value):
                new[name] = value
                print(f"  got it, {len(value)} characters")
                break
            print("  that doesn't look like a key, try again")
    if new:
        save(Path(".env"), new)
        print("\nSaved in .env.")
    if "GROQ_API_KEY" in new:
        print(groq_says(new["GROQ_API_KEY"]))


if __name__ == "__main__":
    main()
