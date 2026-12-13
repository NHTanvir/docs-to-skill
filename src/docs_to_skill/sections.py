"""Cut pages into sections that fit the token budget, and point links at the right section."""

import posixpath
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import unquote

from docs_to_skill import estimate_tokens
from docs_to_skill.html import to_markdown
from docs_to_skill.markdown import (
    FENCE,
    Line,
    anchor,
    clean,
    escape,
    link_targets,
    map_prose,
    plain,
    rewrite_links,
    scan,
)
from docs_to_skill.sources import SUFFIXES, Source

HEADER_SPACE = 80  # characters kept free for the fixed text around the header of a section


@dataclass
class Section:
    source: str
    page: str
    topic: str
    lines: list[Line]
    anchors: dict[str, str] = field(default_factory=dict)  # id in the docs -> id in the section file
    path: str = ""
    text: str = ""

    @property
    def title(self) -> str:
        return self.page if self.topic in ("", self.page) else f"{self.page}: {self.topic}"


def build_sections(sources: list[Source], max_tokens: int) -> list[Section]:
    sections = [section for source in sources for section in _split_page(source, max_tokens)]
    width = max(2, len(str(len(sections))))
    for number, section in enumerate(sections, 1):
        section.path = f"sections/{number:0{width}}-{slug(section.title)}.md"
    pages: dict[str, list[Section]] = {}
    for section in sections:
        pages.setdefault(section.source, []).append(section)
    for section in sections:
        section.text = _render(section, pages)
        if estimate_tokens(section.text) > max_tokens:  # longer link targets pushed it over
            section.text = _render(section, {})
        section.text = _break_dead_links(section.text, {item.path for item in sections})
    return sections


def _break_dead_links(text: str, paths: set[str]) -> str:
    """Broken Markdown can read differently once it is cut. No such leftover may act as a link."""
    for target in set(link_targets(text)):
        local = not re.match(r"[a-z][a-z0-9+.-]*:|//|#|$", target, re.I)
        if local and f"sections/{target.split('#')[0]}" not in paths:
            text = re.sub(rf"\]\((?=\s*<?{re.escape(target)})", "] (", text)
    return text


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text)[:50].strip("-") or "section"


def shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _split_page(source: Source, max_tokens: int) -> list[Section]:
    kind = source.path.lower().rsplit(".", 1)[-1]
    if kind in ("html", "htm"):
        text, fallback = to_markdown(source.text)
        title = ""
    else:
        text, title = clean(source.text, kind == "mdx")
        fallback = ""
    lines = scan(text)
    first = next((line.heading for line in lines if line.level == 1), "") or fallback
    stem = posixpath.basename(source.path).rsplit(".", 1)[0]
    page = shorten(plain(title) or plain(first) or stem, 100)
    room = max(200, max_tokens * 4 - HEADER_SPACE - len(source.path) - 200)
    sections: list[Section] = []
    last = ""
    for chunk in _merge_small(_split(lines, room, 1), room):
        if not any(line.text.strip() for line in chunk):
            continue
        headings = [line for line in chunk if line.level]
        starts = next(line for line in chunk if line.text.strip()).level
        below = [line for line in headings if plain(line.heading) not in ("", page)]
        top = min((line.level for line in below), default=0)
        names = [plain(line.heading) for line in below if line.level == top]
        if not starts and last:
            names.insert(0, f"{last} (continued)")
        if headings:
            last = plain(headings[-1].heading)
        topic = shorten(", ".join(names), 100)
        sections.append(
            Section(
                source.path,
                page,
                topic,
                chunk,
                {anchor(line.heading): anchor(plain(line.heading)) for line in headings},
            )
        )
    return sections


def _size(lines: list[Line]) -> int:
    return sum(len(line.text) + 1 for line in lines)


def _split(lines: list[Line], room: int, level: int) -> list[list[Line]]:
    """Cut at the highest heading level first, and go deeper only where a part is still too big."""
    if _size(lines) <= room:
        return [lines]
    if level > 6:
        return _pack(_blocks(lines), room)
    parts: list[list[Line]] = [[]]
    for line in lines:
        if 0 < line.level <= level and parts[-1]:
            parts.append([])
        parts[-1].append(line)
    return [piece for part in parts for piece in _split(part, room, level + 1)]


