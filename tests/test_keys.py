"""Synthetic values only."""
from first_run.keys import save


def test_save_replaces_only_the_named_lines(tmp_path):
    f = tmp_path / ".env"
    f.write_text("# note\nFI_API_KEY=\nFIRST_RUN_PROVIDER=groq\n", encoding="utf-8")
    save(f, {"FI_API_KEY": "synthetic-a", "GROQ_API_KEY": "synthetic-b"})
    assert f.read_text(encoding="utf-8").splitlines() == [
        "# note", "FI_API_KEY=synthetic-a", "FIRST_RUN_PROVIDER=groq", "GROQ_API_KEY=synthetic-b"]
