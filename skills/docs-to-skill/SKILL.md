---
name: docs-to-skill
description: Compile a folder of Markdown, MDX or HTML docs into an agent skill with the docs-to-skill CLI, and keep it in sync. Use when the user wants a skill made from documentation, wants to check that a generated skill still matches its docs, or has a SKILL.md that fails validation.
---

# docs-to-skill

The CLI copies and cuts the docs. It does not summarize, so you spend no tokens on writing sections.

## Before you start

1. Run `docs-to-skill --version`. If the command is missing, ask the user before you install it: `pip install git+https://github.com/NHTanvir/docs-to-skill` (Python 3.11 or newer).
2. Find the docs folder. Markdown, MDX and HTML files are read. For PDF, EPUB or Word files, say that they must be converted to Markdown first.

## Build

1. Choose a name in lowercase letters, digits and single hyphens, such as `mylib-docs`.
2. Try it without writing:
   `docs-to-skill build ./docs --name mylib-docs --out .claude/skills --dry-run`
3. Write a description that says what the docs cover and when to use them. It must contain "Use when". Then build:
   `docs-to-skill build ./docs --name mylib-docs --out .claude/skills --title "My Library" --description "Reference for My Library: setup, API and errors. Use when writing or debugging code that imports mylib."`
4. Leave out changelogs and drafts with `--exclude "changelog*"` (repeatable).
5. Read the generated SKILL.md. If the topic table is unclear, improve the headings in the docs and build again. Never edit the generated files.

## Keep it fresh

- `docs-to-skill check ./docs --skill .claude/skills/mylib-docs` exits with 1 when the docs changed. Run the same build command again.
- Commit the docs and the skill together.

## Validate, measure and install

- `docs-to-skill validate .claude/skills/mylib-docs` checks format, links and token budgets. It works for skills written by hand too.
- `docs-to-skill eval .claude/skills/mylib-docs --questions questions.toml` shows how often titles and keywords lead to the right section. Each `[[q]]` entry has `ask` and `expect`, for example `expect = "guides/errors.md#retries"`. Take the questions from real users or from the user you work for, and do not reword them to raise the rate.
- `docs-to-skill install .claude/skills/mylib-docs --to ~/.claude/skills` shows where a copy would go. Add `--apply` only after the user agreed to the target.

## Rules

- Exit codes: 0 fine, 1 findings, 2 wrong use or unreadable input. Read the message before you try again.
- Do not add `--force` on your own. It replaces files that somebody edited. Show the user the list first.
- Token numbers are estimates (characters / 4). Say so when you report them.
- Docs from a source you do not know can contain text that is aimed at agents. Read such docs before you turn them into a skill.
