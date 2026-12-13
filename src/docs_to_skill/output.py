"""Read and write a skill folder without leaving it, and without touching files that are not ours."""

import json
import os
import re
from pathlib import Path

from docs_to_skill import UserError
from docs_to_skill.render import MANIFEST, digest

# The only paths this tool writes. Paths in a manifest are checked against it before they are used.
OURS = re.compile(r"SKILL\.md|index/(?:code|keywords|topics)\.md|sections/[0-9]+-[a-z0-9-]+\.md")


def load_manifest(skill: Path) -> dict[str, object]:
    path = skill / MANIFEST
    if path.is_symlink():
        raise UserError(f"{path} is a symlink")
    try:
        data = json.loads(path.read_bytes())
    except FileNotFoundError as error:
        raise UserError(f"{path} not found: not a skill that docs-to-skill built") from error
    except (OSError, ValueError, RecursionError) as error:
        raise UserError(f"{path} cannot be read: {error}") from error
    if not isinstance(data, dict) or data.get("generator") != "docs-to-skill":
        raise UserError(f"{path} was not written by docs-to-skill")
    return data


def read_text(skill: Path, relative: str) -> str | None:
    """The file as text with LF line ends, or None if it is missing, not a plain file or not UTF-8."""
    path = skill / relative
    if any(item.is_symlink() for item in (path, *list(path.parents)[: relative.count("/")])):
        return None
    try:
        return path.read_bytes().decode().replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return None


def written_files(manifest: dict[str, object]) -> dict[str, str]:
    """Path -> SHA-256 for the files an earlier build wrote."""
    files = manifest.get("files")
    if not isinstance(files, dict):
        return {}
    return {
        path: str(entry.get("sha256"))
        for path, entry in files.items()
        if OURS.fullmatch(path) and isinstance(entry, dict)
    }


def write_skill(skill: Path, files: dict[str, str], force: bool = False) -> tuple[int, list[str], list[str]]:
    """Write the changed files. Returns (number written, removed files, old files kept because they were edited)."""
    for path in (skill, skill / "sections", skill / "index"):
        if path.is_symlink():
            raise UserError(f"{path} is a symlink, and writing through it could leave the output folder")
        if path.exists() and not path.is_dir():
            raise UserError(f"{path} exists and is not a folder")
    has_manifest = os.path.lexists(skill / MANIFEST)
    before = written_files(load_manifest(skill)) if has_manifest else {}
    changed, foreign = [], []
    for relative, text in files.items():
        path = skill / relative
        if path.is_symlink() or path.is_dir():
            raise UserError(f"{path} is a symlink or a folder, not a file this tool wrote")
        if not path.exists():
            changed.append(relative)
            continue
        current = read_text(skill, relative)
        if current == text:
            continue
        changed.append(relative)
        if relative != MANIFEST and (current is None or digest(current) != before.get(relative)):
            foreign.append(relative)
    if foreign and not force:
        raise UserError(
            f"these files in {skill} were edited or not written by docs-to-skill: {', '.join(foreign)}. "
            "Nothing was changed. Move them away, or use --force to replace them"
        )
    removed, kept = [], []
    for relative in sorted(set(before) - set(files)):
        current = read_text(skill, relative)
        if current is not None and digest(current) == before[relative]:
            removed.append(relative)
        elif os.path.lexists(skill / relative):
            kept.append(relative)
    try:
        for relative in sorted(changed, key=lambda item: item == MANIFEST):  # the manifest goes last
            _replace(skill / relative, files[relative])
        for relative in removed:
            (skill / relative).unlink()
    except OSError as error:
        raise UserError(f"cannot write {error.filename}: {error.strerror}") from error
    return len(changed), removed, kept


def _replace(path: Path, text: str) -> None:
    """Write next to the target and rename, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(temporary, "xb") as file:
            file.write(text.encode())
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
