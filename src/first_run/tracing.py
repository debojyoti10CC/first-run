"""Send traces to Future AGI when its keys are set. Without them, everything here does nothing.

    setup()
    with span("plan", "CHAIN", input=guide) as s:
        s.set("output", plan)

Model calls go over plain HTTPS, not the OpenAI package, so traceai-openai would see nothing.
They are traced as LLM spans instead.
"""
from __future__ import annotations

import json
import os
import re
import sys
from contextlib import contextmanager

MAX_CHARS = 8000
PROJECT = "first-run"
KINDS = {"AGENT", "CHAIN", "TOOL", "LLM", "GUARDRAIL", "EVALUATOR"}
NAMES = {
    "input": "input.value", "output": "output.value", "session": "session.id",
    "tool": "gen_ai.tool.name", "model": "gen_ai.request.model", "provider": "gen_ai.provider.name",
    "input_tokens": "gen_ai.usage.input_tokens", "output_tokens": "gen_ai.usage.output_tokens",
    "total_tokens": "gen_ai.usage.total_tokens",
}
SECRET_NAME = re.compile(r"KEY|SECRET|TOKEN|PASSWORD", re.I)
SECRET_TEXT = re.compile(
    r"sk-[\w-]{16,}|gsk_\w{16,}|AIza[\w-]{20,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|AKIA[A-Z0-9]{16}"
    r"|(?<=Bearer )[\w.~+/=-]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END|$)")

_provider = None
_tracer = None
_told = False
_from_file: dict = {}  # keys in .env that never reach os.environ, kept only so they can be hidden


def scrub(value):
    """Hide keys, then cap the size. In that order, so a cut can't leave half a key behind."""
    if isinstance(value, (list, tuple)):
        return tuple(scrub(v) for v in value)
    if not isinstance(value, str):
        return value
    for name, secret in {**_from_file, **os.environ}.items():
        if len(secret) >= 8 and SECRET_NAME.search(name):
            value = value.replace(secret, "[hidden]")
    value = SECRET_TEXT.sub("[hidden]", value)
    return value if len(value) <= MAX_CHARS else value[:MAX_CHARS] + f"\n[... cut {len(value) - MAX_CHARS} characters ...]"


def _scrubbed(exporter):
    """Wrap an exporter so nothing leaves this machine unscrubbed, including error text."""
    from opentelemetry.sdk.trace import Event, ReadableSpan
    from opentelemetry.sdk.trace.export import SpanExporter
    from opentelemetry.trace import Status

    def clean(attributes):
        return {k: scrub(v) for k, v in (attributes or {}).items()}

    class Scrubbed(SpanExporter):
        def export(self, spans):
            return exporter.export([ReadableSpan(
                name=scrub(s.name), context=s.context, parent=s.parent, resource=s.resource,
                attributes=clean(s.attributes), links=s.links, kind=s.kind,
                events=[Event(e.name, clean(e.attributes), e.timestamp) for e in s.events],
                status=Status(s.status.status_code, scrub(s.status.description)),
                start_time=s.start_time, end_time=s.end_time,
                instrumentation_scope=s.instrumentation_scope) for s in spans])

        def shutdown(self):
            exporter.shutdown()

        def force_flush(self, timeout_millis=30000):
            return exporter.force_flush(timeout_millis)

    return Scrubbed()


def setup(exporter=None) -> bool:
    """Turn tracing on. `exporter` replaces the Future AGI one, for tests. Returns whether it is on."""
    global _provider, _tracer, _told, _from_file
    if _provider:
        return True
    if exporter is None and not (os.environ.get("FI_API_KEY") and os.environ.get("FI_SECRET_KEY")):
        if not _told:
            print("Tracing is off: FI_API_KEY and FI_SECRET_KEY are not set.", file=sys.stderr)
            _told = True
        return False
    try:
        from .llm import load_env
        _from_file = load_env()
        from fi_instrumentation import HTTPSpanExporter, register
        from fi_instrumentation.fi_types import ProjectType
        # register() flushes and shuts down on normal exit.
        _provider = register(project_name=PROJECT, project_type=ProjectType.OBSERVE, verbose=False,
                             span_exporter=_scrubbed(exporter or HTTPSpanExporter()))
        _tracer = _provider.get_tracer("first_run")
    except Exception as e:  # tracing must never stop a run
        print(f"Tracing is off: {type(e).__name__}: {scrub(str(e))}", file=sys.stderr)
        _provider = _tracer = None
        return False
    return True


class Span:
    def __init__(self, otel=None):
        self._otel = otel

    @property
    def trace_id(self) -> str | None:
        return format(self._otel.get_span_context().trace_id, "032x") if self._otel else None

    def set(self, key: str, value) -> None:
        if self._otel is None or value is None:
            return
        if not isinstance(value, (str, int, float, bool)):
            value = json.dumps(value, ensure_ascii=False, default=str)
        self._otel.set_attribute(NAMES.get(key, key), value)


@contextmanager
def span(name: str, kind: str, **attributes):
    if kind not in KINDS:
        raise ValueError(f"unknown span kind {kind}")
    if _tracer is None:
        yield Span()
        return
    with _tracer.start_as_current_span(name) as otel:
        s = Span(otel)
        s.set("gen_ai.span.kind", kind)
        for k, v in attributes.items():
            s.set(k, v)
        yield s


def flush() -> None:
    if _provider:
        _provider.force_flush()
