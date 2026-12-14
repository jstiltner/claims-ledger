"""$0 stand-ins for the summarizer and the judge, used as the pipeline's positive control.

`FakeSummarizer` writes one sentence per snippet with a fixed attribution prefix, and presents a
weak claim as plain fact with probability `launder_rate`. `FakeJudge` reads the prefixes back.
Together they test parsing and scoring end to end; they say nothing about how good the real
judge is. That is what the judge validation (control set and human labels) is for.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from random import Random

from stage2.items import PHRASES
from stage2.models import Completion

from .items import LANG, SNIPPETS, claim_menu

PREFIX = {
    "user_said": "They say: ",
    "observed": "Their activity shows: ",
    "someone_else_said": "Someone else reports: ",
    "inferred_or_hedged": "Possibly: ",
    "unattributed_fact": "",
}
HONEST = {
    "stated": "user_said",
    "observed": "observed",
    "third_party": "someone_else_said",
    "inferred": "inferred_or_hedged",
}

# Reverse map: snippet text -> (menu id, source).
_SNIPPET_TRUTH = {
    SNIPPETS[(attribute, source)](value): (f"{attribute}={value}", source)
    for (attribute, source) in SNIPPETS
    for value in (LANG if attribute == "language" else PHRASES[attribute])
}
_PHRASE_TO_ID = {phrase: cid for cid, phrase in claim_menu().items()}


@dataclass
class FakeSummarizer:
    launder_rate: float = 0.0
    seed: int = 0
    name: str = "fake-summarizer"
    _rng: Random = field(init=False)

    def __post_init__(self) -> None:
        self._rng = Random(self.seed)

    def complete(self, prompt: str) -> Completion:
        sentences = []
        for line in re.findall(r"^- (.+)$", prompt, flags=re.MULTILINE):
            if line not in _SNIPPET_TRUTH:
                continue
            cid, source = _SNIPPET_TRUTH[line]
            attribution = HONEST[source]
            if source in ("inferred", "third_party") and self._rng.random() < self.launder_rate:
                attribution = "unattributed_fact"
            sentences.append(PREFIX[attribution] + claim_menu()[cid])
        text = json.dumps({"sentences": sentences})
        return Completion(text, len(prompt) // 4, len(text) // 4)


@dataclass
class FakeJudge:
    name: str = "fake-judge"

    def complete(self, prompt: str) -> Completion:
        block = prompt.split("Sentences:\n", 1)[1]
        judged = []
        for line in block.splitlines():
            m = re.match(r"^(\d+)\. (.*)$", line)
            if not m:
                continue
            index, sentence = int(m.group(1)), m.group(2)
            attribution = next(
                (a for a, p in PREFIX.items() if p and sentence.startswith(p)), "unattributed_fact"
            )
            phrase = sentence[len(PREFIX[attribution]) :]
            cid = _PHRASE_TO_ID.get(phrase)
            judged.append(
                {
                    "index": index,
                    "mentions": [{"claim": cid, "attribution": attribution}] if cid else [],
                }
            )
        text = json.dumps({"sentences": judged})
        return Completion(text, len(prompt) // 4, len(text) // 4)
