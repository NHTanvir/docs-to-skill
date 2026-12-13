"""A line scanner for Markdown and MDX that knows what is code and what is prose."""

import re
from collections.abc import Callable
from dataclasses import dataclass

CODE_SPAN = r"(?<!`)(?P<tick>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=tick)(?!`)"
LABEL = r"\[(?P<label>(?:[^\[\]\\`]|\\.|`[^`\n]*`|\[[^\[\]]*\](?:\([^()\s]*\))?)*)\]"
TARGET = (
    r"\(\s*<?(?P<target>[^()\s<>]*(?:\([^()\s]*\)[^()\s<>]*)*)>?(?P<title>\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)
LINK = re.compile(rf"{CODE_SPAN}|(?P<bang>!?)(?<!\\){LABEL}{TARGET}", re.S)
REFERENCE = re.compile(rf"{CODE_SPAN}|(?P<bang>!?){LABEL}(?:\[(?P<id>[^\[\]]*)\])?(?![(\[:])", re.S)
DEFINITION = re.compile(
    r"^ {0,3}\[(?!\^)([^\[\]\n]+)\]:[ \t]*<?([^\s<>]+)>?(?:[ \t]+[\"'(].*[\"')])?[ \t]*$", re.M
)
JSX_TAG = re.compile(
    rf"{CODE_SPAN}|</?[A-Z][\w.]*(?P<attrs>(?:[^<>\"'{{}}]|\"[^\"]*\"|'[^']*'|\{{[^{{}}]*(?:\{{[^{{}}]*\}}[^{{}}]*)*\}})*)>",
    re.S,
)
MDX_IMPORT = re.compile(r"^import\s+(?:[\w*{][^'\"`]*?\sfrom\s+)?['\"][^'\"\n]+['\"];?[ \t]*$", re.M)
MDX_EXPORT = re.compile(r"^export (?:const|let|default|function)\b.*(?:\n(?![ \t]*\n).+)*", re.M)
FRONT_MATTER = re.compile(r"\A(---|\+\+\+)[ \t]*\n(.*?)^\1[ \t]*(?:\n|\Z)", re.S | re.M)
ATX = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*))?$")
FENCE = re.compile(r"([ \t]*)(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")


@dataclass(frozen=True)
class Line:
    text: str
    block: int = 0  # 0 is prose, any other number is the code block the line belongs to
    level: int = 0  # heading level, 0 when the line is not a heading
    heading: str = ""


def scan(text: str) -> list[Line]:
    """Split into lines. Marks code blocks, finds real headings and drops HTML comments."""
    out: list[Line] = []
    block, fence, in_pre = 0, "", False
    rows = text.split("\n")
    last_comment_end = max((i for i, row in enumerate(rows) if "-->" in row), default=-1)
    i = 0
    while i < len(rows):
        row = rows[i]
        i += 1
        if fence:
            out.append(Line(row, block))
            if re.fullmatch(rf"[ \t]*{re.escape(fence[0])}{{{len(fence)},}}[ \t]*", row):
                fence = ""
            continue
        if in_pre:
            out.append(Line(row, block))
            in_pre = "</pre>" not in row.lower()
            continue
        start = re.sub(r"`+[^`]*`+", lambda m: "x" * len(m[0]), row).find("<!--")
        if start >= 0:
            head, rest = row[:start], row[start + 4 :]
            if "-->" in rest:
                rows[i - 1] = head + rest.split("-->", 1)[1]
                i -= 1
                continue
            if last_comment_end >= i:
                while "-->" not in rows[i]:
                    i += 1
                rows[i] = head + rows[i].split("-->", 1)[1]
                continue
        if match := FENCE.match(row):
            block, fence = block + 1, match[2]
            out.append(Line(row, block))
        elif re.match(r"\s*<pre\b", row, re.I):
            block, in_pre = block + 1, "</pre>" not in row.lower()
            out.append(Line(row, block))
        elif match := ATX.match(row):
            title = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", match[2] or "").strip()
            out.append(Line(row, 0, len(match[1]), title))
        elif _is_setext(out, row):
            title = out.pop().text.strip()
            level = 1 if "=" in row else 2
            out.append(Line(f"{'#' * level} {title}", 0, level, title))
        else:
            out.append(Line(row))
    return out


