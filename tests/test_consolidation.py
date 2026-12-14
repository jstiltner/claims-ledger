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
