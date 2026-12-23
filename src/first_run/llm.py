"""One small door to a model: send text, get JSON that matches a schema.

Plain HTTPS from the standard library. Keys come from .env or the environment and never leave this file
except in the request header.
"""
from __future__ import annotations

import json
import os
import re
import socket
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

# Model ids and endpoints were read from each provider's docs on 23 Dec 2026.
# prompt_chars: Groq's documented base limit is 8K tokens a minute, so a bigger prompt could never be sent.
PROVIDERS = {
    "groq": {"key": "GROQ_API_KEY", "model": "openai/gpt-oss-120b", "output_tokens": 3000, "prompt_chars": 16_000,
             "url": "https://api.groq.com/openai/v1/chat/completions"},
    "gemini": {"key": "GEMINI_API_KEY", "model": "gemini-3.8-flash", "output_tokens": 8000, "prompt_chars": 200_000,
               "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"},
    "openai": {"key": "OPENAI_API_KEY", "model": "gpt-6-luna", "output_tokens": 8000, "prompt_chars": 200_000,
               "url": "https://api.openai.com/v1/chat/completions"},
    "anthropic": {"key": "ANTHROPIC_API_KEY", "model": "claude-opus-5-6", "output_tokens": 8000,
                  "prompt_chars": 200_000, "url": "https://api.anthropic.com/v1/messages"},
}
MAX_REPLY = 2_000_000
MAX_WAIT = 65
BUSY_WAITS = 5


class ModelError(Exception):
    """The model could not give a usable answer."""


class NoKey(ModelError):
    pass


class OutOfCalls(ModelError):
    pass


class _Retry(Exception):
    def __init__(self, why: str, wait: float = 0, busy: bool = False):
        super().__init__(why)
        self.wait, self.busy = wait, busy


class _Silent:
    def set(self, key, value):
        pass


@contextmanager
def span(name: str, kind: str, **attributes):
    """tracing.span when it is there, otherwise nothing."""
    try:
        from . import tracing
    except ImportError:
        yield _Silent()
        return
    with tracing.span(name, kind, **attributes) as s:
        yield s if s is not None else _Silent()


def load_env(path: Path = Path(".env")) -> dict:
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, eq, value = line.strip().removeprefix("export ").partition("=")
            if eq and not name.startswith("#"):
                values[name.strip()] = value.strip().strip("'\"")
    values.update({k: v for k, v in os.environ.items() if v})
    return values


def schema_problem(value, schema: dict, at: str = "reply") -> str | None:
    """The part of JSON Schema we use: type, enum, properties, required, items."""
    kinds = schema.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    fits = {"object": isinstance(value, dict), "array": isinstance(value, list), "string": isinstance(value, str),
            "integer": isinstance(value, int) and not isinstance(value, bool), "boolean": isinstance(value, bool),
            "null": value is None}
    if not any(fits.get(k) for k in kinds):
        return f"{at} should be {' or '.join(map(str, kinds))}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{at} is not one of the allowed values"
    if isinstance(value, dict):
        props = schema.get("properties", {})
        if missing := [k for k in schema.get("required", []) if k not in value]:
            return f"{at} is missing {missing[0]}"
        if any(k not in props for k in value):
            return f"{at} has a field that was not asked for"
        for k, v in value.items():
            if bad := schema_problem(v, props[k], f"{at}.{k}"):
                return bad
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            if bad := schema_problem(v, schema["items"], f"{at}[{i}]"):
                return bad
    return None


def obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def arr(items: dict) -> dict:
    return {"type": "array", "items": items}


STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}


def maybe(kind: str) -> dict:
    return {"type": [kind, "null"]}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # a redirect would carry the key to another address
        return None


def _post(url: str, headers: dict, body: dict, timeout: int) -> dict:
    req = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "User-Agent": "first-run", **headers})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            data = r.read(MAX_REPLY + 1)
    except urllib.error.HTTPError as e:
        detail = e.read(2000).decode("utf-8", "replace")
        if e.code in (408, 409, 429) or e.code >= 500:
            try:
                wait = float(e.headers.get("retry-after") or 5)
            except ValueError:
                wait = 5
            raise _Retry(f"HTTP {e.code}: {detail[:300]}", wait, busy=e.code == 429) from None
        if e.code == 400 and re.search(r"failed_generation|json_validate_failed|Generated JSON", detail):
            raise _Retry(f"the reply did not fit the format: {detail[:300]}") from None  # the model's slip, not our request
        raise ModelError(f"HTTP {e.code}: {detail[:300]}") from None
    except (urllib.error.URLError, socket.timeout, ConnectionError) as e:
        raise _Retry(f"no answer from the model service: {e}", 3) from None
    if len(data) > MAX_REPLY:
        raise ModelError("the reply was too large")
    try:
        return json.loads(data)
    except ValueError:
        raise _Retry("the service did not send JSON") from None


