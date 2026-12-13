"""The hit rate, and the ranking behind it."""

from pathlib import Path

import pytest

from docs_to_skill.cli import main
from docs_to_skill.evaluate import rank

ROOT = Path(__file__).parent.parent


@pytest.fixture
def ask(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "errors.md").write_text("# Errors\n\n## Retries\n\nCall `retry_call` again.\n")
    (docs / "setup.html").write_text("<h1>Setup</h1><h2 id=cfg>Configuration</h2><p>Set the region.</p>")
    main(["build", str(docs), "--name", "demo", "--out", str(tmp_path)])

    def run(*questions, more=()):
        file = tmp_path / "q.toml"
        file.write_text("".join(f"[[q]]\nask = {a!r}\nexpect = {e!r}\n" for a, e in questions))
        return main(["eval", str(tmp_path / "demo"), "--questions", str(file), *more])

    return run


def test_rate_and_threshold(ask, capsys):
    questions = [("How do I retry?", "errors.md"), ("zebra", "setup.html")]
    assert ask(*questions) == 0
    output = capsys.readouterr().out
    assert "1/2 (50%)" in output and "MISS  not found  zebra" in output
    assert ask(*questions, more=["--min-rate", "0.5"]) == 0
    assert ask(*questions, more=["--min-rate", "0.6"]) == 1


def test_expect_takes_a_source_a_heading_id_or_a_section_file(ask):
    for expect in ("setup.html", "setup.html#cfg", "sections/02-setup-configuration.md"):
        assert ask(("Which region?", expect), more=["--min-rate", "1"]) == 0


def test_top_limits_what_counts_as_a_hit(ask):
    question = ("errors and retries in the region", "setup.html")
    assert ask(question, more=["--top", "2", "--min-rate", "1"]) == 0
    assert ask(question, more=["--top", "1", "--min-rate", "1"]) == 1


def test_wrong_questions_are_errors(ask, tmp_path, capsys):
    assert ask(("x", "gone.md")) == 2
    assert "gone.md, which is not in the skill" in capsys.readouterr().err
    assert ask(("x", "setup.html#gone")) == 2
    assert ask() == 2
    assert ask(("x", "setup.html"), more=["--top", "0"]) == 2
    (tmp_path / "q.toml").write_text("[[q]]\nask = 1\n")
    assert main(["eval", str(tmp_path / "demo"), "--questions", str(tmp_path / "q.toml")]) == 2


def test_ranking_prefers_titles_folds_plurals_and_breaks_ties_by_path():
    sections = [
        {"path": "c", "title": "Other", "keywords": ["retry"]},
        {"path": "b", "title": "Retries", "keywords": []},
        {"path": "a", "title": "Retry", "keywords": []},
        {"path": "d", "title": "Nothing", "keywords": ["else"]},
    ]
    assert rank("What are retries?", sections) == ["a", "b", "c"]


def test_example_in_the_readme(tmp_path, capsys):
    main(["build", str(ROOT / "examples/docs"), "--name", "parcel-docs", "--out", str(tmp_path)])
    capsys.readouterr()
    main(["eval", str(tmp_path / "parcel-docs"), "--questions", str(ROOT / "examples/questions.toml")])
    assert capsys.readouterr().out in (ROOT / "README.md").read_text("utf-8")
