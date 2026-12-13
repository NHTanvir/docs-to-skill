"""Keywords for each section. Integer maths only, so every machine agrees."""

import re
from collections import Counter
from math import isqrt

from docs_to_skill.sections import Section

TERM = re.compile(r"[^\W\d_](?:[\w.\-]*\w)?")
PER_SECTION = 10
STOPWORDS = frozenset(
    """a about above after again all also an and any are as at be because been before being below between both but
    by can cannot could did do does doing done down each else etc every few for from get gets got had has have
    having he her here how however http https i if in into is isn it its just let like made make makes many may
    me might more most much must my need needs new no nor not now of off on once one only or other our out over
    own per please same see set she should so some source such than that the their them then there these they
    this those through to too true false two under until up us use used uses using very via want was we were
    what when where which while who why will with within without would www you your yours""".split()
)


def terms(text: str) -> list[str]:
    """Lower-case words and API names such as `create_client`, without stopwords."""
    found = (match.group().lower() for match in TERM.finditer(text))
    return [word for word in found if 2 < len(word) <= 40 and word not in STOPWORDS]


def keywords(sections: list[Section]) -> dict[str, list[str]]:
    """Section path -> its best terms. Frequent here and rare elsewhere wins, headings count more."""
    counts = []
    for section in sections:
        body = re.sub(r"\]\([^()\s]*\)|https?://\S+", "] ", section.text.split("\n", 1)[-1])
        count = Counter(terms(body))
        for word in terms(section.title):
            count[word] += 4
        counts.append(count)
    spread = Counter(word for count in counts for word in count)
    out = {}
    for section, count in zip(sections, counts, strict=True):
        score = {word: n * isqrt(len(sections) * 1_000_000 // spread[word]) for word, n in count.items()}
        out[section.path] = sorted(score, key=lambda word: (-score[word], word))[:PER_SECTION]
    return out
