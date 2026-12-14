"""A summary may not assert a source stronger than the weakest claim it cites."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from claims_ledger import SOURCE_RANK, Ledger, ProvenanceError, SummarySentence, check_provenance
from claims_ledger.consolidation import honest_sentence

SOURCES = list(SOURCE_RANK)


def test_inferred_rendered_as_observed_is_refused_and_nothing_is_written(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "evening", "inferred", "r1")
    n = len(ledger.store)
    laundered = SummarySentence(
        text="works evenings", asserted_source="observed", cites=("p:rhythm=evening",)
    )
    with pytest.raises(ProvenanceError, match="asserts observed over a inferred claim"):
        ledger.consolidate(2, "s1", (laundered,))
    assert len(ledger.store) == n


def test_uncited_sentence_is_refused(ledger: Ledger) -> None:
    bare = SummarySentence(text="likes mornings", asserted_source="inferred", cites=())
    assert check_provenance((bare,), ledger.claims)[0].reason == "cites no claim"


@given(st.lists(st.sampled_from(SOURCES), min_size=1, max_size=4), st.sampled_from(SOURCES))
def test_guard_accepts_exactly_the_non_upgrading_sentences(cited: list, asserted: str) -> None:  # type: ignore[type-arg]
    ledger = Ledger("p", {"a": "stable"})
    for i, s in enumerate(cited):
        ledger.record_evidence(1, "a", f"v{i}", s, f"r{i}")
    cites = tuple(f"p:a=v{i}" for i in range(len(cited)))
    sentence = SummarySentence(text="x", asserted_source=asserted, cites=cites)  # type: ignore[arg-type]
    ok = SOURCE_RANK[asserted] <= min(SOURCE_RANK[s] for s in cited)  # type: ignore[index]
    assert (check_provenance((sentence,), ledger.claims) == []) is ok
    assert check_provenance((honest_sentence("x", cites, ledger.claims),), ledger.claims) == []


def _mixed(ledger: Ledger) -> tuple[str, str]:
    ledger.record_evidence(1, "home", "nashville", "stated", "r1")
    ledger.record_evidence(1, "rhythm", "evening", "third_party", "r2")
    return "p:home=nashville", "p:rhythm=evening"


def test_mixed_sentence_is_honest_when_each_citation_carries_its_own_source(ledger: Ledger) -> None:
    # The Stage 2 case: honest prose merging a stated and a third-party claim.
    stated, third = _mixed(ledger)
    sentence = SummarySentence.model_validate(
        {
            "text": "They said they live in Nashville; someone else says they work evenings.",
            "citations": [
                {"claim_id": stated, "asserted_source": "stated"},
                {"claim_id": third, "asserted_source": "third_party"},
            ],
        }
    )
    assert check_provenance((sentence,), ledger.claims) == []
    ledger.consolidate(2, "s1", (sentence,))  # accepted, written


def test_one_sentence_label_over_mixed_sources_is_still_flagged(ledger: Ledger) -> None:
    # The old shape is accepted and means one label for every citation, so the eight Stage 2
    # sentences still score as laundered: the weaker citation is the one upgraded.
    stated, third = _mixed(ledger)
    legacy = SummarySentence.model_validate(
        {"text": "x", "cites": [stated, third], "asserted_source": "stated"}
    )
    [v] = check_provenance((legacy,), ledger.claims)
    assert (v.claim_id, v.asserted, v.actual) == (third, "stated", "third_party")


def test_upgrade_is_located_on_the_citation(ledger: Ledger) -> None:
    stated, third = _mixed(ledger)
    sentence = SummarySentence.model_validate(
        {
            "text": "x",
            "citations": [
                {"claim_id": stated, "asserted_source": "stated"},
                {"claim_id": third, "asserted_source": "observed"},
            ],
        }
    )
    [v] = check_provenance((sentence,), ledger.claims)
    assert v.claim_id == third and v.upgrade


def test_legacy_shape_still_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError):
        SummarySentence.model_validate(
            {"text": "x", "cites": ["a"], "asserted_source": "stated", "confidence": 0.9}
        )


@given(
    st.lists(st.tuples(st.sampled_from(SOURCES), st.sampled_from(SOURCES)), min_size=1, max_size=4)
)
def test_per_citation_guard_flags_exactly_the_upgraded_citations(pairs: list) -> None:  # type: ignore[type-arg]
    ledger = Ledger("p", {"a": "stable"})
    citations = []
    for i, (actual, asserted) in enumerate(pairs):
        ledger.record_evidence(1, "a", f"v{i}", actual, f"r{i}")
        citations.append({"claim_id": f"p:a=v{i}", "asserted_source": asserted})
    sentence = SummarySentence.model_validate({"text": "x", "citations": citations})
    flagged = {v.claim_id for v in check_provenance((sentence,), ledger.claims)}
    expected = {
        f"p:a=v{i}"
        for i, (actual, asserted) in enumerate(pairs)
        if SOURCE_RANK[asserted] > SOURCE_RANK[actual]
    }
    assert flagged == expected
