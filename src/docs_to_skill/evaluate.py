"""Measure how often the keyword index leads to the right section."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from docs_to_skill import UserError
from docs_to_skill.index import terms
from docs_to_skill.output import load_manifest


def stem(word: str) -> str:
    """Folds plain plurals only, so that "retries" finds "retry"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def rank(question: str, sections: list[dict[str, object]]) -> list[str]:
    """Section paths, best first. A match in the title counts twice as much as one in the keywords."""
    asked = {stem(word) for word in terms(question)}
    scored = []
    for section in sections:
        title = {stem(word) for word in terms(str(section["title"]))}
        words = section["keywords"]
        known = {stem(str(word)) for word in words} if isinstance(words, list) else set()
        if score := 2 * len(asked & title) + len(asked & known):
            scored.append((-score, str(section["path"])))
    return [path for _, path in sorted(scored)]


@dataclass(frozen=True)
class Answer:
    ask: str
    expect: str
    place: int  # 1 is best, 0 is not found


def evaluate(skill: Path, questions: Path) -> list[Answer]:
    sections = load_manifest(skill).get("sections")
    if not isinstance(sections, list) or not all(
        isinstance(s, dict) and {"path", "source", "title", "anchors", "keywords"} <= s.keys()
        for s in sections
    ):
        raise UserError("the manifest has no usable list of sections, build the skill again")
    try:
        data = tomllib.loads(questions.read_text("utf-8"))
    except (OSError, ValueError) as error:
        raise UserError(f"{questions} cannot be read: {error}") from error
    asked = data.get("q")
    if not isinstance(asked, list) or not asked:
        raise UserError(f"{questions} has no [[q]] entries")
    answers = []
    for number, entry in enumerate(asked, 1):
        ask, expect = (entry.get("ask"), entry.get("expect")) if isinstance(entry, dict) else (None, None)
        if not isinstance(ask, str) or not isinstance(expect, str):
            raise UserError(f"{questions}: question {number} needs `ask` and `expect` as text")
        page, _, anchor = expect.partition("#")
        right = {
            s["path"]
            for s in sections
            if page in (s["path"], s["source"]) and (not anchor or anchor in s["anchors"])
        }
        if not right:
            raise UserError(f"{questions}: question {number} expects {expect}, which is not in the skill")
        order = rank(ask, sections)
        answers.append(Answer(ask, expect, next((i for i, path in enumerate(order, 1) if path in right), 0)))
    return answers
