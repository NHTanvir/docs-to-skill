import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

from docs_to_skill import estimate_tokens
from docs_to_skill.cli import main
from docs_to_skill.markdown import link_targets
from docs_to_skill.render import Options, render
from docs_to_skill.sources import Source
from docs_to_skill.validate import validate_files

ROOT = Path(__file__).parent.parent


@pytest.fixture
def docs(tmp_path):
    folder = tmp_path / "docs"
    (folder / "guides").mkdir(parents=True)
    (folder / "index.md").write_text(
        "# Demo\n\nStart. See [errors](guides/errors.md#retries) and [code](../src/x.py).\n"
    )
    (folder / "guides" / "errors.md").write_text("# Errors\n\n## Retries\n\nCall `retry_call` again.\n")
    return folder


def build(docs, *more):
    return main(["build", str(docs), "--name", "demo", "--out", str(docs.parent / "out"), *more])


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_build_is_byte_identical_in_other_places_and_processes(docs, tmp_path):
    assert build(docs) == 0
    for seed in ("1", "2"):
        out = tmp_path / f"other{seed}"
        command = [
            sys.executable,
            "-m",
            "docs_to_skill",
            "build",
            str(docs),
            "--name",
            "demo",
            "--out",
            str(out),
        ]
        env = {**os.environ, "PYTHONHASHSEED": seed, "PYTHONPATH": str(ROOT / "src")}
        subprocess.run(command, check=True, env=env, capture_output=True)
        assert tree(out / "demo") == tree(tmp_path / "out" / "demo")
    assert str(tmp_path).encode() not in b"".join(tree(tmp_path / "out").values())


def test_windows_line_ends_give_the_same_skill(docs):
    build(docs)
    first = tree(docs.parent / "out")
    page = docs / "index.md"
    page.write_bytes(b"\xef\xbb\xbf" + page.read_bytes().replace(b"\n", b"\r\n"))
    assert build(docs) == 0
    assert tree(docs.parent / "out") == first


def test_links_point_at_sections_and_outside_links_become_text(docs):
    build(docs)
    text = (docs.parent / "out/demo/sections/01-demo.md").read_text()
    assert "[errors](02-errors-retries.md#retries) and code." in text


def test_check_is_fresh_then_lists_changed_files(docs, capsys):
    build(docs, "--title", "Demo Kit", "--exclude", "draft*")
    command = ["check", str(docs), "--skill", str(docs.parent / "out/demo")]
    assert main(command) == 0
    (docs / "draft.md").write_text("ignored, because check repeats the build options")
    assert main(command) == 0
    (docs / "guides/errors.md").write_text("# Errors\n\nnew\n")
    (docs / "added.md").write_text("# Added\n")
    capsys.readouterr()
    assert main(command) == 1
    output = capsys.readouterr().out
    assert "changed: guides/errors.md" in output and "added: added.md" in output and "index.md" not in output


def test_check_finds_an_edited_skill(docs):
    build(docs)
    with open(docs.parent / "out/demo/SKILL.md", "a") as file:
        file.write("extra\n")
    assert main(["check", str(docs), "--skill", str(docs.parent / "out/demo")]) == 1


def test_no_section_is_over_budget_and_no_text_is_lost():
    rng = random.Random(7)
    words = [f"word{i}" for i in range(3000)]
    parts = ["# Big"]
    for i in range(0, 3000, 100):
        parts.append(f"{'#' * rng.randint(2, 4)} Part {i}\n\n" + " ".join(words[i : i + 60]))
        parts.append("```py\n# not a heading\n" + "\n".join(words[i + 60 : i + 100]) + "\n```")
    parts.append("```text\n" + "x1 " * 2000 + "\n```")
    files = render([Source("big.md", "\n\n".join(parts))], Options("big", max_section_tokens=300))
    sections = [text for path, text in files.items() if path.startswith("sections/")]
    assert len(sections) > 10 and max(map(estimate_tokens, sections)) <= 300
    bodies = " ".join(text.split("\n", 1)[1] for text in sections)
    assert re.findall(r"word\d+", bodies) == words and bodies.count("x1") == 2000
    assert all(text.count("```") % 2 == 0 for text in sections)
    assert validate_files("big", files, 300) == []


