"""Sentence selection for paper abstracts. Only numeric weights ship with the app."""
import json
import re
from functools import lru_cache
from pathlib import Path

WEIGHTS = Path(__file__).with_name("salience.json")


def terms(text):
    return {t for t in re.findall(r"\w+", text.casefold()) if len(t) > 2} - {
        "the", "and", "with", "from", "are", "for", "that", "this", "our", "using",
    }


def features(title, sentence, index, count):
    topic, words = terms(title), terms(sentence)
    shared = len(topic & words)
    return [
        shared / max(1, len(topic)),
        shared / max(1, len(words)),
        min(len(words), 50) / 25,
        index / max(1, count - 1),
        int(index == 0), int(index == count - 1),
        int(bool(re.search(r"\d", sentence))),
        *[int(bool(words & set(group.split()))) for group in (
            "propose present introduce develop provide proposed",
            "paper work study article", "novel new first",
            "show demonstrate find prove establish", "model method framework algorithm approach",
            "results experiments experimental evaluation", "outperforms performance accuracy",
            "recent however despite although existing", "specifically furthermore additionally also",
            "these such which they", "code available github",
        )],
    ]


@lru_cache(maxsize=1)
def weights():
    return json.loads(WEIGHTS.read_text())["weights"]


def salience(title, sentence, index, count):
    return sum(w * x for w, x in zip(weights(), features(title, sentence, index, count), strict=True))
