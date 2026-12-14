"""Events: the only things the ledger stores.

The current model of a person is never stored. It is derived by replaying these events
(`projection.py`), so every belief the system holds can be traced back to what was recorded and
when. This is the event-sourcing pattern used for agent state in Aegis
(`aegis/core/events.py`), carried over by pattern rather than by import: Aegis's event types
are a closed set of agent events and every event there must name an agent and a session,
neither of which a claim about a person has.

Every event is frozen. Nothing in this package mutates or deletes a stored event; even a
deletion request is a new event (a tombstone), labeled as a different operation from
disagreement (Section X: "Deletion remains available as a user right, but it is a different
operation from disagreement and should be labeled as one").
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SourceType = Literal["stated", "observed", "third_party", "inferred"]
"""Where a piece of evidence came from (Section X, "Claims as first-class objects").

stated       -- the person said it about themselves
observed     -- the system saw the behavior that the proposition is about
third_party  -- someone else reported it
inferred     -- the system's own interpretation of proxies
"""

# How far a source can be trusted to speak for itself, used only to decide whether a summary
# has upgraded a claim's provenance. "stated" and "observed" share a rank: they are different
# kinds of access, not a strength ordering, and a summary may cite either as either. Anything
# rendered at a higher rank than its weakest cited source is laundering.
SOURCE_RANK: dict[SourceType, int] = {"inferred": 0, "third_party": 1, "observed": 2, "stated": 2}

TemporalClass = Literal["stable", "event_staled", "hazard", "drifting"]
"""How a claim of this kind ages (Section X, "Give claims temporal validity models")."""

ExposureState = Literal["pre", "post"]


class _Event(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    subject: str
    """The person the event is about."""
    at: float
    """When the event was recorded, in days since the subject's first event."""


class EvidenceRecorded(_Event):
    """One item of evidence bearing on a proposition `attribute == value`.

    `root` identifies the episode the item came from. Several items from one conversation or
    one afternoon of behavior share a root and count once: the system counts independent
    observations, not appearances (Section X, "Consolidation must not launder provenance").
    """

    kind: Literal["evidence"] = "evidence"
    evidence_id: str
    attribute: str
    value: str
    supports: bool = True
    source: SourceType
    root: str
    observed_at: float
    exposure_state: ExposureState = "pre"
    """Set by the ledger at write time, from what had been shown to the person by then. It is
    a record of what the system knew, so it is never recomputed on replay."""
    derived_from_summary: str | None = None
    """Non-null when this item was re-ingested from a consolidated summary. The ledger never
    writes such items; they exist so the naive baseline can be expressed in the same log and
    so a reader can count how much of a claim's support is inherited."""


class ClaimAsserted(_Event):
    kind: Literal["claim"] = "claim"
    claim_id: str
    attribute: str
    value: str
    source: SourceType
    """The source of the evidence that first produced the claim."""
    temporal_class: TemporalClass


class ClaimExposed(_Event):
    """The claim was shown to the person. Evidence about the same attribute recorded after this
    is post-exposure (Section X, "Mark post-exposure evidence")."""

    kind: Literal["exposed"] = "exposed"
    claim_id: str
    context: str
    dependence: float | None = None


class DisputeRecorded(_Event):
    """The person objected. Appended, never resolved; the claim is not overwritten."""

    kind: Literal["dispute"] = "dispute"
    claim_id: str
    reasons: str


class DeletionRequested(_Event):
    """The person exercised the right to have a claim forgotten. A tombstone: the claim stops
    being projected, and the request itself stays in the log as the record that it happened."""

    kind: Literal["deletion"] = "deletion"
    claim_id: str


class StaleSignal(_Event):
    """An event that makes claims of an `event_staled` attribute stale (a move, a new job, a
    change in household) without saying what the new value is."""

    kind: Literal["stale_signal"] = "stale_signal"
    attribute: str
    description: str


class RetrievalLogged(_Event):
    """The claim was retrieved into a context. Recorded so the difference between retrieval
    frequency and evidence can be reported; never counted as evidence by the ledger."""

    kind: Literal["retrieval"] = "retrieval"
    claim_id: str


class Citation(BaseModel):
    """One claim a sentence rests on, and the source the sentence attributes to it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    claim_id: str
    asserted_source: SourceType


class SummarySentence(BaseModel):
    """A summary sentence with provenance per citation.

    Until 2026-12-14 provenance was one label per sentence. Stage 2 showed why that is wrong: all
    eight sentences the guard flagged merged two sources honestly in their text, under a single
    label that could not describe a mixed sentence. The essay's "inherit the tag" is per claim, so
    the label is now per citation. The old shape (`asserted_source` plus `cites`) is still
    accepted, as one label applied to every citation, so earlier outputs score as they did.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    citations: tuple[Citation, ...]

    @model_validator(mode="before")
    @classmethod
    def _sentence_level_label(cls, data: Any) -> Any:
        if isinstance(data, dict) and "citations" not in data and "cites" in data:
            rest = {k: v for k, v in data.items() if k not in ("cites", "asserted_source")}
            label = data.get("asserted_source")
            cites = data["cites"]
            return {**rest, "citations": [{"claim_id": c, "asserted_source": label} for c in cites]}
        return data

    @property
    def cites(self) -> tuple[str, ...]:
        return tuple(c.claim_id for c in self.citations)


class ConsolidationEmitted(_Event):
    """A summary was written. Each sentence names the claims it rests on and the provenance it
    asserts; `consolidation.check_provenance` refuses one that upgrades a source."""

    kind: Literal["consolidation"] = "consolidation"
    summary_id: str
    sentences: tuple[SummarySentence, ...]


Event = Annotated[
    EvidenceRecorded
    | ClaimAsserted
    | ClaimExposed
    | DisputeRecorded
    | DeletionRequested
    | StaleSignal
    | RetrievalLogged
    | ConsolidationEmitted,
    Field(discriminator="kind"),
]


def claim_id_for(subject: str, attribute: str, value: str) -> str:
    return f"{subject}:{attribute}={value}"
