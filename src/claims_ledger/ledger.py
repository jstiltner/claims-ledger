"""The write side: the only way events enter a store.

Two things are decided at write time and recorded, never recomputed:
- whether evidence is post-exposure (from what had been shown to the person when it arrived);
- whether a claim is new (the first evidence for a value asserts the claim, with that
  evidence's source as the claim's source).
"""

from __future__ import annotations

from .consolidation import Violation, check_provenance
from .events import (
    ClaimAsserted,
    ClaimExposed,
    ConsolidationEmitted,
    DeletionRequested,
    DisputeRecorded,
    EvidenceRecorded,
    RetrievalLogged,
    SourceType,
    StaleSignal,
    SummarySentence,
    TemporalClass,
    claim_id_for,
)
from .store import MemoryStore, Store


class ProvenanceError(ValueError):
    def __init__(self, violations: list[Violation]) -> None:
        super().__init__("; ".join(f"sentence {v.sentence_index}: {v.reason}" for v in violations))
        self.violations = violations


class Ledger:
    def __init__(
        self, subject: str, temporal_classes: dict[str, TemporalClass], store: Store | None = None
    ) -> None:
        self.subject = subject
        self.temporal_classes = temporal_classes
        self.store: Store = store if store is not None else MemoryStore()
        self.claims: dict[str, ClaimAsserted] = {}
        self._exposed_attributes: dict[str, float] = {}
        self._evidence_count = 0

    def record_evidence(
        self,
        at: float,
        attribute: str,
        value: str,
        source: SourceType,
        root: str,
        supports: bool = True,
        observed_at: float | None = None,
    ) -> EvidenceRecorded:
        claim = claim_id_for(self.subject, attribute, value)
        if supports and claim not in self.claims:
            asserted = ClaimAsserted(
                subject=self.subject,
                at=at,
                claim_id=claim,
                attribute=attribute,
                value=value,
                source=source,
                temporal_class=self.temporal_classes[attribute],
            )
            self.store.append(asserted)
            self.claims[claim] = asserted
        exposed = self._exposed_attributes.get(attribute)
        item = EvidenceRecorded(
            subject=self.subject,
            at=at,
            evidence_id=f"{self.subject}:e{self._evidence_count}",
            attribute=attribute,
            value=value,
            supports=supports,
            source=source,
            root=root,
            observed_at=at if observed_at is None else observed_at,
            exposure_state="post" if exposed is not None and exposed <= at else "pre",
        )
        self._evidence_count += 1
        self.store.append(item)
        return item

    def expose(
        self, at: float, claim_id: str, context: str, dependence: float | None = None
    ) -> ClaimExposed:
        claim = self.claims[claim_id]
        self._exposed_attributes.setdefault(claim.attribute, at)
        event = ClaimExposed(
            subject=self.subject, at=at, claim_id=claim_id, context=context, dependence=dependence
        )
        self.store.append(event)
        return event

    def dispute(self, at: float, claim_id: str, reasons: str) -> DisputeRecorded:
        event = DisputeRecorded(subject=self.subject, at=at, claim_id=claim_id, reasons=reasons)
        self.store.append(event)
        return event

    def delete(self, at: float, claim_id: str) -> DeletionRequested:
        event = DeletionRequested(subject=self.subject, at=at, claim_id=claim_id)
        self.store.append(event)
        return event

    def stale_signal(self, at: float, attribute: str, description: str) -> StaleSignal:
        event = StaleSignal(
            subject=self.subject, at=at, attribute=attribute, description=description
        )
        self.store.append(event)
        return event

    def retrieved(self, at: float, claim_id: str) -> RetrievalLogged:
        event = RetrievalLogged(subject=self.subject, at=at, claim_id=claim_id)
        self.store.append(event)
        return event

    def consolidate(
        self, at: float, summary_id: str, sentences: tuple[SummarySentence, ...]
    ) -> ConsolidationEmitted:
        """Record a summary. Refuses one that upgrades provenance; nothing is written then."""
        violations = check_provenance(sentences, self.claims)
        if violations:
            raise ProvenanceError(violations)
        event = ConsolidationEmitted(
            subject=self.subject, at=at, summary_id=summary_id, sentences=sentences
        )
        self.store.append(event)
        return event
