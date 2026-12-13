# Changelog

## 0.1.0 (2026-12-13)

First version.

- `build` compiles Markdown, MDX and HTML docs into a skill with section files, a keyword index, a code index and a manifest.
- `check` exits with 1 when the skill no longer matches the docs.
- `validate` checks the format, links and token budgets of any skill folder.
- `eval` measures how often the titles and keywords lead to the expected section.
- `install` copies a built skill into a skills folder, as a dry run unless `--apply` is given.
- A skill that teaches an agent to use the CLI.
