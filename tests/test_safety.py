"""The tool must stay inside its two folders and leave other people's files alone."""

import json

import pytest
from test_build import build, docs, tree  # noqa: F401

from docs_to_skill.cli import main


@pytest.fixture
def skill(docs):  # noqa: F811
    assert build(docs) == 0
    return docs.parent / "out/demo"


def test_symlinks_in_the_docs_are_not_followed(docs, tmp_path, capsys):  # noqa: F811
    secret = tmp_path / "private"
    secret.mkdir()
    (secret / "secret.md").write_text("# topsecret")
    (docs / "file.md").symlink_to(secret / "secret.md")
    (docs / "folder").symlink_to(secret)
    assert build(docs) == 0
    assert b"topsecret" not in b"".join(tree(tmp_path / "out").values())
    warnings = capsys.readouterr().err
    assert "file.md is a symlink" in warnings and "folder is a symlink" in warnings


@pytest.mark.parametrize("name", ["..", "../x", "a/b", "/tmp/x", "A", "a--b", "x" * 65])
def test_bad_names_are_refused(docs, name):  # noqa: F811
    before = tree(docs.parent)
    assert main(["build", str(docs), "--name", name, "--out", str(docs.parent / "out")]) == 2
    assert tree(docs.parent) == before


@pytest.mark.parametrize("what", ["", "sections", "index", "SKILL.md", "manifest.json"])
def test_symlinks_in_the_output_are_refused(docs, tmp_path, what):  # noqa: F811
    target = tmp_path / "elsewhere"
    link = tmp_path / "out/demo" / what
    link.parent.mkdir(parents=True, exist_ok=True)
    if "." in what:
        target.write_text("mine")
    else:
        target.mkdir()
    link.symlink_to(target)
    assert build(docs, "--force") == 2
    assert target.read_text() == "mine" if "." in what else not list(target.iterdir())


def test_a_manifest_cannot_make_the_tool_delete_other_files(docs, skill):  # noqa: F811
    outside, inside = docs.parent / "outside.md", skill / "notes.md"
    manifest = json.loads((skill / "manifest.json").read_text())
    entry = {"sha256": "2c26b46b68ffc68ff99b453c1d30413413422d706483bfa0f98a5e886266e7ae"}  # of "foo"
    for path in (outside, inside):
        path.write_text("foo")
    manifest["files"] |= {
        "../../outside.md": entry,
        str(outside): entry,
        "notes.md": entry,
        "sections/../notes.md": entry,
    }
    (skill / "manifest.json").write_text(json.dumps(manifest))
    assert build(docs) == 0
    assert outside.exists() and inside.exists()


def test_old_sections_go_but_edited_and_foreign_files_stay(docs, skill):  # noqa: F811
    (docs / "extra.md").write_text("# Extra\n")
    (docs / "zeta.md").write_text("# Zeta\n")
    build(docs)
    own, edited = skill / "sections/02-extra.md", skill / "sections/03-zeta.md"
    assert own.exists()
    edited.write_text("my notes")
    (skill / "sections/mine.md").write_text("mine")
    (docs / "extra.md").unlink()
    (docs / "zeta.md").unlink()
    assert build(docs) == 0
    assert not own.exists()
    assert edited.read_text() == "my notes" and (skill / "sections/mine.md").read_text() == "mine"


def test_edited_files_are_only_replaced_with_force(docs, skill, capsys):  # noqa: F811
    (skill / "SKILL.md").write_text("my version")
    before = tree(skill)
    assert build(docs) == 2
    assert "SKILL.md" in capsys.readouterr().err and tree(skill) == before
    assert build(docs, "--force") == 0
    assert "my version" not in (skill / "SKILL.md").read_text()


def test_a_skill_written_by_hand_is_not_replaced(docs):  # noqa: F811
    path = docs.parent / "out/demo/SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("by hand")
    assert build(docs) == 2
    assert path.read_text() == "by hand" and len(tree(path.parent)) == 1


def test_output_inside_the_docs_is_not_read_back(docs):  # noqa: F811
    command = ["build", str(docs), "--name", "demo", "--out", str(docs)]
    assert main(command) == 0
    first = tree(docs)
    assert main(command) == 0 and tree(docs) == first
    assert main(["check", str(docs), "--skill", str(docs / "demo")]) == 0


def test_dry_run_and_failed_validation_write_nothing(docs):  # noqa: F811
    assert build(docs, "--dry-run") == 0
    assert build(docs, "--description", "Too vague") == 1
    assert build(docs, "--description", "Use when " + "x" * 1024) == 1
    assert not (docs.parent / "out").exists()


def test_unreadable_input_is_a_clear_error(docs, skill, capsys):  # noqa: F811
    (docs / "bad.md").write_bytes(b"\xff\xfe\x00")
    assert build(docs) == 2
    assert "bad.md" in capsys.readouterr().err
    assert main(["build", str(docs / "nope"), "--name", "a", "--out", str(docs)]) == 2
    (skill / "manifest.json").write_text("{")
    assert main(["check", str(docs), "--skill", str(skill)]) == 2


def test_validate_reports_problems_in_any_skill(tmp_path, capsys):
    skill = tmp_path / "my-skill"
    skill.mkdir()
    page = skill / "SKILL.md"
    page.write_text(
        "---\nname: my-skill\ndescription: >\n  Does things.\n  Use when needed.\n---\n[ok](SKILL.md)\n"
    )
    assert main(["validate", str(skill)]) == 0
    page.write_text("---\nname: Other\ndescription: Does: things\n---\n[a](gone.md) [b](../out.md)\n")
    (skill / "link.md").symlink_to(page)
    capsys.readouterr()
    assert main(["validate", str(skill)]) == 1
    output = capsys.readouterr().out
    for part in (
        "lowercase",
        "folder name",
        "quoted",
        "Use when",
        "gone.md has no file",
        "leaves the skill",
        "symlink",
    ):
        assert part in output


def test_validate_finds_missing_and_edited_files(skill, capsys):
    (skill / "index/keywords.md").unlink()
    (skill / "sections/01-demo.md").write_text("edited")
    assert main(["validate", str(skill)]) == 1
    output = capsys.readouterr().out
    assert "in the manifest but missing" in output and "was edited" in output


def test_install_is_a_dry_run_unless_told(skill, tmp_path, capsys):
    target = tmp_path / "agent/skills"
    command = ["install", str(skill), "--to", str(target)]
    assert main(command) == 0
    assert not target.exists() and "dry run" in capsys.readouterr().out
    (skill / "private.md").write_text("not part of the skill")
    assert main([*command, "--apply"]) == 0
    expected = tree(skill)
    del expected["private.md"]
    assert tree(target / "demo") == expected


def test_install_keeps_edits_in_the_target_and_refuses_a_broken_skill(skill, tmp_path):
    command = ["install", str(skill), "--to", str(tmp_path / "skills"), "--apply"]
    main(command)
    copy = tmp_path / "skills/demo/SKILL.md"
    copy.write_text("edited")
    assert main(command) == 2 and copy.read_text() == "edited"
    (skill / "SKILL.md").write_text("broken")
    assert main([*command, "--force"]) == 1 and copy.read_text() == "edited"


def test_docs_without_text_are_an_error(docs, capsys):  # noqa: F811
    (docs / "empty.md").write_text("<!-- nothing -->\n")
    assert build(docs) == 0
    assert "no text found in empty.md" in capsys.readouterr().err
    (docs / "index.md").write_text("")
    (docs / "guides/errors.md").write_text("\n")
    assert build(docs) == 2
