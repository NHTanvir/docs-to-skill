"""Command line: build, check, validate, eval, install. Exit codes: 0 fine, 1 findings, 2 wrong use or unreadable input."""

import argparse
import json
import sys
from pathlib import Path

from docs_to_skill import UserError, __version__, estimate_tokens
from docs_to_skill.evaluate import evaluate
from docs_to_skill.output import load_manifest, read_text, write_skill, written_files
from docs_to_skill.render import MANIFEST, Options, render
from docs_to_skill.sources import read_sources
from docs_to_skill.validate import name_problem, validate_files, validate_folder


def _budget(text: str) -> int:
    value = int(text)
    if not 200 <= value <= 1_000_000:
        raise argparse.ArgumentTypeError("must be between 200 and 1000000")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docs-to-skill", description="Compile a documentation folder into an agent skill."
    )
    parser.add_argument("--version", action="version", version=f"docs-to-skill {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="write the skill for a docs folder")
    build.add_argument("docs", type=Path, help="folder with Markdown, MDX or HTML files")
    build.add_argument("--name", required=True, help="skill name, also the folder name")
    build.add_argument("--out", type=Path, required=True, help="folder that gets the skill folder")
    build.add_argument("--title", default="", help="product name (default: title of the first page)")
    build.add_argument("--description", default="", help='frontmatter description, must contain "Use when"')
    build.add_argument(
        "--exclude", action="append", default=[], metavar="GLOB", help="skip matching paths, repeatable"
    )
    build.add_argument("--max-section-tokens", type=_budget, default=2000, metavar="N", help="default 2000")
    build.add_argument(
        "--max-skill-tokens", type=_budget, default=5000, metavar="N", help="for SKILL.md, default 5000"
    )
    build.add_argument(
        "--force", action="store_true", help="replace generated files that were edited by hand"
    )
    build.add_argument("--dry-run", action="store_true", help="build and validate, but write nothing")
    build.set_defaults(run=_build)

    check = commands.add_parser("check", help="exit 1 if the skill no longer matches the docs")
    check.add_argument("docs", type=Path)
    check.add_argument("--skill", type=Path, required=True, help="the skill folder")
    check.set_defaults(run=_check)

    validate = commands.add_parser("validate", help="check format, links and budgets of a skill folder")
    validate.add_argument("skill", type=Path)
    validate.set_defaults(run=_validate)

    evaluation = commands.add_parser("eval", help="measure how often the index finds the right section")
    evaluation.add_argument("skill", type=Path)
    evaluation.add_argument(
        "--questions", type=Path, required=True, help="TOML file with [[q]] ask and expect"
    )
    evaluation.add_argument(
        "--top", type=int, default=3, metavar="K", help="a hit is a place in the first K (default 3)"
    )
    evaluation.add_argument(
        "--min-rate", type=float, default=0.0, metavar="R", help="exit 1 below this rate, 0 to 1"
    )
    evaluation.set_defaults(run=_eval)

    install = commands.add_parser("install", help="copy a built skill into an agent's skills folder")
    install.add_argument("skill", type=Path)
    install.add_argument("--to", type=Path, required=True, help="skills folder, such as ~/.claude/skills")
    install.add_argument(
        "--apply", action="store_true", help="really copy (default: only show what would happen)"
    )
    install.add_argument("--force", action="store_true", help="replace files there that were edited by hand")
    install.set_defaults(run=_install)
    return parser


def _compile(docs: Path, skill: Path, options: Options) -> dict[str, str]:
    sources, links = read_sources(docs, list(options.exclude), skill)
    for link in links:
        print(f"warning: {link} is a symlink and was skipped", file=sys.stderr)
    files = render(sources, options)
    used = {section["source"] for section in json.loads(files[MANIFEST])["sections"]}
    for source in sources:
        if source.path not in used:
            print(f"warning: no text found in {source.path}", file=sys.stderr)
    return files


def _build(args: argparse.Namespace) -> int:
    if problem := name_problem(args.name):
        raise UserError(problem)
    title, description = " ".join(args.title.split()), " ".join(args.description.split())
    options = Options(
        args.name, title, description, args.max_section_tokens, args.max_skill_tokens, tuple(args.exclude)
    )
    skill = args.out / args.name
    files = _compile(args.docs, skill, options)
    if not any(path.startswith("sections/") for path in files):
        raise UserError(f"no text found in the documents in {args.docs}")
    if problems := validate_files(args.name, files, options.max_section_tokens, options.max_skill_tokens):
        print("\n".join(problems))
        print(f"{len(problems)} problem(s), nothing was written")
        return 1
    sections = [estimate_tokens(text) for path, text in files.items() if path.startswith("sections/")]
    summary = (
        f"{len(sections)} sections, about {sum(sections)} tokens in all. "
        f"SKILL.md is about {estimate_tokens(files['SKILL.md'])} tokens, the largest section {max(sections)}."
    )
    if args.dry_run:
        print(f"dry run, nothing written to {skill.as_posix()}: {summary}")
        return 0
    written, removed, kept = write_skill(skill, files, args.force)
    for path in kept:
        print(f"warning: {path} is no longer needed, but it was edited, so it stays", file=sys.stderr)
    print(f"built {skill.as_posix()}: {summary}")
    print(f"{written} files written, {len(files) - written} unchanged, {len(removed)} removed")
    return 0


def _stored_options(manifest: dict[str, object]) -> Options:
    try:
        stored = dict(manifest["options"])
        stored["exclude"] = tuple(stored["exclude"])
        options = Options(**stored)
        texts = (options.name, options.title, options.description, *options.exclude)
        numbers = (options.max_section_tokens, options.max_skill_tokens)
        if not all(isinstance(t, str) for t in texts) or not all(
            type(n) is int and n >= 200 for n in numbers
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError) as error:
        raise UserError("the manifest has no usable build options, build the skill again") from error
    return options


def _check(args: argparse.Namespace) -> int:
    manifest = load_manifest(args.skill)
    files = _compile(args.docs, args.skill, _stored_options(manifest))
    stale = [path for path, text in files.items() if read_text(args.skill, path) != text]
    if not stale:
        print(f"fresh: {args.skill.as_posix()} matches the docs")
        return 0
    print(f"stale: {len(stale)} of {len(files)} files differ from a new build")
    old, new = manifest.get("sources"), json.loads(files[MANIFEST])["sources"]
    old = old if isinstance(old, dict) else {}
    for path in sorted(old.keys() | new.keys()):
        if old.get(path) != new.get(path):
            print(f"  {'added' if path not in old else 'removed' if path not in new else 'changed'}: {path}")
    if old == new:
        print("  the docs did not change, so the skill was edited or built by another version:")
        print("\n".join(f"  {path}" for path in stale[:20]))
    if manifest.get("version") != __version__:
        print(f"  built with version {manifest.get('version')}, this is {__version__}")
    print("Run the same `docs-to-skill build` command again and commit the result.")
    return 1


def _validate(args: argparse.Namespace) -> int:
    problems = validate_folder(args.skill)
    print(
        "\n".join([*problems, f"{len(problems)} problem(s)"])
        if problems
        else f"valid: {args.skill.as_posix()}"
    )
    return 1 if problems else 0


def _eval(args: argparse.Namespace) -> int:
    if args.top < 1 or not 0 <= args.min_rate <= 1:
        raise UserError("--top must be 1 or more, and --min-rate between 0 and 1")
    answers = evaluate(args.skill, args.questions)
    hits = 0
    for answer in answers:
        hit = 0 < answer.place <= args.top
        hits += hit
        place = f"place {answer.place}" if answer.place else "not found"
        print(f"{'hit ' if hit else 'MISS'}  {place:<10} {answer.ask} -> {answer.expect}")
    rate = hits / len(answers)
    print(f"hit rate in the first {args.top}: {hits}/{len(answers)} ({rate:.0%})")
    return 1 if rate < args.min_rate else 0


def _install(args: argparse.Namespace) -> int:
    if problems := validate_folder(args.skill):
        print("\n".join([*problems, f"{len(problems)} problem(s), nothing was copied"]))
        return 1
    names = [*written_files(load_manifest(args.skill)), MANIFEST]
    files = {name: text for name in names if (text := read_text(args.skill, name)) is not None}
    target = args.to.expanduser() / args.skill.resolve().name
    if not args.apply:
        print(f"dry run: would copy {len(files)} files to {target.as_posix()}. Add --apply to do it.")
        return 0
    written, removed, kept = write_skill(target, files, args.force)
    for path in kept:
        print(f"warning: {path} is no longer needed, but it was edited, so it stays", file=sys.stderr)
    print(f"installed {target.as_posix()}: {written} files written, {len(removed)} removed")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except UserError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