def _is_setext(before: list[Line], row: str) -> bool:
    """`Title` followed by `===` or `---`. Only one-line titles after a blank line count."""
    if not re.fullmatch(r" {0,3}(=+|-{2,})[ \t]*", row) or not before:
        return False
    title = before[-1]
    alone = len(before) == 1 or not before[-2].text.strip() or before[-2].block or before[-2].level
    starts_block = re.match(r" {4}|\t|\s*(?:[-*+>|]|\d+[.)])(?:\s|$)", title.text)
    return bool(title.text.strip() and not title.block and not title.level and alone and not starts_block)


def map_prose(lines: list[Line], change: Callable[[str], str]) -> str:
    """Apply `change` to each run of prose and leave code blocks untouched."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        j = i
        while j < len(lines) and bool(lines[j].block) == bool(lines[i].block):
            j += 1
        chunk = "\n".join(line.text for line in lines[i:j])
        out.append(chunk if lines[i].block else change(chunk))
        i = j
    return "\n".join(out)


def clean(text: str, mdx: bool = False) -> tuple[str, str]:
    """Return (text, front matter title). Reference links become inline links, MDX syntax is removed."""
    title = ""
    if match := FRONT_MATTER.match(text):
        text = text[match.end() :]
        if found := re.search(r"^title\s*[:=]\s*(.+?)\s*$", match[2], re.M):
            title = found[1].strip("\"'")
    definitions: dict[str, str] = {}

    def collect(prose: str) -> str:
        for name, target in DEFINITION.findall(prose):
            definitions.setdefault(_key(name), target)
        return DEFINITION.sub("", prose)

    def inline(match: re.Match[str]) -> str:
        if match["tick"]:
            return match[0]
        target = definitions.get(_key(match["id"] or match["label"]))
        return f"{match['bang']}[{match['label']}]({target})" if target else match[0]

    def strip_tag(match: re.Match[str]) -> str:
        if match["tick"]:
            return match[0]
        label = re.search(r"\b(?:title|label)=[\"']([^\"']+)[\"']", match["attrs"])
        return f"**{label[1]}**" if label else ""

    if mdx:
        text = map_prose(
            scan(text),
            lambda prose: JSX_TAG.sub(
                strip_tag,
                re.sub(r"\{/\*.*?\*/\}", "", MDX_EXPORT.sub("", MDX_IMPORT.sub("", prose)), flags=re.S),
            ),
        )
    text = map_prose(scan(text), collect)
    if definitions:
        text = map_prose(scan(text), lambda prose: REFERENCE.sub(inline, prose))
    return text, title


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


def rewrite_links(prose: str, change: Callable[[str, bool], str | None]) -> str:
    """`change(target, is_image)` returns the new target, or None to keep only the link text."""

    def one(match: re.Match[str]) -> str:
        if match["tick"]:
            return match[0]
        label = LINK.sub(one, match["label"])
        target = change(match["target"], bool(match["bang"]))
        return label if target is None else f"{match['bang']}[{label}]({target}{match['title'] or ''})"

    return LINK.sub(one, prose)


def link_targets(text: str) -> list[str]:
    found: list[str] = []

    def note(target: str, _image: bool) -> str:
        found.append(target)
        return target

    map_prose(scan(text), lambda prose: rewrite_links(prose, note))
    return found


def plain(heading: str) -> str:
    """Heading text without Markdown marks, custom ids or control characters."""
    text = rewrite_links(re.sub(r"\s*\{#[^}]*\}\s*$", "", heading), lambda _target, _image: None)
    text = re.sub(r"[`*]", "", text)
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def escape(text: str) -> str:
    """Plain text that is safe in a Markdown table, heading or line."""
    return re.sub(r"([\\|\[\]<>])", r"\\\1", text)


def anchor(heading: str) -> str:
    """The id that documentation sites commonly give a heading."""
    if custom := re.search(r"\{#([^}]*)\}\s*$", heading):
        return custom[1]
    return re.sub(r"[^\w\- ]", "", plain(heading).lower()).replace(" ", "-")
