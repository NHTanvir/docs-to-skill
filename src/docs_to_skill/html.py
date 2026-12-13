"""Turn the main content of an HTML page into Markdown. Only the standard library parser is used."""

import re
from html.parser import HTMLParser
from urllib.parse import quote

SKIP = {
    "script",
    "style",
    "template",
    "noscript",
    "svg",
    "nav",
    "footer",
    "form",
    "button",
    "select",
    "iframe",
    "head",
}
OUTSIDE_MAIN = {"header", "aside"}  # inside the main part these often hold the title and the notes
BLOCKS = set(
    """address article aside blockquote body dd details div dl dt fieldset figcaption figure header hr html li main
    ol p section summary table tbody tfoot thead tr ul h1 h2 h3 h4 h5 h6""".split()
)
VOID = set("area base br col embed hr img input link meta source track wbr".split())


class _Finder(HTMLParser):
    """Which element holds the content: main, an element with role=main, article, or none."""

    def __init__(self) -> None:
        super().__init__()
        self.found: set[str] = set()
        self.role_tag = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("main", "article"):
            self.found.add(tag)
        elif dict(attrs).get("role") == "main" and not self.role_tag:
            self.role_tag = tag


class _Writer(HTMLParser):
    def __init__(self, main: str, by_role: bool) -> None:
        super().__init__()
        self.main, self.by_role = main, by_role
        self.depth = 0  # how many `main` elements are open
        self.skipped: list[str] = []
        self.out: list[tuple[str, bool]] = []  # text, and whether it follows the line before without a gap
        self.inline: list[str] = []
        self.heading, self.heading_id = 0, ""
        self.lists: list[int] = []  # 0 for a bullet list, else the next number
        self.marker = ""
        self.after_item = False  # the last text belongs to a list
        self.pre: list[str] | None = None
        self.language = ""
        self.code = -1  # where in `inline` the open code span or link starts
        self.link = -1
        self.href = ""
        self.row: list[str] | None = None
        self.rows = 0
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag == "title" and not self.title:
            self.in_title = True
        if self.skipped:
            if tag == self.skipped[0]:
                self.skipped.append(tag)
            return
        if (
            self.main
            and tag == self.main
            and (self.depth or not self.by_role or values.get("role") == "main")
        ):
            self.depth += 1
        numbers = "linenos" in values.get("class", "").split()
        if tag not in VOID and (tag in SKIP or numbers or (not self.main and tag in OUTSIDE_MAIN)):
            self.skipped = [tag]
            return
        if self.main and not self.depth:
            return
        if match := re.search(r"(?:^|\s)(?:language|lang|highlight)-([\w+#.-]+)", values.get("class", "")):
            if match[1] not in ("default", "none", "plaintext"):
                self.language = match[1]
        if self.pre is not None:
            if tag == "br":
                self.pre.append("\n")
            return
        if tag == "pre":
            self.flush()
            self.pre = []
        elif tag == "br":
            self.inline.append(" ")
        elif tag == "img":
            self.inline.append(values.get("alt", ""))
        elif tag == "code" and self.code < 0:
            self.code = len(self.inline)
        elif tag == "a" and values.get("href"):
            self.link, self.href = len(self.inline), values["href"].strip()
        elif tag in ("td", "th"):
            self.flush()
            self.row = self.row if self.row is not None else []
            self.row.append("")
        elif tag in BLOCKS:
            self.flush()
            if tag in ("ul", "ol"):
                self.lists.append(int(tag == "ol"))
            elif tag == "li":
                number = self.lists[-1] if self.lists else 0
                self.marker = "  " * max(0, len(self.lists) - 1) + (f"{number}. " if number else "- ")
                if number:
                    self.lists[-1] += 1
            elif tag == "table":
                self.rows = 0
            elif tag == "tr":
                self.row = []
            elif re.fullmatch("h[1-6]", tag):
                self.heading, self.heading_id = int(tag[1]), values.get("id", "")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if self.skipped:
            if tag == self.skipped[0]:
                self.skipped.pop()
            return
        if self.main and not self.depth:
            return
        if tag == "pre" and self.pre is not None:
            self.end_pre()
        elif self.pre is not None:
            return
        elif tag == "code" and self.code >= 0:
            text = " ".join("".join(self.inline[self.code :]).split())
            ticks = "`" * (max((len(run) for run in re.findall("`+", text)), default=0) + 1)
            pad = " " if text.startswith("`") or text.endswith("`") else ""
            self.inline[self.code :] = [f"{ticks}{pad}{text}{pad}{ticks}"] if text else []
            self.code = -1
        elif tag == "a" and self.link >= 0:
            self.end_link()
        elif tag in ("td", "th") or tag in BLOCKS:
            self.flush()
            if tag in ("ul", "ol") and self.lists:
                self.lists.pop()
            elif tag == "li":
                self.marker = ""
            elif tag == "tr":
                self.end_row()
            elif re.fullmatch("h[1-6]", tag):
                self.heading = 0
        if self.main and tag == self.main:
            self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data
        if self.skipped or (self.main and not self.depth):
            return
        if self.pre is not None:
            self.pre.append(data)
        elif self.code >= 0:
            self.inline.append(data)
        else:
            data = data.replace("<!--", "&lt;!--").replace("`", "\\`")
            self.inline.append(re.sub(r"([\[\]])", r"\\\1", data) if self.link >= 0 else data)

    def end_link(self) -> None:
        text = " ".join("".join(self.inline[self.link :]).split())
        start, self.link = self.link, -1
        if self.heading and not any(char.isalnum() for char in text):
            text = ""  # the permalink sign after a heading
        elif text and not self.heading:
            text = f"[{text}]({quote(self.href, safe='/:?#@!$&*+,;=%~-._')})"
        space = " " if self.inline[start:] and self.inline[start][:1].isspace() else ""
        self.inline[start:] = [space + text]

    def end_pre(self) -> None:
        text = "".join(self.pre or []).replace("\r", "").strip("\n")
        fence = "`" * max(3, 1 + max((len(run) for run in re.findall("`+", text)), default=0))
        if text.strip():
            self.out.append((f"{fence}{self.language}\n{text}\n{fence}", False))
        self.pre, self.language = None, ""

    def end_row(self) -> None:
        row, self.row = self.row or [], None
        if not any(row):
            return
        cells = [cell.replace("|", "\\|") for cell in row]
        self.out.append((f"| {' | '.join(cells)} |", self.rows > 0))
        if not self.rows:
            self.out.append((f"|{' --- |' * len(cells)}", True))
        self.rows += 1

    def flush(self) -> None:
        text = " ".join("".join(self.inline).split())
        self.inline, self.code, self.link = [], -1, -1
        if not text:
            return
        if self.row:
            self.row[-1] = f"{self.row[-1]} {text}".strip()
        elif self.heading:
            suffix = f" {{#{self.heading_id}}}" if re.fullmatch(r"[^\s{}]+", self.heading_id) else ""
            self.after_item = False
            self.out.append((f"{'#' * self.heading} {text}{suffix}", False))
        else:
            if re.match(r"#{1,6}(?:\s|$)|~~~|=+$|-+$", text):
                text = "\\" + text
            self.out.append((self.marker + text, bool(self.marker and self.out and self.after_item)))
            self.after_item = bool(self.marker)
            self.marker = " " * len(self.marker)


def to_markdown(page: str) -> tuple[str, str]:
    """Return (Markdown, title of the page)."""
    finder = _Finder()
    finder.feed(page)
    finder.close()
    by_role = "main" not in finder.found and bool(finder.role_tag)
    main = (
        "main"
        if "main" in finder.found
        else finder.role_tag or ("article" if "article" in finder.found else "")
    )
    writer = _Writer(main, by_role)
    writer.feed(page)
    writer.close()
    if writer.pre is not None:
        writer.end_pre()
    writer.flush()
    text = ""
    for part, tight in writer.out:
        text += ("\n" if tight else "\n\n") * bool(text) + part
    return text + "\n", " ".join(writer.title.split())