class Model:
    def __init__(self, provider: str, key: str, model: str = "", max_calls: int = 12, timeout: int = 120):
        if provider not in PROVIDERS:
            raise NoKey(f"Unknown provider. Set FIRST_RUN_PROVIDER to one of: {', '.join(PROVIDERS)}.")
        if not key:
            raise NoKey(f"No key found. Put {PROVIDERS[provider]['key']} in .env.")
        self.provider, self._key = provider, key
        self.settings = PROVIDERS[provider]
        self.model = model or self.settings["model"]
        self.prompt_chars = self.settings["prompt_chars"]
        self.max_calls, self.timeout = max_calls, timeout
        self.usage = {"model_calls": 0, "input_tokens": 0, "output_tokens": 0}

    def __repr__(self) -> str:
        return f"Model({self.provider}, {self.model})"

    @property
    def name(self) -> str:
        return f"{self.provider}/{self.model}"

    @classmethod
    def from_env(cls, max_calls: int = 12) -> "Model":
        env = load_env()
        provider = env.get("FIRST_RUN_PROVIDER", "").strip().lower()
        if not provider:
            provider = next((p for p, s in PROVIDERS.items() if env.get(s["key"])), "")
        if not provider:
            raise NoKey("No model key found. Copy .env.example to .env and fill in one of: "
                        + ", ".join(s["key"] for s in PROVIDERS.values()) + ".")
        key = env.get(PROVIDERS[provider]["key"], "") if provider in PROVIDERS else ""
        return cls(provider, key, env.get("FIRST_RUN_MODEL", ""), max_calls)

    def _send(self, system: str, user: str, schema: dict, name: str) -> str:
        """One HTTPS call. Returns the reply text and adds up the tokens."""
        limit = self.settings["output_tokens"]
        if self.provider == "anthropic":
            r = _post(self.settings["url"], {"x-api-key": self._key, "anthropic-version": "2026-10-21"}, {
                "model": self.model, "max_tokens": limit, "system": system,
                "messages": [{"role": "user", "content": user}],
                "output_config": {"format": {"type": "json_schema", "schema": schema}}}, self.timeout)
            used = r.get("usage") or {}
            self._count(sum(used.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens",
                                                       "cache_creation_input_tokens")), used.get("output_tokens"))
            if r.get("stop_reason") != "end_turn":
                raise _Retry(f"the model stopped early ({r.get('stop_reason')})")
            text = [b.get("text") for b in r.get("content") or [] if b.get("type") == "text"]
            return text[-1] if text else ""
        body = {"model": self.model, "max_completion_tokens": limit,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": name, "strict": True, "schema": schema}}}
        if "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"
        r = _post(self.settings["url"], {"Authorization": f"Bearer {self._key}"}, body, self.timeout)
        used = r.get("usage") or {}
        self._count(used.get("prompt_tokens"), used.get("completion_tokens"))
        choice = (r.get("choices") or [{}])[0]
        if choice.get("finish_reason") != "stop":
            raise _Retry(f"the model stopped early ({choice.get('finish_reason')})")
        return (choice.get("message") or {}).get("content") or ""

    def _count(self, sent, got) -> None:
        self.usage["input_tokens"] += sent or 0
        self.usage["output_tokens"] += got or 0

    def _scrub(self, text: str) -> str:
        return re.sub(r"\borg[-_]\w+", "[account]", text.replace(self._key, "[key]"))

    def ask(self, system: str, user: str, schema: dict, name: str) -> dict:
        if len(system) + len(user) > self.prompt_chars * 1.25:
            raise ModelError(f"The text is too long for {self.name}. Use a provider with a bigger limit.")
        problem, turn, waits = "", 0, 0
        while turn < 2:
            if self.usage["model_calls"] >= self.max_calls:
                raise OutOfCalls(f"Reached the limit of {self.max_calls} model calls for this run.")
            self.usage["model_calls"] += 1
            before = dict(self.usage)
            wait, busy = 0.0, False
            with span(f"model: {name}", "LLM", model=self.model, provider=self.provider) as s:
                s.set("input", f"{system}\n\n{user}")
                try:
                    text = self._send(system, user, schema, name)
                    s.set("output", self._scrub(text))
                    value = json.loads(text)
                    problem = schema_problem(value, schema) or ""
                    if not problem:
                        return value
                except _Retry as e:
                    problem, wait, busy = self._scrub(str(e)), e.wait, e.busy
                except ValueError:
                    problem = "the reply was not valid JSON"
                except ModelError as e:
                    raise ModelError(self._scrub(str(e))) from None
                finally:
                    for k in ("input_tokens", "output_tokens"):
                        s.set(k, self.usage[k] - before[k])
                    if problem:
                        s.set("problem", problem)
            if wait > MAX_WAIT:
                break
            if busy and waits < BUSY_WAITS:
                # Free plans allow so many tokens a minute. The model never saw this call, so it doesn't count as a try.
                waits += 1
                self.usage["model_calls"] -= 1
                time.sleep(max(wait, 5) + 5 * waits)
                continue
            if turn == 0 and wait:
                time.sleep(wait)
            turn += 1
        raise ModelError(f"No usable answer from {self.name}: {problem}")