def _merge_small(chunks: list[list[Line]], room: int) -> list[list[Line]]:
    """A part under a quarter of the budget joins the part before it, if both fit."""
    out: list[list[Line]] = []
    for chunk in chunks:
        if out and _size(out[-1]) + _size(chunk) <= room and min(_size(out[-1]), _size(chunk)) < room // 4:
            out[-1] = out[-1] + chunk
        else:
            out.append(chunk)
    return out


def _blocks(lines: list[Line]) -> list[list[Line]]:
    """Paragraphs and whole code blocks."""
    blocks: list[list[Line]] = []
    for i, line in enumerate(lines):
        new = i == 0 or line.block != lines[i - 1].block
        new = new or (not line.block and bool(line.text.strip()) and not lines[i - 1].text.strip())
        if new:
            blocks.append([])
        blocks[-1].append(line)
    return blocks


def _pack(blocks: list[list[Line]], room: int) -> list[list[Line]]:
    out: list[list[Line]] = [[]]
    for block in blocks:
        for piece in [block] if _size(block) <= room else _cut(block, room):
            if out[-1] and _size(out[-1]) + _size(piece) > room:
                out.append([])
            out[-1].extend(piece)
    return out


def _cut(block: list[Line], room: int) -> list[list[Line]]:
    """Last resort: cut between lines, then inside a line. A cut code block is closed and opened again."""
    number = block[0].block
    fence = FENCE.match(block[0].text) if number else None
    opening, closing = block[0], Line(fence[1] + fence[2], number) if fence else None
    wrap = bool(fence) and len(opening.text) < room // 4
    body = block[1:] if wrap else block
    if wrap and closing and body and re.fullmatch(r"[ \t]*(`{3,}|~{3,})[ \t]*", body[-1].text):
        body = body[:-1]
    space = room - (2 * len(opening.text) + 4 if wrap else 0)
    pieces: list[list[Line]] = [[]]
    for line in body:
        for text in _wrap(line.text, space - 1):
            if pieces[-1] and _size(pieces[-1]) + len(text) + 1 > space:
                pieces.append([])
            pieces[-1].append(line if text == line.text else Line(text, number))
    return [[opening, *piece, closing] for piece in pieces] if wrap and closing else pieces


def _wrap(text: str, width: int) -> list[str]:
    out = []
    while len(text) > width:
        at = text.rfind(" ", width // 2, width) + 1 or width
        out.append(text[:at])
        text = text[at:]
    return [*out, text]


def _render(section: Section, pages: dict[str, list[Section]]) -> str:
    def change(target: str, image: bool) -> str | None:
        if re.match(r"(?:https?|mailto|tel):|//", target, re.I):
            return target
        return None if image else _resolve(target, section, pages)

    lines = [
        Line(re.sub(r"\s*\{#[^}]*\}\s*$", "", line.text)) if line.level else line for line in section.lines
    ]
    body = map_prose(lines, lambda prose: rewrite_links(prose, change))
    body = "\n".join(line.rstrip() if not line.strip() else line for line in body.strip("\n").split("\n"))
    source = "".join(c for c in section.source if c.isprintable() and c != "`")
    return f"> Source: `{source}` | {escape(section.title)}\n\n{body}\n"


def _resolve(target: str, section: Section, pages: dict[str, list[Section]]) -> str | None:
    """Find the section for a link between docs. Only the list of pages is used, never the disk."""
    raw, _, wanted = target.partition("#")
    path = unquote(raw.split("?")[0])
    if path.startswith("/"):
        path = posixpath.normpath(path.lstrip("/") or ".")
    elif path:
        path = posixpath.normpath(posixpath.join(posixpath.dirname(section.source), path))
    else:
        path = section.source
    base = path.removesuffix(".html")
    names = [path, *(base + suffix for suffix in SUFFIXES)]
    names += [
        posixpath.normpath(f"{path}/{name}{suffix}") for name in ("index", "README") for suffix in SUFFIXES
    ]
    page = next((pages[name] for name in names if name in pages), None)
    if page is None:
        return None
    wanted = unquote(wanted)
    hit = next((item for item in page if wanted and wanted in item.anchors), page[0])
    if hit is section:
        return f"#{section.anchors[wanted]}" if wanted in section.anchors else None
    return posixpath.basename(hit.path) + (f"#{hit.anchors[wanted]}" if wanted in hit.anchors else "")
