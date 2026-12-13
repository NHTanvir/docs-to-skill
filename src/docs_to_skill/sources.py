"""Find and read the documentation files of one folder, and nothing outside it."""

import hashlib
import os
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from docs_to_skill import UserError

SUFFIXES = (".md", ".mdx", ".markdown", ".html", ".htm")
SKIPPED_FOLDERS = {"node_modules", "__pycache__"}


@dataclass(frozen=True)
class Source:
    path: str  # relative to the docs folder, with forward slashes
    text: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def read_sources(docs: Path, exclude: list[str], skill: Path) -> tuple[list[Source], list[str]]:
    """Return the documents in a stable order, and the symlinks that were not followed."""
    if not docs.is_dir():
        raise UserError(f"{docs} is not a folder")
    root, skill = docs.resolve(), skill.resolve()
    if root == skill or skill in root.parents:
        raise UserError("the docs folder must not be inside the skill folder")
    found: list[Source] = []
    links: list[str] = []
    for folder, folders, files in os.walk(root, followlinks=False, onerror=_stop):
        here = Path(folder)
        keep = []
        for name in folders:
            path = here / name
            if name.startswith(".") or name in SKIPPED_FOLDERS or path == skill:
                continue
            if path.is_symlink():
                links.append(path.relative_to(root).as_posix())
            else:
                keep.append(name)
        folders[:] = keep
        for name in files:
            path = here / name
            relative = path.relative_to(root).as_posix()
            if name.startswith(".") or not name.lower().endswith(SUFFIXES):
                continue
            if any(fnmatchcase(relative, pattern) for pattern in exclude):
                continue
            if path.is_symlink():
                links.append(relative)
            elif path.is_file():
                found.append(Source(relative, _read(path, relative)))
    if not found:
        raise UserError(f"no documents ({', '.join(SUFFIXES)}) found in {docs}")
    return sorted(found, key=lambda source: _order(source.path)), sorted(links)


def _stop(error: OSError) -> None:
    raise UserError(f"cannot read a folder in the docs: {error.strerror}")


def _read(path: Path, relative: str) -> str:
    try:
        text = path.read_bytes().decode("utf-8-sig")
        relative.encode()
    except UnicodeError as error:
        raise UserError(f"{relative!r}: the file and its name must be UTF-8") from error
    except OSError as error:
        raise UserError(f"{relative}: {error.strerror}") from error
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")


def _order(path: str) -> tuple[object, ...]:
    """Files before subfolders, index and README first, and 2-x before 10-x."""
    *folders, name = path.split("/")
    first = name.lower().rsplit(".", 1)[0] not in ("index", "readme")
    return ([_natural(part) for part in folders], first, _natural(name), path)


def _natural(text: str) -> list[tuple[int, int, str]]:
    parts = re.findall(r"[0-9]+|[^0-9]+", text.casefold())
    return [(0, int(part[:18]), "") if part[0] in "0123456789" else (1, 0, part) for part in parts]
