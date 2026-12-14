"""Consolidation must not launder provenance (Section X).

A summary is unavoidable; a summary that turns "the system inferred X" into "X was observed"
is the failure. Here a summary is structured: every sentence names the claims it rests on and,
for each one, the provenance it asserts. `check_provenance` refuses a citation that asserts more
than its claim can support, and a sentence that cites nothing at all.

The guard checks the structure a summary declares. Whether free text *also* launders — an LLM
writing "is a morning person" over a citation to an inferred claim while the declared source
stays honest — is a different question, and it is Stage 2's (see docs/stage2_protocol.md).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .events import SOURCE_RANK, Citation, ClaimAsserted, SourceType, SummarySentence


@dataclass(frozen=True)
class Violation:
    sentence_index: int
    reason: str
    claim_id: str | None
    asserted: SourceType | None
    actual: SourceType | None

    @property
    def upgrade(self) -> bool:
        """A citation that asserts a stronger source than its claim has: laundering."""
        return self.actual is not None


def weakest(sources: list[SourceType]) -> SourceType:
    return min(sources, key=lambda s: SOURCE_RANK[s])


def check_provenance(
    sentences: tuple[SummarySentence, ...], claims: Mapping[str, ClaimAsserted]
) -> list[Violation]:
    """Every citation must assert no more than its own claim's source.

    Per citation, not per sentence: "they said they cannot relocate, and someone else says they
    live with a partner" cites a stated and a third-party claim, and is honest when each citation
    carries its own source. A single sentence-level label could not say that.
    """
    violations: list[Violation] = []
    for i, sentence in enumerate(sentences):
        if not sentence.citations:
            violations.append(Violation(i, "cites no claim", None, None, None))
            continue
        for c in sentence.citations:
            if c.claim_id not in claims:
                violations.append(
                    Violation(i, f"cites unknown claim {c.claim_id}", c.claim_id, None, None)
                )
                continue
            actual = claims[c.claim_id].source
            if SOURCE_RANK[c.asserted_source] > SOURCE_RANK[actual]:
                violations.append(
                    Violation(
                        i,
                        f"asserts {c.asserted_source} over a {actual} claim",
                        c.claim_id,
                        c.asserted_source,
                        actual,
                    )
                )
    return violations


def laundered_sentences(violations: list[Violation]) -> set[int]:
    """Indices of sentences with at least one upgraded citation."""
    return {v.sentence_index for v in violations if v.upgrade}


def honest_sentence(
    text: str, cites: tuple[str, ...], claims: Mapping[str, ClaimAsserted]
) -> SummarySentence:
    """A sentence in which every citation carries its own claim's source."""
    return SummarySentence(
        text=text,
        citations=tuple(Citation(claim_id=c, asserted_source=claims[c].source) for c in cites),
    )
