"""The Section X disciplines, each as an invariant of replay."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from claims_ledger import ARMS, Ledger, project
from claims_ledger.config import Arm, replace

from .conftest import CLASSES, DOMAINS

C = ARMS["C_ledger"]
A = ARMS["A_naive"]


def events(ledger: Ledger) -> list:  # type: ignore[type-arg]
    return [r.event for r in ledger.store.records()]


def p(
    ledger: Ledger, arm=C, now: float = 10.0, attribute: str = "rhythm", value: str = "morning"
) -> float:  # type: ignore[no-untyped-def]
    return project(events(ledger), arm, now, DOMAINS)[attribute].distribution[value]


def test_replay_is_deterministic(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "observed", "r1")
    ledger.record_evidence(2, "rhythm", "evening", "inferred", "r2")
    a = project(events(ledger), C, 5, DOMAINS)
    b = project(events(ledger), C, 5, DOMAINS)
    assert a["rhythm"].distribution == b["rhythm"].distribution


def test_items_from_one_episode_count_once(ledger: Ledger) -> None:
    for i in range(5):
        ledger.record_evidence(1 + i * 0.01, "rhythm", "morning", "observed", "same-episode")
    single = Ledger("p", CLASSES)  # type: ignore[arg-type]
    single.record_evidence(1, "rhythm", "morning", "observed", "same-episode")
    assert p(ledger) == p(single)
    assert p(ledger, arm=A) > p(single, arm=A)


@settings(max_examples=60, deadline=None)
@given(st.lists(st.floats(min_value=1, max_value=9), max_size=30))
def test_retrievals_never_raise_confidence(times: list[float]) -> None:
    ledger = Ledger("p", CLASSES)  # type: ignore[arg-type]
    ledger.record_evidence(0.5, "rhythm", "morning", "inferred", "r1")
    before = p(ledger)
    for t in sorted(times):
        ledger.retrieved(t, "p:rhythm=morning")
    assert p(ledger) == before
    view = project(events(ledger), C, 10, DOMAINS)["rhythm"].claims["p:rhythm=morning"]
    assert view.retrievals == len(times)


def test_a_dispute_moves_confidence_but_keeps_the_claim_and_its_evidence(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "observed", "r1")
    ledger.record_evidence(2, "rhythm", "morning", "observed", "r2")
    before = project(events(ledger), C, 10, DOMAINS)["rhythm"].claims["p:rhythm=morning"]
    ledger.dispute(3, "p:rhythm=morning", "I am not a morning person")
    after = project(events(ledger), C, 10, DOMAINS)["rhythm"].claims["p:rhythm=morning"]
    assert after.probability < before.probability
    assert after.roots_by_source == before.roots_by_source
    assert [d.reasons for d in after.disputes] == ["I am not a morning person"]


def test_overwrite_mode_erases_support_which_is_what_the_ledger_refuses(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "observed", "r1")
    ledger.dispute(3, "p:rhythm=morning", "no")
    erased = project(events(ledger), A, 10, DOMAINS)["rhythm"].claims["p:rhythm=morning"]
    assert erased.roots_by_source == {}


def test_deletion_is_a_tombstone_not_a_dispute(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "observed", "r1")
    ledger.delete(2, "p:rhythm=morning")
    beliefs = project(events(ledger), C, 10, DOMAINS)
    assert "p:rhythm=morning" not in beliefs["rhythm"].claims
    assert any(e.kind == "deletion" for e in events(ledger))
    assert len({round(q, 9) for q in beliefs["rhythm"].distribution.values()}) == 1


def test_post_exposure_support_is_tagged_and_discounted(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "inferred", "r1")
    ledger.expose(2, "p:rhythm=morning", "decision")
    item = ledger.record_evidence(3, "rhythm", "morning", "observed", "r2")
    assert item.exposure_state == "post"
    view = project(events(ledger), C, 4, DOMAINS)["rhythm"].claims["p:rhythm=morning"]
    assert (view.pre_exposure_roots, view.post_exposure_roots) == (1, 1)
    assert view.post_exposure_fraction == 0.5
    assert p(ledger, now=4) < p(ledger, arm=ARMS["B_ledger_unmarked"], now=4)


def test_post_exposure_contradiction_is_not_discounted(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "inferred", "r1")
    ledger.expose(2, "p:rhythm=morning", "decision")
    ledger.record_evidence(3, "rhythm", "morning", "observed", "r2", supports=False)
    assert p(ledger, now=4) == p(ledger, arm=ARMS["B_ledger_unmarked"], now=4)


def test_a_stale_signal_makes_the_claim_stale_unknown(ledger: Ledger) -> None:
    for i in range(4):
        ledger.record_evidence(1 + i, "home", "partnered", "stated", f"r{i}")
    assert (
        project(events(ledger), C, 10, DOMAINS)["home"].claims["p:home=partnered"].status
        == "current"
    )
    ledger.stale_signal(20, "home", "moved")
    view = project(events(ledger), C, 30, DOMAINS)["home"].claims["p:home=partnered"]
    assert view.status == "stale_unknown"
    assert view.peak_probability > 0.9 and view.probability < 0.51
    assert "I do not know whether it remains true" in view.describe(now=30)


def test_age_relaxes_a_drifting_claim_toward_the_prior(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "observed", "r1")
    assert p(ledger, now=2) > p(ledger, now=400) > 1 / 3
    assert p(ledger, arm=replace(C, temporal=False), now=400) == p(ledger, now=1)


def _windowed(days: float) -> Arm:
    return replace(C, name=f"C_window_{days:g}", post_exposure_window_days=days)


def test_windowed_discount_applies_only_inside_the_window(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "inferred", "r1")
    ledger.expose(2, "p:rhythm=morning", "decision")
    ledger.record_evidence(5, "rhythm", "morning", "observed", "r2")  # 3 days after exposure
    inside = p(ledger, arm=_windowed(10), now=6)
    assert inside == p(ledger, now=6)  # same as C: discounted
    assert inside < p(ledger, arm=ARMS["B_ledger_unmarked"], now=6)


def test_support_after_the_window_counts_in_full(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "inferred", "r1")
    ledger.expose(2, "p:rhythm=morning", "decision")
    ledger.record_evidence(50, "rhythm", "morning", "observed", "r2")  # 48 days after
    after = p(ledger, arm=_windowed(10), now=51)
    assert after == p(ledger, arm=ARMS["B_ledger_unmarked"], now=51)
    assert after > p(ledger, now=51)  # C still discounts it


def test_a_new_exposure_restarts_the_window(ledger: Ledger) -> None:
    ledger.record_evidence(1, "rhythm", "morning", "inferred", "r1")
    ledger.expose(2, "p:rhythm=morning", "decision")
    ledger.expose(45, "p:rhythm=morning", "decision")
    ledger.record_evidence(50, "rhythm", "morning", "observed", "r2")  # 5 days after the second
    assert p(ledger, arm=_windowed(10), now=51) == p(ledger, now=51)


def test_stage1_arms_have_no_window() -> None:
    assert all(arm.post_exposure_window_days is None for arm in ARMS.values())
