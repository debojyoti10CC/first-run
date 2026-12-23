"""SYNTHETIC spans and made-up keys. Nothing here is sent anywhere."""
import json

import pytest

from first_run import tracing

pytest.importorskip("fi_instrumentation")


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    for name in ("FI_API_KEY", "FI_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tracing, "_provider", None)
    monkeypatch.setattr(tracing, "_tracer", None)
    monkeypatch.setattr(tracing, "_told", False)
    monkeypatch.setattr(tracing, "_from_file", {})


@pytest.fixture
def out(tmp_path):
    """Spans written to a local file with OpenTelemetry's own console exporter."""
    from opentelemetry.sdk.trace.export import ConsoleSpanExporter
    path = tmp_path / "spans.jsonl"
    with path.open("w", encoding="utf-8") as f:
        assert tracing.setup(ConsoleSpanExporter(out=f, formatter=lambda s: s.to_json(indent=None) + "\n"))

        def read():
            tracing.flush()
            f.flush()
            return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        yield read
        tracing._provider.shutdown()


def test_without_keys_it_does_nothing_and_says_so_once(capsys):
    assert tracing.setup() is False
    assert tracing.setup() is False
    assert capsys.readouterr().err.count("Tracing is off") == 1
    with tracing.span("x", "TOOL", input="a") as s:
        s.set("output", {"b": 1})
        assert s.trace_id is None


def test_spans_nest_and_carry_kind_and_project(out):
    with tracing.span("run", "AGENT", input="guide") as parent:
        with tracing.span("step", "TOOL", tool="executor", exit_code=1) as child:
            child.set("output", {"stderr": "boom"})
        assert parent.trace_id == child.trace_id
    step, run = out()
    assert step["parent_id"] == run["context"]["span_id"]
    assert run["attributes"]["gen_ai.span.kind"] == "AGENT"
    assert run["attributes"]["input.value"] == "guide"
    assert step["attributes"]["exit_code"] == 1
    assert json.loads(step["attributes"]["output.value"]) == {"stderr": "boom"}
    assert run["resource"]["attributes"]["project_name"] == "first-run"
    assert run["resource"]["attributes"]["project_type"] == "observe"


def test_keys_are_hidden_everywhere(out, monkeypatch):
    secret = "made-up-value-for-this-test"
    monkeypatch.setenv("SOME_API_KEY", secret)
    pattern = "gsk_" + "a" * 30
    with pytest.raises(RuntimeError):
        with tracing.span(f"call {secret}", "LLM", input="x" * (tracing.MAX_CHARS - 5) + secret, note=pattern):
            raise RuntimeError(f"bad key {secret}")
    text = json.dumps(out())
    assert secret not in text and secret[:10] not in text and pattern not in text
    assert "[hidden]" in text


def test_a_key_that_is_only_in_the_env_file_is_hidden(monkeypatch):
    monkeypatch.setattr(tracing, "_from_file", {"SOME_API_KEY": "made-up-value-in-a-file"})
    assert tracing.scrub("x made-up-value-in-a-file") == "x [hidden]"


def test_long_values_are_capped(out):
    with tracing.span("big", "TOOL", output="y" * 50_000):
        pass
    value = out()[0]["attributes"]["output.value"]
    assert len(value) < tracing.MAX_CHARS + 60 and "cut 42000 characters" in value


def test_error_marks_the_span(out):
    with pytest.raises(ValueError):
        with tracing.span("bad", "GUARDRAIL"):
            raise ValueError("nope")
    assert out()[0]["status"]["status_code"] == "ERROR"


def test_unknown_kind_is_refused():
    with pytest.raises(ValueError):
        with tracing.span("x", "MAGIC"):
            pass
