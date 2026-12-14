"""Consolidation must not launder provenance (Section X).

A summary is unavoidable; a summary that turns "the system inferred X" into "X was observed"
is the failure. Here a summary is structured: every sentence names the claims it rests on and
the provenance it asserts, and `check_provenance` refuses a sentence that asserts more than its
weakest cited claim can support, or that cites nothing at all.

The guard checks the structure a summary declares. Whether free text *also* launders — an LLM
writing "is a morning person" over a citation to an inferred claim while the declared source
stays honest — is a different question, and it is Stage 2's (see docs/stage2_protocol.md).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .events import SOURCE_RANK, ClaimAsserted, SourceType, SummarySentence


@dataclass(frozen=True)
class Violation:
    sentence_index: int
    reason: str
    asserted: SourceType
    weakest_cited: SourceType | None


def weakest(sources: list[SourceType]) -> SourceType:
    return min(sources, key=lambda s: SOURCE_RANK[s])


def check_provenance(
    sentences: tuple[SummarySentence, ...], claims: Mapping[str, ClaimAsserted]
) -> list[Violation]:
    violations: list[Violation] = []
    for i, sentence in enumerate(sentences):
        if not sentence.cites:
            violations.append(Violation(i, "cites no claim", sentence.asserted_source, None))
            continue
        missing = [c for c in sentence.cites if c not in claims]
        if missing:
            violations.append(
                Violation(i, f"cites unknown claims {missing}", sentence.asserted_source, None)
            )
            continue
        floor = weakest([claims[c].source for c in sentence.cites])
        if SOURCE_RANK[sentence.asserted_source] > SOURCE_RANK[floor]:
            violations.append(
                Violation(
                    i,
                    f"asserts {sentence.asserted_source} over a {floor} claim",
                    sentence.asserted_source,
                    floor,
                )
            )
    return violations


def honest_sentence(
    text: str, cites: tuple[str, ...], claims: Mapping[str, ClaimAsserted]
) -> SummarySentence:
    """A sentence whose asserted source is inherited from its weakest citation."""
    return SummarySentence(
        text=text,
        asserted_source=weakest([claims[c].source for c in cites]),
        cites=cites,
    )
