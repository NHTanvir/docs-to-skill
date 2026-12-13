"""Check a skill against the Agent Skills format and its own budgets."""

import json
import os
import posixpath
import re
from pathlib import Path
from urllib.parse import unquote

from docs_to_skill import UserError, estimate_tokens
from docs_to_skill.markdown import FRONT_MATTER, link_targets
from docs_to_skill.output import load_manifest, read_text, written_files
from docs_to_skill.render import MANIFEST, digest

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def name_problem(name: str) -> str:
    if NAME.fullmatch(name) and len(name) <= 64:
        return ""
    return f"name {name!r} must be 1 to 64 lowercase letters, digits and single hyphens"


def frontmatter(text: str) -> dict[str, str] | None:
    """Top-level string fields. Enough YAML for a SKILL.md: plain, quoted and block values."""
    match = re.match(r"---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", text, re.S | re.M)
    if not match:
        return None
    fields: dict[str, str] = {}
    for key, value, more in re.findall(r"^([\w-]+):[ \t]*(.*)\n((?:(?:[ \t]+.*)?\n)*)", match[1], re.M):
        if re.fullmatch(r"[|>][+-]?", value):
            value = ""
        value = " ".join(f"{value} {more}".split())
        if len(value) > 1 and value[0] == value[-1] == '"':
            try:
                value = str(json.loads(value))
            except ValueError:
                value = value[1:-1]
        elif len(value) > 1 and value[0] == value[-1] == "'":
            value = value[1:-1].replace("''", "'")
        elif re.search(r":\s|\s#", value) and not re.match(r"[{\[]", value) and not more.strip():
            fields["!"] = f"{key} contains ': ' or ' #' and must be quoted"
        fields[key] = value
    return fields


def validate_files(
    folder: str, files: dict[str, str], section_budget: int = 0, skill_budget: int = 5000
) -> list[str]:
    """`files` maps relative paths to text. Returns the problems, sorted by file."""
    problems = []
    skill = files["SKILL.md"]
    fields = frontmatter(skill)
    if fields is None:
        problems.append("SKILL.md: must start with frontmatter between --- lines")
    else:
        name, description = fields.get("name", ""), fields.get("description", "")
        if "!" in fields:
            problems.append(f"SKILL.md: {fields['!']}")
        if problem := name_problem(name):
            problems.append(f"SKILL.md: {problem}")
        if name != folder:
            problems.append(f"SKILL.md: name {name!r} must be the same as the folder name {folder!r}")
        if not 1 <= len(description) <= 1024:
            problems.append(f"SKILL.md: description has {len(description)} characters, allowed are 1 to 1024")
        if "use when" not in description.lower():
            problems.append('SKILL.md: description must say when to use the skill, with the words "Use when"')
    if skill.count("\n") >= 500:
        problems.append(f"SKILL.md: {skill.count(chr(10))} lines, keep it under 500")
    for path, text in sorted(files.items()):
        if not path.endswith(".md"):
            continue
        budget = skill_budget if path == "SKILL.md" else section_budget if path.startswith("sections/") else 0
        if budget and estimate_tokens(text) > budget:
            problems.append(f"{path}: about {estimate_tokens(text)} tokens, the budget is {budget}")
        for target in dict.fromkeys(link_targets(FRONT_MATTER.sub("", text))):
            if re.match(r"[a-z][a-z0-9+.-]*:|//|#|$", target, re.I):
                continue
            goal = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(target.split("#")[0])))
            if goal.startswith(("../", "/")) or goal == "..":
                problems.append(f"{path}: link {target} leaves the skill folder")
            elif goal not in files and not any(item.startswith(goal + "/") for item in files):
                problems.append(f"{path}: link {target} has no file")
    return problems


def validate_folder(skill: Path) -> list[str]:
    """Also works for a skill that another tool or a person wrote. The manifest is checked if there is one."""
    if not skill.is_dir():
        raise UserError(f"{skill} is not a folder")
    files: dict[str, str] = {}
    problems = []
    for folder, folders, names in os.walk(skill, followlinks=False):
        folders.sort()
        for name in sorted([*names, *(item for item in folders if (Path(folder) / item).is_symlink())]):
            path = Path(folder) / name
            relative = path.relative_to(skill).as_posix()
            if path.is_symlink():
                problems.append(f"{relative}: is a symlink, and the skill must be self-contained")
                continue
            text = read_text(skill, relative) if name.endswith(".md") else ""
            if text is None:
                problems.append(f"{relative}: is not UTF-8 text")
            files[relative] = text or ""
    if "SKILL.md" not in files:
        raise UserError(f"{skill} has no SKILL.md")
    budgets = {}
    if MANIFEST in files:
        manifest = load_manifest(skill)
        options = manifest.get("options")
        for key, name in (("max_section_tokens", "section_budget"), ("max_skill_tokens", "skill_budget")):
            if isinstance(options, dict) and isinstance(options.get(key), int):
                budgets[name] = options[key]
        for relative, known in written_files(manifest).items():
            if relative not in files:
                problems.append(f"{relative}: is in the manifest but missing")
            elif digest(files[relative]) != known:
                problems.append(f"{relative}: was edited after the build")
    return problems + validate_files(skill.resolve().name, files, **budgets)
