# docs-to-skill — convert documentation into an agent skill (SKILL.md) without an LLM

[![CI](https://github.com/NHTanvir/docs-to-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/NHTanvir/docs-to-skill/actions/workflows/ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

docs-to-skill is a command line tool that turns a folder of Markdown, MDX or HTML docs into a validated skill for coding agents, with a token budget for every file. It is for people who keep docs in a repository and want a skill that is the same on every build and is checked in CI.

## Install

Python 3.11 or newer, no other dependencies.

```bash
pip install git+https://github.com/NHTanvir/docs-to-skill
```

The repo also has a small skill that teaches an agent to run the tool. Install it with `npx skills add NHTanvir/docs-to-skill`, or copy `skills/docs-to-skill/` into `.claude/skills/`.

## Use

Clone this repo to try it on the sample docs:

```console
$ docs-to-skill build examples/docs --name parcel-docs --out .claude/skills
built .claude/skills/parcel-docs: 3 sections, about 381 tokens in all. SKILL.md is about 348 tokens, the largest section 138.
7 files written, 0 unchanged, 0 removed
```

| File | What is in it |
| --- | --- |
| `SKILL.md` | frontmatter, how to use the skill, a table of topics with links |
| `sections/NN-title.md` | the text of one page, or of a part of a long page, with its source file |
| `index/keywords.md` | terms and the sections they belong to |
| `index/code.md` | one line for each fenced code block, by language |
| `index/topics.md` | the topic table, only when it is too big for `SKILL.md` |
| `manifest.json` | build options, list of sections, SHA-256 of sources and files, bytes and estimated tokens |

In CI, check that the skill still matches the docs. This is the output after an edit in `guides/errors.md`:

```console
$ docs-to-skill check examples/docs --skill .claude/skills/parcel-docs
stale: 3 of 7 files differ from a new build
  changed: guides/errors.md
Run the same `docs-to-skill build` command again and commit the result.
```

`examples/check-skill.yml` is a GitHub Actions workflow that runs this check on every pull request.

Two more commands:

- `docs-to-skill validate FOLDER` checks any skill folder, also one written by hand: name, description, links, symlinks and budgets.
- `docs-to-skill install FOLDER --to ~/.claude/skills` copies a built skill to another skills folder. It only shows the target until you add `--apply`.

### Measure the index

Write questions with the place where the answer is, and see how often the titles and keywords lead there:

```console
$ docs-to-skill eval .claude/skills/parcel-docs --questions examples/questions.toml
hit   place 1    How do I retry a failed request? -> guides/errors.md#retry-a-failed-request
hit   place 1    Which header holds the webhook signature? -> guides/webhooks.mdx
MISS  not found  How long until a call times out? -> guides/errors.md#timeouts
hit   place 1    How do I install the library? -> index.md#install
hit rate in the first 3: 3/4 (75%)
```

The third question fails because the index knows `timeouts`, not "times out". That is a hint to change a heading or the text. `expect` is a document, a document with a heading id (`guides/errors.md#timeouts`), or a file in `sections/`.

`--top K` sets how many places count as a hit (default 3). With `--min-rate 0.8` the command exits with 1 below 80%. The rate describes a word match on titles and keywords only. It does not say how well an agent answers.

### Build options

`check` reads these from the manifest, so you don't repeat them.

| Option | Meaning |
| --- | --- |
| `--name` | skill name and folder name: lowercase letters, digits, single hyphens, at most 64 |
| `--out` | folder that gets the skill folder |
| `--title` | product name, default is the title of the first page |
| `--description` | frontmatter description, must contain "Use when" |
| `--exclude GLOB` | skip matching paths, repeatable |
| `--max-section-tokens N` | budget for one section, default 2000 |
| `--max-skill-tokens N` | budget for `SKILL.md`, default 5000 |
| `--dry-run` | build and validate, write nothing |
| `--force` | replace generated files that were edited by hand |

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | fine |
| 1 | findings: stale skill, validation problems, or a rate below `--min-rate` |
| 2 | wrong use, unreadable input, or files that would be overwritten |

### Which files it touches

- It reads only inside the docs folder. Symlinks there are skipped with a warning.
- It writes only inside `OUT/NAME`, and stops if the files or folders it would write to are symlinks.
- It deletes only sections that an earlier build wrote and nobody changed since. Edited files stay, and are replaced only with `--force`.

## When to use something else

Use [book-to-skill](https://github.com/virgiliojr94/book-to-skill) when your source is a PDF or EPUB book or a mix of formats, or when you want an agent to write summaries, a glossary and a cheat sheet. docs-to-skill fits when you already have Markdown or HTML docs and want a repeatable build that copies the text and can be checked in CI.

## Questions

### How do I turn my library's docs into a Claude Code skill?

Run `docs-to-skill build ./docs --name mylib-docs --out .claude/skills`. Each page becomes one section file, and long pages are cut at their headings. `SKILL.md` lists the topics, so the agent opens only the file it needs.

### How do I keep a SKILL.md in sync with my docs in CI?

Commit the skill and run `docs-to-skill check ./docs --skill .claude/skills/mylib-docs` on every pull request. It builds the skill again in memory and exits with 1 if a file differs. Pin the tool to a commit or tag, because another version may build different files.

### Why does my generated skill fail validation?

Common reasons are a name that is not the same as the folder name, a description over 1,024 characters, or an unquoted description with a colon in it. `docs-to-skill validate` names the file and the reason. The limits come from the [Agent Skills specification](https://agentskills.io/specification). The "Use when" rule and the section budgets are this tool's own.

### How many tokens does my skill cost to load?

`build` prints the number for `SKILL.md` and for the largest section, and the manifest has it for every file. It is an estimate: characters divided by four. Real tokenizers give other numbers, above all for code and for languages other than English.

## Limits

- Only Markdown, MDX and HTML files. No PDF, EPUB or Word files, and no crawling of websites.
- Links between docs point to the matching section. Links to files outside the docs, and local images, become plain text. Raw HTML links stay as they are.
- From an HTML page only the `main` or `article` part is used, without navigation and footers. Bold, italics and text drawn by scripts are lost.
- HTML comments, MDX imports, exports and component tags are removed. Content that only a component renders is not in the skill.
- A code block that is bigger than the budget is cut, and very long lines in it are wrapped.
- The index needs spaces between words, so it is of little use for Chinese, Japanese or Thai docs.
- The text of the docs goes into the skill as it is. Read docs you do not trust before you build a skill from them.
- Every build reads all docs again, there is no cache. 1,000 pages of about 2 KB each took 3 seconds on one laptop.
- Tested on Linux with Python 3.14; CI also runs 3.11. Not tested on Windows or macOS, and not tested for how well agents answer with a generated skill.

## Contributing

```bash
pip install -e ".[dev]"
ruff format . && ruff check . && pytest
```

## License

[MIT](LICENSE)