def test_many_topics_move_out_of_skill_md():
    sources = [Source(f"api/{i}.md", f"# Page {i}\n\ntext [next]({i + 1}.md)\n") for i in range(400)]
    files = render(sources, Options("many"))
    assert estimate_tokens(files["SKILL.md"]) <= 5000
    assert "| api | 400 |" in files["SKILL.md"] and files["index/topics.md"].count("../sections/") == 400
    assert validate_files("many", files, 2000) == []


def test_hostile_headings_do_not_break_the_skill():
    text = '---\ntitle: "x\\"\\nname: evil"\n---\n# a | b [c](../../etc/passwd) <script>\n\n[up](../../../etc/passwd)\n'
    files = render([Source("../`a.md", text)], Options("safe"))
    assert validate_files("safe", files) == []
    assert all(not target.startswith("..") for t in files.values() for target in link_targets(t))


def test_code_index_names_the_language_and_the_first_line():
    text = "# A\n\n```py title='x'\n\nrun()\nmore()\n```\n\n- ```sh\n  # setup\n  ```\n\n## After\n"
    files = render([Source("a.md", text)], Options("code"))
    assert (
        "## py\n\n- 01: ` run() `\n" in files["index/code.md"]
        and "## sh\n\n- 01: ` # setup `" in files["index/code.md"]
    )
    assert "index/code.md" in files["SKILL.md"]
    assert "index/code.md" not in render([Source("a.md", "text")], Options("code"))["SKILL.md"]


def test_keywords_prefer_terms_that_are_rare_elsewhere():
    sources = [
        Source(f"{word}.md", f"# {word}\n\nclient client {word}_call the the") for word in ("alpha", "beta")
    ]
    index = render(sources, Options("words"))["index/keywords.md"]
    assert "- alpha_call: 01\n" in index and "- beta: 02\n" in index and "- the:" not in index


def test_broken_markdown_never_leaves_a_dead_link():
    rng = random.Random(3)
    bits = [
        "# a",
        "\n",
        "\n\n",
        "```",
        "- ",
        "[x](b.md)",
        "[x](../../y)",
        "`",
        "<!--",
        "-->",
        "|",
        "\\",
        "word " * 300,
    ]
    bits += [
        "<pre>",
        "</pre>",
        "<li>",
        "<a href='b.html'>",
        "</a>",
        "<code>",
        "</code>",
        "<td>",
        "<Tab>",
        "[r]: b.md",
    ]
    for _ in range(300):
        pages = [
            Source(name, "".join(rng.choices(bits, k=20)) + "end") for name in ("a.md", "c.mdx", "d.html")
        ]
        files = render(pages, Options("mess", max_section_tokens=300))
        assert validate_files("mess", files, 300) == [], pages


def test_files_sort_naturally_with_the_index_first(docs):
    for name in ("10-z.md", "2-a.md"):
        (docs / name).write_text("text")
    build(docs)
    manifest = json.loads((docs.parent / "out/demo/manifest.json").read_text())
    assert list(manifest["sources"]) == ["index.md", "2-a.md", "10-z.md", "guides/errors.md"]
    for path, entry in manifest["files"].items():
        assert entry["bytes"] == (docs.parent / "out/demo" / path).stat().st_size and entry["tokens"] > 0


def test_example_in_the_readme(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    main(["build", str(ROOT / "examples/docs"), "--name", "parcel-docs", "--out", ".claude/skills"])
    readme = (ROOT / "README.md").read_text("utf-8")
    for line in capsys.readouterr().out.splitlines():
        assert line in readme
